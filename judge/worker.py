"""Run with python -m judge.worker from the repository root."""
import logging
import time
from judge import queue_repository as queue
from judge.docker_runner import cleanup_orphans, SandboxError
from judge.evaluate import evaluate
from judge.parameter_parser import ParameterError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("online-judge")


def process(conn, job):
    nodes, cases, files = [], [], {}
    try:
        nodes, cases, files, args = queue.load(conn, job)
        if job["attempts"] >= 3:
            queue.finish(conn, job, nodes, files, {"error": "worker_lease_expired", "cases": []}, system_error=True)
            return
        result = evaluate(nodes, job["node_key"], files, cases, job["kind"], args)
        result["queueMs"] = float(job["queue_ms"])
        queue.finish(conn, job, nodes, files, result)
    except ParameterError as exc:
        # A bad student parameter is a failed submission, not an infrastructure error.
        queue.finish(conn, job, nodes, files, {"passed": False, "error": str(exc), "cases": []})
    except (SandboxError, ValueError, KeyError) as exc:
        message = str(exc) if isinstance(exc, SandboxError) else "invalid_job_or_input"
        queue.finish(conn, job, nodes, files, {"error": message, "cases": []}, system_error=True)


def main():
    try:
        cleanup_orphans()
    except Exception:
        log.warning("Docker unavailable during startup cleanup")
    while True:
        conn = None
        try:
            conn = queue.connect()
            job = queue.claim(conn)
            if job:
                process(conn, job)
                log.info("Finished job %s", job["id"])
            else:
                time.sleep(.5)
        except Exception:
            log.exception("Worker iteration failed")
            time.sleep(2)
        finally:
            if conn:
                conn.close()


if __name__ == "__main__":
    main()

