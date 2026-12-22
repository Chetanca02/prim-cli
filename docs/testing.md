# Testing

Status: **Draft**
Applies to: all specs. Spec acceptance criteria become tests; this document defines where those tests and their data live.

---

## 1. Principles

- Tests use real temporary Git repositories and a bare repository as the remote, never mocks of `git`.
- Every diagnostic code defined in specs 001–007 is produced by at least one test.
- Test data is minimal: a golden workspace plus named mutations, not a folder per case.
- Tests run on Linux, macOS and Windows in CI. No pseudo-terminal tests; interactive prompts are tested with a faked TTY and scripted stdin (spec 002 §8, criterion 17).

---

## 2. Layout

```
tests/
├── conftest.py              # fixtures: temp workspace, bare remote, CLI runner
├── fixtures/
│   ├── golden/              # valid workspace: one primitive of each type (spec 001 §9.2)
│   │   ├── prim.yaml
│   │   ├── agents/reviewer/AGENT.md
│   │   ├── skills/pdf-tools/SKILL.md
│   │   ├── steering/style/STEERING.md
│   │   └── hooks/lint-on-save/HOOK.yaml  (+ run.sh)
│   └── git/                 # small data committed as real files (tags, prim.lock)
├── mutations.py             # code -> mutation of golden workspace (the table)
├── unit/                    # refs, semver, frontmatter, names, tag parsing
├── diagnostics/             # one test per code, driven by mutations.py
├── integration/             # commands end to end in temp Git repos
├── cli/                     # help tree walk (criterion 15), exit codes, dry-run guarantees
└── schemas/                 # JSON Schema contract tests against src/prim/schemas/
```

Schemas themselves live in `src/prim/schemas/` (spec 002 §8, criterion 7). `tests/schemas/` only holds the tests that validate `--json` output against them.

---

## 3. The golden workspace

`tests/fixtures/golden/` is a complete, valid workspace with:
- `prim.yaml` with `schema: 1` and a `name`,
- one primitive of each type, with descriptions that are not placeholders (so it validates with no diagnostics, spec 002 criterion 3),
- the `run.sh` of the hook, executable on POSIX.

It is the only fixture that is always present. Tests never modify it in place: the `workspace` pytest fixture copies it into a temporary directory, runs `git init`, commits, and returns the path.

---

## 4. Mutations

`tests/mutations.py` holds one entry per diagnostic code:

```python
MUTATIONS = {
    "E011": Mutation(
        target="skills/pdf-tools/SKILL.md",
        apply=rename_folder("skills/pdf-tools", "skills/pdf-tool"),
        expect={"E011"},
    ),
    "W002": Mutation(
        target="prim.yaml",
        apply=add_key("unknown_key: 1"),
        expect={"W002"},
    ),
    ...
}
```

Each mutation is a small function that changes exactly one thing in a copy of the golden workspace. The diagnostics test:
1. copies the golden workspace,
2. applies the mutation,
3. runs `prim validate --json`,
4. asserts that the expected code is present **and** that no other error appears (so one mutation cannot hide a bug in another rule).

A check at test collection time fails if any code listed in specs 001–007 has no entry in `MUTATIONS`. That keeps coverage honest when a new code is added.

Codes that need Git state (`W090`, `E091`, `W092`, `E130` against `prim.lock`) are the exception: their mutations also run `git` in the temp repo (create a lightweight tag, move `HEAD`), so they live in `tests/integration/` rather than the pure mutation table. They are still registered in `MUTATIONS` with a `needs_git=True` flag so the coverage check sees them.

---

## 5. Real-file fixtures

`tests/fixtures/git/` holds the few cases that need on-disk data a mutation can't easily produce: a `prim.lock` from a previous install (spec 007), and a bare remote snapshot with tags for `outdated` and `sync` (spec 005). These are kept as small as possible and documented in the test that uses them.

---

## 6. Naming and running

- Test files: `test_<area>.py`. Test functions name the criterion or code they cover, e.g. `test_E011_folder_mismatch` or `test_spec002_crit_12_dry_run_leaves_tree_unchanged`.
- Run all: `pytest`. Diagnostics only: `pytest tests/diagnostics`.
- Coverage goal: every code in the specs is hit by the diagnostics suite; every acceptance criterion is covered by at least one test.

---

## 7. Open points

1. The exact `Mutation` helper API (dataclass vs. plain dict) is decided when the first diagnostics test is written.
2. Whether `tests/fixtures/git/` is needed before spec 005 exists is deferred until then.
