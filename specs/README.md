# Specs

Each spec defines one area precisely enough to implement and test. Specs are reviewed one at a time; a spec is implemented only after it is **Approved**.

## Process

1. **Draft**: written and open for review.
2. **Approved**: review comments resolved; ready to implement.
3. **Implemented**: code and tests merged; the spec matches the code.

Each spec has: scope, definitions/formats, behavior, errors, acceptance criteria (which become tests), and open questions.

## Index

| # | Spec | Phase | Depends on | Status |
|---|---|---|---|---|
| 001 | [Workspace and primitive format](001-workspace-and-primitive-format.md) | 1 | — | Approved |
| 002 | [Authoring commands: `init`, `new`, `list`, `show`, `validate`](002-authoring-commands.md) | 1 | 001 | Approved |
| 003 | [Git wrapper and version control: `status`, `diff`, `log`, `versions`, `restore`, `commit`](003-git-wrapper-and-version-control.md) | 1 | 001 | Approved |
| 004 | [Versioning and releases: semver, ranges, `bump`, `release`, changelog, tags](004-versioning-and-releases.md) | 1 | 001, 003 | Approved |
| 005 | [Remote sync and update discovery: `remote`, `fetch`, `outdated`, `sync`, update cache](005-remote-sync-and-update-discovery.md) | 2 | 003, 004 | Draft |
| 006 | [Collaboration: `propose`, `contribute`, `review`, `ci`, `hooks install`, guardrail files](006-collaboration.md) | 2 | 004, 005 | Draft |
| 007 | [Distribution: `install`, `update`, `prim.lock`, consumer `outdated`, `changelog`](007-distribution.md) | 3 | 004, 005 | Draft |
| 008 | [Deploy adapters: Claude Code, Kiro, Cursor, Copilot](008-deploy-adapters.md) | 3 | 001, 007 | Draft |
