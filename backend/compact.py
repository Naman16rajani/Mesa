"""Compact agent outputs for downstream consumption.

Each agent's full output is preserved in the LangGraph state for API/UI,
but ChromaDB stores a compact version that downstream agents consume.
This prevents prompt size from growing unboundedly through the pipeline.

Two-phase strategy:
1. Deterministic stripping — remove known bloat fields (site_content, AEO reasoning)
2. LLM compression — condense the stripped data into a maximally concise brief

If LLM compression fails, the deterministically-stripped JSON is used as fallback.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

COMPACT_SYSTEM_PROMPT = (
    "You are a lossless data compressor. Rewrite the following agent output as a "
    "maximally concise prose brief. Keep ALL: company names, competitor names, "
    "numbers, scores, URLs, segment names, pain points, and actionable insights. "
    "Remove: redundancy, verbose descriptions, filler adjectives, repeated data. "
    "Output compact prose, NOT JSON. Be ruthlessly concise — every word must earn its place."
)


def _strip_research(data: dict) -> dict:
    """Strip known large fields from research output."""
    out = {k: v for k, v in data.items() if k != "site_content"}

    if "aeo_details" in out:
        out["aeo_details"] = [
            {k: v for k, v in d.items() if k != "reasoning"}
            for d in out["aeo_details"]
        ]

    if "press_coverage" in out:
        out["press_coverage"] = [
            {**p, "snippet": (p.get("snippet") or "")[:100]}
            for p in out["press_coverage"]
        ]

    return out


def _strip_profile(data: dict) -> dict:
    """Strip verbose fields from profile output."""
    out = dict(data)
    if "brand_dna" in out and isinstance(out["brand_dna"], dict):
        bd = dict(out["brand_dna"])
        bd.pop("voice_example", None)
        out["brand_dna"] = bd
    return out


def _strip_audience(data: dict) -> dict:
    """Strip verbose fields from audience output."""
    out = dict(data)
    if "segments" in out and isinstance(out["segments"], list):
        compact_segments = []
        for seg in out["segments"]:
            s = dict(seg)
            s.pop("synthetic_attributes", None)
            if "reasoning" in s:
                s["reasoning"] = s["reasoning"][:200]
            if "psychographics" in s and isinstance(s["psychographics"], dict):
                psych = dict(s["psychographics"])
                psych.pop("personality_traits", None)
                s["psychographics"] = psych
            compact_segments.append(s)
        out["segments"] = compact_segments
    return out


def _strip_content(data: dict) -> dict:
    """Strip verbose fields from content output."""
    return data


def _strip_sales(data: dict) -> dict:
    """Strip verbose fields from sales output."""
    return data


_STRIPPERS = {
    "research": _strip_research,
    "profile": _strip_profile,
    "audience": _strip_audience,
    "content": _strip_content,
    "sales": _strip_sales,
}


async def compact_for_downstream(raw_json: str, agent_name: str) -> tuple[str, int]:
    """Compress an agent's JSON output for downstream agent consumption.

    Phase 1: Deterministic field stripping (instant, always succeeds).
    Phase 2: LLM compression into concise prose (may fail → fallback to phase 1).

    The full output is still in the LangGraph state for API/UI responses.

    Returns:
        (compact_string, llm_tokens) — tokens are 0 when the LLM step is skipped or fails.
    """
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return raw_json, 0

    stripper = _STRIPPERS.get(agent_name)
    stripped = stripper(data) if stripper else data
    stripped_json = json.dumps(stripped, ensure_ascii=False, default=str)

    try:
        from llm import acompletion

        response, llm_tokens = await acompletion(
            messages=[
                {"role": "system", "content": COMPACT_SYSTEM_PROMPT},
                {"role": "user", "content": stripped_json},
            ],
            temperature=0.0,
            max_tokens=2000,
            timeout=300.0,
        )
        compact = (response.choices[0].message.content or "").strip()
        if compact and len(compact) < len(stripped_json):
            logger.info(
                "compact_for_downstream OK | agent=%s | raw=%d → stripped=%d → compact=%d chars (%.0f%% of raw)",
                agent_name,
                len(raw_json),
                len(stripped_json),
                len(compact),
                len(compact) / len(raw_json) * 100,
            )
            return compact, llm_tokens
    except Exception as exc:
        logger.warning(
            "compact_for_downstream LLM failed, using stripped JSON | agent=%s | exc=%r",
            agent_name,
            exc,
        )

    logger.info(
        "compact_for_downstream fallback | agent=%s | raw=%d → stripped=%d chars (%.0f%% of raw)",
        agent_name,
        len(raw_json),
        len(stripped_json),
        len(stripped_json) / len(raw_json) * 100 if raw_json else 0,
    )
    return stripped_json, 0
