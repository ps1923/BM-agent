from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from starlette.requests import Request
from starlette.responses import JSONResponse

from harnesses.common.contracts import AcceptanceCriterion, ConfirmedIntent, ExperimentTree, NodeGuide, PlanNode, PlanTask
from harnesses.common.provider import ProviderError, generate_json
from harnesses.common.text_segments import split_top_level, stack_mentions


PLANNER_SKILL_PATH = Path(__file__).with_name("skills") / "node-planning.md"
MIN_USEFUL_STAGE_MINUTES = 15
MAX_FALLBACK_NODE_COUNT = 80
MAX_NODE_MINUTES = 1440


def load_node_planning_skill() -> str:
    """Load the planner's project-owned node design rules explicitly at runtime."""
    try:
        content = PLANNER_SKILL_PATH.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as error:
        raise RuntimeError("planner node-planning skill is missing or unreadable") from error
    if not content:
        raise RuntimeError("planner node-planning skill is empty")
    return content


SYSTEM_PROMPT = """
你是实验流程规划 Harness。你只能把已经确认的 ConfirmedIntent 转换成实验流程节点，不能与学生对话、追问、修改需求或访问原始消息。
节点数量、递归细分、学生视角的粒度、分支、任务和节点验收准则必须遵循随后附带的 Planner Skill；该 Skill 是实验创建时的一次性规划规范，不是让你再次向学生追问。
严格返回 schema_version="0.2"，每节点 unlock_rule="open"，completion_rule="all_tasks_completed"。
parent_key 是画布归属，prerequisite_keys 是验收所需成果。父节点收集全部直接子节点；真实的跨分支依赖可另列。所有节点共享一份项目目录。
第一项任务的 validation_config.guide 须符合下方 Planner Skill。每条成功标准原文必须可追溯，不得静默漏项。
每节点预计时间是学习量级估算，duration_minutes 是范围与节奏参考；不得因整树估算用时超出该值而拒绝计划或删减已确认成果。单节点预计时间须为 1–1440 分钟。difficulty 决定提示与独立完成程度。
不要输出数据库 ID、SQL、画布坐标、聊天内容或额外文字。严格返回 ExperimentTree JSON。
""".strip()


def planner_system_prompt() -> str:
    return f"{SYSTEM_PROMPT}\n\n<planner_skill>\n{load_node_planning_skill()}\n</planner_skill>"


mcp = MCPServer("planner-harness")
logger = logging.getLogger(__name__)


def task(title: str, description: str, validation_type: str = "manual") -> PlanTask:
    return PlanTask(
        title=title,
        description=description,
        validation_type=validation_type,
        validation_config={},
    )


def _criteria_for_tasks(tasks: list[PlanTask]) -> list[AcceptanceCriterion]:
    methods = {
        "command": "test_artifact",
        "test": "test_artifact",
        "agent": "static_code",
        "manual": "manual_demo",
    }
    return [
        AcceptanceCriterion(
            criterion=item.title,
            verification_method=methods.get(item.validation_type, "manual_demo"),
            expected_evidence=item.description,
        )
        for item in tasks
    ]


def _ensure_node_acceptance_criteria(tree: ExperimentTree) -> ExperimentTree:
    """Backfill explicit criteria for older planner responses and deterministic fallback nodes."""
    nodes = [
        node if node.acceptance_criteria else node.model_copy(
            update={"acceptance_criteria": _criteria_for_tasks(node.tasks)}
        )
        for node in tree.nodes
    ]
    return tree.model_copy(update={"nodes": nodes})


def _allocate_node_minutes(duration_minutes: int, node_count: int) -> list[int]:
    """Allocate a positive integer budget deterministically without exceeding node caps."""
    if duration_minutes <= 0 or node_count <= 0:
        raise ValueError("duration and node count must be positive")
    base = max(1, min(MAX_NODE_MINUTES, duration_minutes // node_count))
    remainder = min(max(0, duration_minutes - base * node_count), (MAX_NODE_MINUTES - base) * node_count)
    extra_per_node, extra_remainder = divmod(remainder, node_count)
    return [
        base + extra_per_node + (1 if index < extra_remainder else 0)
        for index in range(node_count)
    ]


def _environment_confirms_stack(stack: str, environment_items: list[str]) -> bool:
    stack_pattern = rf"(?<![a-z0-9]){re.escape(stack.casefold())}(?![a-z0-9])"
    unavailable_markers = (
        "未安装", "没有安装", "尚未安装", "未配置", "没有配置", "尚未配置", "未就绪", "不可用", "不可执行", "缺少",
        "not installed", "isn't installed", "isn't currently installed", "not currently installed", "not yet installed",
        "not configured", "isn't configured", "not available", "isn't available",
        "not present", "isn't present", "not enabled", "not executable", "not ready", "isn't ready",
        "not usable", "not working", "unavailable", "missing",
    )
    unknown_markers = ("未知", "未确认", "unknown", "unconfirmed", "not sure")
    available_markers = (
        "已安装", "安装完成", "已配置", "配置完成", "已就绪", "已验证", "可用", "可执行", "运行正常", "可运行",
        "installed", "configured", "available", "ready", "present", "working", "enabled", "executable",
    )
    pronoun_markers = ("it", "this runtime", "that runtime", "它", "该环境", "当前环境", "这个环境")
    direct_clauses = []
    associated_clauses = []
    for item in environment_items:
        item_clauses = re.split(r"[,，;；!?。]+|\.(?![a-z0-9])", item.casefold().replace("’", "'"))
        for index, clause in enumerate(item_clauses):
            if not re.search(stack_pattern, clause):
                continue
            direct_clauses.append(clause)
            associated_clauses.append(clause)
            for following in item_clauses[index + 1:]:
                normalized = following.strip()
                normalized = re.sub(r"^(?:(?:but|however|yet)\b|但是|然而|不过|但)\s*", "", normalized)
                refers_to_stack = normalized.startswith(pronoun_markers)
                carries_unqualified_status = any(
                    normalized.startswith(marker)
                    for marker in (*unavailable_markers, *unknown_markers, "is not ", "isn't ", "isn’t ")
                )
                if not normalized or not (refers_to_stack or carries_unqualified_status):
                    break
                associated_clauses.append(following)
    return any(
        any(marker in clause for marker in available_markers) for clause in direct_clauses
    ) and not any(
        any(marker in clause for marker in (*unavailable_markers, *unknown_markers))
        for clause in associated_clauses
    )


def _explicit_dependency_indices(criteria: list[str], criterion_index: int) -> list[int]:
    criterion = criteria[criterion_index].casefold()
    suffix_markers = ("后", "之后", "完成后", "后再", "后才能", "after", "before", "then")
    prefix_markers = ("前置", "依赖于", "依赖", "基于", "once", "after", "depends on", "requires")
    matches = []
    for referenced_index, referenced_criterion in enumerate(criteria):
        if referenced_index == criterion_index:
            continue
        referenced = referenced_criterion.casefold()
        start = 0
        while True:
            start = criterion.find(referenced, start)
            if start < 0:
                break
            end = start + len(referenced)
            before = criterion[max(0, start - 24):start].rstrip(" \t\"'“‘《「『")
            after = criterion[end:end + 24].lstrip(" \t\"'”’》」』")
            if any(before.endswith(marker) for marker in prefix_markers) or any(
                after.startswith(marker) for marker in suffix_markers
            ):
                matches.append((start, end, referenced_index))
            start += 1
    return list(dict.fromkeys(
        index for start, end, index in matches
        if not any(
            other_index != index
            and other_start <= start and end <= other_end
            and (other_start < start or end < other_end)
            for other_start, other_end, other_index in matches
        )
    ))


def _criteria_in_dependency_order(criteria: list[str]) -> tuple[list[int], dict[int, list[int]]]:
    dependencies = {
        index: _explicit_dependency_indices(criteria, index)
        for index in range(len(criteria))
    }
    ordered: list[int] = []
    remaining = set(dependencies)
    while remaining:
        ready = next((index for index in range(len(criteria)) if index in remaining and all(
            prerequisite in ordered for prerequisite in dependencies[index]
        )), None)
        if ready is None:
            raise ValueError("confirmed criterion dependencies contain a cycle")
        ordered.append(ready)
        remaining.remove(ready)
    return ordered, dependencies


def _criterion_dependency_closure(index: int, dependencies: dict[int, list[int]]) -> set[int]:
    closure: set[int] = set()
    pending = [index]
    while pending:
        current = pending.pop()
        if current in closure:
            continue
        closure.add(current)
        pending.extend(dependencies[current])
    return closure


@dataclass(frozen=True)
class _ConfirmedOutcome:
    text: str
    children: tuple[_ConfirmedOutcome, ...] = ()

    @property
    def node_count(self) -> int:
        return 1 + sum(child.node_count for child in self.children)

    @property
    def height(self) -> int:
        return max((child.height + 1 for child in self.children), default=0)


def _explicit_outcome_parts(text: str) -> list[str]:
    """Split explicit lists, retaining quoted examples and nested groups intact."""
    parts = split_top_level(text, ";；\n")
    if len(parts) > MAX_FALLBACK_NODE_COUNT:
        raise ValueError("confirmed outcome list exceeds the fallback node limit")
    return parts or [text]


def _confirmed_outcome(text: str, depth: int = 0, count: list[int] | None = None) -> _ConfirmedOutcome:
    if depth > 8:
        raise ValueError("confirmed outcome nesting exceeds the supported tree depth")
    count = [0] if count is None else count
    count[0] += 1
    if count[0] > MAX_FALLBACK_NODE_COUNT:
        raise ValueError("confirmed outcome decomposition exceeds the fallback node limit")
    parts = _explicit_outcome_parts(text)
    # Multiple input/output examples specify one behavior.
    if len(parts) > 1 and all(_is_input_output_example(part) for part in parts):
        return _ConfirmedOutcome(text)
    if len(parts) == 1:
        # Parenthesized, explicitly listed sub-outcomes can themselves contain groups.
        match = re.fullmatch(r"([^()（）]+)(?:\((.*)\)|（(.*)）)", text, flags=re.DOTALL)
        if match:
            parts = _explicit_outcome_parts(match.group(2) if match.group(2) is not None else match.group(3))
            if len(parts) > 1 and all(_is_input_output_example(part) for part in parts):
                return _ConfirmedOutcome(text)
    children = tuple(_confirmed_outcome(part, depth + 1, count) for part in parts) if len(parts) > 1 else ()
    return _ConfirmedOutcome(text, children)


def _is_input_output_example(text: str) -> bool:
    return bool(re.search(
        r"(?:\d|[\[\]'\"“‘]|空(?:列表|集合|购物车|输入|字符串))"
        r".{0,40}(?:返回|输出|等于|得到|为|及格|不及格|=>|→|\breturns?\b)",
        text, re.I,
    ))


def _needs_model_decomposition(outcome: _ConfirmedOutcome) -> bool:
    if outcome.children:
        child_texts = [child.text for child in outcome.children]
        return any(
            _needs_model_decomposition(child) or _explicit_dependency_indices(child_texts, index)
            for index, child in enumerate(outcome.children)
        ) or any(re.search(
            r"先|然后|之后|后再|再|\b(?:once|after|before|then)\b",
            child.text, flags=re.IGNORECASE,
        ) for child in outcome.children)
    # Conjunctions inside words (及格、之和) and examples do not identify deliverables.
    text = re.sub(r"\[[^\[\]]*\]", "[]", outcome.text)
    text = re.sub(r"(?:不?及格|之和|求和|总和|和值|和谐)", "", text)
    action = r"(?:注册|登录|登录后|创建|加入|移除|删除|编辑|搜索|计算|保存|读取|写入|校验|验证|发布|显示|返回|运行|启动|退出|提交|跳转|课程发布)"
    conjunction = rf"{action}(?:[^，,；;、]{{0,12}}?)(?:以及|并且|和|与|及|、|同时|并){action}"
    # Broad outcomes and distinct actions need independent deliverables.
    return bool(re.search(
        conjunction + r"|并且|并(?:登录|注册|退出|创建|实现|支持|提供|显示|返回|提交|保存|读取|写入|校验|验证|启动|运行|查看|删除|编辑|搜索|转换|计算)|"
        r"\b(?:register|create|save|read|add|remove|calculate|show|support)\b.{0,30}\band\s+(?:log|login|create|save|read|add|remove|calculate|show|support)\b|"
        r"[,，][^，,]{0,15}(?:能够|可以|支持|显示|返回|创建|发布|加入|移除|删除|计算|登录|注册|运行|提交|读取|写入|校验|验证|保存|退出|跳转|shows|returns|creates|supports)|"
        r"(?:实现|完成|构建|开发).*(?:完整系统|整套系统|完整应用|完整项目|整个模块)|"
        r"\b(?:complete|entire|full)\s+(?:system|application|project|module)\b",
        text, flags=re.IGNORECASE,
    ))


_FILE_ROLES = (
    (("购物车", "加入商品", "移除商品", "增删", "共用商品", "cart", "basket"),
     ("cart", "basket", "shoppingcart", "购物车")),
    (("金额", "总价", "计价", "价格", "空车", "空购物车", "pricing", "price", "total"),
     ("pricing", "price", "cost", "billing", "calculator", "金额", "价格")),
    (("库存", "存货", "inventory", "stock"), ("inventory", "stock", "warehouse", "库存")),
    (("统计", "平均分", "均值", "及格率", "average", "statistics", "stats"), ("stats", "statistics", "score", "analysis", "统计")),
    (("排版", "报告", "render", "report", "format"), ("render", "report", "format", "报告")),
    (("账户", "登录", "注册", "account", "login", "auth"), ("account", "auth", "user", "login")),
    (("借阅", "归还", "图书", "library", "loan"), ("library", "loan", "borrow", "book")),
)
_METHOD_ROLES = (
    (("移除", "删除", "归还", "remove", "delete"), "remove", "按标识定位并移除元素"),
    (("加入", "添加", "借阅", "add", "insert"), "add", "追加元素并保留已有记录"),
    (("总价", "计价", "金额", "total", "price"), "total", "遍历明细并累加金额"),
    (("总分", "求和", "之和", "sum"), "sum", "累加输入元素并核对返回值"),
    (("及格率", "pass rate"), "passRate", "按条件计数并处理空输入"),
    (("平均", "均值", "average"), "average", "遍历列表并计算平均值"),
    (("报告", "排版", "report", "render"), "render", "组合结果并格式化输出"),
)


def _scoped_file_and_entry(intent: ConfirmedIntent, title: str, files: list[str]) -> tuple[str | None, str | None]:
    """Use a file and signature only when they occur in the same task clause."""
    subject = re.sub(r"^(?:实现并验证|实现|联调)[：:]\s*", "", title).strip()
    clauses = split_top_level(intent.intent.raw_request, "，,。；;\n")
    for clause in clauses:
        if not subject or _normalized_match_text(subject) not in _normalized_match_text(clause):
            continue
        matches = [file for file in files if file.casefold() in clause.casefold()]
        if len(matches) != 1:
            continue
        signature = re.search(r"(?<![A-Za-z0-9_])(?:[A-Za-z_][A-Za-z0-9_]*\.)?"
                              r"[A-Za-z_][A-Za-z0-9_]*\([^()\n]{0,100}\)", clause)
        return matches[0], signature.group() if signature else None
    return None, None


def _fallback_guide(intent: ConfirmedIntent, phase: str, title: str) -> dict[str, str]:
    """Select a shared project file by responsibility and label inferred entries as suggestions."""
    stack = _confirmed_languages(intent)
    assets = sorted(f for f in intent.intent.current_state.starting_assets
                    if re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.\w+", f))
    code_assets = [f for f in assets if Path(f).suffix.casefold() in {".py", ".java", ".js", ".ts", ".go", ".cs", ".kt"}]
    if len(stack & {"python", "java"}) == 1:
        language = next(iter(stack & {"python", "java"}))
        ext = ".py" if language == "python" else ".java"
        candidates = [f for f in code_assets if f.casefold().endswith(ext)]
    else:
        candidates = code_assets
        language = "python" if candidates and candidates[0].casefold().endswith(".py") else "java" if candidates and candidates[0].casefold().endswith(".java") else ""
        if not language and stack == {"python"}:
            language = "python"
        if not language and stack == {"java"}:
            language = "java"
    subject = title.casefold()
    roles = [aliases for terms, aliases in _FILE_ROLES if any(term in subject for term in terms)]
    if re.search(r"总价|计价|金额|价格|pricing|price|total|空(?:购物车|车).*(?:返回|总价|金额)", subject):
        roles.sort(key=lambda aliases: 0 if "pricing" in aliases else 1)
    scoped_file, scoped_entry = _scoped_file_and_entry(intent, title, candidates)

    def file_score(file: str) -> tuple[int, str]:
        stem = Path(file).stem.casefold()
        score = 100 if file.casefold() in subject else 0
        artifact = intent.intent.target_artifact.strip().casefold()
        if file == scoped_file:
            score += 200
        if phase == "implement" and not roles and file.casefold() == artifact:
            score += 50
        if phase == "verify" and file.casefold() == artifact:
            score += 150
        if phase in {"verify", "setup"} and stem in {"main", "app", "index", "程序入口"}:
            score += 60
        for index, aliases in enumerate(roles):
            if any(alias in stem for alias in aliases):
                score += 20 - index
        return score, file.casefold()

    ranked = sorted(candidates, key=file_score, reverse=True)
    if phase == "implement" and len(ranked) > 1 and file_score(ranked[0])[0] == file_score(ranked[1])[0]:
        raise ValueError(f"任务“{title}”的文件候选无法区分，请确认使用哪个文件：{', '.join(ranked)}")
    path = ranked[0] if ranked else (
        "main.py" if language == "python" else "src/Main.java" if language == "java" else "README.md")
    suffix = Path(path).suffix.casefold()
    language = "python" if suffix == ".py" else "java" if suffix == ".java" else ""
    template = (("python-function" if phase == "implement" else "python-program") if language == "python"
                else ("java-method" if phase == "implement" else "java-program") if language == "java"
                else "project-module")
    method = next(((name, concept) for terms, name, concept in _METHOD_ROLES
                   if any(term in subject for term in terms)), None)
    if re.search(r"空(?:购物车|车).*(?:返回|总价|金额)", subject):
        method = ("total", "空集合上的累加初值与返回值")
    if phase == "verify":
        main_entry = {"java": f"{Path(path).stem}.main(String[] args)", "python": "main()"}.get(language, "项目运行入口")
        explicit_main = re.search(rf"(?<![A-Za-z0-9_]){re.escape(Path(path).stem)}\.main(?:\([^()\n]{{0,100}}\))?",
                                  intent.intent.raw_request, re.I)
        if explicit_main:
            main_entry = explicit_main.group()
        entry, concept = (f"建议：{main_entry}，核对已有入口", "跨模块调用与端到端验证")
    elif phase == "setup":
        entry, concept = ("建议：项目启动与测试配置", "运行环境与项目入口")
    elif method:
        name, concept = method
        entry = f"建议：{Path(path).stem}.{name}(...)，优先沿用已有签名"
    else:
        entry = f"建议：{title[:115]} 对应的入口，先核对已有签名"
        concept = {"integrate": "模块接口与联调", "design": "共享数据与接口约定"}.get(phase, "实现并验证该入口的输入输出约定")
    if scoped_entry and path == scoped_file and phase == "implement":
        entry = scoped_entry
    if not candidates:
        entry = ("建议新建入口：" + entry.removeprefix("建议："))[:160]
    return dict(phase=phase, template=template, file=path, entry=entry[:160], concept=concept)


def deterministic_tree(intent: ConfirmedIntent, duration_minutes: int, difficulty: str) -> ExperimentTree:
    if duration_minutes <= 0:
        raise ValueError("duration_minutes must be positive")
    if duration_minutes < MIN_USEFUL_STAGE_MINUTES:
        raise ValueError("duration_minutes must be at least 15 to retain meaningful practice and verification")
    goal = intent.intent.observable_outcome.strip() or intent.intent.target_artifact.strip()
    artifact = intent.intent.target_artifact.strip() or goal
    criteria = list(dict.fromkeys(
        item.strip() for item in intent.intent.success_criteria if item.strip()
    ))
    if not artifact or not criteria:
        raise ValueError("confirmed intent must include an observable outcome and non-empty success criteria")
    criterion_order, all_dependencies = _criteria_in_dependency_order(criteria)
    outcomes = [_confirmed_outcome(criterion) for criterion in criteria]
    eligible = {index for index, outcome in enumerate(outcomes) if not _needs_model_decomposition(outcome)}
    short_candidates = [index for index in criterion_order if index in eligible and not all_dependencies[index]]
    if not short_candidates:
        raise ValueError("目前没有可安全生成的单项验收成果；请先将复合标准拆成可独立检查的子成果，或恢复规划模型后重试")
    constraints = intent.intent.constraints
    current_state = intent.intent.current_state
    known_skills = "、".join(item.strip() for item in current_state.known_skills if item.strip()) or "未记录"
    starting_assets = "、".join(item.strip() for item in current_state.starting_assets if item.strip()) or "无已确认的现成素材"
    stack_items = [item.strip() for item in constraints.required_stack if item.strip()]
    required_stack = "、".join(stack_items) or "未指定；沿用现有可用技术，不新增技术栈"
    has_required_stack = bool(stack_items)
    excluded_scope = "、".join(item.strip() for item in constraints.excluded_scope if item.strip()) or "无额外排除项"
    criteria_text = "；".join(criteria)
    experience_text = current_state.relevant_experience.strip() or "未记录"
    environment_text = "、".join(item.strip() for item in constraints.environment if item.strip()) or "沿用现有学习环境"
    title = (goal[:52] + "实验") if len(goal) <= 52 else (goal[:52] + "…")

    guidance = {
        "beginner": "提供完整骨架、操作提示和示例",
        "easy": "提供关键骨架与少量提示",
        "normal": "提供与目标相符的必要约定，关键实现由学生完成",
        "hard": "只提供必要上下文和验收标准",
        "challenge": "只提供目标、约束和自动验收入口",
    }[difficulty]
    personalized_guidance = (
        f"{guidance}；复用学生已具备能力：{known_skills}（经验：{experience_text}）；"
        f"先检查并复用现有素材：{starting_assets}。"
    )

    root_tasks = [
        task("核对共享项目接口", f"沿用已有素材：{starting_assets}。按确认技术栈：{required_stack}，环境：{environment_text}，核对输入输出。排除范围：{excluded_scope}"),
        task("集成各分支成果", f"在同一项目目录完成交付物“{artifact}”，保留其他节点写入的代码。"),
        task("执行整体验收", f"从项目入口逐项复测：{criteria_text}。记录实际结果与预期的差异。", "test"),
    ]
    root_title = goal[:150] if len(goal) >= 2 else title
    root_description = f"汇合已完成的功能并验证“{artifact}”，参考周期为 {duration_minutes} 分钟。"

    environment_items = [item.strip() for item in constraints.environment if item.strip()]
    environment_ready = has_required_stack and all(
        _environment_confirms_stack(stack, environment_items) for stack in stack_items
    )
    setup_needed = has_required_stack and not environment_ready
    # Explicit single-function exercises may have several example cases but one deliverable.
    signature = re.search(r"(?<![A-Za-z0-9_])[A-Za-z_][A-Za-z0-9_]*\([^()\n]{0,100}\)",
                          goal + " " + artifact + " " + intent.intent.raw_request)
    is_function = re.search(r"函数|方法|\b(?:function|method)\b", goal + artifact + intent.intent.raw_request, re.I)
    if signature and is_function and (
        len(criteria) == 1 or all(_is_input_output_example(c) or
                                  re.search(r"返回|输出|\breturns?\b", c, re.I) for c in criteria)
    ) and all(not outcome.children and not _needs_model_decomposition(outcome) for outcome in outcomes):
        entry = signature.group()
        guide = _fallback_guide(intent, "implement", entry)
        guide.update(entry=entry, concept="函数契约与边界测试")
        tasks = [
            PlanTask(title=f"实现 {entry}", description=f"在共享项目中仅补充指定入口，保留其他实现。{personalized_guidance}",
                     validation_config={"guide": guide}),
            task("验证函数返回值", f"逐例测试并保存结果：{criteria_text}", "test"),
        ]
        node = PlanNode(key="goal", depth=0, stage="函数练习", title=f"实现 {entry}",
                        description=root_title, tasks=tasks, unlock_rule="open",
                        estimated_minutes=min(duration_minutes, MAX_NODE_MINUTES),
                        acceptance_criteria=[AcceptanceCriterion(criterion=c[:500], verification_method="test_artifact",
                                             expected_evidence=f"{entry} 对照测试记录：{c[:800]}") for c in criteria])
        return ExperimentTree(schema_version="0.2", title=title, purpose=[goal], nodes=[node])

    node_specs = [("goal", None, 0, "集成验收", root_title, root_description, root_tasks)]
    if setup_needed:
        setup_tasks = [
            task("检查项目起点", f"确认工作区内是否有可复用项目；已确认基础为：{known_skills}；现成素材记录为：{starting_assets}"),
            task("准备已确认运行条件", f"仅准备明确要求的技术栈：{required_stack}；不得引入未确认框架或服务", "command"),
            task("运行最小环境检查", f"执行对应的启动或测试命令，保存结果，确认环境能支持“{artifact}”", "test"),
        ]
        node_specs.append(("setup", "goal", 1, "准备工作环境", "准备并验证最小环境", f"复用已有项目与能力，仅补齐目标“{goal}”明确需要的运行条件。", setup_tasks))
    shared_contract = (
        len(current_state.starting_assets) >= 2
        and re.search(r"(?:先|确认|约定|定义).{0,15}(?:共用|共享).{0,15}(?:数据|接口|类型|约定)", intent.intent.raw_request)
    )
    if shared_contract:
        contract_tasks = [
            task("核对已有数据接口", f"在共享项目中检查已有文件和方法，按原签名约定共同数据与单位。确认要求：{intent.intent.raw_request}"),
            task("验证共用接口样例", "构造最小样例，检查各分支能够读取同一数据并保留原有实现。", "test"),
        ]
        node_specs.append(("contract", "goal", 1, "共用约定", "确认共用商品数据接口" if "商品" in intent.intent.raw_request
                           else "确认共用数据接口", "为独立分支提供一致的输入输出约定。", contract_tasks))
    criterion_capacity = MAX_FALLBACK_NODE_COUNT - len(node_specs)
    representable_indices = {i for i in eligible if outcomes[i].height < 8}
    selected_indices: set[int] = set()
    for candidate_index in range(len(criteria)):
        if candidate_index not in representable_indices:
            continue
        closure = _criterion_dependency_closure(candidate_index, all_dependencies)
        if not closure <= representable_indices:
            continue
        additional = closure - selected_indices
        if sum(outcomes[index].node_count for index in selected_indices | additional) <= max(0, criterion_capacity):
            selected_indices.update(additional)
    if not selected_indices:
        raise ValueError("确认的成果因节点数量、深度或依赖结构限制无法安全表达；请减少目标数量或简化依赖关系")

    outcome_by_key: dict[str, str] = {}

    def append_outcome(outcome: _ConfirmedOutcome, key: str, parent: str, depth: int, context: str) -> None:
        criterion = outcome.text
        outcome_by_key[key] = criterion
        criterion_title = criterion if len(criterion) <= 125 else criterion[:124] + "…"
        if outcome.children:
            child_text = "；".join(child.text for child in outcome.children)
            tasks = [
                task("核对分支接口", f"在共享项目中检查子成果的输入输出约定：{child_text}"),
                task("联调并验证成果", f"组合各分支并验证“{criterion}”，记录联合测试结果和失败样例", "test"),
            ]
            node_specs.append((key, parent, depth, "模块联调", f"联调：{criterion_title}",
                               f"汇合各分支并验证：{criterion}。所属标准：{context}。", tasks))
            for position, child in enumerate(outcome.children, start=1):
                append_outcome(child, f"{key}-{position}", key, depth + 1, context)
        else:
            action = ("在现有入口中定位相关逻辑，按该标准补齐实现；准备满足条件和边界输入，"
                      "记录实际输出并与标准对照")
            tasks = [
                task("明确验收证据", f"为标准“{criterion}”选择与交付物“{artifact}”匹配的证据，如文件内容、运行结果、测试结果或人工检查"),
                task(f"实现：{criterion[:175]}", f"先检查已确认素材“{starting_assets}”和能力“{known_skills}”是否已满足标准“{criterion}”。{action}；保留已有实现，核对排除范围：{excluded_scope}"),
                task("检查并记录结果", f"针对标准“{criterion}”运行适用的测试、示例或人工检查；保存结果，失败时修正后重验", "test"),
            ]
            node_specs.append((key, parent, depth, "成果实现与验证", f"实现并验证：{criterion_title}",
                               f"独立完成并自验已确认成果：“{criterion}”；所属标准：{context}。", tasks))

    required = {}
    for i in criterion_order:
        if i not in selected_indices:
            continue
        key = f"criterion-{i+1}"
        required[key] = [f"criterion-{j+1}" for j in all_dependencies[i]]
        append_outcome(outcomes[i], key, "goal", 1, criteria[i])

    covered_indices = selected_indices
    omitted_criteria = [criteria[index] for index in range(len(criteria)) if index not in covered_indices]
    omitted_count = len(omitted_criteria)
    purpose = [goal]
    if omitted_count > 0:
        purpose.append(f"因节点数量、树深度、依赖限制或需要进一步澄清而未覆盖 {omitted_count} 项：{'；'.join(omitted_criteria)}")
    else:
        purpose.append("每条确认的验收标准均有对应成果节点与验证步骤")

    minute_allocations = _allocate_node_minutes(duration_minutes, len(node_specs))
    task_guidance = {
        "beginner": "先按任务顺序完成，每步对照清单并保存示例或运行证据。",
        "easy": "优先复用已有骨架；每个任务完成后进行一次对应自检。",
        "normal": "自行完成实现，并为当前验收标准保留可复核证据。",
        "hard": "自主选择实现方案，严格按对应验收标准验证。",
        "challenge": "独立选择并论证实现路径，以自动化结果或明确观察证据证明完成。",
    }[difficulty]
    children = {spec[0]: [] for spec in node_specs}
    for key, parent, *_ in node_specs:
        if parent:
            children[parent].append(key)
    nodes = []
    for index, (key, parent, depth, stage, node_title, description, tasks) in enumerate(node_specs):
        guided_tasks = [
            PlanTask(
                title=item.title,
                description=f"{item.description}；{task_guidance}",
                validation_type=item.validation_type,
                validation_config=item.validation_config,
            )
            for item in tasks
        ]
        phase = "setup" if key == "setup" else "design" if key == "contract" else "verify" if key == "goal" else (
            "integrate" if children[key] else "implement")
        dependencies = children[key] + required.get(key, [])
        if shared_contract and key.startswith("criterion-") and not children[key] and "contract" not in dependencies:
            dependencies.append("contract")
        if key == "contract" and setup_needed:
            dependencies.append("setup")
        if not dependencies and setup_needed and key != "setup":
            dependencies = ["setup"]
        guided_tasks[0].validation_config["guide"] = _fallback_guide(
            intent, phase, node_title)
        acceptance = _criteria_for_tasks(guided_tasks)
        if key in outcome_by_key and not children[key]:
            criterion = outcome_by_key[key]
            guide = guided_tasks[0].validation_config["guide"]
            guided_tasks[1].description = (
                f"在 {guide['file']} 中核对 {guide['entry']}，按“{guide['concept']}”补齐“{criterion}”的实现。"
                f"保留已有代码，核对输入与返回结果。{task_guidance}"
            )
            guided_tasks[2].description = (
                f"针对“{criterion}”调用 {guide['entry']}，保存输入、预期输出和实际输出的对照测试记录。"
                f"失败时修正后重验。{task_guidance}"
            )
            acceptance = [AcceptanceCriterion(
                criterion=f"验证：{criterion}"[:500], verification_method="test_artifact",
                expected_evidence=f"{guide['entry']} 对“{criterion}”的输入、预期输出和实际输出测试记录。"[:1000],
            )]
        if children[key] and key in outcome_by_key:
            criterion = outcome_by_key[key]
            acceptance.append(AcceptanceCriterion(criterion=criterion[:500], verification_method="test_artifact",
                                expected_evidence=f"保存联调测试的实际输出和预期结果：{criterion}"[:1000]))
        nodes.append(PlanNode(
            key=key,
            parent_key=parent,
            prerequisite_keys=dependencies,
            unlock_rule="open",
            completion_rule="all_tasks_completed",
            depth=depth,
            stage=stage,
            title=node_title,
            description=f"{description}；{personalized_guidance}",
            estimated_minutes=minute_allocations[index],
            tasks=guided_tasks,
            acceptance_criteria=acceptance,
        ))
    return ExperimentTree(schema_version="0.2", title=title, purpose=purpose, nodes=nodes)


def _safe_fallback_tree(intent: ConfirmedIntent, duration_minutes: int, difficulty: str) -> ExperimentTree:
    try:
        tree = deterministic_tree(intent, duration_minutes, difficulty)
        return _validate_model_tree(tree.model_dump(), duration_minutes, intent, require_project=True)
    except ValueError as error:
        raise ToolError(str(error)) from error


def _normalized_match_text(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


def _node_plan_text(node: PlanNode) -> str:
    return " ".join([
        node.title,
        node.description,
        *(item.title for item in node.tasks),
        *(item.description for item in node.tasks),
    ])


def _omission_clauses(tree: ExperimentTree) -> list[str]:
    clauses = []
    for item in tree.purpose:
        active = False
        for clause in re.split(r"[；;。\n]", item):
            lowered = clause.casefold()
            if re.search(r"已覆盖|已落实|已完成|本次覆盖|included:", lowered):
                active = False
            if re.search(r"未覆盖|未完整覆盖|未完成|未纳入|暂不包含|留待|不在本次范围|not covered|omitted|deferred|out of scope", lowered):
                active = True
            if active:
                clauses.append(clause)
    return clauses


def _declares_criterion_omitted(tree: ExperimentTree, criterion: str) -> bool:
    normalized = _normalized_match_text(criterion)
    return any(normalized in _normalized_match_text(clause) for clause in _omission_clauses(tree))


def _has_criterion_omission_reason(tree: ExperimentTree, criterion: str) -> bool:
    normalized = _normalized_match_text(criterion)
    return any(
        normalized in _normalized_match_text(item)
        and re.search(r"原因|由于|因为|受限|缺少|无法|不足|需(?:要)?(?:确认|澄清)|reason|because|due to", item, re.I)
        for item in tree.purpose
    )


def _outcome_terms(value: str) -> set[str]:
    """Find concrete outcome terms without treating generic workflow verbs as evidence."""
    value = re.sub(r"^(?:实现|生成|计算|验证|检查|返回|输出|创建|编写|完成|显示|保存|移除|加入|删除|支持)+", "", value.strip())
    value = re.sub(r"(?:之和|的结果|结果)$", "", value)
    terms = set(re.findall(r"[a-zA-Z_][a-zA-Z_0-9]*|\d+", value.casefold()))
    for group in re.findall(r"[\u4e00-\u9fff]+", value):
        if len(group) >= 2:
            terms.add(group)
            terms.add(group[-2:])
            if len(group) >= 3:
                terms.add(group[-3:])
    return terms


def _mentions_outcome(text: str, criterion: str) -> bool:
    normalized = _normalized_match_text(criterion)
    if normalized in _normalized_match_text(text):
        return True
    if _is_input_output_example(criterion):
        numbers = re.findall(r"\d+(?:\.\d+)?", criterion)
        if numbers and not all(re.search(rf"(?<!\d){re.escape(n)}(?!\d)", text) for n in numbers):
            return False
        for polarity in (("不及格", "False"), ("及格", "True")):
            if any(word.casefold() in criterion.casefold() for word in polarity):
                return any(word.casefold() in text.casefold() for word in polarity)
        if "空列表" in criterion and "空列表" not in text:
            return False
    return any(term in _normalized_match_text(text) for term in _outcome_terms(criterion))


def _has_outcome_work(node: PlanNode, criterion: str, *, root: bool, strict: bool) -> bool:
    """Require an actionable task and observable evidence for the same outcome."""
    actions = ("实现", "补全", "补齐", "完成", "创建", "构建", "编写", "生成", "联调",
               "验证", "检查", "执行", "运行", "测试", "核对", "产出", "演示", "接入",
               "删除", "移除", "加入", "计算", "调用", "接收", "返回")
    planning = ("规划", "列出", "整理", "准备", "确认范围", "明确验收", "核对接口")
    work = [
        task for task in node.tasks
        if any(action in task.title for action in actions)
        and not any(marker in task.title for marker in planning)
    ]
    if not work:
        return False
    if not strict:
        return True
    work = [task for task in work if not any(
        marker in task.title for marker in ("整体验收", "全部标准", "所有标准", "验收清单", "验收证据"))]
    specific_work = any(
        _mentions_outcome(task.description, criterion)
        and _mentions_outcome(task.title + " " + task.description, criterion)
        for task in work
    )
    guide = node.tasks[0].validation_config.get("guide", {})
    entry = str(guide.get("entry", "")) if isinstance(guide, dict) else ""
    symbol = re.search(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)\s*\(", entry)
    linked_symbol = symbol.group(1).casefold() if symbol else ""
    example_work = (
        _is_input_output_example(criterion)
        and isinstance(guide, dict) and guide.get("phase") == "implement"
        and any(task.validation_type == "test" and (
                    _mentions_outcome(task.description, criterion)
                    or (linked_symbol and linked_symbol in task.description.casefold()
                        and all(re.search(rf"(?<!\d){re.escape(n)}(?!\d)", task.description)
                                for n in re.findall(r"\d+", criterion))
                        and bool(re.findall(r"\d+", criterion))))
                for task in node.tasks)
    )
    if linked_symbol and not any(linked_symbol in (t.title + " " + t.description).casefold() for t in work):
        linked_symbol = ""
    observable = r"测试|样例|示例|记录|输出|结果|断言|截图|运行|演示|文件|检查|验证|读取|返回|长度|仅有|首次|第一次|依次|test|output|assert|result|record"

    def concrete_example_link(evidence: str) -> bool:
        # A concrete shared sample connects paraphrased acceptance to the task.
        pattern = r"(?<![A-Za-z0-9_])(?:[A-Z]|\d+)(?![A-Za-z0-9_])"
        samples = set(re.findall(pattern, evidence))
        return any(
            any(action in (task.title + task.description) for action in re.findall(
                r"加入|移除|删除|计算|生成|返回|显示|保存", criterion))
            and bool(samples & set(re.findall(pattern, task.description)))
            for task in work
        )

    return any(
        _mentions_outcome(item.criterion, criterion)
        and re.search(observable, item.expected_evidence, re.I)
        and ((specific_work or example_work) and (
            _mentions_outcome(item.expected_evidence, criterion)
            or bool(linked_symbol and linked_symbol in item.expected_evidence.casefold())
        ) or concrete_example_link(item.expected_evidence))
        for item in node.acceptance_criteria
    )


def _validate_criterion_coverage(tree: ExperimentTree, intent: ConfirmedIntent) -> None:
    children_by_parent: dict[str, list[PlanNode]] = {}
    for node in tree.nodes:
        if node.parent_key is not None:
            children_by_parent.setdefault(node.parent_key, []).append(node)

    def has_recursive_outcome_coverage(
        outcome: _ConfirmedOutcome,
        parent_candidates: list[PlanNode],
    ) -> bool:
        if not outcome.children and not _needs_model_decomposition(outcome):
            return True

        for parent in parent_candidates:
            direct_children = children_by_parent.get(parent.key, [])
            if not direct_children:
                continue

            descendants: list[PlanNode] = []
            pending = list(direct_children)
            while pending:
                descendant = pending.pop()
                descendants.append(descendant)
                pending.extend(children_by_parent.get(descendant.key, []))

            if not outcome.children:
                if sum(_has_outcome_work(n, n.title, root=False, strict=False) for n in descendants) >= 2:
                    return True
                continue

            candidates_by_child = []
            for child in outcome.children:
                normalized_child = _normalized_match_text(child.text)
                candidates = [
                    node for node in descendants
                    if normalized_child in _normalized_match_text(_node_plan_text(node))
                    and _has_outcome_work(node, child.text, root=False, strict=False)
                    and (
                        (not child.children and not _needs_model_decomposition(child))
                        or bool(children_by_parent.get(node.key))
                    )
                    and has_recursive_outcome_coverage(child, [node])
                ]
                if not candidates:
                    break
                candidates_by_child.append(candidates)
            else:
                matched_children: dict[str, int] = {}

                def assign_child(index: int, visited: set[str]) -> bool:
                    for candidate in candidates_by_child[index]:
                        if candidate.key in visited:
                            continue
                        visited.add(candidate.key)
                        previous = matched_children.get(candidate.key)
                        if previous is None or assign_child(previous, visited):
                            matched_children[candidate.key] = index
                            return True
                    return False

                if all(assign_child(index, set()) for index in range(len(candidates_by_child))):
                    return True
        return False

    covered = []
    omitted = []
    for criterion in dict.fromkeys(item.strip() for item in intent.intent.success_criteria if item.strip()):
        if _declares_criterion_omitted(tree, criterion):
            omitted.append(criterion)
            continue

        normalized_criterion = _normalized_match_text(criterion)
        matching_nodes = [
            node for node in tree.nodes
            if normalized_criterion in _normalized_match_text(_node_plan_text(node))
        ]
        if not matching_nodes:
            candidates = [n.key for n in tree.nodes if any(
                _mentions_outcome(a.criterion, criterion) for a in n.acceptance_criteria)]
            raise ValueError(f"generated plan silently omits confirmed success criterion: {criterion[:120]}; "
                             f"candidate nodes: {', '.join(candidates) or 'none'}; "
                             "repair the executable task and its expected evidence")

        outcome = _confirmed_outcome(criterion)
        needs_decomposition = bool(outcome.children) or _needs_model_decomposition(outcome)
        if needs_decomposition:
            decomposed = [node for node in matching_nodes if children_by_parent.get(node.key)
                          and (tree.schema_version == "0.1" or
                               _has_outcome_work(node, criterion, root=node.depth == 0, strict=True))]
            if not decomposed:
                raise ValueError(f"composite success criterion remains an unsplit leaf: {criterion[:120]}")
            if not has_recursive_outcome_coverage(outcome, decomposed):
                raise ValueError(f"composite success criterion lacks independently traceable child outcomes: {criterion[:120]}")
            covered.append(criterion)
            continue

        if not any(_has_outcome_work(node, criterion, root=node.depth == 0, strict=tree.schema_version == "0.2")
                   for node in matching_nodes):
            keys = ", ".join(n.key for n in matching_nodes)
            raise ValueError(f"confirmed criterion appears only in planning text or has mismatched task/evidence: "
                             f"{criterion[:120]}; candidate nodes: {keys}; "
                             "repair the executable task, acceptance criterion and expected evidence")
        covered.append(criterion)
    if not covered:
        raise ValueError("zero coverage: no confirmed success criterion has executable work; clarify the requested outcomes")
    for criterion in omitted:
        if not _has_criterion_omission_reason(tree, criterion):
            raise ValueError(f"未覆盖的标准须在 purpose 中注明原文和原因: {criterion[:120]}")


def _validate_model_tree(result: Any, duration_minutes: int, intent: ConfirmedIntent, *,
                         require_project: bool = False) -> ExperimentTree:
    if require_project and (not isinstance(result, dict) or result.get("schema_version") != "0.2"):
        raise ValueError("new plans require schema_version 0.2 and open navigation")
    tree = _ensure_node_acceptance_criteria(ExperimentTree.model_validate(result))
    if tree.schema_version == "0.2":
        _validate_guide_languages(tree, intent)
    _validate_criterion_coverage(tree, intent)
    return tree


def _confirmed_languages(intent: ConfirmedIntent) -> set[str]:
    constraints = intent.intent.constraints
    languages = {"python", "java", "javascript", "typescript", "kotlin", "go", "c#", "c++"}
    required = {s.casefold() for item in constraints.required_stack for s in stack_mentions(item)} & languages
    excluded = {s.casefold() for item in constraints.excluded_scope for s in stack_mentions(item)} & languages
    if required & excluded:
        raise ValueError(f"conflicting confirmed languages: {', '.join(sorted(required & excluded))}; clarify first")
    return required - excluded


def _validate_guide_languages(tree: ExperimentTree, intent: ConfirmedIntent) -> None:
    languages = _confirmed_languages(intent)
    if not languages:
        return
    extensions = {".py": "python", ".java": "java", ".js": "javascript", ".ts": "typescript",
                  ".kt": "kotlin", ".go": "go", ".cs": "c#"}
    for node in tree.nodes:
        guide = NodeGuide.model_validate(node.tasks[0].validation_config["guide"])
        template_language = next((lang for lang in ("python", "java") if guide.template.startswith(lang + "-")), None)
        file_language = extensions.get(Path(guide.file).suffix.casefold())
        for field, language in (("template", template_language), ("file", file_language)):
            if language and language not in languages:
                raise ValueError(f"node {node.key}: {field} uses {language}; expected confirmed stack: {', '.join(sorted(languages))}")


@mcp.tool()
async def generate_experiment_tree(
    confirmed_intent: dict[str, Any],
    duration_minutes: int,
    difficulty: str,
) -> ExperimentTree:
    """Generate a dependency-aware experiment flow from a confirmed intent only."""
    intent = ConfirmedIntent.model_validate(confirmed_intent)
    if duration_minutes <= 0:
        raise ValueError("duration_minutes must be positive")
    if duration_minutes < MIN_USEFUL_STAGE_MINUTES:
        raise ValueError("duration_minutes must be at least 15 to retain meaningful practice and verification")
    if difficulty not in {"beginner", "easy", "normal", "hard", "challenge"}:
        raise ValueError("unsupported difficulty")
    if os.getenv("HARNESS_PROVIDER", "deterministic") == "deterministic":
        return _safe_fallback_tree(intent, duration_minutes, difficulty)
    request_payload = {
        "confirmed_intent": intent.model_dump(mode="json"),
        "duration_minutes": duration_minutes,
        "difficulty": difficulty,
    }
    schema = ExperimentTree.model_json_schema()
    schema["properties"]["schema_version"] = {"const": "0.2"}
    schema["required"].append("schema_version")
    schema["$defs"]["PlanNode"]["required"].extend(["unlock_rule", "prerequisite_keys"])
    schema["$defs"]["PlanTask"]["properties"]["validation_config"]["properties"] = {
        "guide": NodeGuide.model_json_schema()
    }
    schema["$defs"]["PlanNode"]["properties"]["unlock_rule"] = {"const": "open"}
    try:
        system_prompt = planner_system_prompt()
    except RuntimeError as error:
        logger.warning(
            "planner skill unavailable; using safe fallback (failure=%s)",
            type(error).__name__,
        )
        return _safe_fallback_tree(intent, duration_minutes, difficulty)
    try:
        result = await generate_json(system_prompt, request_payload, "PLANNER_MODEL", schema)
    except (ProviderError, httpx.HTTPError, json.JSONDecodeError) as error:
        if not (
            isinstance(error, ProviderError) and str(error) == "model returned invalid JSON"
            or isinstance(error, json.JSONDecodeError)
        ):
            logger.warning(
                "planner model request failed; using safe fallback (failure=%s)",
                type(error).__name__,
            )
            return _safe_fallback_tree(intent, duration_minutes, difficulty)
        result = {"_model_output_invalid": True}
    try:
        tree = _validate_model_tree(result, duration_minutes, intent, require_project=True)
    except (ValidationError, ValueError) as error:
        validation_errors = (
            error.errors(include_url=False, include_context=False, include_input=False)
            if isinstance(error, ValidationError)
            else [{"type": "business_validation", "msg": str(error)}]
        )
        repair_payload = {
            "request": request_payload,
            "invalid_output": result,
            "validation_errors": validation_errors,
            "instruction": "修复合同、验收标准覆盖与递归细分；每条成功标准须原文出现在可执行成果节点，预算不足时在purpose原文标注未覆盖。不改变 ConfirmedIntent。",
        }
        try:
            repaired = await generate_json(
                system_prompt + "\n当前请求是格式修复，必须返回完整合法实验树。",
                repair_payload,
                "PLANNER_MODEL",
                schema,
            )
        except (ProviderError, httpx.HTTPError, json.JSONDecodeError) as second_error:
            logger.warning(
                "planner model repair failed; using safe fallback (failure=%s)",
                type(second_error).__name__,
            )
            return _safe_fallback_tree(intent, duration_minutes, difficulty)
        try:
            tree = _validate_model_tree(repaired, duration_minutes, intent, require_project=True)
        except (ValidationError, ValueError) as second_error:
            logger.warning(
                "planner model output failed contract or budget validation twice; using safe fallback "
                "(failure=%s)",
                type(second_error).__name__,
            )
            tree = _safe_fallback_tree(intent, duration_minutes, difficulty)
    return tree


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    if os.getenv("HARNESS_PROVIDER", "deterministic") == "openai-compatible" and (
        not os.getenv("AI_API_KEY") or not os.getenv("PLANNER_MODEL")
    ):
        return JSONResponse({"status": "not_ready", "harness": "planner"}, status_code=503)
    return JSONResponse({"status": "ok", "harness": "planner"})


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host=os.getenv("HARNESS_HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8102")),
        stateless_http=True,
        json_response=True,
    )
