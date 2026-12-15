"""Deterministic node-level scheduling shared by submissions and rechecks."""
import hashlib
import json


class BatchExecutionError(RuntimeError):
    def __init__(self, message, results, failed_node=None):
        super().__init__(message)
        self.results = results
        self.failed_node = failed_node


def ordered_targets(nodes, target_keys):
    by_key = {node["key"]: node for node in nodes}
    targets = list(dict.fromkeys(target_keys))
    if not targets or any(key not in by_key for key in targets):
        raise ValueError("复验目标为空或包含未知节点")
    ordered, active, done = [], set(), set()

    def visit(key):
        if key in done:
            return
        if key in active or key not in by_key:
            raise ValueError("依赖无效")
        active.add(key)
        for dep in by_key[key]["prerequisiteKeys"]:
            visit(dep)
        active.remove(key)
        done.add(key)
        if key in targets:
            ordered.append(key)

    # Manifest order is deterministic even when targets arrive in another order.
    for node in nodes:
        if node["key"] in targets:
            visit(node["key"])
    return ordered


def dependency_hash(nodes, key, files):
    from judge.snapshot_loader import scope
    by_key = {node["key"]: node for node in nodes}
    payload = [(by_key[k]["file"], files[by_key[k]["file"]]) for k in scope(nodes, key)]
    encoded = json.dumps(sorted(payload), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def prior_pass_is_current(nodes, key, row, files):
    if not row or row.get("status") not in ("passed", "recheck_required") or not row.get("last_passed_snapshot_id"):
        return False
    expected = row.get("dependency_hash")
    if expected:
        return expected == dependency_hash(nodes, key, files)
    # Legacy progress has no stored hash. Compare its actual last-passed files.
    historical = row.get("last_passed_files")
    if not isinstance(historical, dict):
        return False
    try:
        return dependency_hash(nodes, key, historical) == dependency_hash(nodes, key, files)
    except (KeyError, ValueError):
        return False


def blocked_progress_status(current_status, has_historical_pass):
    """A blocked attempt must preserve a real prior failure."""
    if current_status == "failed":
        return "failed"
    if has_historical_pass or current_status in ("passed", "recheck_required"):
        return "recheck_required"
    return "pending"


def run_plan(nodes, target_keys, files, progress, evaluate_node):
    """Run target nodes in dependency order and keep independent branches moving."""
    ordered = ordered_targets(nodes, target_keys)
    by_key = {node["key"]: node for node in nodes}
    targets = set(ordered)
    results = []
    by_result = {}
    for key in ordered:
        missing = []
        for dep in by_key[key]["prerequisiteKeys"]:
            if dep in targets:
                previous = by_result.get(dep)
                if not previous or previous["status"] != "passed":
                    missing.append(dep)
            elif not prior_pass_is_current(nodes, dep, progress.get(dep), files):
                missing.append(dep)
        if missing:
            item = {"nodeKey": key, "status": "blocked", "executed": False,
                    "blockedBy": list(dict.fromkeys(missing))}
            results.append(item)
            by_result[key] = item
            continue
        try:
            value = evaluate_node(key)
        except Exception as exc:
            raise BatchExecutionError(str(exc), results, key) from exc
        if not isinstance(value, dict) or not isinstance(value.get("passed"), bool):
            raise BatchExecutionError("评测结果格式无效", results, key)
        item = {"nodeKey": key, "status": "passed" if value["passed"] else "failed",
                "executed": True, "result": value,
                "dependencyHash": dependency_hash(nodes, key, files)}
        results.append(item)
        by_result[key] = item
    return results
