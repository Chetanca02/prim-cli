# Spec 005: Remote sync and update discovery

Status: **Draft**
Phase: 2
Depends on: 003, 004

## 1. Scope

Defines remote synchronization and update discovery for primitives:

- `prim remote add <name> <url>`: add a remote repository
- `prim remote list`: list configured remotes
- `prim remote remove <name>`: remove a remote
- `prim fetch [ref...]`: fetch release tags and primitives from remotes
- `prim outdated`: check for newer versions of installed primitives
- `prim sync`: fetch and apply updates (combine fetch + outdated + optional apply)
- Update cache: local cache of remote primitive versions for offline checking

Out of scope: PR-based collaboration (006), installation from remotes (007).

---

## 2. Remote management

### 2.1 `prim remote add`

```
prim remote add <name> <url>
```

Adds a remote repository URL to the workspace config (`prim.yaml` under `remotes`).

- Name must be unique: error `E501` if already exists.
- URL must be a valid Git remote URL: error `E502` if invalid.
- Updates `prim.yaml` adding `remotes.<name>: <url>`.
- Does not fetch anything.

### 2.2 `prim remote list`

```
prim remote list
```

Lists all configured remotes with name and URL.

JSON output: `{"schema": 1, "remotes": [{"name": "...", "url": "..."}]}`.

### 2.3 `prim remote remove`

```
prim remote remove <name>
```

Removes a remote from `prim.yaml`.

- Name must exist: error `E503` if not found.

---

## 3. `prim fetch`

```
prim fetch [ref...] [--dry-run]
```

Fetches release tags and primitive data from remotes.

### 3.1 Behavior

1. Discovers the workspace (001 §2.1).
2. For each configured remote, runs `git ls-remote <url>` to list available tags matching `<type>/<name>@v*`.
3. Compares against local tags to find new versions.
4. Optionally fetches primitive folders (clone/checkout specific refs).
5. Updates the update cache (see §5).

### 3.2 Dry run

Prints the planned `git ls-remote` commands and which tags would be fetched, without running them.

### 3.3 Acceptance criteria

1. `prim remote add origin https://github.com/org/prims` adds remote to `prim.yaml`.
2. `prim remote add origin https://...` again exits `2` with `E501`.
3. `prim remote list` shows all remotes.
4. `prim fetch` runs `git ls-remote` against each remote.
5. `--dry-run` prints plan without executing network commands.

---

## 4. `prim outdated`

```
prim outdated [ref...] [--json]
```

Checks if newer versions of primitives are available on remotes.

### 4.1 Behavior

1. For each primitive (or specified refs), get the current local version.
2. Query remotes for the latest available version of that primitive.
3. Compare: if remote version > local version, report as outdated.
4. Print table: `REF`, `LOCAL`, `LATEST`, `OUTDATED` (yes/no).

### 4.2 JSON output

```json
{
  "schema": 1,
  "outdated": [
    {"ref": "skill/pdf-tools", "local": "1.0.0", "latest": "1.2.0", "outdated": true}
  ]
}
```

### 4.3 Acceptance criteria

1. `prim outdated` lists primitives with newer remote versions.
2. Primitives with no remote version available show `-` for latest.
3. `--json` output validates against schema.

---

## 5. `prim sync`

```
prim sync [--apply] [--dry-run]
```

Combines fetch + outdated: fetches from remotes, checks for updates, optionally applies them.

### 5.1 Behavior

1. Runs `prim fetch` to update local cache.
2. Runs `prim outdated` to find outdated primitives.
3. If `--apply`: for each outdated primitive, fetches the newer version and updates local files.
4. If `--dry-run`: prints what would be done without changes.

### 5.2 Acceptance criteria

1. `prim sync` without `--apply` reports outdated primitives without applying.
2. `prim sync --apply` updates primitives to latest available versions.
3. `--dry-run` leaves working tree unchanged.

---

## 6. Update cache

Per spec 001 §2.3, `.prim/` is the cache directory (gitignored).

### 6.1 Cache structure

```
.prim/cache/
  remotes/
    <remote-name>/
      index.json  # Cached remote tag index
```

### 6.2 Cache TTL

Controlled by `prim.yaml` `updates.check_interval` (default 24h, "0" disables).

### 6.3 Acceptance criteria

1. Cache is stored under `.prim/cache/`.
2. `updates.check_interval: 0` disables cache expiry checks.
3. Stale cache entries are refreshed on next fetch.

---

## 7. Error codes

| Code | Meaning |
|------|---------|
| `E501` | Remote already exists |
| `E502` | Invalid remote URL |
| `E503` | Remote not found |
| `E504` | Fetch failed (network error) |
| `E505` | No remotes configured |

Exit codes: `0` OK, `1` check failed, `2` usage error, `3` Git error, `4` network error.

---

## 8. Acceptance criteria (summary)

1. `prim remote add` adds remotes to `prim.yaml`; duplicates rejected with `E501`.
2. `prim remote list` shows configured remotes.
3. `prim remote remove` removes remotes; missing remote → `E503`.
4. `prim fetch` runs `git ls-remote` against each remote.
5. `prim outdated` reports primitives with newer remote versions.
6. `prim sync` combines fetch + outdated; `--apply` updates files.
7. `--dry-run` on all commands leaves working tree unchanged.
8. Update cache stored under `.prim/cache/`.
9. All `--json` outputs validate against schemas in `src/prim/schemas/`.

---

## 9. Decisions

1. **Git-native transport**: Uses `git ls-remote` and `git clone`/`git fetch` rather than forge APIs, so any Git remote works (GitHub, GitLab, self-hosted, etc.).
2. **No auto-update**: `prim sync` only reports; `--apply` required to actually change files.
3. **Cache in `.prim/`**: Follows spec 001 — `.prim/` is gitignored workspace-local cache.