"""Build trusted expectations outside the sandbox; redact hidden results before persistence."""
from judge.parameter_parser import read_threshold, with_threshold, ParameterError
from judge.rules.score_analysis_v1 import ENTRIES, THRESHOLD_NODES, expected, validate_args
from judge.snapshot_loader import scope, scoped_files
from judge.result_comparator import matches
from judge.docker_runner import execute


def evaluate(nodes, key, files, cases, kind="submit", custom_args=None, execute_fn=execute):
    # cases: {node_key, visibility, input, required_case}. No expected value enters the container.
    threshold = read_threshold(files["passed.py"]) if "passed" in scope(nodes, key) else None
    if threshold is None:
        # Independent branches must remain usable even if passed.py is invalid.
        threshold = 60
    keys = scope(nodes, key) if kind == "submit" else [key]
    specs, meta = [], []
    for k in keys:
        selected = [c for c in cases if c["node_key"] == k and (kind == "submit" or c["visibility"] == "public")]
        if kind == "run" and custom_args is not None:
            selected = [{"node_key": k, "visibility": "public", "input": custom_args, "required_case": True}]
        if not selected:
            raise ValueError("节点缺少测试用例")
        for case in selected:
            args = case["input"]
            validate_args(k, args)
            variants = [threshold]
            if kind == "submit" and k in THRESHOLD_NODES:
                variants.append(80 if threshold != 80 else 60)
            for limit in variants:
                local_files = scoped_files(nodes, k, files)
                if "passed.py" in local_files:
                    local_files["passed.py"] = with_threshold(local_files["passed.py"], limit)
                module, function = ENTRIES[k]
                specs.append({"files": local_files, "module": module, "function": function, "args": args})
                meta.append((k, case, expected(k, args, limit), limit != threshold))
    outputs, metrics = execute_fn(specs)
    details = []
    for (k, case, want, alternate), output in zip(meta, outputs):
        ok = "actual" in output and matches(output["actual"], want)
        public = case["visibility"] == "public" and not alternate
        row = {"nodeKey": k, "passed": ok, "required": bool(case.get("required_case", True))}
        if public:
            row.update({"input": case["input"], "expected": want})
            if "actual" in output:
                row["actual"] = output["actual"]
            else:
                row["error"] = output.get("error", "execution_error")
        details.append(row)
    passed = all(d["passed"] for d in details if d["required"])
    return {"passed": passed, "passedCount": sum(d["passed"] for d in details), "total": len(details),
            "cases": details, **metrics}

