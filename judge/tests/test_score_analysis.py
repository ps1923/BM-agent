import pytest
from judge.rules.score_analysis_v1 import expected, validate_args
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

