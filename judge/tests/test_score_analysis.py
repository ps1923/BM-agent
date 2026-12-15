import pytest
from judge.rules.score_analysis_v1 import expected, validate_args
from judge.evaluate import boundary_scores, evaluate, threshold_inputs
from judge.result_comparator import matches

@pytest.mark.parametrize("key,args,threshold,want", [
    ("passed", [60], 60, True), ("passed", [60], 80, False),
    ("passed", [80], 80, True), ("average", [[59,60,91]], 80, 70),
    ("rate", [[59,60,91]], 60, 2/3), ("rate", [[59,60,91]], 80, 1/3),
    ("stats", [[]], 80, [0,0]), ("report", [[59,60,91]], 80, "平均分 70.0，及格率 33.3%"),
    ("percent", [0.5], 60, "50.0%"), ("render", [55,0.5], 60, "平均分 55.0，及格率 50.0%")
])
def test_rules(key,args,threshold,want):
    assert expected(key,args,threshold) == want

def test_types():
    assert not matches(1,True)
    assert not matches(False,0)
    assert matches([0.3333333],[1/3])
    with pytest.raises(ValueError):
        validate_args("passed",[True])

def test_dynamic_public_boundaries_for_threshold_73():
    assert boundary_scores(73) == [72,73,74]
    assert threshold_inputs("passed",73) == [[0],[72],[73],[74],[100]]
    assert threshold_inputs("rate",73) == [[[72,73,74]]]
    assert threshold_inputs("stats",0) == [[[0,1]]]
    assert threshold_inputs("report",100) == [[[99,100]]]

def test_non_integer_render_average_contract():
    assert expected("render",[79.5,.5],73) == "平均分 79.5，及格率 50.0%"

def test_equivalent_code_behaviors_pass_generated_cases():
    nodes=[{"key":"passed","file":"passed.py","prerequisiteKeys":[]}]
    files={"passed.py":"PASS_SCORE=73\ndef passed(score):\n    if score < PASS_SCORE:\n        return False\n    return True\n"}
    cases=[{"node_key":"passed","visibility":"public","input":[60],"required_case":True}]
    observed=[]
    def fake(specs):
        observed.extend(specs)
        return [{"actual":expected("passed",s["args"],int(
            s["files"]["passed.py"].split("=",1)[1].splitlines()[0].strip()))} for s in specs], {}
    result=evaluate(nodes,"passed",files,cases,execute_fn=fake,only_node=True)
    assert result["passed"]
    assert {tuple(s["args"]) for s in observed if s["files"]["passed.py"].split("=",1)[1].splitlines()[0].strip()=="73"} \
        >= {(0,),(72,),(73,),(74,),(100,),(60,)}
    hidden=[c for c in result["cases"] if "input" not in c]
    assert hidden
    assert all(set(c)=={"nodeKey","required","passed"} for c in hidden)

