import os
import pytest
from judge.docker_runner import execute

@pytest.mark.skipif(os.getenv("ONLINE_DOCKER_TEST") != "1", reason="需要真实 Docker Linux 引擎及预构建镜像")
def test_real_container():
    cases=[{"files":{"passed.py":"PASS_SCORE=80\ndef passed(score):\n    return score >= PASS_SCORE\n"},
            "module":"passed","function":"passed","args":[s]} for s in (79,80)]
    results,metrics=execute(cases)
    assert results == [{"actual":False},{"actual":True}]
    assert metrics["elapsedMs"] > 0

@pytest.mark.skipif(os.getenv("ONLINE_DOCKER_TEST") != "1", reason="需要真实 Docker Linux 引擎及预构建镜像")
def test_real_errors_limits_and_fresh_processes():
    sources = [
        "def f(:\n    pass",
        "def f():\n    raise ValueError('bad')",
        "def f():\n    while True: pass",
        "def f():\n    return bytearray(512 * 1024 * 1024)",
        "import os\ndef f():\n    os.write(1, b'x' * 70000)\n    return 1",
        "counter=0\ndef f():\n    global counter\n    counter+=1\n    return counter",
    ]
    cases = [{"files": {"testcase.py": s}, "module": "testcase", "function": "f", "args": []}
             for s in sources]
    cases.append(cases[-1])
    results, metrics = execute(cases)
    assert [r.get("error") for r in results[:5]] == [
        "execution_error", "execution_error", "timeout", "execution_error", "execution_error"]
    assert results[5:] == [{"actual": 1}, {"actual": 1}]
    assert metrics["peakBytes"] > 0

@pytest.mark.skipif(os.getenv("ONLINE_DOCKER_TEST") != "1", reason="需要真实 Docker Linux 引擎及预构建镜像")
def test_real_network_and_credentials_isolation():
    source = """import os
def f():
    import socket
    s=socket.socket()
    s.settimeout(1)
    try:
        s.connect(('1.1.1.1', 443))
        connected=True
    except OSError:
        connected=False
    finally:
        s.close()
    return [connected, 'ONLINE_DB_PASSWORD' in os.environ, os.getuid() == 0]
"""
    results,_=execute([{"files":{"testcase.py":source},"module":"testcase","function":"f","args":[]}])
    assert results == [{"actual":[False,False,False]}]

