# prim

A Git-backed command line tool for version control, versioning and collaboration on **Agent Primitives**: agents, skills, steering/instructions and hooks.

> Status: design phase. No code yet. See the documents below.

## Documents

| Document | What it covers |
|---|---|
| [docs/design.md](../docs/design.md) | Overall design: naming, goals, stack, layout, commands, workflows, phases |
| [specs/README.md](../specs/README.md) | Spec index, spec process and status of each spec |
| [docs/testing.md](../docs/testing.md) | Test layout, golden workspace, diagnostic mutations, coverage rules |

## In one paragraph

A *prim workspace* is a Git repo holding many primitives (`agents/`, `skills/`, `steering/`, `hooks/`). Each primitive has its own semantic version, changelog and Git tags (`skill/pdf-tools@v1.2.0`). `prim` wraps Git so you can diff, log, restore, bump and release one primitive at a time; propose changes as PRs (including from forks); find newer versions on the remote; and, later, install primitives from other repos and deploy them in the native format of Claude Code, Kiro, Cursor or GitHub Copilot.
