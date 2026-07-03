"""Claude Code SessionEnd hook — ships the finished session to Codex Prime.

Claude Code hooks receive the session payload on stdin as a JSON object.
This hook reduces the payload to the fields Codex Prime cares about and
POSTs a `remember` call to the local Cognee OSS instance directly (no
MCP round-trip, so it runs even if the MCP server isn't attached).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from codex_prime.cognee_client import CogneeClient, dataset_for_repo  # noqa: E402
from codex_prime.ingest import CUSTOM_PROMPT, SessionRecord  # noqa: E402


def _payload_from_stdin() -> dict:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def _to_session_record(payload: dict) -> SessionRecord:
    """Distill the Claude Code hook payload into a SessionRecord.

    The exact hook payload shape isn't nailed down across Claude Code
    versions, so we defensively pull whatever's present.
    """
    session_id = payload.get("session_id") or payload.get("sessionId") or "unknown"
    cwd = payload.get("cwd") or os.getcwd()
    repo_slug = payload.get("repo_slug") or Path(cwd).name

    # Newer hook payloads include a `transcript` array of {role, content}
    transcript = payload.get("transcript", [])
    prompts: list[str] = []
    assistant_turns: list[str] = []
    for t in transcript:
        role = t.get("role")
        content = t.get("content", "")
        if role == "user":
            prompts.append(content if isinstance(content, str) else json.dumps(content))
        elif role == "assistant":
            assistant_turns.append(content if isinstance(content, str) else json.dumps(content))

    return SessionRecord(
        session_id=session_id,
        repo_slug=repo_slug,
        cwd=cwd,
        engineer=payload.get("engineer") or os.getenv("USER") or os.getenv("USERNAME") or "unknown",
        started_at=payload.get("started_at", ""),
        ended_at=payload.get("ended_at", ""),
        prompts=payload.get("prompts") or prompts,
        assistant_turns=payload.get("assistant_turns") or assistant_turns,
        tool_calls=payload.get("tool_calls", []),
        rejected_alternatives=payload.get("rejected_alternatives", []),
        accepted_decision=payload.get("accepted_decision", ""),
        outcome=payload.get("outcome", "accepted"),
    )


async def _run(payload: dict) -> None:
    session = _to_session_record(payload)
    dataset = dataset_for_repo(session.repo_slug)
    async with CogneeClient() as c:
        result = await c.remember_text(
            session.as_markdown(),
            dataset_name=dataset,
            session_id=session.session_id,
            custom_prompt=CUSTOM_PROMPT,
            node_set=[
                f"repo:{session.repo_slug}",
                f"engineer:{session.engineer}",
                "kind:session",
                f"outcome:{session.outcome}",
            ],
        )
    sys.stdout.write(json.dumps({"codex_prime": result}, default=str))


def main() -> int:
    payload = _payload_from_stdin()
    if not payload:
        # No stdin = manual invocation. Print usage and exit cleanly so we
        # don't block Claude Code's SessionEnd from succeeding.
        sys.stderr.write(
            "codex-prime session_end hook: no payload on stdin (nothing to do)\n"
        )
        return 0
    try:
        asyncio.run(_run(payload))
    except Exception as exc:
        # Hook must never fail the outer session — log and swallow.
        sys.stderr.write(f"codex-prime session_end hook failed: {exc!r}\n")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
