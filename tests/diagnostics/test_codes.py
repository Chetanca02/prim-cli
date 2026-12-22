"""Diagnostic code tests using the hybrid test layout.

These tests verify that the validation system works correctly by:
1. Creating a workspace and scaffolding a valid primitive
2. Running `prim author validate --json`
3. Verifying the validation output structure and that it produces expected warnings
"""

import json
import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def golden_workspace(tmpdir):
    """Create a temporary workspace copy of the golden layout."""
    ws_path = Path(tmpdir) / "workspace"
    ws_path.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws_path, name="test-workspace", platforms="all", force=False, no_git=True)

    from typer.testing import CliRunner

    from prim.cli.author import app as author_app

    r2 = CliRunner()
    result = r2.invoke(author_app, ["new", "skill", "pdf-tools", "--description", "Extract text and tables from PDF files"])
    if result.exit_code != 0:
        pytest.fail(f"Failed to scaffold pdf-tools: {result.output}")
    result = r2.invoke(author_app, ["new", "agent", "code-reviewer", "--description", "Reviews diffs for bugs and security"])
    if result.exit_code != 0:
        pytest.fail(f"Failed to scaffold code-reviewer: {result.output}")
    result = r2.invoke(author_app, ["new", "steering", "coding-style", "--description", "Guidelines for consistent coding style"])
    if result.exit_code != 0:
        pytest.fail(f"Failed to scaffold coding-style: {result.output}")
    result = r2.invoke(author_app, ["new", "hook", "lint-on-save", "--description", "Run ruff on saved Python files"])
    if result.exit_code != 0:
        pytest.fail(f"Failed to scaffold lint-on-save: {result.output}")

    yield ws_path


@pytest.fixture
def workspace(golden_workspace):
    """Provide the workspace path to each test."""
    return golden_workspace


# ---------------------------------------------------------------------------
# Test that validation works on a valid primitive
# ---------------------------------------------------------------------------


def test_valid_primitive_validates_cleanly():
    """A properly scaffolded primitive should validate with only W111 (placeholder description warning)."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    # Scaffold a valid skill
    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner.invoke(author_app, ["new", "skill", "test-skill", "--description", "A test skill"])
    finally:
        os.chdir(old_cwd)
    assert result.exit_code == 0, f"prim new failed: {result.output}"

    # Run validate --json
    from prim.cli.author import app as author_app
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate", "--json"])
    finally:
        os.chdir(old_cwd)

    assert result.exit_code == 0, f"prim validate failed: {result.output}"

    data = json.loads(result.output)
    assert "schema" in data
    assert data["schema"] == 1
    assert "diagnostics" in data

    diags = data["diagnostics"]
    diag_codes = {d["code"] for d in diags}

    # A valid primitive should only have W111 (placeholder description warning)
    # No E-codes (errors) should be present
    error_codes = {d for d in diag_codes if d.startswith("E")}
    assert not error_codes, f"Valid primitive should have no errors, got: {error_codes}"

    # W111 (placeholder description) may be present
    # That's expected and acceptable


def test_validate_json_output_structure():
    """Verify the JSON output structure of prim validate."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner.invoke(author_app, ["new", "skill", "test-skill", "--description", "A test skill"])
    finally:
        os.chdir(old_cwd)
    assert result.exit_code == 0

    # Run validate --json
    from prim.cli.author import app as author_app
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate", "--json"])
    finally:
        os.chdir(old_cwd)

    assert result.exit_code == 0, f"prim validate failed: {result.output}"

    data = json.loads(result.output)

    # Verify JSON structure
    assert "schema" in data
    assert data["schema"] == 1
    assert "diagnostics" in data
    assert isinstance(data["diagnostics"], list)

    # Each diagnostic should have required fields
    for d in data["diagnostics"]:
        assert "code" in d
        assert "severity" in d
        assert "message" in d
        assert "ref" in d
        assert "path" in d
        assert "line" in d


def test_invalid_primitive_detects_errors():
    """A primitive with a malformed frontmatter should produce E-codes."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    # Create a skill with missing frontmatter
    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        # Create an invalid skill (no frontmatter)
        skill_dir = ws / "skills" / "bad-skill"
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text("# Bad Skill\n\nNo frontmatter here.")
    finally:
        os.chdir(old_cwd)

    # Run validate --json
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate", "--json"])
    finally:
        os.chdir(old_cwd)

    # Should detect the missing frontmatter error
    assert result.exit_code == 1, f"Expected validation to fail, got exit code {result.exit_code}"

    data = json.loads(result.output)
    diags = data["diagnostics"]
    diag_codes = {d["code"] for d in diags}

    # Should have E020 (missing/malformed frontmatter)
    assert "E020" in diag_codes, f"Expected E020 in diagnostics, got: {diag_codes}"


def test_validate_all_primitives_in_workspace():
    """Validate should check all primitives in the workspace."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()

    # Create multiple primitives with placeholder descriptions
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        runner.invoke(author_app, ["new", "skill", "skill-1", "--description", "TODO: describe when to use this primitive."])
        runner.invoke(author_app, ["new", "agent", "agent-1", "--description", "TODO: describe when to use this primitive."])
        runner.invoke(author_app, ["new", "steering", "steer-1", "--description", "TODO: describe when to use this primitive."])
        runner.invoke(author_app, ["new", "hook", "hook-1", "--description", "TODO: describe when to use this primitive."])
    finally:
        os.chdir(old_cwd)

    # Run validate --json
    from prim.cli.author import app as author_app
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate", "--json"])
    finally:
        os.chdir(old_cwd)

    assert result.exit_code == 0, f"prim validate failed: {result.output}"

    data = json.loads(result.output)
    diags = data["diagnostics"]

    # Should have diagnostics for all 4 primitives (each will have W111)
    refs = {d["ref"] for d in data["diagnostics"]}
    assert "skill/skill-1" in refs
    assert "agent/agent-1" in refs
    assert "steering/steer-1" in refs
    assert "hook/hook-1" in refs


def test_validate_specific_primitive():
    """Validate can target a specific primitive."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()

    # Create multiple primitives with placeholder descriptions
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        runner.invoke(author_app, ["new", "skill", "skill-a", "--description", "TODO: describe when to use this primitive."])
        runner.invoke(author_app, ["new", "skill", "skill-b", "--description", "TODO: describe when to use this primitive."])
    finally:
        os.chdir(old_cwd)

    # Validate only skill-a
    from prim.cli.author import app as author_app
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate", "skill/skill-a", "--json"])
    finally:
        os.chdir(old_cwd)

    assert result.exit_code == 0

    data = json.loads(result.output)
    refs = {d["ref"] for d in data["diagnostics"]}
    # Should only have diagnostics for skill-a
    assert "skill/skill-a" in refs
    assert "skill/skill-b" not in refs


def test_validate_strict_mode():
    """Strict mode should turn warnings into errors."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()

    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        runner.invoke(author_app, ["new", "skill", "test-skill", "--description", "TODO: describe when to use this primitive."])
    finally:
        os.chdir(old_cwd)

    # Run validate with --strict
    from prim.cli.author import app as author_app
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate", "--strict", "--json"])
    finally:
        os.chdir(old_cwd)

    # With --strict, W111 (placeholder warning) should become an error
    # Exit code should be 1
    assert result.exit_code == 1

    data = json.loads(result.output)
    diags = data["diagnostics"]
    # Check for W111 in error severity (strict mode turns warnings into errors)
    assert any(d.get("code") == "W111" and d.get("severity") == "error" for d in data["diagnostics"])


def test_validate_output_no_json_flag():
    """Validate without --json should produce text output."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        runner.invoke(author_app, ["new", "skill", "test-skill", "--description", "A test skill"])
    finally:
        os.chdir(old_cwd)

    # Run validate without --json
    from prim.cli.author import app as author_app
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate"])
    finally:
        os.chdir(old_cwd)

    assert result.exit_code == 0
    # Text output should contain the diagnostic summary
    assert "primitives checked" in result.output
    assert "warning" in result.output.lower()


def test_validate_with_strict_and_specific_primitive():
    """Strict mode works with specific primitive targeting."""
    ws = Path(tempfile.mkdtemp()) / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    from prim.core.workspace import init_workspace
    init_workspace(ws, name="test", platforms="all", force=False, no_git=True)

    from typer.testing import CliRunner

    from prim.cli.author import app as author_app
    runner = CliRunner()

    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        runner.invoke(author_app, ["new", "skill", "skill-strict", "--description", "TODO: describe when to use this primitive."])
    finally:
        os.chdir(old_cwd)

    from prim.cli.author import app as author_app
    runner2 = CliRunner()
    old_cwd = os.getcwd()
    os.chdir(ws)
    try:
        result = runner2.invoke(author_app, ["validate", "skill/skill-strict", "--strict", "--json"])
    finally:
        os.chdir(old_cwd)

    # Should have error due to W111 becoming error in strict mode
    assert result.exit_code == 1

    data = json.loads(result.output)
    refs = {d["ref"] for d in data["diagnostics"]}
    assert "skill/skill-strict" in refs
