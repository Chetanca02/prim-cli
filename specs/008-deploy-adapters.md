# Spec 008: Deploy adapters

Status: **Draft**
Phase: 3
Depends on: 001, 007

## 1. Scope

Defines deploy adapters that install primitives into the native format of AI tools:

- `prim deploy [--platform NAME] [--dry-run]`: deploy primitives to AI tool configs
- Adapter for Claude Code (`.claude/`)
- Adapter for Kiro (`.kiro/`)
- Adapter for Cursor (`.cursor/`)
- Adapter for GitHub Copilot (`.github/`)

Out of scope: installation from remotes (007 must be done first).

---

## 2. `prim deploy`

```
prim deploy [--platform NAME] [--type T] [--dry-run]
```

Deploys primitives from the workspace to AI tool native formats.

### 2.1 Behavior

1. Discovers the workspace (001 §2.1).
2. Reads `prim.yaml` `platforms` to determine default targets (or `--platform` overrides).
3. For each platform adapter, converts primitives to the tool's native format.
4. Writes files to the appropriate config directory (`.claude/`, `.kiro/`, etc.).
5. `--type T` deploys only primitives of that type.
6. `--dry-run`: prints planned deployments without writing files.

### 2.2 Acceptance criteria

1. `prim deploy` deploys to all platforms in `prim.yaml`.
2. `prim deploy --platform claude` deploys only to Claude Code.
3. `prim deploy --type skill` deploys only skills.
4. `--dry-run` prints plan without writing files.

---

## 3. Claude Code adapter

### 3.1 Output location

`.claude/` directory at workspace root (or project root).

### 3.2 Mapping

| Primitive type | Claude Code format | Output path |
|---------------|-------------------|-------------|
| agent | `.claude/agents/<name>.md` | System prompt + frontmatter |
| skill | `.claude/skills/<name>/SKILL.md` | Copied as-is |
| steering | `.claude/settings.md` or project rules | Guidance text |
| hook | `.claude/hooks/<name>.json` | Hook config |

### 3.3 Field mapping

- `name` → file name / identifier
- `description` → description in tool config
- `version` → version comment/header
- `tools` → Claude Code tool allowlist
- `skills` → skill references resolved

### 3.4 Acceptance criteria

1. Agents deployed to `.claude/agents/<name>.md`.
2. Skills deployed to `.claude/skills/<name>/SKILL.md`.
3. Steering deployed as project guidance.
4. Hooks deployed as Claude Code hook configs.
5. Unknown event types skipped with warning.

---

## 4. Kiro adapter

### 4.1 Output location

`.kiro/` directory at workspace root.

### 4.2 Mapping

| Primitive type | Kiro format | Output path |
|---------------|-------------|-------------|
| agent | `.kiro/agents/<name>.md` | System prompt |
| skill | `.kiro/skills/<name>.md` | Instructions |
| steering | `.kiro/steering/<name>.md` | Guidance with `inclusion` mode |
| hook | `.kiro/hooks/<name>.yaml` | Hook config |

### 4.3 Field mapping

- `inclusion: always` → auto-loaded
- `inclusion: fileMatch` → glob-based activation
- `inclusion: manual` → user-triggered
- `inclusion: auto` → tool-decided

### 4.4 Acceptance criteria

1. Steering with `inclusion: fileMatch` includes `globs`.
2. Hooks with `action.prompt` supported by Kiro.
3. Other targets skip with warning.

---

## 5. Cursor adapter

### 5.1 Output location

`.cursor/` directory at workspace root.

### 5.2 Mapping

| Primitive type | Cursor format | Output path |
|---------------|---------------|-------------|
| agent | `.cursor/agents/<name>.md` | Agent definition |
| skill | `.cursor/skills/<name>.md` | Skill instructions |
| steering | `.cursor/rules/<name>.md` | Cursor rules |
| hook | `.cursor/hooks/<name>.json` | Hook config |

### 5.3 Acceptance criteria

1. Agents deployed as Cursor agent definitions.
2. Skills deployed as Cursor skill instructions.
3. Steering deployed as Cursor rules.
4. Hooks deployed as Cursor hook configs.

---

## 6. GitHub Copilot adapter

### 6.1 Output location

`.github/` directory at workspace root (e.g., `.github/copilot/`).

### 6.2 Mapping

| Primitive type | Copilot format | Output path |
|---------------|----------------|-------------|
| agent | `.github/copilot-agents/<name>.md` | Agent instructions |
| skill | `.github/copilot-skills/<name>.md` | Skill instructions |
| steering | `.github/copilot-instructions/<name>.md` | Instructions |
| hook | `.github/copilot-hooks/<name>.json` | Hook config |

### 6.3 Acceptance criteria

1. All four primitive types deployed to Copilot format.
2. Platform-specific fields mapped appropriately.

---

## 7. Platform filtering

Per spec 001 §2.2, `prim.yaml` `platforms` key determines default deploy targets:

- `platforms: [claude, kiro]` → deploy only to those two
- `platforms` omitted → deploy to all (default)
- `platforms: []` → deploy to none

Per-primitive `platforms` field (spec 001 §4) can limit individual primitives.

### 7.1 Acceptance criteria

1. `prim.yaml` `platforms` controls default deploy targets.
2. Per-primitive `platforms` overrides workspace default.
3. Unknown platform in `platforms` → `E004` (from spec 001).

---

## 8. Error codes

| Code | Meaning |
|------|---------|
| `E801` | Platform not supported |
| `E802` | Deploy target write failed |
| `E803` | Adapter configuration error |
| `E804` | Primitive not compatible with platform |

Exit codes: `0` OK, `1` check failed, `2` usage error, `3` Git error, `4` network error.

---

## 9. Acceptance criteria (summary)

1. `prim deploy` deploys to all platforms in `prim.yaml`.
2. `prim deploy --platform <name>` deploys to specific platform.
3. Claude Code adapter writes to `.claude/`.
4. Kiro adapter writes to `.kiro/`.
5. Cursor adapter writes to `.cursor/`.
6. Copilot adapter writes to `.github/`.
7. Per-primitive `platforms` field respected.
8. `--dry-run` leaves working tree unchanged.
9. Unsupported platform → `E801`.

---

## 10. Decisions

1. **Single-command deploy**: `prim deploy` handles all platforms; no separate `deploy claude`, `deploy kiro` subcommands.
2. **Native formats**: Each adapter writes in the tool's native config format, not a generic intermediate.
3. **Platform gating**: Both workspace-level (`prim.yaml`) and primitive-level `platforms` fields control deployment targets.