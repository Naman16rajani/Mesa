"""LangGraph node function for Agent 0 (Research).

Runs the research pipeline and stores the output in ChromaDB for downstream agents.
"""

from __future__ import annotations

import json
import logging

from agents.agent_0_research.research import run_research
from chroma_db import store_agent_output
from compact import compact_for_downstream
from run_store import save_agent_to_run, set_run_status
from state import MesaState

logger = logging.getLogger(__name__)


async def agent_0_research_node(state: MesaState) -> dict:
    """Research Scout node: gathers company intelligence.

    Args:
        state: MesaState with company_url and run_id.

    Returns:
        State update dict with current_step and research_output.
    """
    company_url: str = state.get("company_url", "")
    run_id: str = state.get("run_id", "")

    logger.info("agent_0_research_node START | run_id=%s | company_url=%s", run_id, company_url)

    output, research_llm_tokens = await run_research(company_url, run_id)

    full_json = json.dumps(output.model_dump())
    compact_json, compact_toks = await compact_for_downstream(full_json, "research")
    store_agent_output(
        run_id,
        "research_decision",
        compact_json,
        metadata={"company_name": output.company_name},
    )
    await save_agent_to_run(
        run_id,
        0,
        output.model_dump(),
        compact_json,
        tokens=research_llm_tokens + compact_toks,
    )
    await set_run_status(run_id, "running", company_name=output.company_name)

    update = {
        "current_step": 0,
        "research_output": output.model_dump(),
    }
    logger.info(
        "agent_0_research_node return | run_id=%s | state_update=%s",
        run_id,
        json.dumps(update, ensure_ascii=False, default=str),
    )
    return update
