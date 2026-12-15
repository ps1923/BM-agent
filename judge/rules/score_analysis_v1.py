"""Trusted, versioned behavior rules. No student code is executed here."""
import math

ENTRIES = {"passed": ("passed", "passed"), "average": ("average", "average"),
           "percent": ("percent", "percent"), "rate": ("rate", "pass_rate"),
           "stats": ("stats", "stats"), "render": ("render", "render"),
           "report": ("report", "report")}
THRESHOLD_NODES = {"passed", "rate", "stats", "report"}


def _number(x, low, high, integer=False):
    return type(x) in (int, float) and math.isfinite(x) and low <= x <= high and (not integer or int(x) == x)


def validate_args(key, args):
    if not isinstance(args, list):
        raise ValueError("参数须为列表")
    scores = lambda a: isinstance(a, list) and len(a) <= 1000 and all(_number(s, 0, 100, True) for s in a)
    ok = (key == "passed" and len(args) == 1 and _number(args[0], 0, 100, True)
          or key in {"average", "rate", "stats", "report"} and len(args) == 1 and scores(args[0])
          or key == "percent" and len(args) == 1 and _number(args[0], 0, 1)
          or key == "render" and len(args) == 2 and _number(args[0], 0, 100) and _number(args[1], 0, 1))
    if not ok:
        raise ValueError("参数与节点约定不匹配")


def expected(key, args, threshold):
    validate_args(key, args)
    x = args[0]
    if key == "passed":
        return x >= threshold
    if key == "percent":
        return f"{x:.1%}"
    if key == "render":
        return f"平均分 {x:.1f}，及格率 {args[1]:.1%}"
    average = sum(x) / len(x) if x else 0
    rate = sum(s >= threshold for s in x) / len(x) if x else 0
    if key == "average":
        return average
    if key == "rate":
        return rate
    if key == "stats":
        return [average, rate]
    if key == "report":
        return f"平均分 {average:.1f}，及格率 {rate:.1%}"
    raise ValueError("未知规则")

