"""Docker-only execution. Never fall back to running student code on the host."""
import json
import os
import subprocess
import threading
import time


class SandboxError(RuntimeError):
    pass


def execute(cases, timeout=10):
    import docker
    from docker.types import LogConfig
    client = docker.from_env(timeout=5)
    container = None
    proc = None
    peak = [0, 0.0]
    stop = threading.Event()
    started = time.monotonic()
    try:
        container = client.containers.create(
            os.getenv("ONLINE_PYTHON_IMAGE", "bmhs-online-python:3.12"),
            name="bmhs-online-" + __import__("uuid").uuid4().hex,
            stdin_open=True, tty=False, network_disabled=True, read_only=True,
            user="65534:65534", cap_drop=["ALL"], security_opt=["no-new-privileges:true"],
            mem_limit="256m", memswap_limit="256m", nano_cpus=1_000_000_000, pids_limit=64,
            tmpfs={"/tmp": "rw,noexec,nosuid,size=64m,mode=1777"},
            labels={"bmhs.online": "temporary"},
            log_config=LogConfig(type="json-file", config={"max-size": "1m", "max-file": "1"}))

        def sample():
            while not stop.is_set():
                try:
                    stats = container.stats(stream=False)
                    peak[0] = max(peak[0], int(stats.get("memory_stats", {}).get("usage", 0)))
                    cpu, prev = stats.get("cpu_stats", {}), stats.get("precpu_stats", {})
                    delta = cpu.get("cpu_usage", {}).get("total_usage", 0) - prev.get("cpu_usage", {}).get("total_usage", 0)
                    system = cpu.get("system_cpu_usage", 0) - prev.get("system_cpu_usage", 0)
                    if delta > 0 and system > 0:
                        peak[1] = max(peak[1], 100 * delta / system * cpu.get("online_cpus", 1))
                except Exception:
                    pass
                stop.wait(.2)

        # docker start attaches stdin without exposing a Docker socket to the student container.
        launch_wall = time.time()
        proc = subprocess.Popen(["docker", "start", "--attach", "--interactive", container.id],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        monitor = threading.Thread(target=sample, daemon=True)
        monitor.start()
        buffers = [bytearray(), bytearray()]
        overflow = threading.Event()

        def drain(stream, target):
            while chunk := stream.read(4096):
                if len(target) + len(chunk) > 65536:
                    overflow.set()
                    try:
                        container.kill()
                    except Exception:
                        pass
                    return
                target.extend(chunk)

        readers = [threading.Thread(target=drain, args=(stream, buf), daemon=True)
                   for stream, buf in zip((proc.stdout, proc.stderr), buffers)]
        for reader in readers:
            reader.start()
        def send_input():
            try:
                proc.stdin.write(json.dumps({"cases": cases}, ensure_ascii=False).encode("utf8"))
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass

        writer = threading.Thread(target=send_input, daemon=True)
        writer.start()
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                container.kill()
            except Exception:
                pass
            proc.kill()
            raise SandboxError("sandbox_timeout")
        finally:
            writer.join(timeout=1)
            for reader in readers:
                reader.join(timeout=1)
            stop.set()
        if overflow.is_set():
            raise SandboxError("output_limit")
        if proc.returncode != 0:
            raise SandboxError("sandbox_exit")
        try:
            report = json.loads(buffers[0])
            results = report["results"]
        except (ValueError, UnicodeError) as exc:
            raise SandboxError("invalid_sandbox_output") from exc
        if not isinstance(results, list) or len(results) != len(cases):
            raise SandboxError("invalid_sandbox_output")
        startup_ms = None
        try:
            from datetime import datetime
            container.reload()
            began = datetime.fromisoformat(container.attrs["State"]["StartedAt"].replace("Z", "+00:00"))
            startup_ms = max(0, round((began.timestamp() - launch_wall) * 1000))
        except (KeyError, ValueError, TypeError):
            pass
        return results, {"elapsedMs": round((time.monotonic() - started) * 1000), "peakBytes": peak[0],
                         "peakCpuPercent": round(peak[1], 1), "containerStartupMs": startup_ms,
                         "executionMs": report.get("executionMs")}
    except SandboxError:
        raise
    except Exception as exc:
        raise SandboxError("sandbox_unavailable") from exc
    finally:
        stop.set()
        if proc and proc.poll() is None:
            proc.kill()
        if container:
            try:
                container.remove(force=True)
            except Exception:
                pass
        client.close()


def cleanup_orphans():
    """Call on worker startup. Do not remove containers belonging to another active worker."""
    import docker
    client = docker.from_env(timeout=5)
    try:
        # Containers older than the maximum lease are abandoned.
        from datetime import datetime, timezone
        for c in client.containers.list(all=True, filters={"label": "bmhs.online=temporary"}):
            try:
                created = datetime.fromisoformat(c.attrs["Created"].replace("Z", "+00:00")[:26] + "+00:00")
                if (datetime.now(timezone.utc) - created).total_seconds() > 90:
                    c.remove(force=True)
            except (ValueError, KeyError):
                continue
    finally:
        client.close()

