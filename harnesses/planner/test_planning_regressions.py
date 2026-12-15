import asyncio
from copy import deepcopy
from pathlib import Path

import pytest

from harnesses.common.contracts import NodeGuide
from harnesses.planner import service
from harnesses.planner.test_service import sample_intent


@pytest.mark.parametrize("variant,valid", [
    ("title-only", False), ("criterion-only", False), ("wrong-evidence", False), ("consistent", True),
])
def test_outcome_requires_matching_task_and_evidence(variant, valid):
    intent = sample_intent()
    intent.intent.success_criteria = ["生成折线图"]
    tree = service.deterministic_tree(intent, 60, "normal").model_dump()
    node = next(n for n in tree["nodes"] if n["key"] == "criterion-1")
    node.update(key="percent", title="百分比转换", description="转换百分比")
    tree["nodes"][0]["prerequisite_keys"] = ["percent"]
    node["tasks"][1].update(title="实现 percent(rate)", description="转换百分比")
    node["acceptance_criteria"] = [dict(criterion="百分比转换", verification_method="test_artifact",
                                        expected_evidence="保存 percent(rate) 的用例和输出")]
    node["tasks"][0]["title"] = "检查项目"
    node["tasks"][2]["title"] = "检查结果"
    node["tasks"][2]["description"] = "保存百分比输出"
    if variant == "title-only":
        node["title"] = "生成折线图"
    elif variant == "criterion-only":
        node["acceptance_criteria"][0]["criterion"] = "生成折线图"
    else:
        node["title"] = "生成折线图"
        node["tasks"][1].update(title="实现折线图", description="在 scores.py 中生成折线图并连接成绩点")
        node["tasks"][0]["validation_config"]["guide"].update(entry="plot_scores(scores)")
        node["acceptance_criteria"][0]["criterion"] = "生成折线图"
        if variant == "consistent":
            node["acceptance_criteria"][0]["expected_evidence"] = "保存折线图测试记录和实际输出"
    if valid:
        service._validate_model_tree(tree, 60, intent, require_project=True)
    else:
        with pytest.raises(ValueError, match="生成折线图"):
            service._validate_model_tree(tree, 60, intent, require_project=True)


@pytest.mark.parametrize("files,raw,criteria,expected", [
    (["src/Main.java", "src/Cart.java", "src/Pricing.java"],
     "在 src/Pricing.java 计算购物车总价，在 src/Cart.java 移除商品，最后通过 Main 演示。",
     ["计算购物车总价", "移除商品"], ["src/Pricing.java", "src/Cart.java", "src/Main.java"]),
    (["src/App.java", "src/BasketStore.java", "src/PriceEngine.java"],
     "在 src/PriceEngine.java 计算购物车总价，在 src/BasketStore.java 移除商品，最后通过 App.main 演示。",
     ["计算购物车总价", "移除商品"], ["src/PriceEngine.java", "src/BasketStore.java", "src/App.java"]),
])
def test_scoped_file_assignments(files, raw, criteria, expected):
    for order in (files, list(reversed(files))):
        intent = project()
        intent.intent.current_state.starting_assets = order
        intent.intent.target_artifact = files[0]
        intent.intent.raw_request = intent.intent.observable_outcome = raw
        intent.intent.success_criteria = criteria
        tree = service.deterministic_tree(intent, 120, "normal")
        guides = {n.key: n.tasks[0].validation_config["guide"] for n in tree.nodes}
        assert [guides[k]["file"] for k in ("criterion-1", "criterion-2", "goal")] == expected
        assert Path(expected[-1]).stem + ".main" in guides["goal"]["entry"]


def test_non_cart_scoped_file_assignment():
    intent = project()
    intent.intent.constraints.required_stack = ["Python"]
    intent.intent.current_state.starting_assets = ["main.py", "render.py", "stats.py"]
    intent.intent.target_artifact = "main.py"
    intent.intent.raw_request = "在 stats.py 计算均值，在 render.py 排版报告，最后通过 main.py 汇总。"
    intent.intent.observable_outcome = "成绩分析"
    intent.intent.success_criteria = ["计算均值", "排版报告"]
    tree = service.deterministic_tree(intent, 120, "normal")
    guides = {n.key: n.tasks[0].validation_config["guide"] for n in tree.nodes}
    assert [guides[k]["file"] for k in ("criterion-1", "criterion-2", "goal")] == ["stats.py", "render.py", "main.py"]


def test_one_file_keeps_distinct_explicit_signatures():
    intent = project()
    intent.intent.constraints.required_stack = ["Python"]
    intent.intent.current_state.starting_assets = ["stats.py"]
    intent.intent.target_artifact = "stats.py"
    intent.intent.raw_request = ("在 stats.py 用 mean_score(scores) 计算均值，"
                                 "在 stats.py 用 format_report(avg) 排版报告。")
    intent.intent.observable_outcome = "成绩分析"
    intent.intent.success_criteria = ["计算均值", "排版报告"]
    tree = service.deterministic_tree(intent, 120, "normal")
    guides = {n.key: n.tasks[0].validation_config["guide"] for n in tree.nodes}
    assert guides["criterion-1"]["entry"] == "mean_score(scores)"
    assert guides["criterion-2"]["entry"] == "format_report(avg)"
    assert guides["criterion-1"]["file"] == guides["criterion-2"]["file"] == "stats.py"


def test_ambiguous_file_names_require_confirmation():
    intent = project()
    intent.intent.constraints.required_stack = ["Python"]
    intent.intent.current_state.starting_assets = ["a/stats.py", "b/stats.py"]
    intent.intent.raw_request = "计算平均分"
    intent.intent.target_artifact = "成绩分析"
    intent.intent.success_criteria = ["计算平均分"]
    with pytest.raises(ValueError, match="请确认"):
        service.deterministic_tree(intent, 60, "normal")


def project():
    intent = sample_intent()
    intent.intent.raw_request = "在已有 Java 项目先约定共用的商品数据，再做购物车和金额计算，最后从 Main 入口联调。"
    intent.intent.observable_outcome = "购物车项目"
    intent.intent.target_artifact = "src/Main.java"
    intent.intent.current_state.starting_assets = ["src/Main.java", "src/Cart.java", "src/Pricing.java"]
    intent.intent.constraints.required_stack = ["Java"]
    intent.intent.constraints.environment = ["Java 已就绪"]
    intent.intent.success_criteria = ["加入商品", "移除商品", "计算总价", "空购物车返回 0"]
    return intent


@pytest.mark.parametrize("criteria", [
    ["59 分不及格", "60 分及格"],
    ["59 分返回 False", "60 分返回 True"],
    ["59 分不及格；60 分及格"],
    ["返回列表元素之和"],
])
def test_single_function_preserves_examples(criteria):
    intent = sample_intent()
    intent.intent.raw_request = "在已有 scores.py 编写 Python 函数 passed(score)"
    intent.intent.observable_outcome = intent.intent.raw_request
    intent.intent.target_artifact = "scores.py"
    intent.intent.current_state.starting_assets = ["scores.py"]
    intent.intent.constraints.required_stack = ["Python"]
    intent.intent.success_criteria = criteria
    tree = service.deterministic_tree(intent, 20, "beginner")
    assert len(tree.nodes) == 1
    assert tree.nodes[0].tasks[0].validation_config["guide"]["file"] == "scores.py"
    assert all(c in tree.nodes[0].tasks[1].description for c in criteria)
    service._validate_model_tree(tree.model_dump(), 20, intent, require_project=True)


def test_distinct_actions_still_require_decomposition():
    assert service._needs_model_decomposition(service._confirmed_outcome("加入商品并计算总价"))
    assert not service._needs_model_decomposition(service._confirmed_outcome("计算及格率"))


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("alternate", [False, True])
def test_responsibility_mapping_is_independent_of_file_order(reverse, alternate):
    intent = project()
    files = (["src/App.java", "src/BasketStore.java", "src/PriceEngine.java"] if alternate
             else intent.intent.current_state.starting_assets)
    intent.intent.current_state.starting_assets = list(reversed(files)) if reverse else files
    tree = service.deterministic_tree(intent, 240, "normal")
    guides = {n.key: n.tasks[0].validation_config["guide"] for n in tree.nodes}
    main, cart, price = (files[0], files[1], files[2])
    assert [guides[k]["file"] for k in ("goal", "contract", "criterion-1", "criterion-2", "criterion-3", "criterion-4")] == [
        main, cart, cart, cart, price, price]
    assert "add" in guides["criterion-1"]["entry"] and "remove" in guides["criterion-2"]["entry"]
    assert "total" in guides["criterion-3"]["entry"] and "空集合" in guides["criterion-4"]["concept"]
    assert all(n.tasks[0].validation_config["workspace"] == "shared" for n in tree.nodes)


@pytest.mark.parametrize("stack,template,file", [
    ("Python", "java-method", "src/Main.java"),
    ("Java", "python-function", "main.py"),
    ("Python", "python-function", "Main.java"),
    ("Java", "java-method", "main.py"),
])
def test_language_template_file_mismatch_is_rejected(stack, template, file):
    intent = project()
    intent.intent.constraints.required_stack = [stack]
    data = service.deterministic_tree(project(), 240, "normal").model_dump()
    data["nodes"][0]["tasks"][0]["validation_config"]["guide"].update(template=template, file=file)
    with pytest.raises(ValueError, match="node|template"):
        service._validate_model_tree(data, 240, intent, require_project=True)


def test_generic_and_multilanguage_guides_remain_legal():
    intent = project()
    intent.intent.constraints.required_stack = ["Java", "Python"]
    data = service.deterministic_tree(intent, 240, "normal").model_dump()
    guide = data["nodes"][0]["tasks"][0]["validation_config"]["guide"]
    guide.update(template="integration-test", file="tests/test_flow.py", entry="test_flow")
    service._validate_model_tree(data, 240, intent, require_project=True)
    guide.update(template="project-module", file="docs/interfaces.md")
    service._validate_model_tree(data, 240, intent, require_project=True)


@pytest.mark.parametrize("entry,template,file", [
    ("public static int total()", "python-function", "stats.py"),
    ("def total()", "java-method", "Stats.java"),
])
def test_obvious_entry_language_conflicts(entry, template, file):
    with pytest.raises(ValueError, match="entry"):
        NodeGuide(phase="implement", template=template, file=file, entry=entry, concept="边界")


def test_failed_model_repair_uses_only_valid_fallback(monkeypatch):
    intent = project()
    bad = service.deterministic_tree(intent, 240, "normal").model_dump()
    bad["purpose"] = ["未覆盖：" + "；".join(intent.intent.success_criteria)]
    calls = []

    async def invalid(*args):
        calls.append(args)
        return deepcopy(bad)

    monkeypatch.setenv("HARNESS_PROVIDER", "openai-compatible")
    monkeypatch.setattr(service, "generate_json", invalid)
    result = asyncio.run(service.generate_experiment_tree(intent.model_dump(), 240, "normal"))
    assert len(calls) == 2
    service._validate_model_tree(result.model_dump(), 240, intent, require_project=True)


def test_omission_markers_do_not_apply_to_covered_clauses():
    intent = sample_intent()
    intent.intent.success_criteria = ["生成报告", "生成折线图"]
    partial = intent.model_copy(deep=True)
    partial.intent.success_criteria = ["生成报告"]
    tree = service.deterministic_tree(partial, 30, "normal")
    tree.purpose = ["因缺少图表数据，未覆盖：生成折线图；已覆盖：生成报告"]
    assert not service._declares_criterion_omitted(tree, "生成报告")
    service._validate_model_tree(tree.model_dump(), 30, intent, require_project=True)


def test_composite_checklists_do_not_count_as_executable_children():
    intent = sample_intent()
    intent.intent.success_criteria = ["注册（邮箱为空提示；密码过短提示）"]
    data = service.deterministic_tree(intent, 90, "normal").model_dump()
    for node in data["nodes"]:
        if node["depth"] == 2:
            for task in node["tasks"]:
                task["title"] = "列出验收清单"
                task["description"] = "仅记录计划"
    with pytest.raises(ValueError, match="independently traceable"):
        service._validate_model_tree(data, 90, intent, require_project=True)
