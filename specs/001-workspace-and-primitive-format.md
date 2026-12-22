# Spec 001: Workspace and primitive format

Status: **Approved**
Phase: 1
Depends on: —

## 1. Scope

Defines what is on disk, so every later command agrees on it:

- how a workspace is found, and the `prim.yaml` manifest,
- where primitives live and how they are discovered,
- the file format and fields for each primitive type,
- naming rules, version format and the reference syntax `type/name@range`,
- the release tag format.

Out of scope: command behavior (specs 002+), range resolution rules (004), `prim.lock` (007).

---

## 2. Workspace

### 2.1 Discovery
- A **workspace root** is the nearest directory, starting at the current directory and walking up, that contains `prim.yaml`.
- Discovery stops at the filesystem root. If none is found, commands that need a workspace fail with:
  `error: not a prim workspace (no prim.yaml found). Run 'prim init'.` and exit code `2`.
  **Error code: E200** (this error is distinct from E001 in spec 003).
- `--workspace PATH` (global option) or `PRIM_WORKSPACE` overrides discovery.
- The workspace root should be the Git repo root. If it is not, `prim validate` warns (`W001`), but it is allowed (monorepo subfolder).

### 2.2 `prim.yaml`

```yaml
schema: 1                     # required, integer; format version of this file
name: acme-primitives         # required; same naming rule as primitives (§4.1)
description: Acme's shared agents and skills   # optional
default_branch: main          # optional, default "main"
paths:                        # optional; folder per type, relative to root
  agent: agents
  skill: skills
  steering: steering
  hook: hooks
platforms: [claude, kiro]     # optional, default all; set by `prim init --platform` (spec 002 §3.1), used by deploy (spec 008)
release:
  contributors_bump: false    # optional, default false (spec 006)
  sign_tags: false            # optional, default false; use `git tag -s`
updates:
  check_interval: 24h         # optional, default 24h; "0" disables the notice (spec 005)
```

Rules:
- Unknown top-level keys: warning `W002` (error with `--strict`). Keys starting with `x-` are always allowed and ignored.
- `schema` greater than what this version of `prim` supports: error `E001` ("upgrade prim").
- `platforms` values must be `claude`, `kiro`, `cursor` or `copilot`: else error `E004`. Omitted or empty means all.
- Duration format for `check_interval`: integer followed by `m`, `h` or `d`, or `0`.

### 2.3 Other workspace files
| Path | Committed | Purpose |
|---|---|---|
| `prim.yaml` | yes | Manifest |
| `prim.lock` | yes | Installed primitives (spec 007) |
| `.prim/` | no (`prim init` adds it to `.gitignore`) | Cache, installed copies, temp files |
| `.gitattributes` | yes | `prim init` sets `* text=auto eol=lf` so diffs are stable across OSes |

---

## 3. Primitives on disk

### 3.1 Location
A primitive is a folder `<paths[type]>/<name>/` containing its **entry file**:

| Type | Folder (default) | Entry file | Format |
|---|---|---|---|
| `agent` | `agents/` | `AGENT.md` | YAML frontmatter + Markdown body (system prompt) |
| `skill` | `skills/` | `SKILL.md` | YAML frontmatter + Markdown body (instructions) |
| `steering` | `steering/` | `STEERING.md` | YAML frontmatter + Markdown body (guidance) |
| `hook` | `hooks/` | `HOOK.yaml` | YAML only |

- Everything inside the folder belongs to the primitive (scripts, references, assets, `CHANGELOG.md`). Releases, diffs, restores and installs operate on the whole folder.
- Nested primitives are not allowed: a primitive folder may not contain another entry file of any type in a subfolder (`E010`).
- A folder under a type directory without an entry file: warning `W010`, otherwise ignored.
- Files directly in a type directory (e.g. `skills/README.md`) are ignored.

### 3.2 Consistency rules
- Folder name must equal the `name` field (`E011`).
- `type` field must equal the folder's type (`E012`).
- `(type, name)` is unique by construction (one folder per name per type). The same name may exist under different types (`skill/review` and `agent/review` are distinct).

### 3.3 Frontmatter parsing
- Markdown entry files must start with `---\n`, followed by YAML, followed by `---\n`. Missing or malformed frontmatter: `E020`.
- YAML must be a mapping. Parsed with a safe loader; anchors and custom tags are rejected.
- When `prim` writes frontmatter (e.g. `bump`), it preserves key order and the body byte-for-byte, and changes only the keys it owns.

---

## 4. Common fields

All types share these fields:

| Field | Required | Type | Rule |
|---|---|---|---|
| `name` | yes | string | §4.1 |
| `type` | yes | enum | `agent` \| `skill` \| `steering` \| `hook` |
| `version` | yes | string | §4.2 |
| `description` | yes | string | 1–1024 chars, single line recommended. Tools use it to decide when to load the primitive |
| `tags` | no | list[string] | each matches §4.1 naming rule |
| `authors` | no | list[string] | `"Name <email>"` or a GitHub handle `@user` |
| `license` | no | string | SPDX identifier, e.g. `MIT` |
| `depends` | no | list[string] | primitive references with ranges (§5), e.g. `skill/pdf-tools@^1.2` |
| `platforms` | no | list[enum] | limit this primitive to some platforms: `claude`, `kiro`, `cursor`, `copilot`. Default: the workspace's `platforms`. A value not in the workspace list: `W031` |
| `x-*` | no | any | extension fields, ignored by `prim`, preserved on write |

Unknown fields that don't start with `x-`: warning `W030` (error with `--strict`). This lets tool-specific fields pass through without blocking.

### 4.1 Names
- Regex: `^[a-z0-9]+(-[a-z0-9]+)*$` (lowercase kebab-case), length 1–64 (`E030` if violated).
- Reserved: `prim`, `all`, `none` (`E031`).

### 4.2 Versions
- [Semantic Versioning 2.0.0](https://semver.org): `MAJOR.MINOR.PATCH[-PRERELEASE][+BUILD]`, no leading `v` in frontmatter.
- New primitives start at `0.1.0`.
- Build metadata (`+...`) is allowed but ignored for ordering and not allowed in tags (`E032`).

---

## 5. References

Grammar:

```
ref      = type "/" name [ "@" selector ]
type     = "agent" | "skill" | "steering" | "hook"
selector = version | range | "latest"
```

- `version`: an exact semver, optional leading `v` accepted (`1.2.0`, `v1.2.0`).
- `range` (resolution rules defined in spec 004): `^1.2`, `~1.2.3`, `>=1.0 <2.0`, `1.x`, `*`.
- No selector means "the working tree" for authoring commands and `latest` for install commands.
- Shorthand: if `name` is unique across types in the workspace, `type/` may be omitted on the command line (`prim show pdf-tools`). Ambiguous shorthand: error `E040` listing the candidates. Shorthand is never allowed in files (`depends`, `prim.lock`).

Examples: `skill/pdf-tools`, `skill/pdf-tools@1.2.0`, `agent/code-reviewer@^2`, `hook/lint-on-save@latest`.

---

## 6. Type-specific fields

### 6.1 Agent (`AGENT.md`)
Body: the agent's system prompt (required, non-empty, `E050`).

| Field | Required | Type | Notes |
|---|---|---|---|
| `model` | no | string | Free-form model ID; adapters map or drop it |
| `tools` | no | list[string] | Tool names the agent may use. Omitted = tool's default |
| `skills` | no | list[string] | References to skills, e.g. `skill/pdf-tools`. Must also appear in `depends` with a range (`W051` if missing) |

```markdown
---
name: code-reviewer
type: agent
version: 1.0.0
description: Reviews diffs for bugs, security issues and style.
model: claude-sonnet
tools: [read, grep, bash]
skills: [skill/pdf-tools]
depends: [skill/pdf-tools@^1.2]
---
You are a careful senior code reviewer...
```

### 6.2 Skill (`SKILL.md`)
Body: the skill's instructions (required, non-empty). Resource files sit next to it.

| Field | Required | Type | Notes |
|---|---|---|---|
| `allowed-tools` | no | list[string] | Tools the skill may use |
| `triggers` | no | list[string] | Phrases or situations that should load the skill; used by tools that support it, otherwise folded into `description` on deploy |

Relative links in the body (e.g. `scripts/extract.py`) must point to files inside the folder (`E060` if missing or outside).

### 6.3 Steering (`STEERING.md`)
Body: the guidance text (required, non-empty).

| Field | Required | Type | Notes |
|---|---|---|---|
| `inclusion` | no | enum | `always` (default), `fileMatch`, `manual`, `auto` |
| `globs` | if `inclusion: fileMatch` | list[string] | Glob patterns relative to the project root (`E070` if missing) |

- `auto` means the tool decides from `description` (Kiro "auto", Cursor "agent requested").
- `globs` given with a different `inclusion`: warning `W071`, ignored.

### 6.4 Hook (`HOOK.yaml`)
No Markdown body; the whole file is YAML.

| Field | Required | Type | Notes |
|---|---|---|---|
| `event` | yes | enum | Tool-neutral event (table below) |
| `matcher` | no | string | Tool events: regex on tool name. `file_saved`: glob. Other events: not allowed (`E080`) |
| `action` | yes | mapping | Exactly one of `command` or `prompt` (`E081`) |
| `action.command` | — | string | Shell command. Paths starting with `./` are relative to the hook folder and must exist (`E082`) and be executable on POSIX (`W083`) |
| `action.prompt` | — | string | Text sent to the agent (supported by Kiro; other targets skip with a warning) |
| `timeout` | no | integer | Seconds, 1–600, default 60 |

Events:

| `event` | Meaning |
|---|---|
| `session_start` | Agent session starts |
| `user_prompt_submit` | User sends a prompt |
| `pre_tool_use` | Before a tool runs (can block, where supported) |
| `post_tool_use` | After a tool runs |
| `file_saved` | A file is saved/edited |
| `stop` | Agent finishes its turn |

```yaml
name: lint-on-save
type: hook
version: 0.3.0
description: Run ruff on saved Python files.
event: file_saved
matcher: "**/*.py"
action:
  command: ./run.sh
timeout: 30
```

Mapping these events to each tool's native names is defined in spec 008; an event a target doesn't support is skipped with a warning at deploy time.

---

## 7. Release tags

- Format: `<type>/<name>@v<version>`, e.g. `skill/pdf-tools@v1.2.0`, `agent/code-reviewer@v2.0.0-rc.1`.
- Annotated tags only; lightweight tags matching the pattern are reported by `prim validate` (`W090`) and ignored by version listings.
- Invariant: at the tagged commit, the primitive's `version` field equals the tag's version (`E091`, checked by `prim ci`).
- Tags matching `*/*@v*` that do not parse (unknown type, bad name or version) are ignored with warning `W092`.

---

## 8. Errors and exit codes

- Diagnostics have a stable code (`E###` error, `W###` warning), a primitive reference, a file path and, where possible, a line number:
  `skills/pdf-tools/SKILL.md:3  E011  folder name 'pdf-tools' does not match name 'pdf-tool'`
- `--strict` turns warnings into errors.
- Exit codes used across prim: `0` OK, `1` validation/check failed, `2` usage or workspace error, `3` Git error, `4` network/remote error.

---

## 9. Acceptance criteria

1. Workspace is found from any subdirectory; `--workspace` and `PRIM_WORKSPACE` override it; missing workspace exits `2`.
2. A workspace with one valid primitive of each type, matching the examples above, validates with no diagnostics.
3. Each error code in this spec has a fixture that produces exactly that code.
4. Custom `paths` in `prim.yaml` are honored for discovery.
5. Reference parser accepts every example in §5 and rejects: uppercase names, unknown types, `@` with an empty selector, `v` prefix on ranges (`@v^1`).
6. Ambiguous shorthand returns `E040` listing both candidates.
7. Rewriting a primitive's `version` preserves all other bytes in the file (key order, comments in YAML, body).
8. Tag parser round-trips `type/name@vX.Y.Z[-pre]` and rejects build metadata.

---

## 10. Decisions

Resolved in review (all proposed defaults accepted):

1. **Entry file names:** `AGENT.md`, `SKILL.md`, `STEERING.md`, `HOOK.yaml`. `SKILL.md` stays identical to the Claude skills format, so a skill folder works in Claude Code as-is.
2. **Steering folder:** `steering/` by default; `paths.steering` can change it.
3. **Hook `prompt` actions:** kept in v1. Targets that don't support them skip the hook with a warning at deploy time (spec 008).
4. **Unknown fields:** warning (`W002`, `W030`) by default; error with `--strict`.
5. **Workspace not at Git root:** allowed with warning `W001`.
