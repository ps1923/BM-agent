"""Measure completed online jobs against a dedicated, already-passing test project."""
import http.cookiejar
import json
import os
from pathlib import Path
import statistics
import sys
import time
import urllib.request
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from judge.parameter_parser import read_threshold
from judge.result_comparator import matches
from judge.rules.score_analysis_v1 import expected


def main():
    if os.getenv("ONLINE_BENCH_ALLOW_SUBMIT") != "1":
        raise SystemExit("Set ONLINE_BENCH_ALLOW_SUBMIT=1 for a dedicated test project.")
    base = os.getenv("ONLINE_BENCH_URL", "http://127.0.0.1:8080").rstrip("/")
    project_id = int(os.environ["ONLINE_BENCH_PROJECT_ID"])
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + "/api" + path, data=data,
                                     headers={"Content-Type": "application/json"} if data else {})
        with opener.open(req, timeout=20) as response:
            return json.load(response)

    request("/auth/login", {"email": os.environ["ONLINE_BENCH_EMAIL"],
                            "password": os.environ["ONLINE_BENCH_PASSWORD"]})
    project = request(f"/online/projects/{project_id}")
    if not project.get("completed") or any(n["status"] != "passed" for n in project["nodes"]):
        raise SystemExit("Use a dedicated project with all seven nodes already passing.")
    threshold = read_threshold(project["files"]["passed.py"])
    version = project["version"]
    report = {}
    for label, key, kind in [("sample", "passed", "runs"), ("single", "passed", "submissions"),
                             ("chain", "rate", "submissions"), ("root", "report", "submissions")]:
        samples, errors, mismatches, checked = [], [], 0, 0
        for _ in range(30):
            started = time.perf_counter()
            try:
                body = {"filePath": key + ".py", "content": project["files"][key + ".py"]}
                if kind == "submissions":
                    body.update(baseVersion=version, clientRequestId=str(uuid.uuid4()))
                receipt = request(f"/online/projects/{project_id}/nodes/{key}/{kind}", body)
                if kind == "submissions":
                    version = receipt["version"]
                deadline = time.monotonic() + 120
                while True:
                    job = request(f"/online/jobs/{receipt['jobId']}")
                    if job["status"] not in ("queued", "running"):
                        break
                    if time.monotonic() > deadline:
                        raise TimeoutError("job polling timeout")
                    time.sleep(.2)
                elapsed = (time.perf_counter() - started) * 1000
                result = job.get("result") or {}
                if job["status"] != "passed":
                    errors.append(job["status"])
                for case in result.get("cases", []):
                    if "input" in case:
                        want = expected(case["nodeKey"], case["input"], threshold)
                        checked += 1
                        if not matches(case.get("actual"), want):
                            mismatches += 1
                samples.append({"responseMs": round(elapsed, 1), **{
                    k: result.get(k) for k in ("queueMs", "containerStartupMs", "executionMs",
                                               "elapsedMs", "peakBytes", "peakCpuPercent")}})
            except Exception as exc:
                errors.append(type(exc).__name__)
        times = sorted(x["responseMs"] for x in samples)
        report[label] = {"samples": samples, "count": len(times), "errors": errors,
                         "meanMs": round(statistics.mean(times), 1) if times else None,
                         "p95Ms": times[(95 * len(times) + 99) // 100 - 1] if times else None,
                         "maxMs": max(times, default=None), "over5s": sum(t > 5000 for t in times),
                         "publicBaselineChecked": checked, "publicBaselineMismatches": mismatches}
    output = json.dumps(report, ensure_ascii=False, indent=2)
    path = os.getenv("ONLINE_BENCH_OUTPUT")
    if path:
        Path(path).write_text(output + "\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()

