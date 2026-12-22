# Spec 006: Collaboration

Status: **Draft**
Phase: 2
Depends on: 004, 005

## 1. Scope

Defines collaboration features for primitives via Git-based workflows:

- `prim propose <ref> <remote>`: propose a change (create PR from fork)
- `prim contribute <ref> <remote>`: contribute changes to a remote workspace
- `prim review <ref> --approve|--request-changes`: review proposed changes
- `prim ci`: run CI checks on primitives
- `prim hooks install`: install guardrail hooks for pre-commit validation
- Guardrail files: `.prim/guardrails/` for workflow enforcement

Out of scope: installation from remotes (007).

---

## 2. `prim propose`

```
prim propose <ref> <remote> [--branch NAME] [--message MSG] [--dry-run]
```

Proposes changes to a primitive by creating a PR on a remote fork.

### 2.1 Behavior

1. Resolves `` and validates the primitive exists.
2. Forks the remote repository (or uses existing fork).
3. Creates a branch from the fork.
4. Pushes the primitive's changes to the branch.
5. Opens a pull request against the original repo.
6. `--dry-run`: prints planned fork/branch/PR without executing.

### 2.2 Acceptance criteria

1. `prim propose skill/pdf-tools origin` creates a PR.
2. `--branch` customizes the branch name.
3. `--dry-run` prints plan without network changes.

---

## 3. `prim contribute`

```
prim contribute <ref> <remote> [--message MSG] [--dry-run]
```

Contributes changes directly to a remote workspace (push + optional PR).

### 3.1 Behavior

1. Resolves `` and validates the primitive exists.
2. Commits local changes (via `prim commit` logic).
3. Pushes to the remote.
4. Optionally opens a PR.
5. `--dry-run`: prints planned changes.

### 3.2 Acceptance criteria

1. `prim contribute skill/pdf-tools origin` pushes changes.
2. `--message` sets the commit message.
3. `--dry-run` prints plan without executing.

---

## 4. `prim review`

```
prim review <ref> --approve|--request-changes [--message MSG] [--dry-run]
```

Reviews a proposed change (PR).

### 4.1 Behavior

1. Resolves `` (the PR/ref being reviewed).
2. `--approve`: approves the change, merges it.
3. `--request-changes`: requests changes with a message.
4. `--dry-run`: prints planned review action.

### 4.2 Acceptance criteria

1. `prim review skill/pdf-tools --approve` approves and merges.
2. `prim review skill/pdf-tools --request-changes` requests changes.
3. `--dry-run` prints plan without executing.

---

## 5. `prim ci`

```
prim ci [ref...] [--strict] [--json]
```

Runs CI checks on primitives: validation, build, test.

### 5.1 Behavior

1. For each primitive (or all if no refs), runs `prim validate --strict`.
2. Optionally runs primitive-specific CI scripts (e.g., tests in the primitive folder).
3. Reports pass/fail per primitive.
4. `--json` for machine-readable output.

### 5.2 Acceptance criteria

1. `prim ci` validates all primitives.
2. `prim ci skill/pdf-tools` validates one primitive.
3. `--strict` fails on warnings.
4. `--json` output validates against schema.

---

## 6. `prim hooks install`

```
prim hooks install [--force] [--dry-run]
```

Installs guardrail hooks (pre-commit, pre-push) for workflow enforcement.

### 6.1 Behavior

1. Creates `.git/hooks/pre-commit` that runs `prim validate --changed`.
2. Creates `.git/hooks/pre-push` that runs `prim ci`.
3. `--force` overwrites existing hooks.
4. `--dry-run` prints planned hook installations.

### 6.2 Acceptance criteria

1. `prim hooks install` creates pre-commit and pre-push hooks.
2. `--force` overwrites existing hooks.
3. `--dry-run` prints plan without writing files.

---

## 7. Guardrail files

`.prim/guardrails/` directory for workflow enforcement:

| File | Purpose |
|------|---------|
| `validate-rules.yaml` | Custom validation rules |
| `ci-config.yaml` | CI pipeline configuration |
| `review-rules.yaml` | Pull request review rules |

---

## 8. Error codes

| Code | Meaning |
|------|---------|
| `E601` | Fork failed |
| `E602` | PR creation failed |
| `E603` | Review action failed |
| `E604` | CI check failed |
| `E605` | Hook installation failed |

Exit codes: `0` OK, `1` check failed, `2` usage error, `3` Git error, `4` network error.

---

## 9. Acceptance criteria (summary)

1. `prim propose` creates a PR from a fork.
2. `prim contribute` pushes changes to a remote.
3. `prim review --approve` approves and merges a PR.
4. `prim review --request-changes` requests changes.
5. `prim ci` runs validation on all primitives.
6. `prim hooks install` creates pre-commit and pre-push hooks.
7. Guardrail files stored under `.prim/guardrails/`.
8. `--dry-run` on all commands leaves working tree unchanged.

---

## 10. Decisions

1. **Git-native collaboration**: Uses Git remotes and PRs via forge APIs where available, falls back to patch-based workflows.
2. **CI is validation-first**: `prim ci` starts with `prim validate --strict`; extensible for primitive-specific tests.
3. **Hooks are local**: Installed in `.git/hooks/`, not synced across remotes.