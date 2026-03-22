"""LangGraph node function for Agent 2 (Audience Intelligence).

Reads Agent 1's marketing profile from ChromaDB, generates audience segments
via GPT-4o, and stores the result for downstream agents.
"""

from __future__ import annotations

import json
import logging

from agents.agent_2_audience.prompts import AUDIENCE_SYNTHESIS_PROMPT
from agents.agent_2_audience.schemas import AudienceOutput
from chroma_db import get_agent_output, store_agent_output
from compact import compact_for_downstream
from json_llm import parse_llm_json
from llm import acompletion
from run_store import save_agent_to_run
from state import MesaState

logger = logging.getLogger(__name__)


async def run_audience(run_id: str, feedback: str | None = None) -> tuple[AudienceOutput, int]:
    """Run the audience synthesis LLM call for a given run_id.

    Args:
        run_id: Pipeline run identifier — used to fetch the profile from ChromaDB.
        feedback: Optional feedback to guide refinement.

    Returns:
        (AudienceOutput, llm_tokens) with 3-5 AudienceSegment instances.
    """
    research_raw = get_agent_output(run_id, "research_decision")
    profile_raw = get_agent_output(run_id, "profile")

    if profile_raw is None:
        logger.warning("Agent 2: no profile found in ChromaDB for run_id=%s", run_id)
    if research_raw is None:
        logger.warning("Agent 2: no research found in ChromaDB for run_id=%s", run_id)

    profile_data = profile_raw or "{}"
    research_data = research_raw or "{}"

    feedback_instruction = (
        f"User feedback from prior attempt: {feedback}\nIncorporate this feedback into your revised audience segments."
        if feedback
        else ""
    )

    prompt = AUDIENCE_SYNTHESIS_PROMPT.format(
        profile_data=profile_data,
        research_data=research_data,
        feedback=feedback_instruction,
    )

    response, llm_tokens = await acompletion(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
    )

    content = response.choices[0].message.content or "{}"
    data = parse_llm_json(content, context="run_audience")
    return AudienceOutput(**data), llm_tokens


async def agent_2_audience_node(state: MesaState) -> dict:
    """Audience Identifier node: generates synthetic audience segments.

    Args:
        state: MesaState with run_id.

    Returns:
        State update dict with current_step and audience_output.
    """
    run_id: str = state.get("run_id", "")

    logger.info("agent_2_audience_node START | run_id=%s", run_id)

    output, node_llm_tokens = await run_audience(run_id)

    full_json = json.dumps(output.model_dump())
    compact_json, compact_toks = await compact_for_downstream(full_json, "audience")
    store_agent_output(run_id, "audience", compact_json)
    await save_agent_to_run(
        run_id,
        2,
        output.model_dump(),
        compact_json,
        tokens=node_llm_tokens + compact_toks,
    )

    update = {
        "current_step": 2,
        "audience_output": output.model_dump(),
    }
    logger.info(
        "agent_2_audience_node return | run_id=%s | state_update=%s",
        run_id,
        json.dumps(update, ensure_ascii=False, default=str),
    )
    return update
