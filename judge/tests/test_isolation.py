from judge.snapshot_loader import scope, scoped_files
from judge.evaluate import evaluate
from judge.parameter_parser import read_threshold

NODES = [
    {"key":k,"file":k+".py","prerequisiteKeys":deps}
    for k,deps in [("passed",[]),("average",[]),("percent",[]),("rate",["passed"]),
                   ("stats",["average","rate"]),("render",["percent"]),("report",["stats","render"])]
]
FILES = {n["file"]:"pass" for n in NODES}
FILES["passed.py"]="PASS_SCORE = 80\n"
CASES = [{"node_key":n["key"],"visibility":"public","input":args,"required_case":True}
         for n,args in zip(NODES,[[80],[[1]],[0.5],[[80]],[[80]],[55,0.5],[[80]]])]

def test_scope_excludes_sibling():
    assert scope(NODES,"rate") == ["passed","rate"]
    assert set(scoped_files(NODES,"average",FILES)) == {"average.py"}
    assert len(scope(NODES,"report")) == 7

def test_hidden_redaction_and_variants():
    cases=CASES+[{"node_key":"passed","visibility":"hidden","input":[79],"required_case":True}]
    seen=[]
    def fake(specs):
        seen.extend(specs)
        return [{"actual":False} for _ in specs], {"elapsedMs":1,"peakBytes":1}
    result=evaluate(NODES,"rate",FILES,cases,execute_fn=fake)
    assert all("render.py" not in s["files"] for s in seen)
    hidden=[c for c in result["cases"] if "input" not in c]
    assert hidden and all(set(c)=={"nodeKey","passed","required"} for c in hidden)
    assert {read_threshold(s["files"]["passed.py"]) for s in seen} == {60, 80}
    assert sum("input" not in c for c in result["cases"]) > 1

def test_unrelated_invalid_parameter_does_not_block():
    files={**FILES,"passed.py":"invalid ("}
    def fake(specs):
        assert all(set(s["files"])=={"average.py"} for s in specs)
        return [{"actual":1} for _ in specs], {}
    assert evaluate(NODES,"average",files,CASES,execute_fn=fake)["passed"]

