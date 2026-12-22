# Spec 002: Authoring commands

Status: **Approved**
Phase: 1
Depends on: 001

## 1. Scope

The commands an author uses to create and inspect primitives locally, with no remote:

- `prim init`: create a workspace,
- `prim new`: scaffold a primitive,
- `prim list`: list primitives,
- `prim show`: inspect one primitive,
- `prim validate`: check the workspace against spec 001.

Also defines the global CLI conventions (options, output, `--json`) that every later command follows.

Out of scope: Git history and release state beyond what `list`/`show` read (003, 004), `init --remote` and `--collab` behavior (005, 006).

---

## 2. Global CLI conventions

### 2.1 Global options
Accepted by every command, before or after the subcommand:

| Option | Env | Meaning |
|---|---|---|
| `--workspace PATH` | `PRIM_WORKSPACE` | Workspace root; skips discovery (001 §2.1) |
| `--json` | — | Machine-readable output on stdout (§2.3) |
| `--strict` | `PRIM_STRICT=1` | Warnings become errors |
| `-q`, `--quiet` | — | Only errors on stderr |
| `-v`, `--verbose` | — | Debug detail on stderr, including Git commands run |
| `--no-color` | `NO_COLOR` | Disable color. Color is also off when stdout is not a TTY |
| `--version` | — | Print `prim <version>` and exit `0` |
| `-h`, `--help` | — | Print help for the root or the given subcommand and exit `0` (§2.6) |

Per-command option, accepted only by commands that change state (§2.5):

| Option | Env | Meaning |
|---|---|---|
| `-n`, `--dry-run` | `PRIM_DRY_RUN=1` | Report what would change; write nothing |

### 2.2 Output streams
- Results go to **stdout**; diagnostics, progress and prompts go to **stderr**. Piping `prim list` never mixes in warnings.
- Diagnostic line format is from 001 §8. Paths are relative to the workspace root, using `/` on every OS.
- Commands never prompt when stdin is not a TTY or `--yes` is given; missing required input is then a usage error (exit `2`).

### 2.3 JSON output
- `--json` prints exactly one JSON document to stdout, even on failure. Exit codes are unchanged.
- Every document has `"schema": 1`. Fields may be added in minor releases of `prim`; never renamed or removed without bumping `schema`.
- Diagnostics in JSON:

```json
{ "code": "E011", "severity": "error", "ref": "skill/pdf-tool",
  "path": "skills/pdf-tools/SKILL.md", "line": 3,
  "message": "folder name 'pdf-tools' does not match name 'pdf-tool'" }
```

### 2.4 Exit codes
As in 001 §8: `0` OK, `1` check failed, `2` usage/workspace error, `3` Git error, `4` network error. Unexpected exceptions print a one-line message (full traceback with `-v`) and exit `70`.

### 2.5 Dry run
Applies to every command that writes files, Git state or remote state.

**Which commands accept it** (full list in design §5):
- Accept: `init`, `new` (this spec); `restore`, `commit` (003); `bump`, `release` (004); `remote add`, `fetch`, `sync` (005); `propose`, `contribute`, `review --approve/--request-changes`, `hooks install` (006); `install`, `update`, `deploy` (later).
- Read-only commands (`list`, `show`, `validate`, `status`, `diff`, `log`, `versions`, `outdated`, `ci`, `remote list`, `changelog`) do not accept `--dry-run`: passing it is a usage error (exit `2`, "`<command>` makes no changes; --dry-run does not apply"). `PRIM_DRY_RUN=1` is ignored by them, so a script can set it once.

**Guarantees** under `--dry-run`:
1. No change to the working tree, index, `.git/` (refs, config, hooks), `prim.lock`, or any remote. No PR, fork, review or comment is created.
2. Network access is read-only. Commands that would fetch use `git ls-remote` (or the forge's read API) instead, so local refs stay unchanged.
3. All checks run as in a real run (validation, preconditions, conflict detection). If the real run would fail, the dry run fails with the same diagnostics and exit code.
4. No prompts. Values that would be prompted for use the non-interactive default (e.g. the placeholder description in `prim new`), shown as such in the plan.
5. Same inputs on the same state produce the same plan as the real run would carry out.

**Output.** A plan on stdout, one action per line, in execution order:

```
would create  skills/pdf-tools/SKILL.md
would modify  .gitignore            (+ .prim/)
would run     git init -b main
Dry run: 3 actions, nothing written.
```

Verbs: `create`, `modify`, `delete`, `run` (Git or hook commands), `tag`, `push`, `open-pr`, `comment`. With `-v`, `modify` lines also print a unified diff. The summary line goes to stderr.

JSON:
```json
{ "schema": 1, "dry_run": true,
  "actions": [
    { "op": "create", "path": "skills/pdf-tools/SKILL.md" },
    { "op": "modify", "path": ".gitignore", "diff": "+.prim/\n" },
    { "op": "run", "command": ["git", "init", "-b", "main"] } ],
  "diagnostics": [] }
```

**Implementation rule.** Commands build a list of actions first and then either print it or execute it; there is one code path for planning, so the dry run cannot drift from the real run. Executors are the only code allowed to write.

### 2.6 Help
- `-h`/`--help` works on the root (`prim --help`), every command (`prim new --help`) and every nested command (`prim remote add --help`). `prim help <command ...>` is an alias.
- Help wins over everything else on the line: it is printed even when other arguments are missing or invalid, outside a workspace, and without `git` installed. It goes to stdout and exits `0`.
- Every command's help contains, in this order:
  1. **Usage** line with arguments and options.
  2. **Summary**: one sentence, also used in the root command list.
  3. **Arguments** and **Options**, each with type, default and env var where one exists. Global options appear in a separate group.
  4. **Examples**: at least two, including one with `--dry-run` for commands that accept it.
  5. **Exit codes** that the command can return.
  6. **See also**: related commands.
- Root help groups commands as in design §5 (Workspace and authoring, Version control, …) and lists the global options.
- Help text comes from the command's definition (docstring and option metadata), not a separate file, so it cannot fall out of date. Width follows the terminal; plain text when not a TTY or with `--no-color`.
- Unknown command: exit `2` with "Did you mean …?" (up to three suggestions) and a pointer to `prim --help`.

---

## 3. `prim init`

```
prim init [PATH] [--name NAME] [--platform NAME[,NAME...]] [--no-git] [--force] [--dry-run]
```

Creates a workspace in `PATH` (default: current directory).

Behavior:
1. If `PATH/prim.yaml` exists: error `E101` ("already a prim workspace"), exit `2`, unless `--force`, which only adds missing files and never overwrites existing ones.
2. Writes `prim.yaml` with `schema: 1`, `name` (from `--name`, else the folder name normalized to kebab-case; invalid result → `E102` asking for `--name`), `default_branch: main`, and `platforms` (§3.1) when chosen. Other optional keys are omitted so defaults apply.
3. Creates `agents/`, `skills/`, `steering/`, `hooks/`, each with a `.gitkeep`.
4. Appends `.prim/` to `.gitignore` (creates it if needed; no duplicate line).
5. Writes `.gitattributes` with `* text=auto eol=lf` if absent; if present and missing that line, appends it.
6. Unless `--no-git`: if `PATH` is not inside a Git repo, runs `git init -b <default_branch>`. If it is inside a repo whose root differs from `PATH`, prints `W001` and continues. Does not commit.
7. Prints the created files and the next step: `prim new skill <name>`.

`git` not on `PATH` and `--no-git` not given: error `E103`, exit `3`. Nothing is written before this check.

`--dry-run`: runs checks 1, the `git` check and the platform check, then prints the files it would create or append to and the `git init` it would run. `PATH` does not have to exist; if it doesn't, the plan starts with `would create  <PATH>/`. With `--force`, only the missing files appear in the plan. No platform prompt; uses `--platform` or the default (all).

### 3.1 Platforms
The AI tools this workspace's primitives are written for. Stored in `prim.yaml` as `platforms` (001 §2.2) and used as the default for `prim deploy` (008).

| Value | Tool |
|---|---|
| `claude` | Claude Code |
| `kiro` | Kiro |
| `cursor` | Cursor |
| `copilot` | GitHub Copilot |
| `all` | Every supported platform, including ones added in later versions |

- `--platform` takes a comma-separated list and can be repeated: `--platform claude,kiro` equals `--platform claude --platform kiro`. Duplicates are dropped; order is kept as given.
- Unknown value: error `E104` with "Did you mean …?" and the list above, exit `2`. Nothing is written.
- `all`, alone or mixed with other values, means the key is omitted from `prim.yaml` (omitted = all).
- Not given, on a TTY without `--yes`: prompts on stderr:
  ```
  Platforms (comma-separated: claude, kiro, cursor, copilot) [all]:
  ```
  Empty input = all. Invalid input repeats the prompt with the error, up to three times, then exits `2`.
- Not given, otherwise (no TTY, `--yes`, `--dry-run`): all.
- `init` only records the choice. It does not create `.claude/`, `.kiro/`, `.cursor/` or `.github/` files; `prim deploy` does that (008).
- With `--force` on an existing workspace, `prim.yaml` is not rewritten; a given `--platform` prints `W102` ("prim.yaml exists; edit 'platforms' there") and is ignored.
- Change later by editing `prim.yaml`; `prim validate` checks the values (`E004` for an unknown platform).

Flags reserved for later specs: `--remote URL` (005), `--collab` (006). Until implemented they fail with exit `2` and "not yet supported".

---

## 4. `prim new`

```
prim new <type> <name> [--description TEXT] [--from REF] [--force] [--dry-run]
```

Scaffolds `<paths[type]>/<name>/` with an entry file at version `0.1.0`.

Behavior:
1. `type` must be one of the four types; `name` must pass 001 §4.1 (`E030`/`E031`).
2. Folder exists: error `E110`, exit `1`. `--force` is not allowed to overwrite a folder that contains an entry file; it only fills in a missing entry file.
3. `description`: from `--description`; else prompt on a TTY (§4.2); else the placeholder `TODO: describe when to use this <type>.`, which `prim validate` reports as `W111`.
4. Writes the template for the type (§4.1). Frontmatter keys appear in the order: `name`, `type`, `version`, `description`, then type-specific keys.
5. `--from REF` copies an existing primitive in the workspace (any type-compatible ref, working tree) to the new name, resets `version` to `0.1.0`, rewrites `name`, and drops its `CHANGELOG.md`. Different type than `<type>`: `E112`.
6. Runs `validate` on the new primitive and prints its path. The result must have no errors (warnings allowed, e.g. `W111`).

`--dry-run`: performs checks 1, 2 and 5 and validates the generated content in memory, then prints each file it would create (with `-v`, its full content). Does not prompt for the description; uses `--description` or the placeholder and reports `W111`.

### 4.1 Templates

`AGENT.md`
```markdown
---
name: <name>
type: agent
version: 0.1.0
description: <description>
tools: []
---
You are <describe the agent's role>.
```

`SKILL.md`
```markdown
---
name: <name>
type: skill
version: 0.1.0
description: <description>
---
# <Name>

## When to use

## Steps
```

`STEERING.md`
```markdown
---
name: <name>
type: steering
version: 0.1.0
description: <description>
inclusion: always
---
# <Name>
```

`HOOK.yaml` plus an executable `run.sh` (`#!/usr/bin/env sh`, `exit 0`):
```yaml
name: <name>
type: hook
version: 0.1.0
description: <description>
event: post_tool_use
action:
  command: ./run.sh
timeout: 60
```

Templates are built into `prim`. Workspace-level custom templates are deferred (§9 Q2).

---

### 4.2 Description prompt

Shown only when all of these hold: `--description` was not given, stdin and stderr are TTYs, and neither `--yes`, `--json` nor `--dry-run` is set. Otherwise the placeholder is used without asking.

```
$ prim new skill pdf-extract
Description (when should an agent use this skill?): Extract text and tables from PDF files.
Created skills/pdf-extract/SKILL.md (skill/pdf-extract@0.1.0)
```

- The prompt is written to stderr; the answer is read as one line from stdin and trimmed.
- Empty answer (just Enter): use the placeholder and print a hint `add a description later; prim validate will warn (W111)`.
- An answer that breaks the description rules in 001 is rejected with the diagnostic message and asked again, up to 3 times; then the command exits `2` and writes nothing.
- Ctrl-C or end of input (Ctrl-D): exit `130`, nothing is written.
- Nothing is written to disk until the answer is accepted, so cancelling never leaves a half-created folder.

---

## 5. `prim list`

```
prim list [--type T] [--tag TAG] [--changed] [--json]
```

Lists primitives in the working tree, sorted by type (agent, skill, steering, hook) then name.

Columns:

| Column | Source |
|---|---|
| `REF` | `type/name` |
| `VERSION` | `version` in the working tree |
| `RELEASED` | Highest release tag version (001 §7), or `-` |
| `STATE` | `clean`, `modified` (files differ from the last release tag), `unreleased` (no tag yet), `invalid` (has validation errors) |
| `DESCRIPTION` | Truncated to terminal width (full in JSON) |

- `RELEASED` and `STATE` need Git; outside a repo they show `-` and `STATE` is only `invalid` or `-`.
- `--type` and `--tag` filter; `--changed` keeps only `modified` and `unreleased`.
- Invalid primitives are still listed so the author can find them. `list` itself exits `0` even when some are invalid; use `validate` to fail.
- JSON: `{"schema":1,"primitives":[{"ref","type","name","version","released","state","description","path","tags"}]}`.
- Empty workspace prints `No primitives. Create one with: prim new <type> <name>` to stderr and exits `0`.

---

## 6. `prim show`

```
prim show <ref> [--json]
```

- `ref` may use shorthand (001 §5); a selector is not allowed here (`E120`; use `prim versions` in spec 003 for history).
- Not found: `E121`, exit `1`, with up to three close-name suggestions.

Output sections:
1. **Header:** ref, version, description, path.
2. **Metadata:** all common and type-specific fields present, in file order; `x-*` fields under "Extensions".
3. **Dependencies:** each `depends` entry and whether it exists in the workspace and which local version satisfies the range (range rules from spec 004; until then, only presence is checked).
4. **Used by:** primitives in the workspace whose `depends` reference this one.
5. **Releases:** up to the 5 most recent tags with dates, or "none".
6. **Files:** all files in the folder with sizes, entry file first.
7. **Diagnostics:** any validation findings for this primitive.

JSON contains the same sections as keys: `primitive`, `fields`, `depends`, `used_by`, `releases`, `files`, `diagnostics`.

---

## 7. `prim validate`

```
prim validate [ref ...] [--strict] [--changed] [--json]
```

Checks primitives and the workspace against every rule in spec 001.

Scope:
- No refs: whole workspace, including `prim.yaml` and tag checks.
- Refs: only those primitives, plus workspace checks that affect them.
- `--changed`: only primitives with `STATE` `modified` or `unreleased` (used by the pre-commit hook in spec 006).

Checks (codes from 001 unless listed):
- `prim.yaml` schema and keys (`E001`, `W002`), workspace at Git root (`W001`).
- Layout and nesting (`E010`, `W010`), name/type consistency (`E011`, `E012`).
- Frontmatter and fields (`E020`, `W030`, `E031`, `E032`), required body (`E050`).
- References in `depends` and `skills` parse and exist in the workspace or `prim.lock` (`E130` unresolved dependency); `W051`.
- Dependency cycles across `depends` (`E131`, listing the cycle).
- Skill relative links (`E060`), steering (`E070`, `W071`), hooks (`E080`–`E082`, `W083`).
- Placeholder description (`W111`).
- Release tags (`W090`, `E091` only for tags on `HEAD`, `W092`).

Output:
- Diagnostics sorted by path then line, then a summary: `3 primitives checked, 1 error, 2 warnings`.
- Exit `0` if no errors (warnings allowed unless `--strict`), `1` otherwise.
- Validation never modifies files.

Performance: validating 500 primitives completes in under 2 seconds on a typical laptop (Git calls are batched: one `git for-each-ref` for tags, one `git status`/`git diff --name-only` per command).

---

## 8. Acceptance criteria

1. `prim init` in an empty folder creates exactly the files in §3 and a Git repo on `main`; running it again exits `2` with `E101`; `--force` adds a deleted `.gitattributes` without touching `prim.yaml`.
2. `prim init --no-git` works with no `git` on `PATH`.
2a. `prim init --platform claude,kiro` writes `platforms: [claude, kiro]`; `--platform all` and a non-TTY run without the flag omit the key; `--platform vscode` exits `2` with `E104` and writes nothing.
3. `prim new <type> demo` for each of the four types produces a primitive that passes `prim validate` with only `W111`; with `--description` it passes with no diagnostics.
4. `prim new` refuses an existing folder (`E110`) and invalid names (`E030`, `E031`).
5. `prim new skill b --from skill/a` copies all files except `CHANGELOG.md`, sets `name: b` and `version: 0.1.0`, and leaves the body unchanged.
6. `prim list` shows `unreleased` for a new primitive, `clean` after it is tagged, and `modified` after editing a file in its folder.
7. `prim list --json` and `prim show --json` output validates against the JSON Schemas shipped in `src/prim/schemas/`.
8. `prim show` resolves shorthand, returns `E040` for ambiguity and `E121` with suggestions for a typo.
9. `prim validate` reports a dependency cycle `a → b → a` as one `E131`.
10. Every command writes nothing to stdout except results, and nothing to stdout at all on usage errors without `--json`.
11. Non-TTY runs never block on a prompt.
12. `prim init --dry-run` and `prim new <type> demo --dry-run` leave the folder byte-identical (checked by hashing the tree, including `.git/`) and print the same file list that the real run then creates.
13. `prim new skill bad_Name --dry-run` exits `1` with `E030`, same as without `--dry-run`.
14. `prim list --dry-run` exits `2`; `PRIM_DRY_RUN=1 prim list` runs normally.
15. `--help` on every registered command exits `0`, prints Usage, Summary, Options, at least two Examples and Exit codes; commands accepting `--dry-run` include a `--dry-run` example. A test walks the command tree so new commands are covered automatically.
16. `prim new --help` works outside a workspace, with no arguments and without `git` on `PATH`.
17. `prim new skill demo` with a faked TTY and scripted stdin writes the typed description; an empty line writes the placeholder; end of input exits `130` and creates no folder. With `--yes`, `--json`, `--dry-run` or non-TTY stdin it does not prompt.
18. `prim new hook demo` creates `hooks/demo/HOOK.yaml` and `hooks/demo/run.sh`; `run.sh` starts with `#!/usr/bin/env sh`, has the executable bit set on POSIX, and is listed in the dry-run plan and in `prim show` files. The hook passes `prim validate` with only `W111` (or no diagnostics with `--description`), and `W083` does not fire for `run.sh`.

---

## 9. Decisions

1. **Interactive `prim new`.** Prompt for the description on a TTY (§4.2).
2. **Custom templates.** Deferred to a later version. v1 ships only the built-in templates; `templates/<type>/` in the workspace is not read.
3. **`STATE` comparison.** `modified` means changed since the primitive's last release tag. Uncommitted changes are reported by `prim status` (spec 003).
4. **Hook template event.** New hooks default to `post_tool_use`.
5. **`prim init` commit.** `prim init` leaves the new files uncommitted; the user reviews and commits them.
