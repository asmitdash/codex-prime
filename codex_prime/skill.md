# SKILL.md — Codex Prime baseline

This is the default SKILL.md that Codex Prime installs into a repo the
first time it ingests a session. Override the per-repo values inline —
Codex Prime re-ingests SKILL.md whenever it changes.

## Repo conventions

- **Naming**: TODO — describe naming style (snake_case Python, camelCase TS, etc.)
- **Testing style**: TODO — pytest / vitest / cargo test; where fixtures live
- **Deploy pattern**: TODO — Vercel / Bedrock / Docker; what "prod" means

## What counts as a Decision

A change in this repo counts as a "Decision" worth recording when at least
one of these is true:

- It rejects an alternative that was seriously considered
- It closes an incident (bug, outage, regression)
- It changes a public interface or migration policy
- It's motivated by a compliance / security constraint

Trivial changes (typo fixes, dependency bumps with no code effect,
formatting) are ingested with `outcome: "cosmetic"` and downweighted at
recall time.

## What counts as an Incident

- A GitHub / Linear issue with `bug` or `regression` labels
- A production event referenced by date or postmortem doc
- A test failure that stayed red > 24h

## What recall should surface first

When multiple sessions/PRs match the query, prefer:

1. The most recent Decision that touched the same Module
2. PRs that closed Incidents on the same Module
3. Rejected Alternatives with matching keywords in the Rejection

## What recall should NOT surface

- Sessions with outcome `abandoned` (mid-session bailouts) unless the
  query is explicitly about "what did we try first?"
- Sessions from engineers who have been offboarded
