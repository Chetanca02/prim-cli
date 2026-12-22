"""Core primitive data models and validation for prim.

Defines the pydantic models for each primitive type (agent, skill, steering, hook),
and provides validation functions referenced by the CLI commands.

This module is imported by:
- src/prim/cli/author.py (validate_primitive, discover_workspace)
- src/prim/core/workspace.py (indirectly through workspace management)
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field, validator

# ---------------------------------------------------------------------------
# Name validation (spec 001 §4.1)
# ---------------------------------------------------------------------------

NAME_REGEX = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

RESERVED_NAMES = {"prim", "all", "none"}


def is_valid_name(name: str) -> bool:
    """Check if *name* matches the kebab-case naming rule."""
    if not name:
        return False
    if name.lower() in RESERVED_NAMES:
        return False
    return bool(NAME_REGEX.match(name))


# ---------------------------------------------------------------------------
# Frontmatter schemas per primitive type
# ---------------------------------------------------------------------------

class CommonFrontmatter(BaseModel):
    """Fields shared by all primitive types."""

    name: str = Field(..., description="Primitive name (kebab-case)")
    type: str = Field(..., description="Primitive type")
    version: str = Field("0.1.0", description="SemVer version")
    description: str = Field(
        ..., min_length=1, max_length=1024,
        description="Short description (1-1024 chars)"
    )
    tags: list[str] | None = Field(default=None, description="Tag list")
    authors: list[str] | None = Field(default=None, description="Author strings")
    license: str | None = Field(default=None, description="SPDX license ID")
    depends: list[str] | None = Field(default=None, description="Dependency references")
    platforms: list[str] | None = Field(
        default=None, description="Target platforms"
    )
    x_star: object | None = Field(
        default=None, description="Extension fields (x-*)"
    )

    @validator("name")
    def name_must_be_kebab_case(cls, v: str) -> str:
        if not is_valid_name(v):
            raise ValueError(
                f"Invalid name '{v}': must match ^[a-z0-9]+(-[a-z0-9]+)*$ "
                f"and not be one of {RESERVED_NAMES}"
            )
        return v

    @validator("type")
    def type_must_be_valid(cls, v: str) -> str:
        if v not in ("agent", "skill", "steering", "hook"):
            raise ValueError(f"Invalid type '{v}': must be one of agent, skill, steering, hook")
        return v

    @validator("version")
    def version_must_be_semver(cls, v: str) -> str:
        """Basic semver check - allow x.x.x format."""
        if not re.match(r"^\d+\.\d+\.\d+(-[a-z0-9.]+)?(\+[a-z0-9.]+)?$", v):
            raise ValueError(f"Invalid semver version '{v}'")
        # Strip leading v if present (spec 001 §4.2)
        if v.startswith("v"):
            v = v[1:]
        # Re-validate after stripping
        if not re.match(r"^\d+\.\d+\.\d+(-[a-z0-9.]+)?(\+[a-z0-9.]+)?$", v):
            raise ValueError(f"Invalid semver version '{v}' after stripping 'v'")
        return v


class AgentFrontmatter(CommonFrontmatter):
    """Frontmatter for agent primitives (AGENT.md)."""

    model: str | None = Field(default=None, description="Model ID")
    tools: list[str] | None = Field(default=None, description="Tool names")
    skills: list[str] | None = Field(
        default=None, description="Skill references"
    )


class SkillFrontmatter(CommonFrontmatter):
    """Frontmatter for skill primitives (SKILL.md)."""

    allowed_tools: list[str] | None = Field(
        default=None, description="Allowed tools list"
    )
    triggers: list[str] | None = Field(
        default=None, description="Phrases that load the skill"
    )


class SteeringFrontmatter(CommonFrontmatter):
    """Frontmatter for steering primitives (STEERING.md)."""

    inclusion: str = Field(
        default="always",
        description="Inclusion mode: always, fileMatch, manual, auto"
    )
    globs: list[str] | None = Field(
        default=None, description="Glob patterns for fileMatch inclusion"
    )

    @validator("inclusion")
    def inclusion_must_be_valid(cls, v: str) -> str:
        if v not in ("always", "fileMatch", "manual", "auto"):
            raise ValueError(f"Invalid inclusion '{v}'")
        return v


class HookFrontmatter(BaseModel):
    """YAML-only frontmatter for hook primitives (HOOK.yaml)."""

    name: str = Field(..., description="Hook name")
    type: str = Field("hook", description="Must be 'hook'")
    version: str = Field("0.1.0", description="SemVer version")
    description: str = Field(
        ..., min_length=1, max_length=1024,
        description="Short description"
    )
    event: str = Field(..., description="Tool-neutral event")
    matcher: str | None = Field(
        default=None, description="Regex on tool name (for file_saved)"
    )
    action: dict = Field(..., description="Exactly one of command or prompt")
    timeout: int | None = Field(
        default=60, ge=1, le=600,
        description="Seconds, 1-600, default 60"
    )

    @validator("type")
    def type_must_be_hook(cls, v: str) -> str:
        if v != "hook":
            raise ValueError(f"Hook type must be 'hook', got '{v}'")
        return v

    @validator("action")
    def action_must_have_command_or_prompt(cls, v: dict) -> dict:
        if "command" not in v and "prompt" not in v:
            raise ValueError(
                "Hook action must have exactly one of 'command' or 'prompt'"
            )
        if "command" in v and "prompt" in v:
            raise ValueError(
                "Hook action cannot have both 'command' and 'prompt'"
            )
        return v


# ---------------------------------------------------------------------------
# Utility functions used by CLI
# ---------------------------------------------------------------------------

def parse_ref(ref_str: str) -> dict:
    """Parse a reference string like ``skill/pdf-tools@1.2.0``.

    Returns a dict with keys: ``type``, ``name``, ``version`` (may be None).
    """
    if "/" not in ref_str:
        raise ValueError(f"Invalid ref '{ref_str}': must contain '/'")

    type_part, rest = ref_str.split("/", 1)
    type_part = type_part.strip()

    if "@" in rest:
        name_part, selector = rest.split("@", 1)
        selector = selector.strip()
    else:
        name_part = rest
        selector = None

    name_part = name_part.strip()

    if not type_part or not name_part:
        raise ValueError(f"Invalid ref '{ref_str}': type and name must be non-empty")

    return {
        "type": type_part,
        "name": name_part,
        "version": selector,
    }


def yaml_loads(content: str) -> dict:
    """Load YAML content safely, returning empty dict on failure."""
    import yaml

    try:
        result = yaml.safe_load(content)
        return result if result is not None else {}
    except Exception:
        return {}


def validate_primitive(primitive_path: str) -> list[dict]:
    """Validate a single primitive folder against spec 001.

    Returns a list of diagnostic dicts, each with keys:
    ``code``, ``severity``, ``ref``, ``path``, ``line``, ``message``.
    """
    path = Path(primitive_path).resolve()
    diagnostics: list[dict] = []

    if not path.is_dir():
        diagnostics.append({
            "code": "E010",
            "severity": "error",
            "ref": "",
            "path": str(path),
            "line": 0,
            "message": f"Primitive folder not found: {path}",
        })
        return diagnostics

    entry_files = {
        "agent": "AGENT.md",
        "skill": "SKILL.md",
        "steering": "STEERING.md",
        "hook": "HOOK.yaml",
    }

    found_entry = None
    entry_type = None
    for t, f in entry_files.items():
        if (path / f).exists():
            found_entry = f
            entry_type = t
            break

    if not found_entry:
        diagnostics.append({
            "code": "E020",
            "severity": "error",
            "ref": "",
            "path": str(path),
            "line": 0,
            "message": f"No entry file found in {path}. Expected one of: {list(entry_files.values())}",
        })
        return diagnostics

    try:
        content = (path / found_entry).read_text()
    except Exception as e:
        diagnostics.append({
            "code": "E020",
            "severity": "error",
            "ref": "",
            "path": str(path),
            "line": 0,
            "message": f"Could not read {found_entry}: {e}",
        })
        return diagnostics

    if entry_type == "hook":
        # Hook: whole file is YAML
        yaml_data = yaml_loads(content)
        if "name" not in yaml_data:
            diagnostics.append({
                "code": "E080",
                "severity": "error",
                "ref": f"{entry_type}/{path.name}",
                "path": str(path),
                "line": 1,
                "message": "Hook frontmatter missing required 'name' field",
            })
        # Check for placeholder description (W111) for hooks
        if "description" in yaml_data:
            desc = yaml_data.get("description", "")
            if desc.strip() == "TODO: describe when to use this primitive.":
                diagnostics.append({
                    "code": "W111",
                    "severity": "warning",
                    "ref": f"{entry_type}/{path.name}",
                    "path": str(path),
                    "line": 1,
                    "message": "Placeholder description found; add a description later; prim validate will warn (W111)",
                })
    else:
        # Markdown types: check for frontmatter
        if not content.startswith("---\n"):
            diagnostics.append({
                "code": "E020",
                "severity": "error",
                "ref": f"{entry_type}/{path.name}",
                "path": str(path),
                "line": 1,
                "message": f"Missing YAML frontmatter in {found_entry}",
            })
        else:
            try:
                close_idx = content.index("---\n", 4)
                yaml_body = content[4:close_idx]
                import yaml as _yaml
                frontmatter = _yaml.safe_load(yaml_body)

                if frontmatter is None:
                    diagnostics.append({
                        "code": "E020",
                        "severity": "error",
                        "ref": f"{entry_type}/{path.name}",
                        "path": str(path),
                        "line": 1,
                        "message": "Frontmatter parsed as None",
                    })
                else:
                    if entry_type == "agent":
                        for field in ("name", "type", "version", "description"):
                            if field not in frontmatter:
                                diagnostics.append({
                                    "code": "E050" if field == "description" else f"missing_{field}",
                                    "severity": "error",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": f"Missing required field '{field}' in agent frontmatter",
                                })
                        # Check for placeholder description (W111)
                        if "description" in frontmatter:
                            desc = frontmatter.get("description", "")
                            if desc.strip() == "TODO: describe when to use this primitive.":
                                diagnostics.append({
                                    "code": "W111",
                                    "severity": "warning",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": "Placeholder description found; add a description later; prim validate will warn (W111)",
                                })
                    elif entry_type == "skill":
                        for field in ("name", "type", "version", "description"):
                            if field not in frontmatter:
                                diagnostics.append({
                                    "code": "E050" if field == "description" else f"missing_{field}",
                                    "severity": "error",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": f"Missing required field '{field}' in skill frontmatter",
                                })
                        # Check for placeholder description (W111)
                        if "description" in frontmatter:
                            desc = frontmatter.get("description", "")
                            if desc.strip() == "TODO: describe when to use this primitive.":
                                diagnostics.append({
                                    "code": "W111",
                                    "severity": "warning",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": "Placeholder description found; add a description later; prim validate will warn (W111)",
                                })
                    elif entry_type == "steering":
                        for field in ("name", "type", "version", "description", "inclusion"):
                            if field not in frontmatter:
                                diagnostics.append({
                                    "code": "E050" if field == "description" else f"missing_{field}",
                                    "severity": "error",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": f"Missing required field '{field}' in steering frontmatter",
                                })
                        # Check for placeholder description (W111)
                        if "description" in frontmatter:
                            desc = frontmatter.get("description", "")
                            if desc.strip() == "TODO: describe when to use this primitive.":
                                diagnostics.append({
                                    "code": "W111",
                                    "severity": "warning",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": "Placeholder description found; add a description later; prim validate will warn (W111)",
                                })
                    elif entry_type == "hook":
                        for field in ("name", "type", "version", "description", "event", "action"):
                            if field not in frontmatter:
                                diagnostics.append({
                                    "code": "E050" if field == "description" else f"missing_{field}",
                                    "severity": "error",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": f"Missing required field '{field}' in hook frontmatter",
                                })
                        # Check for placeholder description (W111)
                        if "description" in frontmatter:
                            desc = frontmatter.get("description", "")
                            if desc.strip() == "TODO: describe when to use this primitive.":
                                diagnostics.append({
                                    "code": "W111",
                                    "severity": "warning",
                                    "ref": f"{entry_type}/{path.name}",
                                    "path": str(path),
                                    "line": 1,
                                    "message": "Placeholder description found; add a description later; prim validate will warn (W111)",
                                })
            except Exception as e:
                diagnostics.append({
                    "code": "E020",
                    "severity": "error",
                    "ref": f"{entry_type}/{path.name}",
                    "path": str(path),
                    "line": 1,
                    "message": f"Error parsing frontmatter in {found_entry}: {e}",
                })

    return diagnostics


def validate_primitive_full(primitive_path: str) -> list[dict]:
    """Full validation return diagnostics list."""
    return validate_primitive(primitive_path)


# ---------------------------------------------------------------------------
# Primitive scaffolding (templates from spec 002)
# ---------------------------------------------------------------------------

def scaffold_primitive(
    workspace_root: Path | str,
    primitive_type: str,
    name: str,
    description: str | None = None,
    from_ref: str | None = None,
    force: bool = False,
) -> dict:
    """Scaffold a new primitive from a template at version 0.1.0.

    Returns a dict with the created primitive's path and version.
    """
    from pathlib import Path

    ws_root = Path(workspace_root).resolve()

    # Validate type
    if primitive_type not in ("agent", "skill", "steering", "hook"):
        raise ValueError(f"Invalid primitive type: {primitive_type}")

    # Validate name
    if not is_valid_name(name):
        raise ValueError(f"Invalid name '{name}': must match ^[a-z0-9]+(-[a-z0-9]+)*$")

    # Default paths (could be configurable via prim.yaml later)
    type_paths = {
        "agent": "agents",
        "skill": "skills",
        "steering": "steering",
        "hook": "hooks",
    }

    primitive_dir = ws_root / type_paths[primitive_type] / name

    # Check if folder exists
    if primitive_dir.exists():
        entry_file = {
            "agent": "AGENT.md",
            "skill": "SKILL.md",
            "steering": "STEERING.md",
            "hook": "HOOK.yaml",
        }[primitive_type]

        if (primitive_dir / entry_file).exists() and not force:
            raise FileExistsError(f"Primitive {primitive_type}/{name} already exists")

        if not force:
            raise FileExistsError(f"Folder {primitive_dir} exists but has no entry file")

    # Create directory
    primitive_dir.mkdir(parents=True, exist_ok=True)

    # Description handling - quote for YAML safety
    desc = description or "TODO: describe when to use this primitive."
    # Escape for YAML - wrap in quotes
    desc_yaml = f'"{desc}"'

    # Template content by type
    templates = {
        "agent": f"""---
name: {name}
type: agent
version: 0.1.0
description: {desc_yaml}
tools: []
---
You are <describe the agent's role>.
""",
        "skill": f"""---
name: {name}
type: skill
version: 0.1.0
description: {desc_yaml}
---
# {name.replace('-', ' ').title()}

## When to use

## Steps
""",
        "steering": f"""---
name: {name}
type: steering
version: 0.1.0
description: {desc_yaml}
inclusion: always
---
# {name.replace('-', ' ').title()}
""",
        "hook": f"""---
name: {name}
type: hook
version: 0.1.0
description: {desc_yaml}
event: post_tool_use
action:
  command: ./run.sh
timeout: 60
""",
    }

    # Hook also needs run.sh
    if primitive_type == "hook":
        run_sh = primitive_dir / "run.sh"
        run_sh.write_text("#!/usr/bin/env sh\n# Hook script\n# TODO: implement hook logic\nexit 0\n")
        run_sh.chmod(0o755)

    # Write entry file
    entry_files = {
        "agent": "AGENT.md",
        "skill": "SKILL.md",
        "steering": "STEERING.md",
        "hook": "HOOK.yaml",
    }
    entry_file = primitive_dir / entry_files[primitive_type]
    entry_file.write_text(templates[primitive_type])

    # If --from is specified, copy additional files
    if from_ref:
        # TODO: implement copying from existing primitive
        pass

    return {
        "path": str(primitive_dir),
        "version": "0.1.0",
    }


def load_primitives(workspace_root: Path | str, refs: list[dict] | None = None) -> list:
    """Load all primitives from a workspace, or filter by refs."""
    from pathlib import Path

    ws_root = Path(workspace_root).resolve()

    type_paths = {
        "agent": "agents",
        "skill": "skills",
        "steering": "steering",
        "hook": "hooks",
    }

    primitives = []

    # If refs is provided, filter to only those
    if refs:
        ref_set = set()
        for r in refs:
            if r.get("type") and r.get("name"):
                ref_set.add((r["type"], r["name"]))

    for ptype, tpath in type_paths.items():
        type_dir = ws_root / tpath
        if not type_dir.is_dir():
            continue

        for pname_dir in type_dir.iterdir():
            if not pname_dir.is_dir():
                continue

            # Skip .gitkeep and hidden
            if pname_dir.name.startswith("."):
                continue

            # Filter by refs if provided
            if refs and (ptype, pname_dir.name) not in ref_set:
                continue

            parsed = {"type": ptype, "name": pname_dir.name}
            prim = load_primitive(parsed, workspace_root=ws_root)
            if prim:
                primitives.append(prim)

    return primitives


def load_primitive(parsed_ref: dict, workspace_root: str | None = None) -> dict | None:
    """Load a primitive's entry file and return its data.

    This is a convenience wrapper used by CLI ``show`` command.
    """
    from pathlib import Path

    ptype = parsed_ref.get("type")
    pname = parsed_ref.get("name")

    if not ptype or not pname:
        return None

    # Map primitive type to directory name
    type_paths = {
        "agent": "agents",
        "skill": "skills",
        "steering": "steering",
        "hook": "hooks",
    }
    dir_name = type_paths.get(ptype, ptype)

    root = Path(workspace_root) if workspace_root else Path.cwd()
    primitive_dir = root / dir_name / pname

    if not primitive_dir.is_dir():
        return None

    entry_file = {
        "agent": "AGENT.md",
        "skill": "SKILL.md",
        "steering": "STEERING.md",
        "hook": "HOOK.yaml",
    }.get(ptype)

    if not entry_file or not (primitive_dir / entry_file).exists():
        return None

    try:
        content = (primitive_dir / entry_file).read_text()
    except Exception:
        return None

    if ptype != "hook" and content.startswith("---\n"):
        try:
            close_idx = content.index("---\n", 4)
            fm_text = content[4:close_idx]
            body_text = content[close_idx + 4:]
            import yaml as _yaml
            frontmatter = _yaml.safe_load(fm_text) or {}
            return {
                "ref": f"{ptype}/{pname}",
                "version": frontmatter.get("version", "0.1.0"),
                "description": frontmatter.get("description", ""),
                "frontmatter": frontmatter,
                "body": body_text,
                "path": str(primitive_dir),
                "type": ptype,
                "name": pname,
            }
        except Exception:
            return None
    else:
        return {
            "ref": f"{ptype}/{pname}",
            "version": "0.1.0",
            "description": "",
            "path": str(primitive_dir),
            "type": ptype,
            "name": pname,
        }
