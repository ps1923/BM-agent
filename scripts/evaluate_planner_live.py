"""Run real planner quality checks. Requires explicit OpenAI-compatible configuration."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextlib import ExitStack
import json
import os
import hashlib
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harnesses.common.contracts import ConfirmedIntent
from harnesses.common.provider import provider_metadata
from harnesses.planner import service


def scenario(raw, artifact, stack, assets, criteria, minutes):
    return {
        "confirmed_intent": {
            "schema_version": "0.1", "intent_hash": "a" * 64, "confirmed_at": "2026-12-15T00:00:00Z",
            "intent": {
                "raw_request": raw, "observable_outcome": raw, "target_artifact": artifact,
                "current_state": {"known_skills": [], "relevant_experience": "", "starting_assets": assets},
                "constraints": {"time_budget_minutes": None, "deadline": None, "required_stack": stack,
                                "environment": [f"{s} 已就绪" for s in stack], "excluded_scope": []},
                "preferences": {"difficulty": None, "guidance_level": None, "language": "zh-CN"},
                "success_criteria": criteria,
            },
        },
        "duration_minutes": minutes, "difficulty": "normal",
    }


SCENARIOS = {
    "boundary": scenario("在已有 scores.py 写 Python 函数 passed(score)，60 分及以上算及格。",
                         "scores.py", ["Python"], ["scores.py"], ["59 分不及格", "60 分及格"], 20),
    "score-analysis": scenario("在已有 scores.py 中实现成绩分析，计算平均分和及格率，分别处理空列表，"
                               "将统计和排版结果汇合生成报告。各分支独立验证。",
                               "scores.py", ["Python"], ["scores.py"],
                               ["计算平均分", "计算及格率", "空列表返回 0", "生成报告"], 140),
    "cart": scenario("在已有 Java 控制台购物车项目先约定共用的商品数据，再分别实现购物车操作和金额计算，"
                     "最后从 Main 入口联调。用整数分表示金额，保留现有方法。",
                     "src/Main.java", ["Java"], ["src/Main.java", "src/Cart.java", "src/Pricing.java"],
                     ["加入商品", "移除商品", "计算总价", "空购物车返回 0"], 240),
}


def save(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


async def run(output: Path, repeats: int):
    output.mkdir(parents=True, exist_ok=False)
    summary = {}
    original_generate = service.generate_json
    original_fallback = service._safe_fallback_tree
    original_validate = service._validate_model_tree
    prompt_version = hashlib.sha256(service.planner_system_prompt().encode("utf-8")).hexdigest()
    for name, request in SCENARIOS.items():
        counts = Counter()
        for index in range(1, repeats + 1):
            calls = 0
            fallback = False
            attempts = []
            validation_errors = []

            async def counted_generate(*args, **kwargs):
                nonlocal calls
                calls += 1
                attempt = {"number": calls}
                attempts.append(attempt)
                try:
                    result = await original_generate(*args, **kwargs)
                    attempt["status"] = "received"
                    attempt["response"] = result
                    return result
                except Exception as error:
                    attempt.update(status="error", reason=f"{type(error).__name__}: {error}"[:500])
                    raise
                finally:
                    attempt["provider"] = dict(provider_metadata.get())

            def counted_validate(*args, **kwargs):
                try:
                    return original_validate(*args, **kwargs)
                except ValueError as error:
                    validation_errors.append(str(error)[:1000])
                    raise

            def counted_fallback(*args, **kwargs):
                nonlocal fallback
                fallback = True
                return original_fallback(*args, **kwargs)

            evidence = {"request": request}
            try:
                with patch.object(service, "generate_json", counted_generate), \
                        patch.object(service, "_validate_model_tree", counted_validate), \
                        patch.object(service, "_safe_fallback_tree", counted_fallback):
                    tree = await service.generate_experiment_tree(**request)
                service._validate_model_tree(tree.model_dump(), request["duration_minutes"],
                                             ConfirmedIntent.model_validate(request["confirmed_intent"]),
                                             require_project=True)
                status = "fallback" if fallback else "first_pass" if calls == 1 else "repaired"
                evidence["tree"] = tree.model_dump()
            except Exception as error:
                status = "failed"
                evidence["error"] = str(error)[:500]
            counts[status] += 1
            fallback_reason = None
            if fallback:
                fallback_reason = (validation_errors[-1] if validation_errors else
                                   next((a["reason"] for a in reversed(attempts) if "reason" in a),
                                        "planner skill or provider unavailable"))
            evidence.update(status=status, model_calls=calls, attempts=attempts,
                            validation_errors=validation_errors, fallback_reason=fallback_reason,
                            requested_model=os.getenv("PLANNER_MODEL"),
                            configured_model_version=os.getenv("PLANNER_MODEL_VERSION"),
                            prompt_sha256=prompt_version)
            save(output / f"{name}-{index}.json", evidence)
        summary[name] = {key: counts[key] for key in ("first_pass", "repaired", "fallback", "failed")}
    save(output / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path, help="New evidence directory")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if (os.getenv("HARNESS_PROVIDER") != "openai-compatible" or not os.getenv("AI_API_KEY")
            or not os.getenv("PLANNER_MODEL")):
        parser.error("Set HARNESS_PROVIDER=openai-compatible, AI_API_KEY and PLANNER_MODEL first")
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    asyncio.run(run(args.output, args.repeats))


if __name__ == "__main__":
    main()
