"""Small, shared scanners for explicit requirement clauses."""
from __future__ import annotations

import re

STACKS = ("Python", "JavaScript", "TypeScript", "Java", "Kotlin", "C#", "C++", "Go", "Vue", "React", "Spring Boot")
PAIRS = {"(": ")", "（": "）", "[": "]", "【": "】", "{": "}", "《": "》", "「": "」"}
QUOTES = {'"': '"', "'": "'", "“": "”", "‘": "’", chr(96): chr(96)}


def split_top_level(text: str, separators: str) -> list[str]:
    """Split only outside balanced groups and quoted text."""
    parts, stack = [], []
    quote = None
    start = 0
    escaped = False
    for index, char in enumerate(text):
        if quote:
            if char == quote and not escaped:
                quote = None
            escaped = char == "\\" and not escaped
        elif char in QUOTES and not (
            char == "'" and index and text[index - 1].isalnum()
        ):
            quote, escaped = QUOTES[char], False
        elif char in PAIRS:
            stack.append(PAIRS[char])
        elif stack and char == stack[-1]:
            stack.pop()
        elif not stack and char in separators:
            parts.append(text[start:index].strip())
            start = index + 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def stack_mentions(text: str) -> list[str]:
    return [name for name in STACKS if re.search(
        rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, re.I)]


NEGATIVE = r"不引入|不使用|不采用|不需要|不要求|不做|不用|不要|无需|排除|禁止"
REFERENCE = r"参考|示例|例子|例如|举例|仅供|仅作|保留旧|旧文件"
REPLACE = r"改用|改成|换成|改为|改以"


def language_scope(text: str) -> tuple[list[str], list[str], list[str]]:
    """Return required, excluded and contradictory language names."""
    required, excluded = [], []
    for clause in split_top_level(text, "，,。；;\n"):
        pieces = re.split(rf"({REPLACE})", clause)
        for index, piece in enumerate(pieces):
            if re.fullmatch(REPLACE, piece or ""):
                continue
            mentions = stack_mentions(piece)
            if not mentions:
                continue
            if re.search(NEGATIVE, piece):
                excluded.extend(mentions)
                continue
            if re.search(REFERENCE, piece) and not re.search(r"(?:使用|采用|用|允许|实现|重写)", piece):
                continue
            if index and re.fullmatch(REPLACE, pieces[index - 1] or ""):
                required = [name for name in required if name not in STACKS[:8]]
            required.extend(mentions)
    return (list(dict.fromkeys(required)), list(dict.fromkeys(excluded)),
            list(dict.fromkeys(name for name in required if name in excluded)))
