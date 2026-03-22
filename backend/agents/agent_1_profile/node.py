"""LangGraph node function for Agent 1 (Marketing Profile).

Reads research dossier from ChromaDB, synthesizes a marketing profile via GPT-4o,
and stores the result for downstream agents.
"""

from __future__ import annotations

import json
import logging
import re

from agents.agent_1_profile.prompts import PROFILE_SYNTHESIS_PROMPT
from agents.agent_1_profile.schemas import MarketingProfile
from chroma_db import get_agent_output, store_agent_output
from compact import compact_for_downstream
from llm import acompletion
from run_store import save_agent_to_run
from state import MesaState

logger = logging.getLogger(__name__)


async def run_profile(run_id: str, feedback: str | None = None) -> tuple[MarketingProfile, int]:
    """Run the profile synthesis LLM call for a given run_id.

    Args:
        run_id: Pipeline run identifier — used to fetch research from ChromaDB.
        feedback: Optional feedback to guide refinement.

    Returns:
        (MarketingProfile, llm_tokens) with brand_dna, positioning_statement, usps, marketing_gaps.
    """
    research_raw = get_agent_output(run_id, "research_decision")
    if research_raw is None:
        logger.warning("Agent 1: no research_decision found in ChromaDB for run_id=%s", run_id)
        research_data = "{}"
    else:
        research_data = research_raw

    feedback_instruction = (
        f"User feedback from prior attempt: {feedback}\nIncorporate this feedback into your revised profile."
        if feedback
        else ""
    )

    prompt = PROFILE_SYNTHESIS_PROMPT.format(
        research_data=research_data,
        feedback=feedback_instruction,
    )

    response, llm_tokens = await acompletion(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
    )

    content = response.choices[0].message.content or "{}"
    content = re.sub(r"```(?:json)?\n?", "", content).strip().rstrip("```").strip()

    data = json.loads(content)
    return MarketingProfile(**data), llm_tokens


async def agent_1_profile_node(state: MesaState) -> dict:
    """Marketing Profile Creator node: synthesizes brand DNA and positioning.

    Args:
        state: MesaState with run_id.

    Returns:
        State update dict with current_step and profile_output.
    """
    run_id: str = state.get("run_id", "")

    logger.info("agent_1_profile_node START | run_id=%s", run_id)

    output, node_llm_tokens = await run_profile(run_id)

    full_json = json.dumps(output.model_dump())
    compact_json, compact_toks = await compact_for_downstream(full_json, "profile")
    store_agent_output(run_id, "profile", compact_json)
    await save_agent_to_run(
        run_id,
        1,
        output.model_dump(),
        compact_json,
        tokens=node_llm_tokens + compact_toks,
    )

    update = {
        "current_step": 1,
        "profile_output": output.model_dump(),
    }
    logger.info(
        "agent_1_profile_node return | run_id=%s | state_update=%s",
        run_id,
        json.dumps(update, ensure_ascii=False, default=str),
    )
    return update
