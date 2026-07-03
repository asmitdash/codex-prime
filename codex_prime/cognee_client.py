"""Thin async HTTP client for local Cognee OSS.

Reuses the four verbs exposed at /api/v1/{remember,recall,improve,forget}.
Auth is disabled in the local OSS deployment (ENABLE_BACKEND_ACCESS_CONTROL=false)
so we don't manage tokens here — if you turn auth on, add a bearer to
`_headers()`.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

COGNEE_URL = os.getenv("COGNEE_URL", "http://localhost:8000").rstrip("/")
DEFAULT_TIMEOUT = httpx.Timeout(600.0, connect=10.0)


class CogneeClient:
    """Minimal client for Cognee OSS. All methods are async."""

    def __init__(self, base_url: str | None = None, timeout: httpx.Timeout | None = None):
        self.base_url = (base_url or COGNEE_URL).rstrip("/")
        self._timeout = timeout or DEFAULT_TIMEOUT
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "CogneeClient":
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=self._timeout)
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _c(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("CogneeClient must be used inside `async with`")
        return self._client

    async def remember_text(
        self,
        text: str,
        *,
        dataset_name: str,
        node_set: list[str] | None = None,
        session_id: str | None = None,
        custom_prompt: str | None = None,
    ) -> dict:
        """Send a chunk of text through /api/v1/remember (multipart form)."""
        # httpx 0.28 rejects data=list_of_tuples together with files=. Push
        # everything through `files` as text-part tuples (None triggers a
        # non-file multipart part).
        parts: list[tuple[str, tuple[str | None, str | bytes, str | None]]] = [
            ("data", ("payload.txt", text.encode("utf-8"), "text/plain")),
            ("datasetName", (None, dataset_name, None)),
        ]
        if session_id:
            parts.append(("session_id", (None, session_id, None)))
        if custom_prompt:
            parts.append(("custom_prompt", (None, custom_prompt, None)))
        if node_set:
            for n in node_set:
                parts.append(("node_set", (None, n, None)))
        r = await self._c().post("/api/v1/remember", files=parts)
        r.raise_for_status()
        return r.json()

    async def recall(
        self,
        query: str,
        *,
        datasets: list[str] | None = None,
        search_type: str = "GRAPH_COMPLETION_COT",
        top_k: int = 15,
        include_references: bool = True,
        node_name: list[str] | None = None,
    ) -> list[dict]:
        """POST /api/v1/recall — returns a list of RecallResponse dicts."""
        payload: dict[str, Any] = {
            "searchQuery": query,
            "searchType": search_type,
            "topK": top_k,
            "includeReferences": include_references,
        }
        if datasets:
            payload["datasets"] = datasets
        if node_name:
            payload["nodeName"] = node_name
        r = await self._c().post("/api/v1/recall", json=payload)
        r.raise_for_status()
        return r.json()

    async def improve(
        self,
        *,
        dataset_name: str,
        session_ids: list[str] | None = None,
    ) -> dict:
        payload: dict[str, Any] = {"datasetName": dataset_name}
        if session_ids:
            payload["sessionIds"] = session_ids
        r = await self._c().post("/api/v1/improve", json=payload)
        r.raise_for_status()
        return r.json()

    async def forget(
        self,
        *,
        dataset: str | None = None,
        data_id: str | None = None,
        everything: bool = False,
        memory_only: bool = False,
    ) -> dict:
        payload: dict[str, Any] = {"everything": everything, "memoryOnly": memory_only}
        if dataset:
            payload["dataset"] = dataset
        if data_id:
            payload["dataId"] = data_id
        r = await self._c().post("/api/v1/forget", json=payload)
        r.raise_for_status()
        return r.json()

    async def health(self) -> dict:
        r = await self._c().get("/api/v1/health")
        r.raise_for_status()
        return r.json()


def dataset_for_repo(repo_slug: str) -> str:
    """Compose a dataset name from the CODEX_DATASET_PREFIX and repo slug."""
    prefix = os.getenv("CODEX_DATASET_PREFIX", "codex_prime")
    clean = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in repo_slug.lower())
    return f"{prefix}__{clean}"
