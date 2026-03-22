"""LangGraph node function for Agent 4 (Sales Enablement).

Reads profile and audience segments from ChromaDB, generates sales outreach
materials via GPT-4o, and stores the result for downstream agents.
"""

from __future__ import annotations

import json
import logging
import re

from agents.agent_4_sales.prompts import SALES_SYNTHESIS_PROMPT
from agents.agent_4_sales.schemas import SalesOutput
from chroma_db import get_agent_output, store_agent_output
from compact import compact_for_downstream
from llm import acompletion
from run_store import save_agent_to_run
from state import MesaState

logger = logging.getLogger(__name__)


async def run_sales(run_id: str, feedback: str | None = None) -> tuple[SalesOutput, int]:
    """Run the sales synthesis LLM call for a given run_id.

    Args:
        run_id: Pipeline run identifier — used to fetch profile and audience.
        feedback: Optional feedback to guide refinement.

    Returns:
        (SalesOutput, llm_tokens) with email sequences, LinkedIn templates, lead scoring, and pipeline stages.
    """
    research_raw = get_agent_output(run_id, "research_decision")
    if research_raw is None:
        logger.warning("Agent 4: no research found in ChromaDB for run_id=%s", run_id)
        research_data = "{}"
    else:
        research_data = research_raw

    profile_raw = get_agent_output(run_id, "profile")
    if profile_raw is None:
        logger.warning("Agent 4: no profile found in ChromaDB for run_id=%s", run_id)
        profile_data = "{}"
    else:
        profile_data = profile_raw

    audience_raw = get_agent_output(run_id, "audience")
    if audience_raw is None:
        logger.warning("Agent 4: no audience found in ChromaDB for run_id=%s", run_id)
        audience_data = "{}"
    else:
        audience_data = audience_raw

    feedback_instruction = (
        f"User feedback from prior attempt: {feedback}\nIncorporate this feedback into your revised sales materials."
        if feedback
        else ""
    )

    prompt = SALES_SYNTHESIS_PROMPT.format(
        research_data=research_data,
        profile_data=profile_data,
        audience_data=audience_data,
        feedback=feedback_instruction,
    )

    response, llm_tokens = await acompletion(
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
    )

    content = response.choices[0].message.content or "{}"
    content = re.sub(r"```(?:json)?\n?", "", content).strip().rstrip("```").strip()

    data = json.loads(content)
    return SalesOutput(**data), llm_tokens


async def agent_4_sales_node(state: MesaState) -> dict:
    """Sales Agent node: generates consultative outreach and pipeline assets.

    Args:
        state: MesaState with run_id.

    Returns:
        State update dict with current_step and sales_output.
    """
    run_id: str = state.get("run_id", "")

    logger.info("agent_4_sales_node START | run_id=%s", run_id)

    output, node_llm_tokens = await run_sales(run_id)

    full_json = json.dumps(output.model_dump())
    compact_json, compact_toks = await compact_for_downstream(full_json, "sales")
    store_agent_output(run_id, "sales", compact_json)
    await save_agent_to_run(
        run_id,
        4,
        output.model_dump(),
        compact_json,
        tokens=node_llm_tokens + compact_toks,
    )

    update = {
        "current_step": 4,
        "sales_output": output.model_dump(),
    }
    logger.info(
        "agent_4_sales_node return | run_id=%s | state_update=%s",
        run_id,
        json.dumps(update, ensure_ascii=False, default=str),
    )
    return update
