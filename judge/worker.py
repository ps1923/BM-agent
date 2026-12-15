"""Run with python -m judge.worker from the repository root."""
import logging
import time
from judge import queue_repository as queue
from judge.docker_runner import cleanup_orphans, SandboxError
from judge.evaluate import evaluate
from judge.parameter_parser import ParameterError
from judge.recheck import BatchExecutionError, run_plan

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("online-judge")


def process(conn, job):
    nodes, cases, files, progress, job_nodes = [], [], {}, {}, []
    try:
        nodes, cases, files, args, progress, job_nodes = queue.load(conn, job)
        if job["kind"] == "run":
            try:
                result = evaluate(nodes, job["node_key"], files, cases, "run", args)
                result["queueMs"] = float(job["queue_ms"])
                queue.finish_run(conn, job, result)
            except ParameterError as exc:
                queue.finish_run(conn, job, {"passed": False, "error": str(exc), "cases": []})
            except Exception as exc:
                message = str(exc) if isinstance(exc, SandboxError) else "judge_unavailable"
                queue.finish_run(conn, job, {"error": message, "cases": []}, system_error=True)
            return

        for row in job_nodes:
            if row["status"] in ("passed", "failed"):
                progress[row["node_key"]]["status"] = row["status"]
        targets = [row["node_key"] for row in job_nodes if row["is_target"] and row["status"] == "queued"]
        if not targets:
            queue.finish_batch(conn, job, [], system_error="no_executable_recheck_targets")
            return

        def execute_node(key):
            queue.start_node(conn, job, key)
            try:
                result = evaluate(nodes, key, files, cases, job["kind"], only_node=True)
                result["queueMs"] = float(job["queue_ms"])
            except ParameterError as exc:
                result = {"passed": False, "error": "invalid_parameter", "message": str(exc), "cases": []}
            item = {"nodeKey": key, "status": "passed" if result["passed"] else "failed",
                    "executed": True, "result": result}
            queue.save_node_result(conn, job, nodes, files, item)
            return result

        run_plan(nodes, targets, files, progress, execute_node)
        queue.finish_batch(conn, job, job_nodes)
    except BatchExecutionError as exc:
        queue.finish_batch(conn, job, exc.results, system_error="sandbox_unavailable")
    except ParameterError as exc:
        queue.finish_batch(conn, job, [], system_error="invalid_frozen_parameters")
    except (SandboxError, ValueError, KeyError, queue.LeaseLost) as exc:
        message = str(exc) if isinstance(exc, SandboxError) else "judge_or_queue_failure"
        queue.finish_batch(conn, job, [], system_error=message)
    except Exception:
        log.exception("Batch evaluation failed")
        queue.finish_batch(conn, job, [], system_error="judge_internal_error")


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

