from __future__ import annotations

import logging
import os
import re
from typing import Any
from pydantic import ValidationError

from mcp.server import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse

from harnesses.common.contracts import (
    CurrentState,
    IntentConstraints,
    IntentPreferences,
    NextQuestion,
    QuestionOption,
    StudentIntent,
    StudentIntentEnvelope,
)
from harnesses.common.provider import ProviderError, generate_json
from harnesses.common.text_segments import (
    NEGATIVE, REPLACE, STACKS, language_scope, split_top_level, stack_mentions,
)


SYSTEM_PROMPT = """
你是需求确认 Harness，只能澄清学生想做或学习的实验方向。
每轮最多提出一个会改变交付物、技术范围、起点或验收方式的问题。
绝对禁止生成实验阶段、节点、任务、代码、SQL 或工作区。
不得询问周期和难度，它们由后续界面收集。
区分学生明确事实、可撤销假设和缺失信息；不要把推断伪装为事实。
信息充分时返回 ready_for_confirmation，只有 confirm=true 时才返回 confirmed。
严格返回符合 StudentIntentEnvelope 的 JSON，不要输出额外文字。
""".strip()

mcp = MCPServer("requirements-harness")
logger = logging.getLogger(__name__)

_STACKS = STACKS
_FILE_PATTERN = (r"(?<![A-Za-z0-9_./\\:-])(?:[A-Za-z]:[/\\]|[/\\]|\.\.?[/\\])?"
                 r"(?:[A-Za-z0-9_.-]+[/\\])*[A-Za-z0-9_-]+\."
                 r"(?:py|java|js|ts|go|cs|kt|sql|html|md)(?![A-Za-z0-9_.])")
_CRITERIA_MARKER = r"验收标准(?:为|是)?|成功标准(?:为|是)?|要求实现|功能包括|并且支持|支持以下功能"
_ACTIONS = r"加入|移除|删除|计算|创建|保存|读取|写入|显示|验证|发布|登录|注册|生成|返回|查看|编辑|搜索"


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item.strip() for item in items if item.strip()))


def _explicit_details(message: str) -> tuple[list[str], list[str], list[str], list[str]]:
    """Extract only stated constraints and deliverables from a free-text turn."""
    stacks, _, _ = language_scope(message)
    files = []
    for clause in split_top_level(message, "。；;\n"):
        matches = list(re.finditer(_FILE_PATTERN, clause, re.I))
        for index, match in enumerate(matches):
            path = match.group()
            if "\\" in path or ":" in path or path.startswith("/") or any(
                part in {".", ".."} for part in path.split("/")
            ):
                continue
            context = clause[:match.start()]
            markers = list(re.finditer(
                r"已有|现有|原有|文件清单|文件列表|新建|创建|拟建|例如|示例|参考|举例", context))
            if re.search(r"(?:例如|示例|举例)[^，,]{0,15}$", context):
                continue
            if markers and markers[-1].group() in {"已有", "现有", "原有", "文件清单", "文件列表"}:
                files.append(path)
    excluded = []
    for clause in split_top_level(message, "。；;\n，,"):
        match = re.search(rf"(?:{NEGATIVE})(.+)", clause)
        if match:
            excluded.extend(re.split(r"、|或|以及|和", match.group(1)))
    criteria = []
    for sentence in split_top_level(message, "。"):
        marker = re.search(rf"(?:{_CRITERIA_MARKER})[：:，,\s]*", sentence)
        if not marker:
            continue
        body = sentence[marker.end():]
        parts = split_top_level(body, "、，,；;\n")
        for part in parts:
            if re.match(rf"(?:{NEGATIVE})", part):
                break
            # Split conjunctions only when both sides describe actions.
            pieces = re.split(rf"(?<=[\u4e00-\u9fff])(?:并且|并|以及|和|及)(?=(?:{_ACTIONS}))", part)
            criteria.extend(p.strip(" ：:。") for p in pieces if len(p.strip()) >= 2)
    # A boundary condition is an explicit outcome even without a list marker.
    if not criteria:
        criteria.extend(m.group().strip() for m in re.finditer(
            r"\d+\s*分(?:也|不|算|为|是|时)?(?:算)?(?:不?及格|返回\s*(?:True|False))", message, re.I))
    return stacks, _unique(files), _unique(excluded), _unique(criteria)


def _merge_details(intent: StudentIntent, message: str) -> StudentIntent:
    stacks, files, excluded, criteria = _explicit_details(message)
    constraints = intent.constraints.model_copy(deep=True)
    state = intent.current_state.model_copy(deep=True)
    replacement = list(re.finditer(REPLACE, message))
    if replacement:
        new_stacks, _, _, _ = _explicit_details(message[replacement[-1].end():])
        if new_stacks:
            stacks = new_stacks
    if stacks and replacement:
        language_group = {"Python", "Java", "JavaScript", "TypeScript", "Kotlin", "C#", "C++", "Go"}
        if any(s in language_group for s in stacks):
            constraints.required_stack = [s for s in constraints.required_stack if s not in language_group]
    constraints.required_stack = _unique(constraints.required_stack + stacks)
    newly_excluded = {name.casefold() for item in excluded for name in stack_mentions(item)}
    explicitly_required = {name.casefold() for name in stacks}
    constraints.required_stack = [name for name in constraints.required_stack
                                  if name.casefold() not in newly_excluded - explicitly_required]
    constraints.excluded_scope = _unique(constraints.excluded_scope + excluded)
    if replacement and stacks:
        constraints.excluded_scope = [s for s in constraints.excluded_scope if s not in stacks]
    state.starting_assets = _unique(state.starting_assets + files)
    existing = [c for c in intent.success_criteria if c not in _INFERRED_CRITERIA]
    merged = _unique(existing + criteria)
    if len(merged) > 12:
        merged = merged[:11] + ["；".join(merged[11:])]
    return intent.model_copy(update={"constraints": constraints, "current_state": state,
                                     "success_criteria": merged[:12] or list(_INFERRED_CRITERIA)})


_INFERRED_CRITERIA = ("能够运行目标功能并现场演示主要交互", "关键结果可以通过操作或测试验证")


def deterministic_envelope(
    message: str,
    current: StudentIntentEnvelope | None,
    confirm: bool,
) -> StudentIntentEnvelope:
    if confirm:
        if current is None or current.status not in {"ready_for_confirmation", "confirmed"}:
            raise ValueError("only a ready intent can be confirmed")
        if _stack_conflicts(current.intent):
            raise ValueError("resolve conflicting required and excluded languages before confirmation")
        return current.model_copy(update={
            "status": "confirmed",
            "assistant_message": "实验方向已经确认，接下来请选择学习周期和难度。",
            "missing_critical_fields": [],
            "next_question": None,
        })

    clean = message.strip()
    if not clean:
        raise ValueError("message cannot be empty")

    if current is None:
        intent = _merge_details(StudentIntent(
            raw_request=clean,
            observable_outcome=clean,
            target_artifact="可运行、可现场演示的实验成果",
            current_state=CurrentState(),
            constraints=IntentConstraints(),
            preferences=IntentPreferences(),
            success_criteria=list(_INFERRED_CRITERIA),
        ), clean)
        _, explicit_files, _, _ = _explicit_details(clean)
        artifact = re.search(
            r"(?:Python|Java|JavaScript|TypeScript)\s*(?:控制台|命令行|Web)\s*[^，,。；;\s]{0,18}?(?:项目|程序|应用)",
            clean, re.I,
        )
        if artifact:
            intent.target_artifact = artifact.group()
        elif len(explicit_files) == 1:
            intent.target_artifact = explicit_files[0]
        conflict = _stack_conflicts(intent)
        if conflict:
            return _conflict_envelope(intent, conflict)
        if all(c in _INFERRED_CRITERIA for c in intent.success_criteria):
            return StudentIntentEnvelope(
                status="needs_clarification",
                assistant_message="我已经记下方向，还需要确认具体可验收的成果。",
                intent=intent,
                field_evidence={
                    "observable_outcome": "explicit",
                    "target_artifact": "inferred",
                    "current_state": "missing",
                    "time_budget": "missing",
                    "success_criteria": "inferred",
                },
                missing_critical_fields=["success_criteria"],
                assumptions=["暂定交付物是一个可运行、可现场演示的功能"],
                next_question=NextQuestion(
                    id="success-criteria",
                    text="实验完成后，你希望现场能够演示哪些具体功能或结果？",
                    answer_type="free_text",
                    options=[],
                    why_it_matters="具体结果用于确定实验边界和验收方式。",
                ),
            )
        status = "ready_for_confirmation"
        assistant = f"我的理解是：围绕“{clean}”完成一个可以运行并现场验证的实验成果。请确认这个方向。"
        return StudentIntentEnvelope(
            status=status,
            assistant_message=assistant,
            intent=intent,
            field_evidence={
                "observable_outcome": "explicit", "target_artifact": "inferred",
                "current_state": "missing", "time_budget": "missing", "success_criteria": "inferred",
            },
            assumptions=["暂按可运行、可现场演示的成果设计"],
        )

    merged_intent = _merge_details(current.intent, clean)
    if current.next_question and current.next_question.id == "conflicting-stack":
        selected, excluded_now, conflicts_now = language_scope(clean)
        if selected and not excluded_now and not conflicts_now:
            merged_intent.constraints.excluded_scope = [
                item for item in merged_intent.constraints.excluded_scope
                if not ({s.casefold() for s in stack_mentions(item)} & {s.casefold() for s in selected})
            ]
    if current.status == "needs_clarification" and all(
            c in _INFERRED_CRITERIA for c in merged_intent.success_criteria):
        parts = _unique([piece for part in split_top_level(clean, "；;、，,。\n")
                         for piece in re.split(rf"(?:并且|并)(?=(?:{_ACTIONS}))", part)])
        if parts and not re.search(r"改用|改成|换成|改为|只用|不要", clean):
            if len(parts) > 12:
                parts = parts[:11] + ["；".join(parts[11:])]
            merged_intent = merged_intent.model_copy(update={"success_criteria": parts})
    merged_intent = merged_intent.model_copy(update={
        "raw_request": f"{current.intent.raw_request}\n补充：{clean}",
    })
    changed_language = any(s in clean for s in ("改用", "改成", "换成", "改为")) and (
        merged_intent.constraints.required_stack != current.intent.constraints.required_stack)
    outcome, artifact = current.intent.observable_outcome, current.intent.target_artifact
    if changed_language:
        for previous in current.intent.constraints.required_stack:
            if previous not in merged_intent.constraints.required_stack:
                replacement = next((s for s in merged_intent.constraints.required_stack if s in _STACKS), previous)
                outcome = re.sub(re.escape(previous), replacement, outcome, flags=re.I)
                artifact = re.sub(re.escape(previous), replacement, artifact, flags=re.I)
    merged_intent = merged_intent.model_copy(update={
        "observable_outcome": f"{outcome}；补充要求：{clean}", "target_artifact": artifact,
    })
    conflict = _stack_conflicts(merged_intent)
    if conflict:
        return _conflict_envelope(merged_intent, conflict)
    if changed_language and current.intent.current_state.starting_assets:
        return StudentIntentEnvelope(
            status="needs_clarification",
            assistant_message="已记录新的技术栈，请确认原有文件如何处理。",
            intent=merged_intent,
            field_evidence={"observable_outcome": "explicit", "current_state": "explicit", "success_criteria": "explicit"},
            missing_critical_fields=["starting_assets"],
            next_question=NextQuestion(id="changed-stack-assets", text="原有文件要作为迁移参考，还是已有新语言的文件可复用？请说明。",
                                       answer_type="free_text", why_it_matters="避免覆盖原有实现或使用不匹配的文件。"),
        )
    return StudentIntentEnvelope(
        status="ready_for_confirmation",
        assistant_message=(
            f"我的理解是：你要完成“{current.intent.observable_outcome}”，补充要求是“{clean}”，"
            "并以能够现场运行和验证为完成标准。请确认这个方向。"
        ),
        intent=merged_intent,
        field_evidence={
            "observable_outcome": "explicit", "target_artifact": "explicit",
            "current_state": "missing", "time_budget": "missing", "success_criteria": "explicit",
        },
        assumptions=[],
    )


def _stack_conflicts(intent: StudentIntent) -> list[str]:
    excluded = {name.casefold() for s in intent.constraints.excluded_scope for name in stack_mentions(s)}
    return [s for s in intent.constraints.required_stack if s.casefold() in excluded]


def _conflict_envelope(intent: StudentIntent, conflicts: list[str]) -> StudentIntentEnvelope:
    names = "、".join(conflicts)
    return StudentIntentEnvelope(
        status="needs_clarification", intent=intent,
        assistant_message=f"技术要求中同时选用和排除了 {names}，需要确认。",
        field_evidence={"required_stack": "explicit"}, missing_critical_fields=["required_stack"],
        next_question=NextQuestion(id="conflicting-stack", text=f"是否使用 {names}？请明确最终技术栈。",
                                   answer_type="free_text", why_it_matters="避免生成与技术约束冲突的实验。"),
    )


def _validate_model_envelope(result: Any, confirm: bool) -> StudentIntentEnvelope:
    envelope = StudentIntentEnvelope.model_validate(result)
    if confirm and envelope.status != "confirmed":
        raise ValueError("confirmation call must return confirmed")
    if not confirm and envelope.status == "confirmed":
        raise ValueError("Harness cannot confirm without explicit user confirmation")
    return envelope


def _safe_fallback(message: str, current: StudentIntentEnvelope | None,
                   confirm: bool) -> StudentIntentEnvelope:
    """Return a valid requirements-only result after two model contract failures."""
    if confirm:
        if current is None or current.status not in {"ready_for_confirmation", "confirmed"}:
            raise ValueError("only a ready intent can be confirmed")
        return deterministic_envelope("", current, True)
    if current is not None and not message.strip():
        return current
    return deterministic_envelope(message.strip() or "请说明希望完成的实验方向。", current, False)


def _preserve_explicit_details(envelope: StudentIntentEnvelope, message: str,
                               current: StudentIntentEnvelope | None) -> StudentIntentEnvelope:
    """Keep user-confirmed facts when a model paraphrases or drops them."""
    baseline = current.intent if current else StudentIntent(
        raw_request=message, observable_outcome=message, target_artifact="可运行的实验成果",
        current_state=CurrentState(), constraints=IntentConstraints(), preferences=IntentPreferences(),
        success_criteria=list(_INFERRED_CRITERIA),
    )
    explicit = _merge_details(baseline, message)
    result = envelope.intent.model_copy(deep=True)
    result.raw_request = (f"{baseline.raw_request}\n补充：{message}" if current else message)
    updated = deterministic_envelope(message, current, False).intent if current and message else baseline
    result.observable_outcome = updated.observable_outcome
    if current and re.search(r"改用|改成|换成|改为", message):
        result.target_artifact = updated.target_artifact
    result.constraints.required_stack = explicit.constraints.required_stack
    # A requested replacement supersedes the old language even if the model repeats it.
    if re.search(r"改用|改成|换成|改为", message):
        result.constraints.required_stack = explicit.constraints.required_stack
    result.constraints.excluded_scope = _unique(explicit.constraints.excluded_scope + [
        item for item in result.constraints.excluded_scope
        if item in result.raw_request and not stack_mentions(item)
    ])
    result.current_state.starting_assets = explicit.current_state.starting_assets
    criteria = [c for c in explicit.success_criteria if c not in _INFERRED_CRITERIA]
    if criteria:
        combined = _unique(criteria + result.success_criteria)
        result.success_criteria = combined if len(combined) <= 12 else combined[:11] + ["；".join(combined[11:])]
    conflicts = _stack_conflicts(result)
    if conflicts:
        return _conflict_envelope(result, conflicts)
    return envelope.model_copy(update={"intent": result})


@mcp.tool()
async def clarify_intent(
    message: str,
    current_intent: dict[str, Any] | None = None,
    confirm: bool = False,
) -> StudentIntentEnvelope:
    """Only clarify or confirm a student's experiment direction; never create nodes or code."""
    current = StudentIntentEnvelope.model_validate(current_intent) if current_intent else None
    if current is not None and current.status == "confirmed" and not confirm:
        raise ValueError("confirmed intent is immutable")
    if confirm:
        return deterministic_envelope(message, current, True)
    if os.getenv("HARNESS_PROVIDER", "deterministic") == "deterministic":
        return deterministic_envelope(message, current, confirm)
    request_payload = {"message": message, "current_intent": current_intent, "confirm": confirm}
    schema = StudentIntentEnvelope.model_json_schema()
    try:
        result = await generate_json(SYSTEM_PROMPT, request_payload, "REQUIREMENTS_MODEL", schema)
    except ProviderError as error:
        if str(error) != "model returned invalid JSON":
            raise
        result = {"_model_output_invalid": True}
    try:
        envelope = _validate_model_envelope(result, confirm)
    except (ValidationError, ValueError) as error:
        validation_errors = (
            error.errors(include_url=False)
            if isinstance(error, ValidationError)
            else [{"type": "business_validation", "msg": str(error)}]
        )
        repair_payload = {
            "request": request_payload,
            "invalid_output": result,
            "validation_errors": validation_errors,
            "instruction": "只修复格式和合同错误，不改变用户已表达的事实。",
        }
        try:
            repaired = await generate_json(
                SYSTEM_PROMPT + "\n当前请求是格式修复，必须返回完整合法对象。",
                repair_payload,
                "REQUIREMENTS_MODEL",
                schema,
            )
        except ProviderError as second_error:
            logger.warning(
                "requirements model repair failed; using safe fallback (failure=%s)",
                type(second_error).__name__,
            )
            return _safe_fallback(message, current, confirm)
        try:
            envelope = _validate_model_envelope(repaired, confirm)
        except (ValidationError, ValueError) as second_error:
            logger.warning(
                "requirements model output failed contract validation twice; using safe fallback "
                "(failure=%s)",
                type(second_error).__name__,
            )
            envelope = _safe_fallback(message, current, confirm)
    return _preserve_explicit_details(envelope, message.strip(), current)


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    if os.getenv("HARNESS_PROVIDER", "deterministic") == "openai-compatible" and (
        not os.getenv("AI_API_KEY") or not os.getenv("REQUIREMENTS_MODEL")
    ):
        return JSONResponse({"status": "not_ready", "harness": "requirements"}, status_code=503)
    return JSONResponse({"status": "ok", "harness": "requirements"})


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host=os.getenv("HARNESS_HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8101")),
        stateless_http=True,
        json_response=True,
    )
