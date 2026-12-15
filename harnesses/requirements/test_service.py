import asyncio
import pytest

from harnesses.requirements import service
from harnesses.requirements.service import deterministic_envelope
from harnesses.common.provider import ProviderError


@pytest.mark.parametrize("separator", ["、", "；", ";", "\n", "，"])
def test_complete_criteria_with_same_rules_in_followup(separator):
    text = f"59 分不及格{separator}60 分及格"
    first = deterministic_envelope(f"在已有scores.py中编写Python函数passed(score)。验收标准：{text}。", None, False)
    assert first.status == "ready_for_confirmation"
    assert first.intent.success_criteria == ["59 分不及格", "60 分及格"]
    assert first.intent.current_state.starting_assets == ["scores.py"]
    pending = deterministic_envelope("我想练习函数", None, False)
    second = deterministic_envelope(f"验收标准：{text}。", pending, False)
    assert second.intent.success_criteria == first.intent.success_criteria


def test_nested_examples_and_exclusions_are_scoped():
    result = deterministic_envelope(
        '在已有src/stats.py中写Python函数average(scores)。验收标准：空列表返回 0；[2,4] 返回 3；'
        '“a,b”返回 [1,[2,4]]。不使用 Java。', None, False)
    assert result.intent.success_criteria == ["空列表返回 0", "[2,4] 返回 3", '“a,b”返回 [1,[2,4]]']
    assert result.intent.constraints.required_stack == ["Python"]
    assert "Java" in result.intent.constraints.excluded_scope
    result = deterministic_envelope("验收标准：返回列表元素之和；不使用 Java。", None, False)
    assert result.intent.success_criteria == ["返回列表元素之和"]
    result = deterministic_envelope("要求实现加入商品并计算总价。", None, False)
    assert result.intent.success_criteria == ["加入商品", "计算总价"]


@pytest.mark.parametrize("text,required,excluded", [
    ("使用 Python，不使用 Java", ["Python"], ["Java"]),
    ("不要 Java，改用 Python", ["Python"], ["Java"]),
    ("允许 Java 和 Python", ["Python", "Java"], []),
    ("保留旧 Java 文件作参考，用 Python 重写", ["Python"], []),
    ("使用 JavaScript，不使用 Java", ["JavaScript"], ["Java"]),
])
def test_language_scopes(text, required, excluded):
    result = deterministic_envelope(text + "。要求实现计算平均分。", None, False)
    assert result.intent.constraints.required_stack == required
    assert result.intent.constraints.excluded_scope == excluded


def test_language_conflict_requires_resolution_before_confirmation():
    first = deterministic_envelope("使用 Java，不使用 Java。要求实现计算平均分。", None, False)
    assert first.status == "needs_clarification"
    with pytest.raises(ValueError):
        deterministic_envelope("", first, True)
    second = deterministic_envelope("改用 Java", first, False)
    assert second.status == "ready_for_confirmation"
    assert "Java" not in second.intent.constraints.excluded_scope
    for answer, required, excluded in [("使用 Java", ["Java"], []), ("不使用 Java", [], ["Java"])]:
        resolved = deterministic_envelope(answer, first, False)
        assert resolved.status == "ready_for_confirmation"
        assert resolved.intent.constraints.required_stack == required
        assert resolved.intent.constraints.excluded_scope == excluded


@pytest.mark.parametrize("text,expected", [
    ("在已有src/scores.py中编写函数", ["src/scores.py"]),
    ("已有 scores.py", ["scores.py"]),
    ("已有文件清单：“src/a.py”、'src/b.py'。", ["src/a.py", "src/b.py"]),
    ("新建 scores.py", []),
    ("例如已有 scores.py", []),
    ("仅作示例参考 scores.py", []),
    ("已有 ../scores.py、/tmp/scores.py、C:\\temp\\scores.py", []),
])
def test_existing_file_scopes(text, expected):
    result = deterministic_envelope(text + "。要求实现计算平均分。", None, False)
    assert result.intent.current_state.starting_assets == expected


def test_followup_preserves_confirmed_files():
    first = deterministic_envelope("在已有scores.py中编写Python函数passed(score)。验收标准：60分及格。", None, False)
    second = deterministic_envelope("已有 src/stats.py。", first, False)
    assert second.intent.current_state.starting_assets == ["scores.py", "src/stats.py"]


def test_requirement_harness_asks_only_one_question_then_confirms():
    first = deterministic_envelope("我想做一个学习画布", None, False)
    assert first.status == "needs_clarification"
    assert first.next_question is not None
    second = deterministic_envelope("能够拖动节点、查看详情并保存数据", first, False)
    assert second.status == "ready_for_confirmation"
    assert second.next_question is None
    confirmed = deterministic_envelope("", second, True)
    assert confirmed.status == "confirmed"
    assert "nodes" not in confirmed.model_dump()


def test_requirement_harness_returns_safe_contract_after_two_invalid_model_outputs(monkeypatch):
    calls = 0

    async def invalid_model_output(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return {"not_a_student_intent": True}

    monkeypatch.setenv("HARNESS_PROVIDER", "openai-compatible")
    monkeypatch.setattr(service, "generate_json", invalid_model_output)

    result = asyncio.run(service.clarify_intent("我想做一个学习画布", None, False))

    assert calls == 2
    assert result.status == "needs_clarification"
    assert result.next_question is not None
    assert result.intent.raw_request == "我想做一个学习画布"


def test_requirement_harness_does_not_swallow_role_violation_on_fallback(monkeypatch):
    calls = 0

    async def confirmed_model_output(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return {"status": "confirmed"}

    monkeypatch.setenv("HARNESS_PROVIDER", "openai-compatible")
    monkeypatch.setattr(service, "generate_json", confirmed_model_output)

    result = asyncio.run(service.clarify_intent("我想做一个学习画布", None, False))

    assert calls == 2
    assert result.status == "needs_clarification"


def test_requirement_harness_confirms_existing_ready_intent_without_model(monkeypatch):
    calls = 0

    async def invalid_model_output(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return {"invalid": True}

    current = deterministic_envelope(
        "我要创建一个可以运行并现场演示的学习实验画布系统，并且支持节点拖动、详情展示、数据保存和结果验收。", None, False)
    monkeypatch.setenv("HARNESS_PROVIDER", "openai-compatible")
    monkeypatch.setattr(service, "generate_json", invalid_model_output)

    result = asyncio.run(service.clarify_intent(
        "", current.model_dump(mode="json"), True))

    assert calls == 0
    assert result.status == "confirmed"
    assert result.next_question is None


def test_confirmed_intent_cannot_be_reopened(monkeypatch):
    current = deterministic_envelope(
        "我要创建一个可以运行并现场演示的学习实验画布系统，并且支持节点拖动、详情展示、数据保存和结果验收。", None, False)
    current = deterministic_envelope("", current, True)
    monkeypatch.setenv("HARNESS_PROVIDER", "openai-compatible")

    with pytest.raises(ValueError, match="confirmed intent is immutable"):
        asyncio.run(service.clarify_intent("改成别的方向", current.model_dump(mode="json"), False))


def test_invalid_json_provider_response_uses_safe_fallback(monkeypatch):
    calls = 0

    async def invalid_json(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        raise ProviderError("model returned invalid JSON")

    monkeypatch.setenv("HARNESS_PROVIDER", "openai-compatible")
    monkeypatch.setattr(service, "generate_json", invalid_json)

    result = asyncio.run(service.clarify_intent("我想做一个学习画布", None, False))
    assert calls == 2
    assert result.status == "needs_clarification"


def test_explicit_stack_files_exclusions_and_outcomes_survive_confirmation():
    raw = "在已有文件清单：src/Main.java、src/Cart.java、src/Pricing.java 的 Java 控制台项目中练习。不引入数据库、网络支付或登录。"
    first = deterministic_envelope(raw, None, False)
    assert first.status == "needs_clarification"
    second = deterministic_envelope("要求实现加入商品、移除商品、计算总价，空购物车返回 0。", first, False)
    confirmed = deterministic_envelope("", second, True)
    assert confirmed.intent.constraints.required_stack == ["Java"]
    assert confirmed.intent.current_state.starting_assets == ["src/Main.java", "src/Cart.java", "src/Pricing.java"]
    assert confirmed.intent.constraints.excluded_scope == ["数据库", "网络支付", "登录"]
    assert confirmed.intent.success_criteria == ["加入商品", "移除商品", "计算总价", "空购物车返回 0"]
    assert raw in confirmed.intent.raw_request


def test_language_change_is_explicit_and_keeps_original_files_for_clarification():
    first = deterministic_envelope("在已有 src/Cart.java 的 Java 项目中要求实现加入商品、移除商品。", None, False)
    assert first.status == "ready_for_confirmation"
    changed = deterministic_envelope("改用 Python，保留原来的验收标准。", first, False)
    assert changed.status == "needs_clarification"
    assert changed.intent.constraints.required_stack == ["Python"]
    assert changed.intent.current_state.starting_assets == ["src/Cart.java"]
    assert changed.intent.success_criteria == first.intent.success_criteria
    assert changed.next_question.id == "changed-stack-assets"
    clarified = deterministic_envelope("旧文件仅作为迁移参考。", changed, False)
    assert clarified.status == "ready_for_confirmation"


def test_unspecified_file_names_are_not_invented():
    result = deterministic_envelope("在已有 Java 控制台项目中要求实现加入商品、计算总价。", None, False)
    assert result.intent.current_state.starting_assets == []


def test_model_cannot_drop_explicit_facts_or_invent_existing_files(monkeypatch):
    first = deterministic_envelope("在已有 src/Cart.java 的 Java 项目中要求实现加入商品、移除商品。不使用数据库。", None, False)
    wrong = first.model_dump()
    wrong["intent"]["constraints"]["required_stack"] = ["Python"]
    wrong["intent"]["constraints"]["excluded_scope"] = []
    wrong["intent"]["current_state"]["starting_assets"] = ["invented.py"]
    wrong["intent"]["success_criteria"] = ["运行程序"]

    async def model(*_args):
        return wrong

    monkeypatch.setenv("HARNESS_PROVIDER", "openai-compatible")
    monkeypatch.setattr(service, "generate_json", model)
    result = asyncio.run(service.clarify_intent(first.intent.raw_request))
    assert result.intent.constraints.required_stack == ["Java"]
    assert result.intent.constraints.excluded_scope == ["数据库"]
    assert result.intent.current_state.starting_assets == ["src/Cart.java"]
    assert {"加入商品", "移除商品"} <= set(result.intent.success_criteria)


def test_language_replacement_uses_new_language_only():
    first = deterministic_envelope("在已有 src/Cart.java 的 Java 项目中要求实现加入商品、移除商品。", None, False)
    changed = deterministic_envelope("从 Java 改为 Python。", first, False)
    assert changed.intent.constraints.required_stack == ["Python"]
