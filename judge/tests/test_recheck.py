import pytest

from judge.recheck import BatchExecutionError, blocked_progress_status, dependency_hash, ordered_targets, run_plan


NODES=[
    {"key":key,"file":key+".py","prerequisiteKeys":deps}
    for key,deps in [
        ("passed",[]),("average",[]),("percent",[]),("rate",["passed"]),
        ("stats",["average","rate"]),("render",["percent"]),("report",["stats","render"])]]
FILES={node["file"]:"source-"+node["key"] for node in NODES}


def passed_progress():
    return {node["key"]:{"status":"passed","last_passed_snapshot_id":1,
                         "dependency_hash":dependency_hash(NODES,node["key"],FILES)}
            for node in NODES}


def test_target_order_deduplicates_shared_dependencies():
    assert ordered_targets(NODES,["report","stats","rate","rate"]) == ["rate","stats","report"]


def test_failed_node_blocks_only_its_dependents_and_other_branch_runs():
    seen=[]
    def evaluate(key):
        seen.append(key)
        return {"passed":key!="rate","cases":[]}
    rows=run_plan(NODES,["rate","stats","report","render"],FILES,passed_progress(),evaluate)
    by_key={row["nodeKey"]:row for row in rows}
    assert seen==["rate","render"]
    assert by_key["rate"]["status"]=="failed"
    assert by_key["stats"]["status"]=="blocked" and by_key["stats"]["blockedBy"]==["rate"]
    assert by_key["report"]["status"]=="blocked" and by_key["report"]["blockedBy"]==["stats"]
    assert by_key["render"]["status"]=="passed"


def test_stale_legacy_pass_does_not_unlock_dependency():
    old={**FILES,"passed.py":"old source"}
    progress=passed_progress()
    progress["passed"].pop("dependency_hash")
    progress["passed"]["last_passed_files"]={"passed.py":"older"}
    seen=[]
    rows=run_plan(NODES,["rate"],FILES,progress,lambda key: seen.append(key) or {"passed":True})
    assert rows[0]["status"]=="blocked"
    assert rows[0]["blockedBy"]==["passed"]
    assert seen==[]


def test_platform_error_keeps_completed_node_results():
    def evaluate(key):
        if key=="stats":
            raise RuntimeError("docker unavailable")
        return {"passed":True}
    with pytest.raises(BatchExecutionError) as raised:
        run_plan(NODES,["average","stats","report"],FILES,passed_progress(),evaluate)
    assert [row["nodeKey"] for row in raised.value.results]==["average"]
    assert raised.value.failed_node=="stats"


def test_invalid_or_empty_target_is_rejected():
    with pytest.raises(ValueError):
        ordered_targets(NODES,[])
    with pytest.raises(ValueError):
        ordered_targets(NODES,["no-such-node"])


def test_blocked_attempt_preserves_real_failure_but_keeps_old_pass_pending():
    assert blocked_progress_status("failed", True) == "failed"
    assert blocked_progress_status("recheck_required", True) == "recheck_required"
    assert blocked_progress_status("not_started", False) == "pending"
