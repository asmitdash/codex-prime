# Codex Prime

**Persistent memory for codebases. It remembers *why* decisions were made, not just what the code says.**

Codex Prime is an MCP server that hooks into Claude Code / Cursor / Codex and turns every AI-assisted coding session into an ingest event for a Cognee knowledge graph tagged to your repo. When any dev later asks "why is this like this?", the answer comes from the graph — grounded in real PR / session history, not made up.

## What it does

Every AI-assisted coding session becomes a **decision record**:
- What you tried, what didn't work, why the final approach was chosen
- Which files were touched, which alternatives got rejected
- Ingested at `SessionEnd` via a Claude Code hook

At recall time (via MCP `codex_prime.recall`), the assistant gets:
- The reasoning chain (`GRAPH_COMPLETION_COT`)
- Code-aware retrieval (`CODING_RULES` where available, `GRAPH_COMPLETION` otherwise)
- Inline references to specific PRs / incidents / sessions

`forget()` covers offboarding — wipe an engineer's session memory when they leave.

## The 4 verbs, wired

| Verb | When |
| --- | --- |
| `remember()` | SessionEnd hook fires → session summary + touched files + rejected alternatives get cognified |
| `recall()` | Every time the AI needs context (MCP tool) — `CODING_RULES` + `GRAPH_COMPLETION_COT` |
| `improve()` | Accepted vs rejected suggestions rescore the graph over time |
| `forget()` | Offboarding: wipe a user's session memory |

## Custom OWL primitives

`Module`, `Function`, `Decision`, `Incident`, `Alternative`, `Rejection`, `Refactor`, `PR`. Every session ends up as an instance of one or more of these, linked to the files it touched.

## SKILL.md per repo

Each codebase teaches Cognee its own conventions via a `SKILL.md` at the repo root — naming, testing style, deploy patterns. Codex Prime ingests it once at project init and re-ingests on change.

## OSS vs Cloud

- **OSS (this repo)** — everything runs local against Cognee OSS at `http://localhost:8000`. Your codebase's decisions never leave your machine.
- **Cloud** — everyone's local sessions sync to a shared graph via `improve(session_ids=[...])`. New hires inherit the team's context. That's the killer feature.

## Layout

```
codex-prime/
├── codex_prime/
│   ├── mcp_server.py       # MCP server over stdio (tools: recall, remember, ingest_pr, offboard)
│   ├── ingest.py           # Session → RememberEntry, PR → RememberEntry
│   ├── cognee_client.py    # Thin HTTP client for local Cognee OSS
│   ├── ontology/codex.owl  # Module/Function/Decision/Incident/Alternative/Rejection/Refactor/PR
│   └── skill.md            # Baseline SKILL.md — override per-repo
├── hooks/
│   ├── session_end.py      # Claude Code SessionEnd hook → POST to Codex Prime → remember()
│   └── on_pr_merge.sh      # Git post-merge hook → ingest merged PR body
├── examples/
│   └── sample_session.json # Example session payload for smoke tests
└── tests/
    └── smoke.py            # End-to-end: remember → recall → forget
```

## Setup

```bash
cd D:\codezzz\Claude\codex-prime
python -m venv .venv
source .venv/Scripts/activate   # Git Bash on Windows
pip install -r requirements.txt

# Confirm Cognee OSS is up
curl -s http://localhost:8000/api/v1/health | head -1

# Smoke test
python tests/smoke.py

# Run MCP server (stdio transport)
python -m codex_prime.mcp_server
```

## Registering with Claude Code

Add to your `.claude/settings.json`:

```json
{
  "mcpServers": {
    "codex-prime": {
      "command": "python",
      "args": ["-m", "codex_prime.mcp_server"],
      "cwd": "D:\\codezzz\\Claude\\codex-prime"
    }
  },
  "hooks": {
    "SessionEnd": [
      {
        "matcher": "*",
        "hooks": [
          { "type": "command", "command": "python D:\\codezzz\\Claude\\codex-prime\\hooks\\session_end.py" }
        ]
      }
    ]
  }
}
```

## Cognee OSS patches applied

To make Bedrock Opus 4.7 work with Cognee OSS 1.2.2 + instructor 1.15+, three changes were applied to [cognee-oss/](../cognee-oss/):

1. **[Bedrock adapter](../cognee-oss/cognee/infrastructure/llm/structured_output_framework/litellm_instructor/llm/bedrock/adapter.py)** — bind `model=` via `functools.partial(litellm.acompletion, model=..., custom_llm_provider='bedrock')` before handing to `instructor.from_litellm`, and add a `response_model is str` shortcut so `generate_completion(str)` skips instructor entirely.
2. **[.env](../cognee-oss/.env)** — set `LLM_INSTRUCTOR_MODE=anthropic_json`. `bedrock_json` and `bedrock_tools` both trip litellm's OpenAI-shape validator; `anthropic_json` is the only mode that survives the round-trip.
3. **In-container deps**: `pip install --upgrade botocore boto3 s3fs` in the running container to fix the `DocumentModifiedShape` import + the `s3fs`-triggered import path in `resolve_data_directories.py`.

Verified live: `remember() → cognify → recall()` returns a graph-grounded answer with data_id + chunk_id citations for `codex_prime__auth-svc`.

## Env

`.env` is read by `codex_prime.cognee_client`. Defaults:

```
COGNEE_URL=http://localhost:8000
CODEX_DATASET_PREFIX=codex_prime
```

The dataset per repo is `<CODEX_DATASET_PREFIX>__<repo-slug>`.
