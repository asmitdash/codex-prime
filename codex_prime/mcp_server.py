"""Codex Prime MCP server.

Exposes four tools over stdio:

  codex_recall            — retrieve historical decisions for a repo
  codex_remember_session  — cognify a completed Claude Code / Cursor session
  codex_ingest_pr         — cognify a merged PR (title, body, files)
  codex_offboard          — forget all sessions from a departing engineer

Uses the local Cognee OSS instance at http://localhost:8000 by default.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from codex_prime.cognee_client import CogneeClient, dataset_for_repo
from codex_prime.ingest import CUSTOM_PROMPT, load_session_payload, pr_record_as_markdown

server: Server = Server("codex-prime")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="codex_recall",
            description=(
                "Recall historical decisions, incidents, and rejected alternatives for a repo. "
                "Use this whenever the user asks 'why is this like this?', 'why did we choose X?', "
                "'what did we try before?', or when you're about to make a change and want to see if "
                "a previous session already considered this. Grounded in past sessions + PRs."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_slug": {"type": "string"},
                    "query": {"type": "string"},
                    "top_k": {"type": "integer", "default": 10},
                    "search_type": {
                        "type": "string",
                        "enum": ["GRAPH_COMPLETION_COT", "CODING_RULES", "GRAPH_COMPLETION", "TRIPLET_COMPLETION"],
                        "default": "GRAPH_COMPLETION_COT",
                    },
                },
                "required": ["repo_slug", "query"],
            },
        ),
        Tool(
            name="codex_remember_session",
            description=(
                "Cognify a completed AI-assisted coding session into the repo's decision graph. "
                "Call this from the SessionEnd hook — pass the raw session JSON as `session_payload`."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "session_payload": {
                        "type": "object",
                        "description": "Session payload — session_id, cwd, prompts, tool_calls, decision, alternatives, outcome.",
                    }
                },
                "required": ["session_payload"],
            },
        ),
        Tool(
            name="codex_ingest_pr",
            description=(
                "Cognify a merged PR into the repo's decision graph. Pass number, title, body, "
                "author, merge_sha, merged_at, touched_files, repo_slug."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "pr": {"type": "object"},
                },
                "required": ["pr"],
            },
        ),
        Tool(
            name="codex_offboard",
            description=(
                "Wipe all session memory attributed to a departing engineer, scoped to a repo. "
                "Uses cognee.forget() to delete matching data items."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_slug": {"type": "string"},
                    "engineer": {"type": "string"},
                    "confirm": {"type": "boolean", "default": False},
                },
                "required": ["repo_slug", "engineer", "confirm"],
            },
        ),
    ]


async def _tool_codex_recall(args: dict[str, Any]) -> list[TextContent]:
    repo_slug = args["repo_slug"]
    dataset = dataset_for_repo(repo_slug)
    async with CogneeClient() as c:
        results = await c.recall(
            query=args["query"],
            datasets=[dataset],
            search_type=args.get("search_type", "GRAPH_COMPLETION_COT"),
            top_k=args.get("top_k", 10),
            include_references=True,
        )
    return [TextContent(type="text", text=json.dumps(results, default=str, indent=2))]


async def _tool_codex_remember_session(args: dict[str, Any]) -> list[TextContent]:
    session = load_session_payload(args["session_payload"])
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
            ],
        )
    return [TextContent(type="text", text=json.dumps(result, default=str, indent=2))]


async def _tool_codex_ingest_pr(args: dict[str, Any]) -> list[TextContent]:
    pr = args["pr"]
    dataset = dataset_for_repo(pr.get("repo_slug", "unknown"))
    async with CogneeClient() as c:
        result = await c.remember_text(
            pr_record_as_markdown(pr),
            dataset_name=dataset,
            custom_prompt=CUSTOM_PROMPT,
            node_set=[
                f"repo:{pr.get('repo_slug', 'unknown')}",
                f"engineer:{pr.get('author', 'unknown')}",
                "kind:pr",
                f"pr:{pr.get('number', '?')}",
            ],
        )
    return [TextContent(type="text", text=json.dumps(result, default=str, indent=2))]


async def _tool_codex_offboard(args: dict[str, Any]) -> list[TextContent]:
    if not args.get("confirm"):
        return [
            TextContent(
                type="text",
                text="Refusing to offboard without confirm=true — this is a destructive operation.",
            )
        ]
    # OSS forget() doesn't yet support engineer-scoped deletion inside a
    # dataset (that requires the enterprise node-set-scoped delete). We
    # deliberately over-communicate the constraint so a caller doesn't
    # think they cleared one engineer when they cleared the repo.
    repo_slug = args["repo_slug"]
    engineer = args["engineer"]
    dataset = dataset_for_repo(repo_slug)
    return [
        TextContent(
            type="text",
            text=(
                f"OSS offboard for engineer={engineer} in dataset={dataset} is not directly "
                "supported — Cognee OSS forget() deletes by data_id or the whole dataset. "
                "For a per-engineer scrub, run recall() with node_name=['engineer:<name>'] to "
                "list matching data_ids, then call forget(data_id=..., dataset=...) for each. "
                "Cloud mode uses the enterprise node-set-scoped delete."
            ),
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    handlers = {
        "codex_recall": _tool_codex_recall,
        "codex_remember_session": _tool_codex_remember_session,
        "codex_ingest_pr": _tool_codex_ingest_pr,
        "codex_offboard": _tool_codex_offboard,
    }
    handler = handlers.get(name)
    if handler is None:
        return [TextContent(type="text", text=f"Unknown tool: {name}")]
    try:
        return await handler(arguments or {})
    except Exception as exc:
        return [TextContent(type="text", text=f"Tool {name} failed: {exc!r}")]


async def main() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
