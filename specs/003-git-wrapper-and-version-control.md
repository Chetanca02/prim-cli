# Spec 003: Git wrapper and version control

Status: **Approved**
Phase: 1
Depends on: 001

## 1. Scope

The Git-backed commands that let an author see history, compare versions, and restore one primitive without touching the rest of the workspace:

- `prim status`: primitives changed since their last release, plus uncommitted changes
- `prim diff <ref>`: diff of one primitive between versions, or working tree vs. latest release
- `prim log <ref>`: commits touching that primitive's folder
- `prim versions <ref>`: released versions with dates and changelog summaries
- `prim restore <ref>@<version>`: restore one primitive's files from a release
- `prim commit [ref...] -m MSG`: stage only those primitives and commit with a Conventional Commit prefix

Out of scope: semver bumps and release tags (004), remote sync and PRs (005, 006).

---

## 2. Global options

As in spec 002 §2: `--workspace`, `--json`, `--strict`, `-q`, `-v`, `--no-color`, `--version`, `-h`, and `--dry-run` where applicable.

All commands in this spec accept `--dry-run` except `log` and `versions`, which are read-only.

---

## 3. `prim status`

```
prim status [--json]
```

Reports the state of each primitive in the workspace relative to its last release tag.

### 3.1 Output columns

| Column | Source |
|---|---|
| `REF` | `type/name` |
| `VERSION` | working-tree `version` field |
| `RELEASED` | highest release tag version (001 §7), or `-` |
| `STATE` | `clean`, `modified`, `unreleased`, `invalid` |
| `UNCOMMITTED` | `yes` if the primitive's folder has staged or unstaged changes, else `-` |

- `clean`: files match the last release tag.
- `modified`: files differ from the last release tag (or from the initial commit if unreleased).
- `unreleased`: no release tag exists yet.
- `invalid`: `prim validate <ref>` returns errors.
- `UNCOMMITTED` is `yes` when `git status --porcelain` lists any path under the primitive's folder.

### 3.2 Behavior

1. Discovers the workspace (001 §2.1). Outside a workspace: error `E200`, exit `2`.
2. Lists primitives (001 §3). For each:
   - Reads `version` from the entry file.
   - Runs `git for-each-ref --format='%(refname:short) %(creatordate:short)' 'refs/tags/<type>/<name>@v*'` to find release tags. Highest tag = `RELEASED`. No tags = `-` and `unreleased`.
   - If `RELEASED` is `-`, compares the working tree to the initial commit of the primitive's folder (if any) to decide `modified` vs `clean`.
   - If `RELEASED` is set, runs `git diff --name-only <tag>:<path> HEAD:<path>` to decide `modified` vs `clean`.
   - Runs `git status --porcelain` on the primitive's folder to set `UNCOMMITTED`.
   - Runs `prim validate <ref> --json` in-memory; any errors → `invalid`.
3. Prints a table to stdout, sorted by type then name. `invalid` primitives appear first within each type.
4. Exit `0` even when some primitives are invalid. Use `prim validate` to fail.

### 3.3 JSON

```json
{
  "schema": 1,
  "primitives": [
    {
      "ref": "skill/pdf-tools",
      "type": "skill",
      "name": "pdf-tools",
      "version": "1.2.0",
      "released": "1.2.0",
      "state": "modified",
      "uncommitted": true,
      "description": "...",
      "path": "skills/pdf-tools"
    }
  ]
}
```

### 3.4 Acceptance criteria

1. A new primitive with no tags shows `STATE: unreleased`, `RELEASED: -`.
2. After `git tag skill/pdf-tools@v1.0.0`, `status` shows `STATE: clean` if files match the tag.
3. Editing a file in the primitive's folder changes `STATE` to `modified`.
4. Staging or unstaging changes sets `UNCOMMITTED: yes`.
5. An invalid primitive (e.g. `E011` folder mismatch) shows `STATE: invalid` and appears first within its type.
6. `--json` output validates against `src/prim/schemas/status.schema.json`.

---

## 4. `prim diff`

```
prim diff <ref> [--from V] [--to V] [--stat] [--dry-run]
```

Shows the diff for one primitive.

### 4.1 Modes

| Arguments | Comparison |
|---|---|
| `prim diff <ref>` | working tree vs. latest release tag (or initial commit if unreleased) |
| `prim diff <ref> --from V` | working tree vs. `V`, or `V` vs. latest if `--to` also given |
| `prim diff <ref> --from V --to V2` | `V` vs. `V2` (both must be release tags) |

### 4.2 Behavior

1. Resolves `<ref>` (001 §5). Shorthand allowed; selector not allowed in `<ref>` (use `--from`/`--to`).
2. Validates that the given versions exist as tags (or `HEAD` for working tree). Missing tag: error `E201`, exit `1`.
3. Runs `git diff <from>:<path> <to>:<path>` and prints unified diff to stdout.
4. `--stat` prints the diffstat summary instead of the full diff.
5. `--dry-run` prints the planned `git diff` command and the paths involved, without running it.

### 4.3 Acceptance criteria

1. `prim diff skill/pdf-tools` after editing a file shows the hunk.
2. `prim diff skill/pdf-tools --from 1.0.0 --to 1.1.0` shows only changes between those tags.
3. Missing tag exits `1` with `E201`.
4. `--stat` output contains one line per changed file and a summary line.
5. `--dry-run` leaves the working tree unchanged and prints the `git diff` command.

---

## 5. `prim log`

```
prim log <ref> [--oneline] [-n N] [--json]
```

Shows commits that touched the primitive's folder.

### 5.1 Behavior

1. Resolves `<ref>` and finds the primitive's folder.
2. Runs `git log --format=... <path>` limited to the folder.
3. Default output: one commit per block with hash, author, date, subject.
4. `--oneline`: one line per commit (`hash subject`).
5. `-n N`: limits to N commits (default 10).
6. `--json`: array of commits with `hash`, `short_hash`, `author`, `date`, `subject`, `body`.

### 5.2 Acceptance criteria

1. `prim log skill/pdf-tools` lists only commits that modified files under `skills/pdf-tools/`.
2. `--oneline` output is one line per commit.
3. `-n 1` shows only the most recent commit.
4. `--json` output validates against `src/prim/schemas/log.schema.json`.

---

## 6. `prim versions`

```
prim versions <ref> [--json]
```

Lists released versions of one primitive with dates and changelog summaries.

### 6.1 Behavior

1. Resolves `<ref>` and finds release tags matching `refs/tags/<type>/<name>@v*`.
2. Filters to annotated tags only; lightweight tags matching the pattern are reported with `W090` (001 §7) and excluded.
3. Sorts by semver descending (highest first).
4. For each tag, extracts:
   - version (from the tag name),
   - date (from the tagger date),
   - changelog entry (the section for that version from `CHANGELOG.md`, or the tag message if no changelog).
5. Prints a table: `VERSION`, `DATE`, `SUMMARY`.
6. `--json`: array of `{version, date, summary, tag_message}`.

### 6.2 Acceptance criteria

1. `prim versions skill/pdf-tools` lists tags in descending semver order.
2. Lightweight tags are excluded with `W090`.
3. `--json` output validates against `src/prim/schemas/versions.schema.json`.
4. A primitive with no tags prints `No releases.` to stderr and exits `0`.

---

## 7. `prim restore`

```
prim restore <ref>@<version> [--dry-run]
```

Restores one primitive's folder from a release tag.

### 7.1 Behavior

1. Resolves `<ref>@<version>`. Version is required here (unlike `diff`).
2. Validates that the tag exists. Missing: `E201`, exit `1`.
3. Checks for uncommitted changes in the primitive's folder (`git status --porcelain <path>`). If any: error `E210` ("primitive has uncommitted changes; commit or stash first"), exit `1`.
4. `--dry-run`: lists files that would be added, modified, or deleted to match the tag, without changing the working tree.
5. Real run:
   - Runs `git checkout <tag> -- <path>` to restore the folder.
   - Prints the restored path and version.

### 7.2 Acceptance criteria

1. `prim restore skill/pdf-tools@1.0.0` restores the folder to that tag.
2. Uncommitted changes in the folder cause `E210` and exit `1`, nothing is written.
3. `--dry-run` prints the planned changes and exits `0` without modifying the working tree.
4. Restoring a missing version exits `1` with `E201`.

---

## 8. `prim commit`

```
prim commit [ref ...] -m MSG [--dry-run]
```

Stages only the given primitives and commits with a Conventional Commit prefix.

### 8.1 Behavior

1. Resolves each `<ref>` (shorthand allowed, no selector). No refs: error `E220` ("at least one primitive required"), exit `2`.
2. Validates that each primitive exists. Missing: `E121`, exit `1`.
3. For each primitive, collects its folder path.
4. Checks that each folder has changes (staged or unstaged). A primitive with no changes: warning `W221` (can be overridden with `--force`).
5. Infers the Conventional Commit type from the changes:
   - `feat`: a new primitive (no prior tag) or a `version` bump with a minor or major change (004 rules).
   - `fix`: a patch-level change (no version field change, only body or resource files).
   - `chore`: metadata-only changes (e.g. `description`, `tags`, `authors`).
   - If multiple primitives with conflicting types: use the highest (feat > fix > chore).
6. Prepends the inferred type to the message: `feat(<scope>): MSG` where `<scope>` is a comma-separated list of `type/name` refs.
7. `--dry-run`: prints the planned `git add` and `git commit` commands, the inferred type, and the final message.
8. Real run:
   - Runs `git add -- <paths>...`
   - Runs `git commit -m "<type>(<scope>): <MSG>"`
   - Prints the commit hash.

### 8.2 Conventional Commit inference

| Change | Inferred type |
|---|---|
| New primitive (no tag) | `feat` |
| `version` field bumped (minor or major) | `feat` |
| `version` field bumped (patch) | `fix` |
| Body or resource files changed, `version` unchanged | `fix` |
| Only `description`, `tags`, `authors`, `x-*` changed | `chore` |

The inference is a hint; the user can override by editing the message in an editor, but `prim commit -m` always prepends the inferred type.

### 8.3 Acceptance criteria

1. `prim commit skill/pdf-tools -m "add table extraction"` with a new primitive commits as `feat(skill/pdf-tools): add table extraction`.
2. Editing a skill's body (no version change) commits as `fix`.
3. Changing only `description` commits as `chore`.
4. Committing two primitives, one `feat` and one `fix`, uses `feat` for both.
5. A primitive with no changes warns `W221`; with `--force` it commits anyway.
6. `--dry-run` prints the planned commands and inferred message, exits `0`, and leaves the index unchanged.
7. No refs given: `E220`, exit `2`.

---

## 9. Git wrapper

All commands use a single Git wrapper module (`src/prim/core/git.py`):

- Runs `git` via `subprocess.run` with `check=False`, captures stdout/stderr.
- Non-zero exit: returns a structured error with the command, exit code, and stderr.
- `-v` logs the command and timing to stderr.
- All paths passed to Git are absolute and use forward slashes on every OS.
- The wrapper does not change `GIT_DIR` or `GIT_WORK_TREE`; it relies on the working directory being the workspace root.

### 9.1 Error codes

| Code | Meaning |
|---|---|
| `E201` | Tag or ref not found |
| `E210` | Uncommitted changes block `restore` |
| `E220` | No primitives given to `commit` |
| `W221` | Primitive given to `commit` has no changes |
| `E230` | Git not on PATH (only for commands that need Git) |
| `E231` | Git command failed (non-zero exit) |

Exit codes: `0` OK, `1` check failed, `2` usage error, `3` Git error, `4` network error.

---

## 10. Acceptance criteria (summary)

1. `prim status` shows `clean`, `modified`, `unreleased`, and `invalid` correctly, and `UNCOMMITTED: yes` when files are staged or unstaged.
2. `prim diff` shows working-tree vs. latest, and `--from`/`--to` between tags.
3. `prim log` lists only commits that touched the primitive's folder.
4. `prim versions` lists annotated tags in descending semver order, excluding lightweight tags with `W090`.
5. `prim restore` refuses to run with uncommitted changes (`E210`), and restores correctly with `--dry-run` showing the plan.
6. `prim commit` infers the Conventional Commit type from the changes, prepends it to the message, and stages only the given primitives.
7. All `--json` outputs validate against their schemas in `src/prim/schemas/`.
8. All commands that accept `--dry-run` print a plan and write nothing.
9. Git errors return exit `3` and print `E231`.

---

## 11. Open questions

1. Should `commit --auto-message` generate a message from the diff (e.g. first hunk header) when `-m` is not given, or always require `-m`?
2. Should `restore` offer a `--force` to overwrite uncommitted changes, or always refuse?
3. Should `diff --stat` be the default, with `--patch` for the full diff, or is full diff the default?
