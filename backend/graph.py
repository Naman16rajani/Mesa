"""LangGraph StateGraph wiring — 6 agent nodes in a straight-through pipeline.

Exports:
  build_graph() — full pipeline (same as build_graph_from_step(0))
  build_graph_from_step(n) — compiled chain starting at agent n (for resume)

Agent nodes run sequentially: research → profile → audience → content → sales → ads.
No HITL interrupts — each node runs to completion and passes data via ChromaDB.
"""

import logging
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agents.agent_0_research.node import agent_0_research_node
from agents.agent_1_profile.node import agent_1_profile_node
from agents.agent_2_audience.node import agent_2_audience_node
from agents.agent_3_content.node import agent_3_content_node
from agents.agent_4_sales.node import agent_4_sales_node
from agents.agent_5_ads.node import agent_5_ads_node
from state import MesaState

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

AGENT_NODES: list[tuple[str, Any]] = [
    ("agent_0_research", agent_0_research_node),
    ("agent_1_profile", agent_1_profile_node),
    ("agent_2_audience", agent_2_audience_node),
    ("agent_3_content", agent_3_content_node),
    ("agent_4_sales", agent_4_sales_node),
    ("agent_5_ads", agent_5_ads_node),
]


def build_graph_from_step(start_step: int = 0):
    """Compile a linear chain from `start_step` (0–5) through ads.

    `start_step=0` is the full pipeline; `start_step=3` starts at Content Strategist.
    """
    if start_step < 0 or start_step > 5:
        raise ValueError(f"start_step must be 0–5, got {start_step}")

    builder = StateGraph(MesaState)
    for name, fn in AGENT_NODES:
        builder.add_node(name, fn)

    chain = [n[0] for n in AGENT_NODES[start_step:]]
    builder.add_edge(START, chain[0])
    for i in range(len(chain) - 1):
        builder.add_edge(chain[i], chain[i + 1])
    builder.add_edge(chain[-1], END)

    checkpointer = MemorySaver()
    compiled = builder.compile(checkpointer=checkpointer)
    logger.info(
        "LangGraph compiled | start_step=%s | chain_len=%s | checkpointer=MemorySaver",
        start_step,
        len(chain),
    )
    return compiled


def build_graph():
    """Full pipeline: research → … → ads."""
    return build_graph_from_step(0)
