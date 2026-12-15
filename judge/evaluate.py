"""Build trusted expectations outside the sandbox; redact hidden results before persistence."""
import json
from judge.parameter_parser import read_threshold, with_threshold, ParameterError
from judge.rules.score_analysis_v1 import ENTRIES, THRESHOLD_NODES, expected, validate_args
from judge.snapshot_loader import scope, scoped_files
from judge.result_comparator import matches
from judge.docker_runner import execute


FORMAL_KINDS = {"submit", "recheck", "retry"}


def boundary_scores(threshold):
    return sorted({x for x in (threshold - 1, threshold, threshold + 1) if 0 <= x <= 100})


def threshold_inputs(key, threshold):
    boundary = boundary_scores(threshold)
    if key == "passed":
        return [[score] for score in sorted(set(boundary) | {0, 100})]
    return [[boundary]]


def test_cases(nodes, key, files, cases, kind, custom_args=None):
    threshold = read_threshold(files["passed.py"]) if "passed" in scope(nodes, key) else 60
    selected = [dict(c) for c in cases if c["node_key"] == key and
                (kind in FORMAL_KINDS or c["visibility"] == "public")]
    if key in THRESHOLD_NODES and kind in FORMAL_KINDS:
        generated = threshold_inputs(key, threshold)
        selected.extend({"node_key": key, "visibility": "public", "input": args, "required_case": True}
                        for args in generated)
        alternate = 80 if threshold != 80 else 60
        alternate_inputs = threshold_inputs(key, alternate)
        selected.extend({"node_key": key, "visibility": "hidden", "input": args, "required_case": True}
                        for args in alternate_inputs)
    if kind == "run" and custom_args is not None:
        selected = [{"node_key": key, "visibility": "public", "input": custom_args, "required_case": True}]
    deduplicated = {}
    for case in selected:
        identity = (case["node_key"], case["visibility"],
                    json.dumps(case["input"], ensure_ascii=False, sort_keys=True))
        if identity in deduplicated:
            deduplicated[identity]["required_case"] = (
                deduplicated[identity].get("required_case", True) or case.get("required_case", True))
        else:
            deduplicated[identity] = case
    return list(deduplicated.values()), threshold


def evaluate(nodes, key, files, cases, kind="submit", custom_args=None, execute_fn=execute, only_node=False):
    # cases: {node_key, visibility, input, required_case}. No expected value enters the container.
    keys = [key] if only_node or kind == "run" else scope(nodes, key)
    specs, meta = [], []
    for k in keys:
        selected, threshold = test_cases(nodes, k, files, cases, kind,
                                         custom_args if k == key else None)
        if not selected:
            raise ValueError("节点缺少测试用例：" + k)
        if not any(bool(case.get("required_case", True)) for case in selected):
            raise ValueError("节点没有必测用例：" + k)
        for case in selected:
            args = case["input"]
            validate_args(k, args)
            variants = [threshold]
            if kind in FORMAL_KINDS and k in THRESHOLD_NODES:
                variants.append(80 if threshold != 80 else 60)
            for limit in variants:
                local_files = scoped_files(nodes, k, files)
                if "passed.py" in local_files:
                    local_files["passed.py"] = with_threshold(local_files["passed.py"], limit)
                module, function = ENTRIES[k]
                specs.append({"files": local_files, "module": module, "function": function, "args": args})
                meta.append((k, case, expected(k, args, limit), limit != threshold))
    outputs, metrics = execute_fn(specs)
    if not isinstance(outputs, list) or len(outputs) != len(meta):
        raise ValueError("判题返回数量与用例数量不符")
    details = []
    for (k, case, want, alternate), output in zip(meta, outputs):
        if not isinstance(output, dict):
            raise ValueError("判题返回格式无效")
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

