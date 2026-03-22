"""LangGraph node function for Agent 3 (Content Strategy).

Reads profile and audience segments from ChromaDB, generates content assets
via GPT-4o, and stores the result for downstream agents.

Generation is split per audience segment (plus one calendar pass) so each LLM
response stays small enough to complete valid JSON before hitting output limits.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from agents.agent_3_content.prompts import (
    CONTENT_CALENDAR_PROMPT,
    CONTENT_SEGMENT_PROMPT,
    CONTENT_SYNTHESIS_PROMPT,
)
from agents.agent_3_content.schemas import ContentOutput
from chroma_db import get_agent_output, store_agent_output
from compact import compact_for_downstream
from json_llm import parse_llm_json
from llm import acompletion
from run_store import save_agent_to_run
from state import MesaState

logger = logging.getLogger(__name__)

_MAX_SEGMENT_TOKENS = 6000
# Calendar JSON is large (many rows); too low a cap yields truncated JSON and parse failures.
_MAX_CALENDAR_TOKENS = 12000
_MAX_SINGLE_SHOT_TOKENS = 8000


def _parse_audience_segments(audience_data: str) -> list[dict]:
    try:
        obj = json.loads(audience_data)
    except json.JSONDecodeError:
        return []
    segs = obj.get("segments")
    if not isinstance(segs, list):
        return []
    return [s for s in segs if isinstance(s, dict) and s.get("name")]


def _assistant_text(response) -> str:
    return response.choices[0].message.content or ""


def _parse_json_from_response(response, *, context: str) -> object:
    return parse_llm_json(_assistant_text(response), context=context)


def _calendar_summary_json(social_posts: list, email_campaigns: list, blog_outlines: list) -> str:
    summary = {
        "social_posts": [
            {
                "segment": p.get("segment", ""),
                "platform": p.get("platform", ""),
                "preview": (p.get("post_copy") or "")[:160],
            }
            for p in social_posts
        ],
        "email_campaigns": [
            {"segment": e.get("segment", ""), "subject": e.get("subject", "")}
            for e in email_campaigns
        ],
        "blog_outlines": [
            {"segment": b.get("audience_segment", ""), "title": b.get("title", "")}
            for b in blog_outlines
        ],
    }
    return json.dumps(summary, ensure_ascii=False, indent=2)


async def _completion_with_json_retry(
    *,
    messages: list[dict],
    max_tokens: int,
    context: str,
    temperature: float = 0.4,
) -> tuple[object, int]:
    """Run LLM and parse JSON; on parse failure retry once with a strict JSON hint."""
    total_tokens = 0
    current_messages = list(messages)
    for attempt in range(2):
        response, toks = await acompletion(
            messages=current_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        total_tokens += toks
        try:
            return _parse_json_from_response(response, context=context), total_tokens
        except json.JSONDecodeError as e:
            if attempt == 0:
                logger.warning(
                    "agent_3 JSON parse failed, retrying | context=%s | err=%s",
                    context,
                    e,
                )
                current_messages = current_messages + [
                    {"role": "assistant", "content": _assistant_text(response)},
                    {
                        "role": "user",
                        "content": (
                            "Your previous reply was not valid JSON (truncated or malformed). "
                            "Return ONLY one complete JSON object: no markdown, no code fences, "
                            "every string closed, trailing braces present."
                        ),
                    },
                ]
                continue
            raise
    raise RuntimeError("agent_3 JSON retry exhausted without return")


async def run_content_from_inputs(
    research_data: str,
    profile_data: str,
    audience_data: str,
    feedback: str | None = None,
) -> tuple[ContentOutput, int]:
    """Run content synthesis from raw JSON strings (used by the graph node and tests)."""
    feedback_instruction = (
        f"User feedback from prior attempt: {feedback}\nIncorporate this feedback into your revised content."
        if feedback
        else ""
    )

    segments = _parse_audience_segments(audience_data)
    if not segments:
        logger.warning("Agent 3: no named audience segments; using single-shot content prompt")
        prompt = CONTENT_SYNTHESIS_PROMPT.format(
            research_data=research_data,
            profile_data=profile_data,
            audience_data=audience_data,
            feedback=feedback_instruction,
        )
        data, total_tokens = await _completion_with_json_retry(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=_MAX_SINGLE_SHOT_TOKENS,
            context="agent_3_content_single_shot",
        )
        if not isinstance(data, dict):
            raise TypeError(f"single-shot LLM output must be a JSON object, got {type(data).__name__}")
        return ContentOutput(**data), total_tokens

    merged: dict[str, Any] = {
        "social_posts": [],
        "email_campaigns": [],
        "blog_outlines": [],
    }
    total_tokens = 0

    for i, seg in enumerate(segments):
        name = str(seg.get("name", "")).strip() or f"Segment {i + 1}"
        segment_json = json.dumps(seg, ensure_ascii=False, indent=2)
        prompt = CONTENT_SEGMENT_PROMPT.format(
            research_data=research_data,
            profile_data=profile_data,
            segment_json=segment_json,
            segment_name=name,
            feedback=feedback_instruction,
        )
        data, toks = await _completion_with_json_retry(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=_MAX_SEGMENT_TOKENS,
            context=f"agent_3_content_segment_{i}",
        )
        if not isinstance(data, dict):
            raise TypeError(f"segment {i} LLM output must be a JSON object, got {type(data).__name__}")
        merged["social_posts"].extend(data.get("social_posts") or [])
        merged["email_campaigns"].extend(data.get("email_campaigns") or [])
        merged["blog_outlines"].extend(data.get("blog_outlines") or [])
        total_tokens += toks

    summary_json = _calendar_summary_json(
        merged["social_posts"],
        merged["email_campaigns"],
        merged["blog_outlines"],
    )
    cal_prompt = CONTENT_CALENDAR_PROMPT.format(
        research_data=research_data,
        profile_data=profile_data,
        content_summary_json=summary_json,
    )
    cal_data, cal_toks = await _completion_with_json_retry(
        messages=[{"role": "user", "content": cal_prompt}],
        max_tokens=_MAX_CALENDAR_TOKENS,
        context="agent_3_content_calendar",
    )
    total_tokens += cal_toks
    if not isinstance(cal_data, dict):
        raise TypeError(f"calendar LLM output must be a JSON object, got {type(cal_data).__name__}")
    merged["content_calendar"] = cal_data.get("content_calendar") or []

    return ContentOutput(**merged), total_tokens


async def run_content(run_id: str, feedback: str | None = None) -> tuple[ContentOutput, int]:
    """Run the content synthesis LLM call for a given run_id.

    Args:
        run_id: Pipeline run identifier — used to fetch profile and audience.
        feedback: Optional feedback to guide refinement.

    Returns:
        (ContentOutput, llm_tokens) with social posts, email campaigns, blog outlines,
        and a 30-day content calendar.
    """
    research_raw = get_agent_output(run_id, "research_decision")
    if research_raw is None:
        logger.warning("Agent 3: no research found in ChromaDB for run_id=%s", run_id)
        research_data = "{}"
    else:
        research_data = research_raw

    profile_raw = get_agent_output(run_id, "profile")
    if profile_raw is None:
        logger.warning("Agent 3: no profile found in ChromaDB for run_id=%s", run_id)
        profile_data = "{}"
    else:
        profile_data = profile_raw

    audience_raw = get_agent_output(run_id, "audience")
    if audience_raw is None:
        logger.warning("Agent 3: no audience found in ChromaDB for run_id=%s", run_id)
        audience_data = "{}"
    else:
        audience_data = audience_raw

    return await run_content_from_inputs(research_data, profile_data, audience_data, feedback=feedback)


async def agent_3_content_node(state: MesaState) -> dict:
    """Content Strategist node: generates platform-optimized content assets.

    Args:
        state: MesaState with run_id.

    Returns:
        State update dict with current_step and content_output.
    """
    run_id: str = state.get("run_id", "")

    logger.info("agent_3_content_node START | run_id=%s", run_id)

    output, node_llm_tokens = await run_content(run_id)

    full_json = json.dumps(output.model_dump())
    compact_json, compact_toks = await compact_for_downstream(full_json, "content")
    store_agent_output(run_id, "content", compact_json)
    await save_agent_to_run(
        run_id,
        3,
        output.model_dump(),
        compact_json,
        tokens=node_llm_tokens + compact_toks,
    )

    update = {
        "current_step": 3,
        "content_output": output.model_dump(),
    }
    logger.info(
        "agent_3_content_node return | run_id=%s | state_update=%s",
        run_id,
        json.dumps(update, ensure_ascii=False, default=str),
    )
    return update
