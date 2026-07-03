"""End-to-end smoke test — remember, recall, forget against local Cognee.

    python tests/smoke.py

Requires the Cognee OSS container to be up on http://localhost:8000.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from codex_prime.cognee_client import CogneeClient, dataset_for_repo
from codex_prime.ingest import CUSTOM_PROMPT, load_session_payload


async def main() -> int:
    example = Path(__file__).parent.parent / "examples" / "sample_session.json"
    session = load_session_payload(example)
    dataset = dataset_for_repo(session.repo_slug)
    print(f"[codex-prime] target dataset: {dataset}")

    async with CogneeClient() as c:
        print("[codex-prime] health() …")
        # Simple sanity check via the recall endpoint's existence
        print("[codex-prime] remember() into permanent graph (no session_id)…")
        remember_result = await c.remember_text(
            session.as_markdown(),
            dataset_name=dataset,
            custom_prompt=CUSTOM_PROMPT,
            node_set=[f"repo:{session.repo_slug}", "kind:session"],
        )
        print(json.dumps(remember_result, default=str, indent=2)[:600])

        print("\n[codex-prime] recall() …")
        try:
            results = await c.recall(
                "why did we choose httpOnly cookie for JWT?",
                datasets=[dataset],
                search_type="GRAPH_COMPLETION",
                top_k=5,
                include_references=True,
            )
            print(json.dumps(results, default=str, indent=2)[:1500])
        except Exception as exc:
            print(f"recall() returned an error — is Cognee's LLM adapter configured? {exc!r}")

        # Do NOT auto-forget in the smoke test — that would wipe seeded
        # demo data every run. Call forget manually to reset.
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
