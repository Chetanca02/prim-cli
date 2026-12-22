# Spec 007: Distribution

Status: **Draft**
Phase: 3
Depends on: 004, 005

## 1. Scope

Defines distribution and installation of primitives:

- `prim install <ref> [--target PATH]`: install a primitive from a remote
- `prim update [ref...]`: update installed primitives to latest versions
- `prim.lock`: lockfile for installed primitive versions
- Consumer `outdated`: check if installed primitives are outdated
- Consumer `changelog`: view changelog for installed primitives

Out of scope: deploy adapters (008).

---

## 2. `prim install`

```
prim install <ref> [--target PATH] [--version V] [--dry-run]
```

Installs a primitive from a remote repository into the local workspace.

### 2.1 Behavior

1. Resolves `` against remotes.
2. Downloads/clones the primitive from the remote at the specified version.
3. Copies the primitive folder into the local workspace.
4. Records the installation in `prim.lock`.
5. `--version V` installs a specific version (default: latest).
6. `--target PATH` installs to a custom path (default: workspace type folder).
7. `--dry-run`: prints planned installation.

### 2.2 Acceptance criteria

1. `prim install skill/pdf-tools@1.2.0` installs version 1.2.0.
2. `prim install skill/pdf-tools` installs latest version.
3. `--target` installs to a custom path.
4. `--dry-run` prints plan without writing files.
5. Installation recorded in `prim.lock`.

---

## 3. `prim update`

```
prim update [ref...] [--dry-run]
```

Updates installed primitives to their latest available versions.

### 3.1 Behavior

1. Reads `prim.lock` to find installed primitives.
2. Checks remotes for newer versions.
3. Updates each primitive and `prim.lock`.
4. `--dry-run`: prints planned updates.

### 3.2 Acceptance criteria

1. `prim update` updates all installed primitives.
2. `prim update skill/pdf-tools` updates one primitive.
3. `--dry-run` prints plan without changes.
4. `prim.lock` updated with new versions.

---

## 4. `prim.lock`

Lockfile tracking installed primitive versions.

### 4.1 Format

```yaml
schema: 1
installed:
  - ref: skill/pdf-tools
    version: 1.2.0
    source: origin
    installed-at: "2026-12-18T10:00:00Z"
```

### 4.2 Rules

- `prim.lock` is committed to the workspace.
- `prim install` and `prim update` modify it.
- `prim.lock` ensures reproducible installations.

---

## 5. Consumer `outdated`

```
prim outdated [--lock] [--json]
```

Checks if installed primitives (per `prim.lock`) are outdated.

### 5.1 Behavior

1. Reads `prim.lock` for installed versions.
2. Checks remotes for latest versions.
3. Reports which are outdated.

### 5.2 Acceptance criteria

1. `prim outdated --lock` checks lockfile entries.
2. `--json` output validates against schema.

---

## 6. Consumer `changelog`

```
prim changelog  [--json]
```

Shows the changelog for an installed primitive.

### 6.1 Behavior

1. Resolves `` against installed primitives.
2. Reads `CHANGELOG.md` from the primitive folder.
3. Prints the changelog content.

### 6.2 Acceptance criteria

1. `prim changelog skill/pdf-tools` shows the changelog.
2. `--json` output validates against schema.

---

## 7. Error codes

| Code | Meaning |
|------|---------|
| `E701` | Primitive not found on remote |
| `E702` | Version not available on remote |
| `E703` | Lockfile corrupted |
| `E704` | Install target already exists |
| `E705` | Update failed |

Exit codes: `0` OK, `1` check failed, `2` usage error, `3` Git error, `4` network error.

---

## 8. Acceptance criteria (summary)

1. `prim install` downloads and installs a primitive from a remote.
2. `prim install --version V` installs a specific version.
3. `prim update` updates all installed primitives.
4. `prim.lock` tracks installed versions.
5. `prim outdated --lock` checks lockfile entries.
6. `prim changelog` shows changelog for installed primitive.
7. `--dry-run` on all commands leaves working tree unchanged.
8. All `--json` outputs validate against schemas.

---

## 9. Decisions

1. **Lockfile-driven**: `prim.lock` is the source of truth for installed versions, ensuring reproducible installs.
2. **Remote-first**: Installation always goes through remotes (spec 005), not direct file copies.
3. **Version pinning**: `prim.lock` pins exact versions; `prim update` bumps them.