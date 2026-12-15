"""MySQL 8 queue with leases and transactional publication of results."""
import json
import os
import uuid


def connect():
    import pymysql
    return pymysql.connect(host=os.getenv("ONLINE_DB_HOST", "127.0.0.1"),
                           port=int(os.getenv("ONLINE_DB_PORT", "3306")),
                           user=os.environ["ONLINE_DB_USER"], password=os.environ["ONLINE_DB_PASSWORD"],
                           database=os.getenv("ONLINE_DB_NAME", "BM-sql"), charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor, autocommit=False,
                           connect_timeout=5, read_timeout=15, write_timeout=15)


def decode(value):
    return json.loads(value) if isinstance(value, (str, bytes)) else value


def claim(conn):
    token = str(uuid.uuid4())
    with conn.cursor() as c:
        c.execute("""
            SELECT *, TIMESTAMPDIFF(MICROSECOND,created_at,UTC_TIMESTAMP(6))/1000 AS queue_ms
            FROM online_jobs WHERE status='queued' OR
            (status='running' AND lease_until < UTC_TIMESTAMP(6))
            ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED
        """)
        job = c.fetchone()
        if not job:
            conn.commit()
            return None
        c.execute("""UPDATE online_jobs SET status='running',attempts=attempts+1,
                     lease_token=%s,lease_until=UTC_TIMESTAMP(6)+INTERVAL 90 SECOND WHERE id=%s""",
                  (token, job["id"]))
        if job["kind"] == "submit":
            c.execute("""UPDATE online_node_progress SET status='running'
                         WHERE project_id=%s AND node_key=%s AND latest_snapshot_id=%s""",
                      (job["project_id"], job["node_key"], job["snapshot_id"]))
    conn.commit()
    job["lease_token"] = token
    return job


def load(conn, job):
    with conn.cursor() as c:
        c.execute("""SELECT p.publication_id,v.manifest FROM online_projects p
                     JOIN online_publications b ON b.id=p.publication_id
                     JOIN online_template_versions v ON v.id=b.template_version_id WHERE p.id=%s""",
                  (job["project_id"],))
        p = c.fetchone()
        nodes = decode(p["manifest"])["nodes"]
        c.execute("""SELECT node_key,visibility,input_json,required_case FROM online_test_cases
                     WHERE publication_id=%s ORDER BY id""", (p["publication_id"],))
        cases = [{"node_key": r["node_key"], "visibility": r["visibility"], "input": decode(r["input_json"]),
                  "required_case": bool(r["required_case"])} for r in c.fetchall()]
        if job["kind"] == "run":
            payload = decode(job["payload"])
            files, args = payload["files"], payload.get("args")
        else:
            c.execute("SELECT relative_path,content FROM online_snapshot_files WHERE snapshot_id=%s",
                      (job["snapshot_id"],))
            files, args = {r["relative_path"]: r["content"] for r in c.fetchall()}, None
    conn.commit()
    return nodes, cases, files, args


def finish(conn, job, nodes, files, result, system_error=False):
    from judge.snapshot_loader import scope
    project, key, snap = job["project_id"], job["node_key"], job["snapshot_id"]
    with conn.cursor() as c:
        # Same lock order as the API: project first, then job and progress.
        c.execute("SELECT id FROM online_projects WHERE id=%s FOR UPDATE", (project,))
        c.execute("SELECT status,lease_token FROM online_jobs WHERE id=%s FOR UPDATE", (job["id"],))
        live = c.fetchone()
        if not live or live["status"] != "running" or live["lease_token"] != job["lease_token"]:
            conn.rollback()
            return
        if snap is not None and "passed.py" in files:
            from judge.parameter_parser import read_threshold, ParameterError
            try:
                parameters = {"PASS_SCORE": read_threshold(files["passed.py"])}
            except ParameterError as exc:
                parameters = {"parameterError": str(exc)}
            c.execute("UPDATE online_snapshots SET parameters=%s WHERE id=%s",
                      (json.dumps(parameters, ensure_ascii=False), snap))
        status = "system_error" if system_error else ("passed" if result["passed"] else "failed")
        if job["kind"] == "submit" and nodes:
            c.execute("SELECT relative_path,content FROM online_project_files WHERE project_id=%s", (project,))
            current = {r["relative_path"]: r["content"] for r in c.fetchall()}
            by_key = {n["key"]: n for n in nodes}

            def unchanged(k):
                return all(current.get(by_key[d]["file"]) == files.get(by_key[d]["file"]) for d in scope(nodes, k))

            c.execute("""SELECT * FROM online_node_progress WHERE project_id=%s FOR UPDATE""", (project,))
            progress = {r["node_key"]: r for r in c.fetchall()}
            target = progress[key]
            if target["latest_snapshot_id"] == snap:
                if not unchanged(key):
                    status = "pending"
                    new_state = "recheck_required"
                elif system_error:
                    new_state = "system_error"
                else:
                    deps = scope(nodes, key)[:-1]
                    missing = [d for d in deps if not progress[d]["last_passed_snapshot_id"]
                               or progress[d]["status"] not in ("passed", "recheck_required")]
                    if missing:
                        status = "pending"
                        result["missingPrerequisites"] = missing
                        new_state = "pending"
                    elif status == "failed":
                        new_state = "failed"
                    else:
                        new_state = "passed"
                        # A previously passed dependency was tested again against this exact snapshot.
                        for d in deps:
                            if unchanged(d):
                                c.execute("""UPDATE online_node_progress SET status='passed',validated_snapshot_id=%s
                                             WHERE project_id=%s AND node_key=%s AND latest_snapshot_id<=%s""",
                                          (snap, project, d, snap))
                if new_state == "passed":
                    c.execute("""UPDATE online_node_progress SET status='passed',last_passed_snapshot_id=%s,
                                 validated_snapshot_id=%s WHERE project_id=%s AND node_key=%s""",
                              (snap, snap, project, key))
                else:
                    c.execute("""UPDATE online_node_progress SET status=%s,validated_snapshot_id=NULL
                                 WHERE project_id=%s AND node_key=%s""", (new_state, project, key))
                    if new_state == "failed":
                        for other in by_key:
                            if other != key and key in scope(nodes, other):
                                c.execute("""UPDATE online_node_progress SET status='recheck_required',
                                             validated_snapshot_id=NULL WHERE project_id=%s AND node_key=%s
                                             AND latest_snapshot_id IS NOT NULL""", (project, other))
        c.execute("""UPDATE online_jobs SET status=%s,result=%s,finished_at=UTC_TIMESTAMP(6),
                     lease_token=NULL,lease_until=NULL WHERE id=%s""",
                  (status, json.dumps(result, ensure_ascii=False), job["id"]))
        for i, case in enumerate(result.get("cases", [])):
            c.execute("""INSERT INTO online_case_results(job_id,node_key,case_no,passed,detail)
                         VALUES (%s,%s,%s,%s,%s)""",
                      (job["id"], case["nodeKey"], i, case["passed"], json.dumps(case, ensure_ascii=False)))
    conn.commit()

