"""Neon/Postgres pipeline run history via Prisma Client Python."""

from __future__ import annotations

import logging
import os
from typing import Any

from prisma.fields import Json
from prisma.models import PipelineRun

from prisma import Prisma

logger = logging.getLogger(__name__)

db = Prisma()

_run_history_enabled: bool = False


def is_run_history_enabled() -> bool:
    return _run_history_enabled


async def connect() -> None:
    global _run_history_enabled  # noqa: PLW0603
    if not os.environ.get("DATABASE_URL"):
        logger.warning("DATABASE_URL not set — pipeline run history (Neon) disabled")
        _run_history_enabled = False
        return
    if not db.is_connected():
        await db.connect()
        _run_history_enabled = True
        logger.info("Prisma connected")


async def disconnect() -> None:
    global _run_history_enabled  # noqa: PLW0603
    if db.is_connected():
        await db.disconnect()
    _run_history_enabled = False
    logger.info("Prisma disconnected")


async def upsert_run(run_id: str, url: str) -> PipelineRun | None:
    if not _run_history_enabled:
        return None
    return await db.pipelinerun.upsert(
        where={"runId": run_id},
        data={
            "create": {
                "runId": run_id,
                "url": url,
                "output": Json({}),
            },
            "update": {},
        },
    )


async def save_agent_to_run(
    run_id: str,
    agent_index: int,
    output: dict[str, Any],
    compact: str,
    tokens: int = 0,
) -> PipelineRun | None:
    if not _run_history_enabled:
        return None
    run = await db.pipelinerun.find_unique(where={"runId": run_id})
    if not run:
        raise ValueError(f"Run {run_id} not found")

    current: dict[str, Any] = dict(run.output) if isinstance(run.output, dict) else {}

    current[f"agent_{agent_index}"] = output
    current[f"agent_{agent_index}_compact"] = compact

    return await db.pipelinerun.update(
        where={"runId": run_id},
        data={
            "output": Json(current),
            "tokensUsed": {"increment": tokens},
        },
    )


async def set_run_status(
    run_id: str,
    status: str,
    company_name: str | None = None,
) -> PipelineRun | None:
    if not _run_history_enabled:
        return None
    data: dict[str, Any] = {"status": status}
    if company_name is not None:
        data["companyName"] = company_name
    return await db.pipelinerun.update(where={"runId": run_id}, data=data)


async def get_all_runs(limit: int = 100) -> list[PipelineRun]:
    if not _run_history_enabled:
        return []
    return await db.pipelinerun.find_many(order={"createdAt": "desc"}, take=limit)


async def get_run(run_id: str) -> PipelineRun | None:
    if not _run_history_enabled:
        return None
    return await db.pipelinerun.find_unique(where={"runId": run_id})


async def delete_run(run_id: str) -> None:
    if not _run_history_enabled:
        return
    await db.pipelinerun.delete(where={"runId": run_id})


async def strip_agent_outputs_from_run(run_id: str, from_step: int) -> dict[str, Any]:
    """Remove agent_k and agent_k_compact for k >= from_step from persisted JSON output.

    Returns the updated output dict (for building LangGraph input state).
    """
    if not _run_history_enabled:
        raise RuntimeError("Run history is disabled (DATABASE_URL not set)")
    run = await db.pipelinerun.find_unique(where={"runId": run_id})
    if not run:
        raise ValueError(f"Run {run_id} not found")

    current: dict[str, Any] = dict(run.output) if isinstance(run.output, dict) else {}
    for k in range(from_step, 6):
        current.pop(f"agent_{k}", None)
        current.pop(f"agent_{k}_compact", None)

    await db.pipelinerun.update(
        where={"runId": run_id},
        data={"output": Json(current)},
    )
    return current
