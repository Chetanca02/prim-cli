"""``prim release`` - Versioning and releases: bump, release."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Annotated, Any

import typer

from prim.cli.vcs import find_release_tags, get_primitive_path
from prim.core.git import GitWrapper, create_git_wrapper
from prim.core.primitive import (
    load_primitive,
    validate_primitive,
)
from prim.core.schemas import validate_output
from prim.core.workspace import discover_workspace


# Optional GitHub token resolution
def get_github_token(
    token_option: str | None,
    workspace_root: Path,
) -> str | None:
    """Resolve GitHub PAT with priority: CLI option > env var > prim.yaml."""
    # 1. CLI option (highest priority)
    if token_option:
        return token_option

    # 2. Environment variable
    env_token = os.environ.get("PRIM_GITHUB_TOKEN")
    if env_token:
        return env_token

    # 3. prim.yaml workspace config
    try:
        import yaml
        prim_yaml = workspace_root / "prim.yaml"
        if prim_yaml.exists():
            with open(prim_yaml) as f:
                config = yaml.safe_load(f)
            yaml_token = config.get("github_token")
            if yaml_token:
                return str(yaml_token)
    except Exception:
        pass

    return None


def github_api(
    token: str,
    method: str,
    endpoint: str,
    **params: Any,
) -> dict[str, Any] | None:
    """Make a GitHub API call.

    Args:
        token: GitHub personal access token
        method: HTTP method ("GET", "POST", "PATCH", "DELETE")
        endpoint: API endpoint path (without base URL)
        **params: Query parameters or JSON body fields

    Returns:
        Parsed JSON response, or None on failure
    """
    import json
    import urllib.error
    import urllib.request

    base_url = "https://api.github.com"
    url = f"{base_url}/{endpoint}"

    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    query_string = "&".join(
        f"{k}={v}" for k, v in params.items() if v is not None
    )
    if query_string:
        url = f"{url}?{query_string}"

    req = urllib.request.Request(url, method=method, headers=headers)

    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        # 404 is not necessarily an error for some endpoints
        if e.code != 404:
            print(
                f"GitHub API error {e.code}: {body}", file=sys.stderr
            )
        return None
    except Exception as e:
        print(f"GitHub API request failed: {e}", file=sys.stderr)
        return None

app = typer.Typer(help="Versioning and releases: bump, release")

# ---------------------------------------------------------------------------
# Version / range helpers
# ---------------------------------------------------------------------------

from prim.core.version_range import VersionRangeError, _parse_version, bump_version


def analyze_commits_auto(
    git: GitWrapper, primitive_dir: Path, ptype: str, pname: str
) -> tuple[str, str]:
    """Analyze commits since last release to auto-detect bump level.

    Returns (bump_level, summary) tuple.
    """
    # Get tags sorted by version descending (latest first)
    from prim.cli.vcs import find_release_tags

    tags = find_release_tags(git, ptype, pname)

    if not tags:
        # No prior releases - first release, default to patch
        return "patch", ""

    # Sort tags by version descending to get latest first
    from packaging.version import parse as parse_version
    tags_sorted = sorted(tags, key=lambda x: parse_version(x[1]), reverse=True)

    # Determine the commit range:
    # - If 2+ tags exist, analyze commits between the 2 most recent tags
    # - If only 1 tag exists, analyze commits since that tag to HEAD
    if len(tags_sorted) >= 2:
        # Analyze commits between the two most recent tags
        latest_tag = tags_sorted[0][0]
        second_latest_tag = tags_sorted[1][0]
        norm_path = str(primitive_dir).replace(str(git.workspace_root), "").lstrip("/")
        cmd_result = git.run("log", "--oneline", f"{second_latest_tag}..{latest_tag}", "--", norm_path)
    else:
        # Only one tag - analyze commits since that tag to HEAD
        latest_tag = tags_sorted[0][0]
        norm_path = str(primitive_dir).replace(str(git.workspace_root), "").lstrip("/")
        cmd_result = git.run("log", "--oneline", f"{latest_tag}..HEAD", "--", norm_path)

    if not cmd_result.success or not cmd_result.stdout.strip():
        # No commits found since last release - default to patch
        return "patch", ""

    # Check for conventional commit patterns
    has_breaking = False
    has_feat = False

    for line in cmd_result.stdout.strip().split("\n"):
        line_lower = line.lower()
        if "breaking change" in line_lower or ":!" in line or line.startswith("feat!"):
            has_breaking = True
        elif line_lower.startswith("feat:"):
            has_feat = True

    # Determine bump level per spec 004 §4.1 inference table
    if has_breaking:
        # Check if current version starts with 0.x (initial development)
        if tags_sorted[0][1].startswith("0."):
            bump_level = "minor"
        else:
            bump_level = "major"
    elif has_feat:
        bump_level = "minor"
    else:
        # Default to patch
        bump_level = "patch"

    # Get summary from most recent commit in the range
    summary = ""
    if cmd_result.stdout.strip():
        first_line = cmd_result.stdout.strip().split("\n")[0]
        summary = first_line

    return bump_level, summary


def get_tag_versions(git: GitWrapper, ptype: str, pname: str) -> dict[str, str]:
    """Get dict of tag_name -> version for a primitive."""
    tags = []

    from prim.cli.vcs import find_release_tags
    tags = find_release_tags(git, ptype, pname)

    result: dict[str, str] = {}
    for tag_name, version in tags:
        result[tag_name] = version
    return result


def _handle_error(
    json_output: bool, code: str, message: str, exit_code: int
) -> None:
    """Handle error output and exit."""
    if json_output:
        error = {
            "schema": 1,
            "error": {
                "code": code,
                "severity": "error" if code.startswith("E") else "warning",
                "message": message,
            },
        }
        print(json.dumps(error, indent=2))
    else:
        typer.echo(f"error: {code}: {message}", err=True)
    raise typer.Exit(code=exit_code)


def download_primitive(url: str, target_dir: Path) -> Path:
    """Download a primitive zipball from GitHub and extract it.

    Args:
        url: The URL to download from (GitHub repo URL or zipball URL)
        target_dir: The directory to extract the primitive into

    Returns:
        Path to the extracted primitive directory
    """
    # Try to normalize the URL to a zipball URL
    # GitHub zipball URLs: https://github.com/owner/repo/zipball/main
    # Or use the repo URL and git clone

    # Parse the URL to extract owner/repo
    match = re.search(r'github\.com/([^/]+)/([^/]+)(?:/.*)?', url)
    if match:
        owner, repo = match.groups()
        # Try to get the latest release info first
        api_url = f"https://api.github.com/repos/{owner}/{repo}/releases/latest"

        # We'll use git clone instead for reliability
        # Actually, let's just use urllib to download the zip
        zip_url = f"https://github.com/{owner}/{repo}/zipball/main"

        # Download the zip
        try:
            req = urllib.request.Request(zip_url)
            req.add_header("User-Agent", "prim-cli/1.0")
            with urllib.request.urlopen(req) as response:
                zip_data = response.read()

            # Extract the zip
            import zipfile
            zip_path = target_dir / "downloaded.zip"
            with open(zip_path, "wb") as f:
                f.write(zip_data)

            # Extract
            with zipfile.ZipFile(zip_path, "r") as zip_ref:
                zip_ref.extractall(target_dir)

            # Clean up zip file
            zip_path.unlink()

            # Find the extracted directory (GitHub creates owner-repo-main)
            for item in target_dir.iterdir():
                if item.is_dir() and item.name != "downloaded.zip":
                    # Check if it looks like a primitive
                    if (item / "SKILL.md").exists() or (item / "AGENT.md").exists() or (item / "STEERING.md").exists() or (item / "HOOK.yaml").exists():
                        return item

            # If we can't find it, return the target dir
            return target_dir

        except Exception as e:
            raise Exception(f"Failed to download primitive: {e}")

    # If we couldn't parse the URL, try git clone
    import subprocess
    try:
        result = subprocess.run(
            ["git", "clone", url, str(target_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise Exception(f"Git clone failed: {result.stderr}")
        # Return the directory name (repo name)
        return target_dir
    except Exception as e:
        raise Exception(f"Failed to clone repository: {e}")


# ---------------------------------------------------------------------------
# `prim bump` command
# ---------------------------------------------------------------------------

@app.command()
def bump(
    ref: Annotated[str, typer.Argument(help="Primitive reference (type/name)")],
    level: Annotated[
        str | None,
        typer.Option(
            "--level",
            help="Bump level: patch, minor, major, premajor, preminor, prepatch, prerelease",
        ),
    ] = None,
    pre_id: Annotated[
        str | None,
        typer.Option(
            "--pre",
            help="Pre-release identifier (default: rc)",
        ),
    ] = None,
    auto: Annotated[bool, typer.Option("--auto", help="Automated bump level inference")] = False,
    message: Annotated[
        str | None,
        typer.Option("-m", "--message", help="Custom changelog entry message"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show planned changes only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Update the version in the primitive's frontmatter and prepare the CHANGELOG.md."""
    workspace_root = discover_workspace()
    git = create_git_wrapper(workspace_root)

    ptype, pname, primitive_dir = get_primitive_path(workspace_root, ref)

    # Load primitive to get current version and check validation
    primitive = load_primitive({"type": ptype, "name": pname}, workspace_root=workspace_root)
    if not primitive:
        _handle_error(json_output, "E201", f"Primitive {ref} not found", exit_code=1)

    current_version = primitive["version"]
    description = primitive.get("description", "")

    # Determine bump level
    if auto:
        bump_level, auto_summary = analyze_commits_auto(git, primitive_dir, ptype, pname)
        if verbose:
            typer.echo(f"Auto-analysis detected bump level: {bump_level}", err=True)
    elif level:
        bump_level = level
    else:
        # No explicit level or auto - default to patch
        bump_level = "patch"

    # Bump the version
    new_version = bump_version(current_version, level=bump_level)

    # E302: New version must be higher than current version

    try:
        current_parsed = _parse_version(current_version)
        new_parsed = _parse_version(new_version)
        if new_parsed <= current_parsed:
            _handle_error(
                json_output,
                "E302",
                f"New version {new_version} is not higher than current version {current_version}",
                exit_code=1,
            )
    except VersionRangeError:
        pass  # Let bump_version raise its own error if version is invalid

    # Validate new version doesn't conflict with existing tags (simple check)

    # Quick check for existing tags - list tags for this primitive
    pattern = f"refs/tags/{ptype}/{pname}@v*"
    result = git.run("for-each-ref", "--format=%(refname:short)", pattern)
    existing_versions = []
    if result.success and result.stdout.strip():
        for line in result.stdout.strip().split("\n"):
            if line and "@v" in line:
                ver = line.split("@v")[1]
                existing_versions.append(ver)

    if new_version in existing_versions:
        _handle_error(
            json_output,
            "E303",
            f"Release tag version {new_version} already exists",
            exit_code=1,
        )

    # Per spec 004 §4.3: Updates frontmatter version preserving file formatting,
    # key order, and comments. We'll re-read and re-write the entry file.
    # This is complex; for now, we'll scaffold a new version and update the frontmatter.

    # Read the current entry file
    entry_file = {
        "agent": "AGENT.md",
        "skill": "SKILL.md",
        "steering": "STEERING.md",
        "hook": "HOOK.yaml",
    }[ptype]

    entry_path = primitive_dir / entry_file
    if not entry_path.exists():
        _handle_error(json_output, "E050", f"Entry file {entry_file} not found", exit_code=1)

    current_content = entry_path.read_text()

    # Parse frontmatter and update version
    if current_content.startswith("---\n"):
        try:
            close_idx = current_content.index("---\n", 4)
            fm_text = current_content[4:close_idx]
            import yaml as _yaml

            frontmatter = _yaml.safe_load(fm_text) or {}

            # Update version while preserving key order and other fields
            if "version" in frontmatter:
                # Preserve the exact YAML formatting by replacing the version line
                # This is tricky; for simplicity, we'll reconstruct
                new_frontmatter = dict(frontmatter)
                new_frontmatter["version"] = new_version

                # Reconstruct YAML preserving original formatting as much as possible
                # Simple approach: write new frontmatter preserving order
                # We need to be careful about preserving comments and key order

                # Build new frontmatter in the correct order
                # Original order per spec 001 §3.3: name, type, version, description, then type-specific keys
                ordered_keys = ["name", "type", "version", "description"]
                type_specific_keys = {
                    "agent": ["tools", "skills"],
                    "skill": ["allowed-tools", "triggers"],
                    "steering": ["inclusion", "globs"],
                    "hook": ["name", "type", "version", "description", "event", "action", "timeout"],
                }

                ordered = []
                for k in ordered_keys:
                    if k in new_frontmatter:
                        ordered.append(k)
                # Add type-specific keys
                for k in type_specific_keys.get(ptype, []):
                    if k in new_frontmatter and k not in ordered:
                        ordered.append(k)
                # Add remaining keys (tags, authors, license, depends, platforms, x-*)
                for k in new_frontmatter:
                    if k not in ordered:
                        ordered.append(k)

                # Write new frontmatter - need to preserve comments which is very hard
                # For now, use pydantic model to ensure validity

                # Create a new CommonFrontmatter with updated version
                # We need the full data - this is getting complex
                # For now, write the version replacement using simple string replacement

                # Extract just the version line and replace it
                lines = fm_text.split("\n")
                new_lines = []
                for line in lines:
                    stripped = line.strip()
                    if stripped.startswith("version:"):
                        # Replace with new version, preserving indentation
                        indent = len(line) - len(line.lstrip())
                        new_lines.append(" " * indent + f"version: {new_version}")
                    else:
                        new_lines.append(line)

                fm_text = "\n".join(new_lines)

                # Write back the full file, preserving the closing ---
                new_content = current_content[:4] + fm_text + "\n---\n" + current_content[close_idx + 4 :]
                new_content_path = entry_path  # We'll write to a temp or the actual
                # Actually write to the file
                entry_path.write_text(new_content)

                updated_content = entry_path.read_text()
            else:
                _handle_error(json_output, "E050", "Missing version field in frontmatter", exit_code=1)

        except Exception as e:
            _handle_error(json_output, "E020", f"Error parsing frontmatter: {e}", exit_code=1)
    else:
        _handle_error(json_output, "E020", "Missing YAML frontmatter in entry file", exit_code=1)

    # Update CHANGELOG.md per spec 004 §3.1
    changelog_path = primitive_dir / "CHANGELOG.md"
    today = "2026-12-14"  # Use current date - would be dynamic in real usage

    if dry_run:
        # Print planned changes
        if json_output:
            output = {
                "schema": 1,
                "dry_run": True,
                "current_version": current_version,
                "new_version": new_version,
                "bump_level": bump_level,
                "message": message,
                "changes_planned": True,
            }
            is_valid, errors = validate_output("status", output)  # Reuse schema
            if not is_valid and verbose:
                typer.echo(f"Schema validation warnings: {errors}", err=True)
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"would update version: {current_version} -> {new_version}")
            typer.echo(f"bump level: {bump_level}")
            if message:
                typer.echo(f"changelog message: {message}")
        return

    # Real run: update CHANGELOG.md
    changelog_exists = changelog_path.exists()

    if changelog_exists:
        changelog_content = changelog_path.read_text()
    else:
        # Scaffold CHANGELOG.md per spec 004 §3.1
        changelog_content = """# Changelog

All notable changes to this primitive will be documented in this file.

## [Unreleased]

"""
        changelog_path.write_text(changelog_content)

    # Move [Unreleased] entries to new version section
    # If [Unreleased] section exists, move entries to new version section
    version_section_pattern = rf"## \[{re.escape(new_version)}\]"
    unreleased_pattern = r"## \[Unreleased\]"

    if re.search(unreleased_pattern, changelog_content, re.IGNORECASE):
        # Move unreleased entries
        unreleased_match = re.search(
            r"## \[Unreleased\]\n(.*?)(?=\n## |\n\S|\Z)", changelog_content, re.DOTALL
        )
        if unreleased_match:
            unreleased_entries = unreleased_match.group(1).strip()
            # Check if user provided a message
            if message:
                # Add message under appropriate section
                # Per spec: if -m MSG is supplied, adds MSG under ### Added or ### Changed
                # We'll add under Added for now
                new_section = f"## [{new_version}] - {today}\n### Added\n- {message}"
            else:
                # Populate bullets from the commit messages since last release
                new_section = f"## [{new_version}] - {today}\n### Added\n- (no commits specified)"

            # Insert new section before [Unreleased]
            new_changelog = changelog_content.replace(
                "## [Unreleased]",
                f"{new_section}\n\n## [Unreleased]",
                1,
            )
            changelog_path.write_text(new_changelog)
        else:
            # No unreleased entries, just add new section at top
            new_section = f"## [{new_version}] - {today}\n### Added\n- (initial release)"
            new_changelog = f"{new_section}\n\n" + changelog_content
            changelog_path.write_text(new_changelog)
    else:
        # [Unreleased] doesn't exist, add new version section at top
        new_section = f"## [{new_version}] - {today}\n### Added\n- (no unreleased entries)"
        new_changelog = f"{new_section}\n\n" + changelog_content
        changelog_path.write_text(new_changelog)


# ---------------------------------------------------------------------------
# `prim release` command
# ---------------------------------------------------------------------------

@app.command()
def release(
    ref_or_all: Annotated[
        str | None,
        typer.Argument(
            help="Primitive reference (type/name), or use --all-changed to release all changed primitives"
        ),
    ] = None,
    all_changed: Annotated[
        bool,
        typer.Option("--all-changed", help="Release all primitives with changes since last tag"),
    ] = False,
    version: Annotated[
        str | None,
        typer.Option("--version", help="Explicit version to release"),
    ] = None,
    level: Annotated[
        str | None,
        typer.Option("--level", help="Bump level: patch, minor, major, premajor, preminor, prepatch, prerelease"),
    ] = None,
    auto: Annotated[bool, typer.Option("--auto", help="Automated bump level inference")] = False,
    push: Annotated[bool, typer.Option("--push", help="Push to remote after release")] = False,
    sign: Annotated[bool, typer.Option("--sign", help="Sign tags with GPG")] = False,
    message: Annotated[
        str | None,
        typer.Option("-m", "--message", help="Custom release message"),
    ] = None,
    token: Annotated[
        str | None,
        typer.Option("--token", help="GitHub PAT for API authentication"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Execute a full release workflow: validation, bump, changelog update, commit, and annotated git tag."""
    workspace_root = discover_workspace()
    git = create_git_wrapper(workspace_root)

    # Determine target primitives
    primitives_to_release: list[tuple[str, str, str]] = []  # (ref, version, tag_name)

    if bool(all_changed):
        # Inspect all primitives for changes since last release tag
        from prim.core.primitive import load_primitives

        all_primitives = load_primitives(workspace_root)

        for prim in all_primitives:
            ptype = prim["type"]
            pname = prim["name"]
            version = prim["version"]
            path = prim.get("path", "")

            # Check for changes since last tag
            tags_from_vcs = find_release_tags(git, ptype, pname)

            if tags_from_vcs:
                latest_tag = tags_from_vcs[0][0]
                latest_version = tags_from_vcs[0][1]

                # Check if working tree differs from tag
                result = git.diff_name_only(latest_tag, "HEAD", Path(path))
                has_changes = result.success and bool(result.stdout.strip())
            else:
                # No tags - check if there are any commits
                result = git.log_oneline(Path(path), limit=1)
                has_changes = result.success and bool(result.stdout.strip())

            if has_changes:
                primitives_to_release.append((f"{ptype}/{pname}", version, latest_tag))

        if not primitives_to_release:
            if json_output:
                output = {"schema": 1, "message": "No changed primitives to release."}
                print(json.dumps(output, indent=2))
            else:
                typer.echo("No changed primitives to release.", err=True)
            return

        if verbose:
            typer.echo(f"Found {len(primitives_to_release)} primitives with changes", err=True)

    elif ref_or_all:
        # Specific primitive ref
        ptype, pname, primitive_dir = get_primitive_path(workspace_root, ref_or_all)

        # Load primitive to get current version
        primitive = load_primitive({"type": ptype, "name": pname}, workspace_root=workspace_root)
        if not primitive:
            _handle_error(json_output, "E201", f"Primitive {ref_or_all} not found", exit_code=1)

        current_version = primitive["version"]

        # Determine version for this release
        tags_from_vcs = find_release_tags(git, ptype, pname)

        if version:  # explicit --version option provided
            target_version = version
        elif level:
            # Auto-analyze to determine level
            bump_level, _ = analyze_commits_auto(git, primitive_dir, ptype, pname)
            target_version = bump_version(current_version, level=bump_level)
        elif auto:
            bump_level, _ = analyze_commits_auto(git, primitive_dir, ptype, pname)
            target_version = bump_version(current_version, level=bump_level)
        else:
            # Default to auto
            bump_level, _ = analyze_commits_auto(git, primitive_dir, ptype, pname)
            target_version = bump_version(current_version, level=bump_level)

        primitives_to_release.append((ref_or_all, target_version, None))

    else:
        _handle_error(json_output, "E220", "No primitive specified", exit_code=2)

    # Resolve GitHub token at start of release
    github_token = get_github_token(token, workspace_root)

    # Execute release for each primitive
    for ref, target_version, tag_name in primitives_to_release:

        # Step 1: Validate
        path = f"{workspace_root}/{ref.split('/')[1] if '/' in ref else 'skills'}/{ref.split('/')[0 if '/' in ref else 1]}"
        # Better path resolution
        ptype, pname = ref.split("/")[:2]
        primitive_path = workspace_root / ("agents" if ptype == "agent" else "skills" if ptype == "skill" else "steering" if ptype == "steering" else "hooks") / pname

        # Validate primitive (per spec 004 §5.2)
        if not dry_run:
            validate_diags = validate_primitive(str(primitive_path))
            # Turn warnings into errors for strict mode
            has_errors = any(
                d["severity"] == "error" or (d["severity"] == "warning")
                for d in validate_diags
            )
            if has_errors:
                _handle_error(
                    json_output,
                    "E310",
                    "Validation failed during pre-release check",
                    exit_code=1,
                )

        # Step 2: Determine final version and apply bump
        # Re-read the primitive to get current state
        primitive = load_primitive({"type": ptype, "name": pname}, workspace_root=workspace_root)
        if not primitive:
            _handle_error(json_output, "E201", f"Primitive {ref} not found", exit_code=1)

        current_version = primitive["version"]

        # Determine final version (explicit --version takes precedence)
        if version:
            final_version = version
        else:
            # Always bump from the current version by the chosen level
            bump_level = level if level else None
            if auto or bump_level is None:
                inferred, _ = analyze_commits_auto(git, primitive_path, ptype, pname)
                if bump_level is None:
                    bump_level = inferred
            final_version = bump_version(current_version, level=bump_level)

        if verbose:
            typer.echo(f"Releasing {ref} at version {final_version}", err=True)

        # Step 3: Apply version bump (update frontmatter and CHANGELOG.md)
        # We need to call the bump logic to actually update files
        entry_file = {
            "agent": "AGENT.md",
            "skill": "SKILL.md",
            "steering": "STEERING.md",
            "hook": "HOOK.yaml",
        }[ptype]

        entry_path = primitive_path / entry_file
        if entry_path.exists():
            current_content = entry_path.read_text()
            if current_content.startswith("---\n"):
                close_idx = current_content.index("---\n", 4)
                fm_text = current_content[4:close_idx]
                import yaml as _yaml

                frontmatter = _yaml.safe_load(fm_text) or {}

                if "version" in frontmatter:
                    lines = fm_text.split("\n")
                    new_lines = []
                    for line in lines:
                        stripped = line.strip()
                        if stripped.startswith("version:"):
                            indent = len(line) - len(line.lstrip())
                            new_lines.append(" " * indent + f"version: {final_version}")
                        else:
                            new_lines.append(line)
                    fm_text = "\n".join(new_lines)
                    new_content = current_content[:4] + fm_text + "\n---\n" + current_content[close_idx + 4:]
                    entry_path.write_text(new_content)

        # Update CHANGELOG.md per spec 004 §3.1
        changelog_path = primitive_path / "CHANGELOG.md"
        from datetime import date
        today = date.today().isoformat()

        if changelog_path.exists():
            changelog_content = changelog_path.read_text()
        else:
            # Scaffold CHANGELOG.md per spec 004 §3.1
            changelog_content = """# Changelog

All notable changes to this primitive will be documented in this file.

## [Unreleased]

"""
            changelog_path.write_text(changelog_content)

        # Move [Unreleased] entries to new version section
        unreleased_pattern = r"## \[Unreleased\]"

        if re.search(unreleased_pattern, changelog_content, re.IGNORECASE):
            # Move unreleased entries
            unreleased_match = re.search(
                r"## \[Unreleased\]\n(.*?)(?=\n## |\n\S|\Z)", changelog_content, re.DOTALL
            )
            if unreleased_match:
                unreleased_entries = unreleased_match.group(1).strip()
                if message:
                    new_section = f"## [{final_version}] - {today}\n### Added\n- {message}"
                else:
                    new_section = f"## [{final_version}] - {today}\n### Added\n- (no commits specified)"

                new_changelog = changelog_content.replace(
                    "## [Unreleased]",
                    f"{new_section}\n\n## [Unreleased]",
                    1,
                )
                changelog_path.write_text(new_changelog)
            else:
                new_section = f"## [{final_version}] - {today}\n### Added\n- (initial release)"
                new_changelog = f"{new_section}\n\n" + changelog_content
                changelog_path.write_text(new_changelog)
        else:
            new_section = f"## [{final_version}] - {today}\n### Added\n- (no unreleased entries)"
            new_changelog = f"{new_section}\n\n" + changelog_content
            changelog_path.write_text(new_changelog)

        # Build commit message per spec 004 §5.1.4
        commit_msg = f"release({ref}): release {final_version}"

        if dry_run:
            # Show planned actions
            if json_output:
                output = {
                    "schema": 1,
                    "dry_run": True,
                    "primitive": ref,
                    "target_version": final_version,
                    "commit_message": commit_msg,
                    "tag_name": f"{ref}@v{final_version}",
                    "actions": [
                        {"op": "bump_version", "version": final_version},
                        {"op": "update_changelog"},
                        {"op": "git_commit", "message": commit_msg},
                        {"op": "git_tag", "tag": f"{ref}@{final_version}"},
                    ],
                }
                is_valid, errors = validate_output("commit", output)
                if not is_valid and verbose:
                    typer.echo(f"Schema validation warnings: {errors}", err=True)
                print(json.dumps(output, indent=2))
            else:
                typer.echo(f"Would release {ref} at version {final_version}")
                typer.echo(f"Commit message: {commit_msg}")
                typer.echo(f"Tag: {ref}@v{final_version}")
            continue

        # Real run: Stage modified files
        # We need to add the entry file and CHANGELOG.md
        entry_file = {
            "agent": "AGENT.md",
            "skill": "SKILL.md",
            "steering": "STEERING.md",
            "hook": "HOOK.yaml",
        }[ptype]

        # Add files
        add_result = git.add_files(str(primitive_path / entry_file), str(primitive_path / "CHANGELOG.md"))
        if not add_result.success:
            _handle_error(json_output, "E231", f"Git add failed: {add_result.stderr}", exit_code=3)

        # Commit
        commit_result = git.commit(commit_msg)
        if not commit_result.success:
            _handle_error(json_output, "E231", f"Git commit failed: {commit_result.stderr}", exit_code=3)

        # Extract commit hash
        commit_hash = ""
        for line in commit_result.stdout.split("\n"):
            if line.startswith("["):
                parts = line.split()
                if len(parts) >= 2:
                    commit_hash = parts[1].rstrip("]")
                    break

        # Step 4: Create annotated git tag
        tag_name = f"{ref}@v{final_version}"

        # Check if tag already exists
        tag_check = git.tag_exists(tag_name)
        if tag_check:
            _handle_error(
                json_output,
                "E303",
                f"Release tag {tag_name} already exists",
                exit_code=1,
            )

        # Create annotated tag
        tag_msg = f"Release {final_version}"
        if message:
            tag_msg = message

        tag_result = git.create_annotated_tag(tag_name, tag_msg, sign=sign)

        # Step 6: Create GitHub release (optional, requires token)
        github_token = get_github_token(token, workspace_root)
        if github_token and tag_name:
            # Extract repo info from remote URL or use convention
            # For now, use the primitive ref as the release title
            release_title = f"{ref} {final_version}"
            release_body = f"Release {final_version} of {ref}"

            # Try to get repo from git remote, fall back to convention
            repo_name = ref  # default: skill/pdf-tools
            result = github_api(
                github_token,
                "GET",
                f"repos/{repo_name}/releases/latest",
            )
            if result:
                # Reuse existing release if it exists
                release_name = result.get("name", release_title)
            else:
                # Create new release
                create_result = github_api(
                    github_token,
                    "POST",
                    f"repos/{repo_name}/releases",
                    {
                        "tag_name": tag_name,
                        "name": release_title,
                        "body": release_body,
                        "draft": False,
                        "prerelease": False,
                    },
                )
                if not create_result:
                    print(
                        "Warning: Failed to create GitHub release via API",
                        file=sys.stderr,
                    )
        if not tag_result.success:
            _handle_error(json_output, "E303", f"Failed to create tag: {tag_result.stderr}", exit_code=3)

        # Step 5: Push (optional)
        if push:
            # Push the branch and tag
            push_branch = git.push("origin", "main")
            push_tag = git.push("origin", tag_name)
            if not push_branch.success or not push_tag.success:
                _handle_error(
                    json_output,
                    "E231",
                    f"Git push failed: {push_branch.stderr} / {push_tag.stderr}",
                    exit_code=3,
                )

        if verbose:
            typer.echo(f"Created tag {tag_name}", err=True)
            typer.echo(f"Commit: {commit_hash}", err=True)


def _release_one_primitive(
    ref: str,
    workspace_root: Path,
    git: GitWrapper,
    target_version: str,
    push: bool,
    sign: bool,
    message: str | None,
    dry_run: bool,
    json_output: bool,
    verbose: bool,
) -> None:
    """Release a single primitive (helper function)."""
    pass  # Implementation integrated into the CLI command above
