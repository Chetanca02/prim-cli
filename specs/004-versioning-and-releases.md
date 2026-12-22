# Spec 004: Versioning and releases

Status: **Approved**
Phase: 1
Depends on: 001, 003

## 1. Scope

Defines how primitives are versioned, bumped, and released:

- Semantic versioning rules (SemVer 2.0.0) and range matching syntax
- `prim bump <ref> [level]`: manual and automated version bumping with changelog updates
- `prim release <ref>|--all-changed`: end-to-end validation, changelog recording, committing, tagging, and optional remote pushing
- The per-primitive `CHANGELOG.md` format
- Release tag generation and validation

Out of scope: remote synchronization and update notifications (005), dependency lockfile resolution (007).

---

## 2. Semantic versioning & ranges

### 2.1 Version format
- Strict [SemVer 2.0.0](https://semver.org) format: `MAJOR.MINOR.PATCH[-PRERELEASE][+BUILD]`
- Version numbers must not have a leading `v` inside primitive frontmatter files.
- Tags must have the `v` prefix: `<type>/<name>@v<MAJOR>.<MINOR>.<PATCH>...` (spec 001 §7).
- Build metadata (`+build`) is ignored for precedence and version comparisons.

### 2.2 Range syntax
Since Python's standard `packaging` adheres to PEP 440 (which does not support npm-style ranges like `^` and `~`), `prim` implements a lightweight SemVer range evaluator supporting:
- **Exact:** `1.2.3`, `=1.2.3`
- **Caret (`^`):** allows changes that do not modify the leftmost non-zero digit:
  - `^1.2.3` := `>=1.2.3 <2.0.0`
  - `^0.2.3` := `>=0.2.3 <0.3.0`
  - `^0.0.3` := `=0.0.3`
- **Tilde (`~`):** allows patch-level changes if minor is specified, minor-level if not:
  - `~1.2.3` := `>=1.2.3 <1.3.0`
  - `~1.2` := `>=1.2.0 <1.3.0`
  - `~1` := `>=1.0.0 <2.0.0`
- **Comparisons:** `>`, `>=`, `<`, `<=` (e.g. `>=1.0.0 <2.0.0`)
- **Wildcards:** `*`, `1.x`, `1.2.*`
- **Logical OR:** `||` (e.g. `^1.0.0 || ^2.0.0`)

Invalid range string: error `E301`.

---

## 3. Changelog format

Each primitive may have a `CHANGELOG.md` in its directory following [Keep a Changelog](https://keepachangelog.com/) standards.

### 3.1 Structure
```markdown
# Changelog

All notable changes to this primitive will be documented in this file.

## [Unreleased]
### Added
- Added table extraction support.

## [1.1.0] - 2026-10-15
### Changed
- Improved error handling for corrupted files.

## [1.0.0] - 2026-09-01
### Added
- Initial release.
```

- Standard section headings: `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`.
- If `CHANGELOG.md` does not exist when bumping or releasing, `prim` scaffolds it automatically.

---

## 4. `prim bump`

```
prim bump <ref> [major|minor|patch|premajor|preminor|prepatch|prerelease] [--pre ID] [--auto] [-m MSG] [--dry-run]
```

Updates the version in the primitive's entry file frontmatter and prepares the `CHANGELOG.md`.

### 4.1 Bump levels

- `patch`: increment PATCH (e.g. `1.0.0` -> `1.0.1`)
- `minor`: increment MINOR, reset PATCH (e.g. `1.0.1` -> `1.1.0`)
- `major`: increment MAJOR, reset MINOR and PATCH (e.g. `1.1.0` -> `2.0.0`)
- Pre-release options:
  - `--pre <identifier>` (e.g. `rc`, `beta`, `alpha`, default `rc`)
  - `prerelease`: increments pre-release counter or transitions `1.0.0` -> `1.0.1-rc.1`
  - `prepatch`, `preminor`, `premajor`: bumps targeted segment with pre-release tag (e.g. `preminor` -> `1.1.0-rc.1`)

### 4.2 Automated level inference (`--auto`)

Analyzes conventional commits touching the primitive folder since the last release tag:

| Commit patterns | Zero-ver (`0.y.z`) | Standard (`>= 1.0.0`) |
|---|---|---|
| Any commit containing `BREAKING CHANGE:` in footer or `!` after type (e.g. `feat!:`) | `minor` | `major` |
| Any commit starting with `feat:` | `minor` | `minor` |
| Any other commit (`fix:`, `refactor:`, `perf:`, etc.) | `patch` | `patch` |
| No commits found since last tag | — | Fails with `W302` (no changes detected) |

### 4.3 Behavior

1. Resolves `<ref>`.
2. Verifies working tree cleanliness of the primitive folder. Uncommitted changes without `--force`: `E210` (uncommitted changes).
3. Computes the target version (either explicit level or via `--auto`).
4. Updates frontmatter `version` preserving file formatting, key order, and comments (spec 001 §3.3).
5. Updates or creates `CHANGELOG.md`:
   - If an `[Unreleased]` section exists, moves its entries to a new section for the new version with today's date.
   - If `-m MSG` is supplied, adds `MSG` under `### Added` or `### Changed`.
   - If no message and no `[Unreleased]` content, populates bullets from the commit messages since the last release.
6. Does **not** create a Git commit or tag. (Use `prim release` for the combined workflow).
7. `--dry-run`: prints diff of changes that would be made to entry file and `CHANGELOG.md`.

---

## 5. `prim release`

```
prim release <ref>|--all-changed [--version V | --level L | --auto] [--push] [--sign] [-m MSG] [--dry-run]
```

Executes a full release workflow for one or more primitives: validation, bump, changelog update, commit, and annotated git tag.

### 5.1 Behavior

1. **Target Selection:**
   - Specific `<ref>`: validates that primitive exists.
   - `--all-changed`: inspects all primitives across the workspace that have changes since their last release tag (or unreleased status). If none changed: prints `No changed primitives to release.` and exits `0`.
2. **Validation:**
   - Runs `prim validate` on target primitives in `--strict` mode. Any errors or warnings halt the process with exit `1`.
3. **Version determination:**
   - Explicit `--version V` or `--level L`.
   - Defaults to `--auto` if no level is specified.
4. **Execution:**
   - Applies version update to frontmatter.
   - Updates `CHANGELOG.md`.
   - Stages modified files: entry file, `CHANGELOG.md`, and any modified assets in the primitive folder.
   - Creates a Git commit:
     `release(<ref>): release <version>` (or multi-scope commit if `--all-changed`).
   - Creates an **annotated Git tag**:
     - Tag name: `<type>/<name>@v<version>`
     - Tag message: summary of changelog entries for this release.
     - Signed with GPG if `--sign` is passed or `release.sign_tags: true` in `prim.yaml`.
5. **Push (optional):**
   - If `--push` is passed, runs `git push origin <branch>` and `git push origin <tag_name>`.
6. `--dry-run`:
   - Lists validation checks.
   - Shows frontmatter version bump and changelog additions.
   - Shows the exact commit message and tag name/message that would be created.
   - Shows git push commands that would be executed.
   - Leaves index and working tree untouched.

---

## 6. Error & warning codes

| Code | Type | Meaning |
|---|---|---|
| `E301` | Error | Invalid SemVer string or range syntax |
| `E302` | Error | Target version is not higher than current version |
| `E303` | Error | Release tag already exists in local or remote repository |
| `W301` | Warning | Bumping a primitive that has no commits since last tag |
| `W302` | Warning | Automated bump could not find conventional commits; defaulted to patch |
| `E310` | Error | Validation failed during pre-release check |

---

## 7. Acceptance criteria

1. Range evaluator correctly satisfies standard ranges (`^1.2.0`, `~0.1.4`, `>=2.0.0 <3.0.0`, `*`).
2. `prim bump skill/demo patch` updates `version: 0.1.0` -> `version: 0.1.1` in `SKILL.md` while preserving whitespace/comments.
3. `prim bump skill/demo --auto` selects `minor` for `feat:` and `patch` for `fix:` commits.
4. `prim release skill/demo` creates an annotated tag `skill/demo@vX.Y.Z` pointing to the release commit.
5. `prim release skill/demo` fails if validation fails on the primitive.
6. `prim release --all-changed` releases all primitives with unreleased changes in a single run.
7. `--dry-run` on both `bump` and `release` prints the exact planned actions without modifying files, index, or tags.
8. Trying to release or bump to an equal or lower version fails with `E302`.
