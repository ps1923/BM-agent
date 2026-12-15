"""MySQL queue with hard deadlines, leases, and node-level durable results."""
import json
import os
import uuid

from judge.recheck import blocked_progress_status, dependency_hash


class LeaseLost(RuntimeError):
    pass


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


def _expire_due(conn):
    """Close unclaimed or lease-lost work. Expired jobs are never automatically rerun."""
    with conn.cursor() as c:
        c.execute("""SELECT id,project_id FROM online_jobs
                     WHERE status IN ('queued','running') AND
                       ((deadline_at IS NOT NULL AND deadline_at<=UTC_TIMESTAMP(6)) OR
                        (status='running' AND lease_until<=UTC_TIMESTAMP(6)))
                     ORDER BY project_id,id LIMIT 50""")
        candidates = c.fetchall()
    for candidate in candidates:
        with conn.cursor() as c:
            # API writes take the project lock before a job lock. Keep the same order here.
            c.execute("SELECT id FROM online_projects WHERE id=%s FOR UPDATE", (candidate["project_id"],))
            c.execute("""SELECT id,kind,snapshot_id,node_key,status FROM online_jobs
                         WHERE id=%s FOR UPDATE""", (candidate["id"],))
            job = c.fetchone()
            if not job or job["status"] not in ("queued", "running"):
                conn.commit()
                continue
            c.execute("""UPDATE online_jobs SET status='system_error',
                         result=%s,finished_at=UTC_TIMESTAMP(6),lease_token=NULL,lease_until=NULL
                         WHERE id=%s AND status IN ('queued','running')""",
                      (json.dumps({"error": "job_deadline_expired", "cases": []}), job["id"]))
            c.execute("""UPDATE online_job_nodes SET status='system_error',
                         summary=COALESCE(summary,JSON_OBJECT('error','job_deadline_expired')),
                         finished_at=UTC_TIMESTAMP(6)
                         WHERE job_id=%s AND status IN ('queued','running')""", (job["id"],))
            if job["kind"] == "submit" and job["snapshot_id"] is not None:
                c.execute("""UPDATE online_node_progress SET status='system_error'
                             WHERE project_id=%s AND node_key=%s AND latest_snapshot_id=%s
                               AND status IN ('queued','running')""",
                          (candidate["project_id"], job["node_key"], job["snapshot_id"]))
        conn.commit()


def claim(conn):
    _expire_due(conn)
    token = str(uuid.uuid4())
    lease_seconds = int(os.getenv("ONLINE_LEASE_SECONDS", "90"))
    with conn.cursor() as c:
        c.execute("""SELECT *,TIMESTAMPDIFF(MICROSECOND,created_at,UTC_TIMESTAMP(6))/1000 AS queue_ms
                     FROM online_jobs
                     WHERE status='queued' AND (deadline_at IS NULL OR deadline_at>UTC_TIMESTAMP(6))
                     ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED""")
        job = c.fetchone()
        if not job:
            conn.commit()
            return None
        c.execute("""UPDATE online_jobs SET status='running',attempts=attempts+1,
                     lease_token=%s,lease_until=LEAST(COALESCE(deadline_at,
                       UTC_TIMESTAMP(6)+INTERVAL %s SECOND),
                       UTC_TIMESTAMP(6)+INTERVAL %s SECOND) WHERE id=%s AND status='queued'""",
                  (token, lease_seconds, lease_seconds, job["id"]))
        if job["kind"] == "submit" and job["snapshot_id"] is not None:
            c.execute("""UPDATE online_node_progress SET status='running'
                         WHERE project_id=%s AND node_key=%s AND latest_snapshot_id=%s""",
                      (job["project_id"], job["node_key"], job["snapshot_id"]))
    conn.commit()
    job["lease_token"] = token
    return job


def renew(conn, job):
    lease_seconds = int(os.getenv("ONLINE_LEASE_SECONDS", "90"))
    with conn.cursor() as c:
        c.execute("""UPDATE online_jobs SET lease_until=LEAST(COALESCE(deadline_at,
                     UTC_TIMESTAMP(6)+INTERVAL %s SECOND),
                     UTC_TIMESTAMP(6)+INTERVAL %s SECOND)
                     WHERE id=%s AND status='running' AND lease_token=%s
                       AND (deadline_at IS NULL OR deadline_at>UTC_TIMESTAMP(6))""",
                  (lease_seconds, lease_seconds, job["id"], job["lease_token"]))
    conn.commit()
    if not c.rowcount:
        raise LeaseLost("作业租约已失效")


def load(conn, job):
    with conn.cursor() as c:
        c.execute("""SELECT p.publication_id,v.manifest FROM online_projects p
                     JOIN online_publications b ON b.id=p.publication_id
                     JOIN online_template_versions v ON v.id=b.template_version_id WHERE p.id=%s""",
                  (job["project_id"],))
        publication = c.fetchone()
        nodes = decode(publication["manifest"])["nodes"]
        c.execute("""SELECT node_key,visibility,input_json,required_case FROM online_test_cases
                     WHERE publication_id=%s ORDER BY id""", (publication["publication_id"],))
        cases = [{"node_key": r["node_key"], "visibility": r["visibility"],
                  "input": decode(r["input_json"]), "required_case": bool(r["required_case"])}
                 for r in c.fetchall()]
        if job["kind"] == "run":
            payload = decode(job["payload"])
            files, args = payload["files"], payload.get("args")
        else:
            c.execute("SELECT relative_path,content FROM online_snapshot_files WHERE snapshot_id=%s",
                      (job["snapshot_id"],))
            files, args = {r["relative_path"]: r["content"] for r in c.fetchall()}, None
        c.execute("SELECT * FROM online_node_progress WHERE project_id=%s", (job["project_id"],))
        progress = {r["node_key"]: r for r in c.fetchall()}
        # Backfill verification for legacy progress records that have no dependency hash.
        for row in progress.values():
            if row.get("last_passed_snapshot_id") and not row.get("dependency_hash"):
                c.execute("SELECT relative_path,content FROM online_snapshot_files WHERE snapshot_id=%s",
                          (row["last_passed_snapshot_id"],))
                row["last_passed_files"] = {r["relative_path"]: r["content"] for r in c.fetchall()}
        c.execute("""SELECT * FROM online_job_nodes WHERE job_id=%s ORDER BY execution_order""", (job["id"],))
        job_nodes = c.fetchall()
    conn.commit()
    return nodes, cases, files, args, progress, job_nodes


def start_node(conn, job, key):
    renew(conn, job)
    with conn.cursor() as c:
        c.execute("""UPDATE online_job_nodes SET status='running',started_at=UTC_TIMESTAMP(6)
                     WHERE job_id=%s AND node_key=%s AND status='queued'""", (job["id"], key))
        if c.rowcount != 1:
            raise LeaseLost("节点已完成或作业租约已失效")
    conn.commit()


def save_node_result(conn, job, nodes, files, item):
    project, snap, key = job["project_id"], job["snapshot_id"], item["nodeKey"]
    summary = {k: v for k, v in item.items() if k != "result"}
    if "result" in item:
        summary.update({k: v for k, v in item["result"].items() if k != "cases"})
    with conn.cursor() as c:
        c.execute("SELECT id FROM online_projects WHERE id=%s FOR UPDATE", (project,))
        c.execute("SELECT status,lease_token FROM online_jobs WHERE id=%s FOR UPDATE", (job["id"],))
        live = c.fetchone()
        if not live or live["status"] != "running" or live["lease_token"] != job["lease_token"]:
            conn.rollback()
            raise LeaseLost("作业租约已失效")
        c.execute("""UPDATE online_job_nodes SET status=%s,executed=%s,blocked_by=%s,summary=%s,
                     finished_at=UTC_TIMESTAMP(6)
                     WHERE job_id=%s AND node_key=%s AND status IN ('queued','running')""",
                  (item["status"], item["executed"],
                   json.dumps(item.get("blockedBy", []), ensure_ascii=False),
                   json.dumps(summary, ensure_ascii=False), job["id"], key))
        if not c.rowcount:
            conn.rollback()
            raise LeaseLost("节点结果已被其他作业更新")
        result = item.get("result", {})
        for i, case in enumerate(result.get("cases", [])):
            c.execute("""INSERT INTO online_case_results(job_id,node_key,case_no,passed,detail)
                         VALUES (%s,%s,%s,%s,%s)""",
                      (job["id"], key, i, case["passed"], json.dumps(case, ensure_ascii=False)))
        if snap is not None:
            state = item["status"]
            if state == "blocked":
                c.execute("SELECT status,last_passed_snapshot_id FROM online_node_progress WHERE project_id=%s AND node_key=%s FOR UPDATE",
                          (project,key))
                prior=c.fetchone() or {}
                state=blocked_progress_status(prior.get("status"),bool(prior.get("last_passed_snapshot_id")))
            elif not item["executed"]:
                conn.rollback()
                raise ValueError("未执行节点返回了非阻塞结论")
            if state in ("passed", "failed", "pending", "recheck_required", "system_error"):
                c.execute("""UPDATE online_node_progress SET status=%s,
                             last_passed_snapshot_id=IF(%s='passed',%s,last_passed_snapshot_id),
                             validated_snapshot_id=IF(%s='passed',%s,NULL),
                             dependency_hash=IF(%s='passed',%s,NULL)
                             WHERE project_id=%s AND node_key=%s""",
                          (state, state, snap, state, snap,
                           state, dependency_hash(nodes, key, files) if state == "passed" else None,
                           project, key))
    conn.commit()


def progress_has_passed(conn, project, key):
    with conn.cursor() as c:
        c.execute("""SELECT status,last_passed_snapshot_id FROM online_node_progress
                     WHERE project_id=%s AND node_key=%s""", (project, key))
        row = c.fetchone()
    return bool(row and row["last_passed_snapshot_id"])


def finish_batch(conn, job, node_results, system_error=None):
    project = job["project_id"]
    with conn.cursor() as c:
        c.execute("SELECT id FROM online_projects WHERE id=%s FOR UPDATE", (project,))
        c.execute("SELECT status,lease_token FROM online_jobs WHERE id=%s FOR UPDATE", (job["id"],))
        live = c.fetchone()
        if not live or live["status"] != "running" or live["lease_token"] != job["lease_token"]:
            conn.rollback()
            return
        if system_error:
            c.execute("""UPDATE online_job_nodes SET status='system_error',
                         summary=COALESCE(summary,JSON_OBJECT('error',%s)),finished_at=UTC_TIMESTAMP(6)
                         WHERE job_id=%s AND status IN ('queued','running')""", (system_error, job["id"]))
            if job["kind"] == "submit" and job["snapshot_id"] is not None:
                c.execute("""UPDATE online_node_progress SET status='system_error'
                             WHERE project_id=%s AND node_key=%s AND latest_snapshot_id=%s
                               AND status IN ('queued','running')""",
                          (project, job["node_key"], job["snapshot_id"]))
        c.execute("SELECT * FROM online_job_nodes WHERE job_id=%s ORDER BY execution_order", (job["id"],))
        persisted = c.fetchall()
        statuses = [r["status"] for r in persisted if r["is_target"]]
        if system_error or "system_error" in statuses:
            status = "system_error"
        elif "failed" in statuses:
            status = "failed"
        elif "blocked" in statuses or "queued" in statuses or "running" in statuses:
            status = "pending"
        else:
            status = "passed" if statuses and all(x == "passed" for x in statuses) else "pending"
        safe_nodes = []
        for row in persisted:
            detail = decode(row["summary"]) if row["summary"] else {}
            safe_nodes.append({"nodeKey": row["node_key"], "status": row["status"],
                               "executed": bool(row["executed"]),
                               "blockedBy": decode(row["blocked_by"]) or [], **detail})
        result = {"passed": status == "passed", "targetKeys": [r["node_key"] for r in persisted if r["is_target"]],
                  "nodeResults": safe_nodes, "cases": []}
        c.execute("""UPDATE online_jobs SET status=%s,result=%s,finished_at=UTC_TIMESTAMP(6),
                     lease_token=NULL,lease_until=NULL WHERE id=%s""",
                  (status, json.dumps(result, ensure_ascii=False), job["id"]))
    conn.commit()


def finish_run(conn, job, result, system_error=False):
    with conn.cursor() as c:
        c.execute("SELECT id FROM online_projects WHERE id=%s FOR UPDATE", (job["project_id"],))
        c.execute("SELECT status,lease_token FROM online_jobs WHERE id=%s FOR UPDATE", (job["id"],))
        live = c.fetchone()
        if not live or live["status"] != "running" or live["lease_token"] != job["lease_token"]:
            conn.rollback()
            return
        status = "system_error" if system_error else ("passed" if result.get("passed") else "failed")
        c.execute("""UPDATE online_jobs SET status=%s,result=%s,finished_at=UTC_TIMESTAMP(6),
                     lease_token=NULL,lease_until=NULL WHERE id=%s""",
                  (status, json.dumps(result, ensure_ascii=False), job["id"]))
        for i, case in enumerate(result.get("cases", [])):
            c.execute("""INSERT INTO online_case_results(job_id,node_key,case_no,passed,detail)
                         VALUES (%s,%s,%s,%s,%s)""",
                      (job["id"], case["nodeKey"], i, case["passed"], json.dumps(case, ensure_ascii=False)))
    conn.commit()
