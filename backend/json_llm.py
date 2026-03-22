"""Parse JSON from LLM outputs: markdown fences, common typos, then json_repair fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def strip_llm_json_fences(text: str) -> str:
    """Return inner JSON from ```json ... ``` if present; else stripped text."""
    t = (text or "").strip()
    m = _FENCE_RE.search(t)
    if m:
        return m.group(1).strip()
    return t


def _replace_invalid_parens_outside_strings(s: str) -> str:
    """Replace `)` with `]` outside JSON strings — `)` is never valid there.

    LLMs sometimes close arrays with `)` instead of `]`, e.g.
    `"values": ["a", "b", "c")` which breaks json.loads.
    """
    out: list[str] = []
    in_string = False
    escape = False
    for ch in s:
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
        elif ch == ")":
            out.append("]")
        else:
            out.append(ch)
    return "".join(out)


def parse_llm_json(text: str, *, context: str = "") -> Any:
    """Parse JSON from an LLM string: strip fences, strict parse, typo fix, json_repair."""
    raw = strip_llm_json_fences(text)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e1:
        fixed = _replace_invalid_parens_outside_strings(raw)
        try:
            return json.loads(fixed)
        except json.JSONDecodeError:
            pass
        try:
            import json_repair  # type: ignore[import-untyped]

            repaired = json_repair.loads(fixed)
            if context:
                logger.info("parse_llm_json: used json_repair | context=%s | err=%s", context, e1)
            return repaired
        except Exception as repair_exc:
            logger.warning(
                "parse_llm_json failed | context=%s | json_err=%s | repair_err=%r",
                context,
                e1,
                repair_exc,
            )
            raise e1 from repair_exc
