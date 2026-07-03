"""Turn coding-session artifacts into text payloads Cognee can ingest.

A `SessionEnd` hook fires when a Claude Code chat closes. It hands us
JSON that looks roughly like:

    {
      "session_id": "cc-1727982123",
      "cwd": "/repo/foo",
      "prompts": ["...user turn 1...", "..."],
      "assistant_turns": ["..."],
      "tool_calls": [{"name": "Edit", "file": "src/auth.py"}, ...],
      "outcome": "accepted" | "abandoned"
    }

We compose a decision record — human-readable Markdown — so Cognee's
default entity extractor can pull out `Module`, `Function`, `Decision`,
`Alternative`, `Rejection`, `PR`, `Incident` cleanly. The ontology stays
optional; strong node-set tagging + a domain custom_prompt do the
heavy lifting.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

CUSTOM_PROMPT = """
Extract entities and relationships for a *software codebase decision log*.

Entity types to prefer:
  Module        - source file or package (e.g. src/auth/session.ts)
  Function      - a specific function or class
  Decision      - a chosen design or implementation approach
  Alternative   - an approach that was considered
  Rejection     - a specific reason an Alternative was rejected
  Incident      - a bug / outage / regression referenced by number or date
  Refactor      - a labelled refactor of an existing area
  PR            - a pull request (title, number, merge_sha if present)
  Engineer      - a person, by handle or name, who authored the session

Relationships to prefer:
  Decision decides_over Alternative
  Decision rejects Alternative because Rejection
  Decision touches Module / Function
  PR implements Decision
  PR closes Incident
  Incident led_to Decision
  Refactor supersedes Module / Function
  Engineer authored Decision / PR

Every fact must trace to the session text. Do not invent PR numbers,
incident IDs, or dates that are not present in the input.
""".strip()


@dataclass
class SessionRecord:
    session_id: str
    repo_slug: str
    cwd: str
    engineer: str = "unknown"
    started_at: str = ""
    ended_at: str = ""
    prompts: list[str] = field(default_factory=list)
    assistant_turns: list[str] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)
    rejected_alternatives: list[str] = field(default_factory=list)
    accepted_decision: str = ""
    outcome: str = "accepted"

    def touched_files(self) -> list[str]:
        seen: list[str] = []
        for tc in self.tool_calls:
            f = tc.get("file") or tc.get("path")
            if f and f not in seen:
                seen.append(f)
        return seen

    def as_markdown(self) -> str:
        """A compact Markdown decision record."""
        lines: list[str] = []
        lines.append(f"# Session {self.session_id}")
        lines.append("")
        lines.append(f"- Repo: `{self.repo_slug}`")
        lines.append(f"- CWD: `{self.cwd}`")
        lines.append(f"- Engineer: {self.engineer}")
        if self.started_at:
            lines.append(f"- Started: {self.started_at}")
        if self.ended_at:
            lines.append(f"- Ended: {self.ended_at}")
        lines.append(f"- Outcome: {self.outcome}")
        lines.append("")

        if self.touched_files():
            lines.append("## Modules touched")
            for f in self.touched_files():
                lines.append(f"- `{f}`")
            lines.append("")

        if self.accepted_decision:
            lines.append("## Decision")
            lines.append(self.accepted_decision.strip())
            lines.append("")

        if self.rejected_alternatives:
            lines.append("## Rejected alternatives")
            for i, alt in enumerate(self.rejected_alternatives, 1):
                lines.append(f"{i}. {alt.strip()}")
            lines.append("")

        if self.prompts:
            lines.append("## Prompts (user)")
            for p in self.prompts:
                lines.append("> " + p.strip().replace("\n", "\n> "))
                lines.append("")

        if self.assistant_turns:
            lines.append("## Assistant reasoning (condensed)")
            for a in self.assistant_turns:
                lines.append(a.strip())
                lines.append("")

        return "\n".join(lines).strip() + "\n"


def load_session_payload(source: str | os.PathLike | dict) -> SessionRecord:
    """Load a session payload from a JSON file path or a dict."""
    if isinstance(source, dict):
        data = source
    else:
        data = json.loads(Path(source).read_text(encoding="utf-8"))

    return SessionRecord(
        session_id=data["session_id"],
        repo_slug=data.get("repo_slug") or Path(data.get("cwd", "unknown")).name,
        cwd=data.get("cwd", "unknown"),
        engineer=data.get("engineer", "unknown"),
        started_at=data.get("started_at", ""),
        ended_at=data.get("ended_at", ""),
        prompts=data.get("prompts", []),
        assistant_turns=data.get("assistant_turns", []),
        tool_calls=data.get("tool_calls", []),
        rejected_alternatives=data.get("rejected_alternatives", []),
        accepted_decision=data.get("accepted_decision", ""),
        outcome=data.get("outcome", "accepted"),
    )


def pr_record_as_markdown(pr: dict) -> str:
    """Turn a merged-PR payload into a decision record."""
    lines = [
        f"# PR #{pr.get('number', '?')} — {pr.get('title', '(untitled)')}",
        "",
        f"- Repo: `{pr.get('repo_slug', 'unknown')}`",
        f"- Author: {pr.get('author', 'unknown')}",
        f"- Merge SHA: `{pr.get('merge_sha', 'unknown')}`",
        f"- Merged at: {pr.get('merged_at', 'unknown')}",
        "",
        "## Body",
        pr.get("body", "").strip() or "(no body)",
        "",
    ]
    if pr.get("touched_files"):
        lines.append("## Files touched")
        for f in pr["touched_files"]:
            lines.append(f"- `{f}`")
    return "\n".join(lines).strip() + "\n"
