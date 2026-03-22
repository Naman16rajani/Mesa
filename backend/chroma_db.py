"""ChromaDB PersistentClient singleton — run_id-scoped document storage.

Design decisions:
- Single shared ChromaDB client and collection (module-level singletons)
- ONE collection ("mesa_pipeline") with metadata filtering for run_id isolation,
  NOT separate collections per run — avoids collection proliferation and ChromaDB
  limits, and makes cross-run queries easy if needed in the future
- Document IDs are "{run_id}::{agent}" — deterministic, enables upsert semantics
  so re-running an agent within the same run safely overwrites instead of crashing
- PersistentClient path is "./chroma_data" — this directory is gitignored
- Run isolation is enforced by where={"run_id": run_id} in all queries;
  a second run_id cannot retrieve the first run's documents
- chromadb.PersistentClient is a factory function (not a class) in chromadb 1.x,
  so we annotate the module-level singleton with Any to avoid TypeError on |
"""

from __future__ import annotations

import logging
from typing import Any

import chromadb
from chromadb import Collection

logger = logging.getLogger(__name__)

_client: Any = None  # chromadb.PersistentClient instance (factory fn, not a class)
_collection: Collection | None = None


def get_collection() -> Collection:
    """Get or create the shared mesa_pipeline collection.

    Initializes the ChromaDB PersistentClient on first call. Subsequent calls
    return the cached collection without I/O.
    """
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path="./chroma_data")
        _collection = _client.get_or_create_collection("mesa_pipeline")
        logger.info(
            "ChromaDB initialized | collection=mesa_pipeline | path=./chroma_data (embeddings on upsert)",
        )
    return _collection


def store_agent_output(
    run_id: str,
    agent: str,
    content: str,
    metadata: dict | None = None,
) -> None:
    """Store an agent's output scoped to a run_id.

    Uses upsert so re-running the same agent within the same run safely
    overwrites the previous output without raising a duplicate ID error.

    Args:
        run_id: The pipeline run identifier (UUID4).
        agent: The agent name/key (e.g. "research", "profile").
        content: The serialized agent output to store.
        metadata: Optional additional metadata fields to attach to the document.
    """
    col = get_collection()
    meta: dict = {"run_id": run_id, "agent": agent}
    if metadata:
        meta.update(metadata)
    doc_id = f"{run_id}::{agent}"
    logger.info(
        "ChromaDB upsert (vector store) | id=%s | metadata=%s | document_chars=%s | document=%s",
        doc_id,
        meta,
        len(content),
        content,
    )
    col.upsert(
        documents=[content],
        metadatas=[meta],
        ids=[doc_id],
    )


def get_run_context(run_id: str) -> list[str]:
    """Retrieve all documents stored for a given run_id.

    Cannot see documents from other runs — the where filter enforces isolation.

    Args:
        run_id: The pipeline run identifier to retrieve documents for.

    Returns:
        List of document strings for this run, in storage order.
        Returns an empty list if no documents exist for this run_id.
    """
    col = get_collection()
    result = col.get(where={"run_id": run_id})
    docs = result["documents"] if result["documents"] else []
    logger.info(
        "ChromaDB get_run_context | run_id=%s | doc_count=%s | documents=%s",
        run_id,
        len(docs),
        docs,
    )
    return docs


def get_agent_output(run_id: str, agent: str) -> str | None:
    """Retrieve a specific agent's output for a run_id.

    Args:
        run_id: The pipeline run identifier.
        agent: The agent name/key used when storing.

    Returns:
        The stored document string, or None if not found.
    """
    col = get_collection()
    doc_id = f"{run_id}::{agent}"
    result = col.get(ids=[doc_id])
    if result["documents"]:
        text = result["documents"][0]
        logger.info(
            "ChromaDB get_agent_output | id=%s | chars=%s | document=%s",
            doc_id,
            len(text),
            text,
        )
        return text
    logger.info("ChromaDB get_agent_output | id=%s | miss", doc_id)
    return None


# Order matches agent index 0–5 (research uses key "research_decision" in Chroma).
CHROMA_AGENT_KEYS: list[str] = [
    "research_decision",
    "profile",
    "audience",
    "content",
    "sales",
    "ads",
]


def delete_chroma_from_step(run_id: str, from_step: int) -> None:
    """Remove stored vectors for agents `from_step`..5 for this run (resume / rerun)."""
    if from_step < 0 or from_step > 5:
        return
    col = get_collection()
    ids = [f"{run_id}::{CHROMA_AGENT_KEYS[i]}" for i in range(from_step, 6)]
    try:
        col.delete(ids=ids)
        logger.info("ChromaDB delete from_step | run_id=%s | from_step=%s | ids=%s", run_id, from_step, ids)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ChromaDB delete failed | run_id=%s | err=%s", run_id, exc)


def get_agent_metadata(run_id: str, agent: str) -> dict | None:
    """Retrieve metadata for a specific agent's stored output.

    Useful for accessing structured fields (e.g. company_name) even when
    the document itself has been compacted to prose.
    """
    col = get_collection()
    doc_id = f"{run_id}::{agent}"
    result = col.get(ids=[doc_id], include=["metadatas"])
    if result["metadatas"]:
        return result["metadatas"][0]
    return None
