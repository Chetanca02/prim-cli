# prim: Design

Status: **Approved** (baseline for the specs in [specs/](../specs/README.md)).
Detailed behavior lives in the specs; when a spec and this document disagree, the spec wins and this document gets updated.
How the code is tested is in [testing.md](testing.md).

---

## 1. Naming

### Umbrella term: Agent Primitives
Agents, skills, steering/instructions and hooks together are called **Agent Primitives** ("primitives" for short).

- The ecosystem already uses the term: GitHub's context-engineering guidance calls instructions, prompts and chat modes "agentic primitives", and Microsoft's APM (Agent Package Manager) uses it too.
- It is neutral across tools. "Steering" is Kiro's word; "instructions"/"rules" is the Copilot, Cursor and Claude wording.
- Vocabulary inside the tool:
  - **primitive**: one item, e.g. the `pdf-tools` skill.
  - **primitive type**: `agent`, `skill`, `steering`, `hook`.
  - **workspace**: a Git repo containing primitives and a `prim.yaml`.

Rejected alternatives: "Agent Context" (too vague, hooks are not context), "Agent Config" (does not cover skills or agents), "Agentware" (not an established term).

### CLI name
`prim` (PyPI package `prim-cli`).

---

## 2. Goals

1. **Version control.** Every primitive is tracked in Git with per-primitive history, diff and restore.
2. **Versioning.** Each primitive has its own semver version, changelog and Git tags.
3. **Collaboration.** Branches, PRs (including from forks), owner review, sync, and checks that run before merge.
4. **Distribution (later phase).** Install versioned primitives from other repos and deploy them in each AI tool's native format.

### Non-goals (for now)
- Hosting a registry or server. Git remotes are the only backend.
- Running agents or hooks. `prim` manages files; tools execute them.
- Setting branch protection or repo permissions automatically.

---

## 3. Tech stack

| Concern | Choice | Reason |
|---|---|---|
| Language | Python 3.10+ | Requested |
| Packaging | `pyproject.toml` + hatchling, console script `prim` | Standard, simple |
| CLI | Typer | Typed commands, good help output |
| Output | Rich | Tables, diffs, colors |
| Parsing | PyYAML | Frontmatter, `prim.yaml`, `HOOK.yaml` |
| Validation | pydantic v2 | Schemas per primitive type |
| Semver | Own small module | npm-style ranges (`^`, `~`) are not supported by `packaging`, which follows PEP 440 |
| Git | System `git` via one `subprocess` wrapper | Exact Git behavior, uses the user's existing SSH/credential setup, no GitPython |
| GitHub | `gh` CLI, optional | PR creation, forks, reviews. Without it, `prim` prints URLs and manual steps |
| Tests | pytest with real temporary Git repos and a bare repo as remote | Tests real behavior |

---

## 4. Workspace layout

```
my-primitives/
├── prim.yaml                 # workspace manifest
├── prim.lock                 # installed primitives (distribution phase)
├── agents/<name>/AGENT.md
├── skills/<name>/SKILL.md    # + any resource files (scripts/, references/, ...)
├── steering/<name>/STEERING.md
├── hooks/<name>/HOOK.yaml    # + scripts it runs
└── .prim/                    # local, git-ignored: cache, installed copies
```

Every primitive folder may contain a `CHANGELOG.md` and any other files; all files in the folder belong to that primitive.

- **Reference syntax:** `type/name[@version|range]`, e.g. `skill/pdf-tools@1.2.0`, `agent/code-reviewer@^2`.
- **Tag scheme:** annotated tags `type/name@vX.Y.Z`, e.g. `skill/pdf-tools@v1.2.0`. One repo, many independently released primitives.
- **Source of truth for version:** the `version` field in the primitive's frontmatter. A release tag must point at a commit where that field equals the tag's version.

Exact formats: [spec 001](../specs/001-workspace-and-primitive-format.md).

---

## 5. Commands

Common to all commands (details in spec 002 §2.5–2.6):
- `-h`/`--help` on every command and subcommand; `prim help <command>` is an alias.
- `-n`/`--dry-run` on every command that changes files, Git or remote state: prints the planned actions and writes nothing. Commands marked **(dry-run)** below accept it; the others are read-only and reject it.

### Workspace and authoring
| Command | Purpose |
|---|---|
| `prim init [--platform claude,kiro,cursor,copilot] [--remote URL] [--collab]` | Create workspace dirs and `prim.yaml` (records the chosen platforms), `git init`, optional remote, optional GitHub guardrail files **(dry-run)** |
| `prim new <type> <name>` | Scaffold a primitive from a template at version `0.1.0` **(dry-run)** |
| `prim list [--type T] [--json]` | Primitives with version, last release, changed state |
| `prim show <ref>` | Metadata, dependencies, versions, files |
| `prim validate [ref] [--strict]` | Schema, naming, dependency and hook-script checks; non-zero exit on failure |

### Version control
| Command | Purpose |
|---|---|
| `prim status` | Primitives changed since their last release, plus uncommitted changes |
| `prim diff <ref> [--from V] [--to V]` | Diff of one primitive between versions, or working tree vs. latest release |
| `prim log <ref>` | Commits touching that primitive's folder |
| `prim versions <ref>` | Released versions with dates and changelog summaries |
| `prim restore <ref>@<version>` | Restore one primitive's files from a release **(dry-run)** |
| `prim commit [ref...] -m MSG` | Stage only those primitives and commit with a Conventional Commit prefix **(dry-run)** |

### Versioning and releases
| Command | Purpose |
|---|---|
| `prim bump <ref> major\|minor\|patch [--pre rc]` | Update version and add a CHANGELOG entry **(dry-run)** |
| `prim bump <ref> --auto` | Pick bump level from Conventional Commits since last tag **(dry-run)** |
| `prim release <ref>\|--all-changed [--push]` | Validate, bump, changelog, commit, tag, optionally push **(dry-run)** |

### Collaboration
| Command | Purpose |
|---|---|
| `prim remote add/list` | Manage Git remotes **(dry-run)** |
| `prim propose <ref> -m MSG` | Branch, commit, push, open PR (for users with write access) **(dry-run)** |
| `prim contribute <ref> -m MSG` | Fork-based flow for outside contributors **(dry-run)** |
| `prim review <pr> [--approve\|--request-changes]` | Owner review: checkout, validate, per-primitive diff, risk flags **(dry-run)** |
| `prim fetch` | Fetch remote commits and tags without touching files **(dry-run)** |
| `prim outdated [--json] [--exit-code]` | Primitives with newer versions on the remote |
| `prim sync` | Pull with rebase, fetch tags, push **(dry-run)** |
| `prim hooks install` | Git pre-commit hook running `prim validate` **(dry-run)** |
| `prim ci` | Validate all, check changed primitives were bumped, check tags match frontmatter |

### Distribution (later phase)
| Command | Purpose |
|---|---|
| `prim install <git-url>#<type>/<name>@<range>` | Install from a remote repo at a resolved tag; record in `prim.lock` **(dry-run)** |
| `prim update [ref]` | Re-resolve ranges, update lock **(dry-run)** |
| `prim changelog <ref> --from V --to V` | Read a primitive's changelog at a remote tag before upgrading |
| `prim deploy [--platform claude\|kiro\|cursor\|copilot]` | Write primitives in each platform's native format; defaults to `platforms` in `prim.yaml` **(dry-run)** |

---

## 6. Key workflows

### 6.1 Finding newer versions on the remote
New versions appear on the remote as tags, so checking for updates means comparing remote tags with local versions.

**Author workspace (you cloned the primitives repo)**
1. `prim fetch` runs `git fetch --tags --prune`. Files are not changed.
2. `prim outdated` compares each primitive's working-tree version with the highest remote tag, and reports whether the branch is behind its upstream.

   | Primitive | Local | Latest remote | Status |
   |---|---|---|---|
   | skill/pdf-tools | 1.2.0 | 1.4.0 | behind (minor) |
   | agent/reviewer | 2.0.0 | 2.0.0 | up to date |
   | hook/lint | 0.3.0 | — | local only (unreleased) |

3. Review with `prim diff skill/pdf-tools --to 1.4.0` or `prim versions`, then `prim sync`.

**Consumer project (primitives installed from other repos)**
1. `prim outdated` reads `prim.lock` and runs `git ls-remote --tags <url> '<type>/<name>@v*'` per source repo, in parallel. No clone or download.
2. It reports **Current** (locked), **Wanted** (highest within the declared range) and **Latest** (highest overall).
3. It warns if a tag now points at a different commit than the lock records.
4. `prim update [ref]` moves to Wanted; `prim update ref@2.0.0 --major` goes past the range.

**Automatic notice**
- Results cached in `.prim/cache/remote-tags.json`, TTL `check_interval` in `prim.yaml` (default 24h).
- After `list`, `status` or `deploy`, a one-line notice: `3 primitives have newer versions — run 'prim outdated'`.
- Disabled with `--offline` or `PRIM_NO_UPDATE_CHECK=1`.
- CI: `prim outdated --json --exit-code` exits 1 when updates exist.

### 6.2 Outside contributors (fork → PR → owner review)
Contributors propose. Only owners/maintainers merge and release.

**Contributor: `prim contribute <ref> -m MSG`**
1. Checks push access (`gh api repos/:owner/:repo --jq .permissions.push`). Without write access, forks (`gh repo fork --remote`), making `origin` the fork and `upstream` the owner's repo.
2. Fetches `upstream`, creates `prim/<type>/<name>/<slug>` from `upstream/main`.
3. Runs `prim validate` on changed primitives; blocks on failure.
4. Does not change `version` or create tags. It suggests a bump level from Conventional Commits in the PR body. Owners can set `contributors_bump: true` in `prim.yaml` to require contributors to bump.
5. Commits (optional DCO `-s`), pushes to the fork, opens a PR with `gh pr create --repo <upstream> --base main` and a generated body: changed primitives, current → suggested version, validation results, checklist.
6. Without `gh`: prints fork and compare URLs and manual steps.
7. `prim contribute --update` rebases on `upstream/main` and pushes with `--force-with-lease`.

**Owner**
1. `prim review <pr>`: `gh pr checkout`, runs `prim validate` and `prim ci`, diffs each changed primitive against its last release, and flags risky changes:
   - hook `command` or script changes (code that runs on users' machines),
   - new `tools` / `allowed-tools` on agents or skills,
   - dependency changes.
2. `prim review <pr> --approve|--request-changes -m MSG` wraps `gh pr review`.
3. After merge: `prim release --all-changed --push` bumps (from the PR's suggestion or `--auto`), writes CHANGELOG entries crediting the PR author and number, tags and pushes. Consumers see it via `prim outdated`.

**Guardrails from `prim init --collab`**
- `.github/workflows/prim-ci.yml` running `prim ci` on PRs.
- `.github/CODEOWNERS` with owners per primitive folder; `prim new` can add entries.
- `.github/pull_request_template.md` and `CONTRIBUTING.md`.
- Documented (not automated): branch protection on `main` with required review and CI.

---

## 7. Platform mapping (later phase)

| Type | Claude Code | Kiro | Cursor | Copilot |
|---|---|---|---|---|
| agent | `.claude/agents/<name>.md` | `.kiro/agents/` | — | `.github/agents/` |
| skill | `.claude/skills/<name>/SKILL.md` | — | — | — |
| steering | merged into `CLAUDE.md` between managed markers | `.kiro/steering/<name>.md` | `.cursor/rules/<name>.mdc` | `.github/instructions/<name>.instructions.md` |
| hook | merged into `.claude/settings.json` `hooks` | `.kiro/hooks/<name>.kiro.hook` | — | — |

"—" means unsupported by that tool; `deploy` skips it with a warning. Exact mappings are verified against each tool's current docs in the deploy spec.

---

## 8. Code structure

```
prim-cli/
├── pyproject.toml
├── README.md
├── docs/
├── src/prim/
│   ├── cli.py              # Typer app
│   ├── commands/           # init, author, vcs, release, collab, distribute
│   ├── core/
│   │   ├── workspace.py    # find root, load prim.yaml
│   │   ├── primitive.py    # model, discovery, frontmatter read/write
│   │   ├── schema.py       # pydantic models per type
│   │   ├── refs.py         # parse type/name@range
│   │   ├── semver.py       # versions and ranges
│   │   ├── versioning.py   # bumps, conventional-commit analysis
│   │   ├── changelog.py
│   │   └── git.py          # subprocess wrapper
│   ├── adapters/           # claude, kiro, cursor, copilot
│   └── templates/
└── tests/
```

---

## 9. Phases

1. **Core:** init, new, list, show, validate, status, diff, log, versions, restore, commit, bump, release.
2. **Collaboration:** remote, fetch, outdated (author mode), sync, propose, contribute, review, hooks install, ci, guardrail files.
3. **Distribution:** install, update, lock, outdated (consumer mode), changelog, deploy adapters.

---

## 10. Assumptions

- One repo holds many primitives, each versioned independently.
- Source format is Markdown with YAML frontmatter (hooks: YAML).
- GitHub is the main collaboration host; any Git remote works for fetch/sync.
