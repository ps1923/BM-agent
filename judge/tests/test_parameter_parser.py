import pytest
from judge.parameter_parser import ParameterError, read_threshold, with_threshold

@pytest.mark.parametrize("source", ["", "PASS_SCORE = True", "PASS_SCORE = 101", "PASS_SCORE = -1",
                                    "PASS_SCORE = 30 + 30", "PASS_SCORE = 60\nPASS_SCORE = 80",
                                    "PASS_SCORE: int = 60", "def f():\n    PASS_SCORE = 60",
                                    "PASS_SCORE = 60\nif True:\n    PASS_SCORE = 80",
                                    "PASS_SCORE = 60\nPASS_SCORE, x = (80, 1)"])
def test_invalid(source):
    with pytest.raises(ParameterError):
        read_threshold(source)

def test_variant_keeps_original():
    source = "PASS_SCORE = 60\ndef passed(score):\n    return score >= PASS_SCORE\n"
    assert read_threshold(source) == 60
    assert read_threshold(with_threshold(source, 80)) == 80
    assert read_threshold(source) == 60

