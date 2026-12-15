"""Runs only inside the isolated image. Each case gets a fresh process and directory."""
import contextlib
import importlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time


def single():
    data = json.load(sys.stdin)
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        for name, content in data["files"].items():
            if not name.endswith(".py") or Path(name).name != name or "/" in name or "\\" in name:
                raise ValueError("invalid path")
            Path(folder, name).write_text(content, encoding="utf8")
        sys.path.insert(0, folder)
        # Limit output from student code. The parent also bounds the container output.
        resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))
        resource.setrlimit(resource.RLIMIT_AS, (192 * 1024 * 1024, 192 * 1024 * 1024))
        with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            module = importlib.import_module(data["module"])
            result = getattr(module, data["function"])(*data["args"])
            encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode("utf8")) > 65536:
            raise ValueError("output limit")
        sys.stdout.write(encoded)


def main():
    data = json.load(sys.stdin)
    started = time.monotonic()
    results = []
    for case in data["cases"]:
        try:
            p = subprocess.run([sys.executable, "-I", "-B", __file__, "--single"],
                               input=json.dumps(case).encode(), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=3, check=False)
            if p.returncode or len(p.stdout) > 65536:
                results.append({"error": "execution_error"})
            else:
                results.append({"actual": json.loads(p.stdout)})
        except subprocess.TimeoutExpired:
            results.append({"error": "timeout"})
        except (ValueError, OSError):
            results.append({"error": "execution_error"})
    print(json.dumps({"results": results, "executionMs": round((time.monotonic()-started)*1000)},
                     ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--single":
        single()
    else:
        main()

