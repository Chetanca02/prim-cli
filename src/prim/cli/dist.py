"""``prim dist`` - Distribution: install, update, prim.lock, consumer outdated, changelog.

Per spec 007.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
import yaml

from prim.core.primitive import parse_ref
from prim.core.workspace import discover_workspace

app = typer.Typer(help="Distribution: install, update, lockfile, changelog")

LOCKFILE_NAME = "prim.lock"


def _load_lockfile(workspace_root: Path) -> dict:
    """Load prim.lock, returning empty structure if missing."""
    lockfile = workspace_root / LOCKFILE_NAME
    if not lockfile.exists():
        return {"schema": 1, "installed": []}
    with open(lockfile) as f:
        return yaml.safe_load(f) or {"schema": 1, "installed": []}


def _save_lockfile(workspace_root: Path, data: dict) -> None:
    """Save prim.lock."""
    lockfile = workspace_root / LOCKFILE_NAME
    with open(lockfile, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)


def _find_installed(lock_data: dict, ref: str) -> dict | None:
    """Find an installed primitive by ref in lock data."""
    for entry in lock_data.get("installed", []):
        if entry.get("ref") == ref:
            return entry
    return None


# ---------------------------------------------------------------------------
# `prim install`
# ---------------------------------------------------------------------------


@app.command()
def install(
    ref: Annotated[str, typer.Argument(help="Primitive reference (type/name@version)")],
    target: Annotated[
        Path | None,
        typer.Option("--target", help="Install target path (default: workspace type folder)"),
    ] = None,
    version: Annotated[
        str | None,
        typer.Option("--version", help="Specific version to install (default: latest)"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Install a primitive from a remote into the workspace."""
    workspace_root = discover_workspace()

    # Parse ref (may include @version)
    from prim.core.primitive import parse_ref
    parsed = parse_ref(ref)
    ptype = parsed["type"]
    pname = parsed["name"]
    requested_version = version or parsed.get("version")

    # Determine target path
    if target is None:
        type_paths = {"agent": "agents", "skill": "skills", "steering": "steering", "hook": "hooks"}
        target = workspace_root / type_paths[ptype] / pname
    else:
        target = target.resolve()

    # Load lockfile
    lock_data = _load_lockfile(workspace_root)

    # Check if already installed
    existing = _find_installed(lock_data, ref)
    if existing and not dry_run:
        typer.echo(f"Primitive {ref} already installed at version {existing['version']}", err=True)
        raise typer.Exit(code=2)

    # Determine version to install
    if requested_version:
        install_version = requested_version
    else:
        # Fetch latest from remotes
        import subprocess
        data_lock = _load_lockfile(workspace_root)  # re-read for remotes context
        # We need remotes - read prim.yaml
        prim_yaml = workspace_root / "prim.yaml"
        if prim_yaml.exists():
            with open(prim_yaml) as f:
                prim_config = yaml.safe_load(f) or {}
        else:
            prim_config = {}
        remotes = prim_config.get("remotes", {}) or {}

        install_version = None
        for remote_name, remote_url in remotes.items():
            try:
                result = subprocess.run(
                    ["git", "ls-remote", remote_url, f"refs/tags/{ptype}/{pname}@v*"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if result.returncode != 0 or not result.stdout.strip():
                    continue
                versions = []
                for line in result.stdout.strip().split("\n"):
                    if not line:
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        tag_name = parts[1].split("/")[-1]
                        if "@v" in tag_name:
                            ver = tag_name.split("@v")[1]
                            versions.append(ver)
                if versions:
                    from packaging.version import parse as parse_version
                    versions.sort(key=lambda v: parse_version(v), reverse=True)
                    remote_latest = versions[0]
                    if install_version is None or parse_version(remote_latest) > parse_version(install_version):
                        install_version = remote_latest
            except Exception:
                continue

        if install_version is None:
            typer.echo(f"error: E702: version not available on remote for {ref}", err=True)
            raise typer.Exit(code=2)

    actions = [
        {"op": "fetch", "ref": ref, "version": install_version},
        {"op": "install", "ref": ref, "target": str(target), "version": install_version},
        {"op": "record", "ref": ref, "version": install_version, "file": LOCKFILE_NAME},
    ]

    if dry_run:
        if json_output:
            output = {"schema": 1, "dry_run": True, "actions": actions}
            print(json.dumps(output, indent=2))
        else:
            for a in actions:
                typer.echo(f"would {a['op']} {a.get('ref', '')} {a.get('version', '')}")
            typer.echo(f"Dry run: {len(actions)} actions, nothing written.", err=True)
        return

    # Real run: download from remote
    import subprocess

    # Find which remote has this primitive
    prim_yaml = workspace_root / "prim.yaml"
    if prim_yaml.exists():
        with open(prim_yaml) as f:
            prim_config = yaml.safe_load(f) or {}
    else:
        prim_config = {}
    remotes = prim_config.get("remotes", {}) or {}

    source_remote = None
    source_url = None
    for remote_name, remote_url in remotes.items():
        try:
            result = subprocess.run(
                ["git", "ls-remote", remote_url, f"refs/tags/{ptype}/{pname}@v{install_version}"],
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
            if result.returncode == 0 and result.stdout.strip():
                source_remote = remote_name
                source_url = remote_url
                break
        except Exception:
            continue

    if source_remote is None:
        typer.echo(f"error: E701: primitive {ref} not found on any remote", err=True)
        raise typer.Exit(code=2)

    # Clone/fetch the primitive from the remote at the specific tag
    tag_name = f"{ptype}/{pname}@v{install_version}"

    if target.exists():
        typer.echo(f"error: E704: install target already exists: {target}", err=True)
        raise typer.Exit(code=2)

    try:
        # Use git archive to download just the tag's version of the primitive folder
        # Or clone and copy
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            clone_result = subprocess.run(
                ["git", "clone", "--depth", "1", "--branch", tag_name, source_url, str(tmp_path / "repo")],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            if clone_result.returncode != 0:
                # Fallback: try ls-remote + archive
                archive_result = subprocess.run(
                    ["git", "archive", "--remote=source_url", tag_name, f"{ptype}/{pname}/"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if archive_result.returncode != 0:
                    typer.echo(f"error: E705: failed to download {ref}@{install_version}", err=True)
                    raise typer.Exit(code=2)

            # Copy the primitive folder
            primitive_src = tmp_path / "repo" / ptype / pname
            if primitive_src.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                import shutil
                shutil.copytree(primitive_src, target)
            else:
                typer.echo(f"error: E701: primitive {ref} not found in remote repository", err=True)
                raise typer.Exit(code=2)

    except typer.Exit:
        raise
    except Exception as e:
        typer.echo(f"error: E705: install failed: {e}", err=True)
        raise typer.Exit(code=2)

    # Record in lockfile
    lock_data = _load_lockfile(workspace_root)
    installed_list = lock_data.get("installed", [])

    # Remove any existing entry for this ref
    installed_list = [e for e in installed_list if e.get("ref") != ref]

    installed_list.append({
        "ref": ref,
        "version": install_version,
        "source": source_remote,
        "installed-at": datetime.utcnow().isoformat() + "Z",
    })
    lock_data["installed"] = installed_list
    _save_lockfile(workspace_root, lock_data)

    if json_output:
        output = {
            "schema": 1,
            "ref": ref,
            "version": install_version,
            "source": source_remote,
            "target": str(target),
            "status": "installed",
        }
        print(json.dumps(output, indent=2))
    else:
        typer.echo(f"Installed {ref}@{install_version} from {source_remote} to {target}")
        typer.echo(f"Recorded in {LOCKFILE_NAME}")


# ---------------------------------------------------------------------------
# `prim update`
# ---------------------------------------------------------------------------


@app.command()
def update(
    ref: Annotated[
        str | None,
        typer.Argument(help="Optional primitive ref to update; updates all if omitted"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Update installed primitives to latest versions."""
    workspace_root = discover_workspace()
    lock_data = _load_lockfile(workspace_root)
    installed = lock_data.get("installed", [])

    if not installed:
        if json_output:
            output = {"schema": 1, "updates": [], "message": "No installed primitives"}
            print(json.dumps(output, indent=2))
        else:
            typer.echo("No installed primitives. Install one with: prim install ")
        return

    # Filter by ref if specified
    if ref:
        installed = [e for e in installed if e.get("ref") == ref]
        if not installed:
            typer.echo(f"Primitive '{ref}' not found in lockfile", err=True)
            raise typer.Exit(code=1)

    # Read prim.yaml for remotes
    prim_yaml = workspace_root / "prim.yaml"
    if prim_yaml.exists():
        with open(prim_yaml) as f:
            prim_config = yaml.safe_load(f) or {}
    else:
        prim_config = {}
    remotes = prim_config.get("remotes", {}) or {}

    updates = []

    for entry in installed:
        entry_ref = entry["ref"]
        current_version = entry["version"]
        source = entry.get("source", "")

        # Parse ref
        parsed = parse_ref(entry_ref)
        ptype = parsed["type"]
        pname = parsed["name"]

        # Find latest version on remote
        latest_version = None
        for remote_name, remote_url in remotes.items():

            try:
                result = subprocess.run(
                    ["git", "ls-remote", remote_url, f"refs/tags/{ptype}/{pname}@v*"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if result.returncode != 0 or not result.stdout.strip():
                    continue
                versions = []
                for line in result.stdout.strip().split("\n"):
                    if not line:
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        tag_name = parts[1].split("/")[-1]
                        if "@v" in tag_name:
                            ver = tag_name.split("@v")[1]
                            versions.append(ver)
                if versions:
                    from packaging.version import parse as parse_version
                    versions.sort(key=lambda v: parse_version(v), reverse=True)
                    remote_latest = versions[0]
                    if latest_version is None or parse_version(remote_latest) > parse_version(latest_version):
                        latest_version = remote_latest
            except Exception:
                continue

        if latest_version:
            from packaging.version import parse as parse_version
            if parse_version(latest_version) > parse_version(current_version):
                updates.append({
                    "ref": entry_ref,
                    "from": current_version,
                    "to": latest_version,
                    "source": source,
                })

    if dry_run:
        if json_output:
            output = {"schema": 1, "dry_run": True, "updates": updates}
            print(json.dumps(output, indent=2))
        else:
            if not updates:
                typer.echo("All installed primitives are up to date.")
            else:
                for u in updates:
                    typer.echo(f"would update {u['ref']} {u['from']} -> {u['to']}")
            typer.echo(f"Dry run: {len(updates)} updates planned, nothing changed.", err=True)
        return

    # Apply updates
    updated = []
    for u in updates:
        # Re-install at new version
        import subprocess
        from tempfile import TemporaryDirectory

        entry_ref = u["ref"]
        new_version = u["to"]
        parsed = parse_ref(entry_ref)
        ptype = parsed["type"]
        pname = parsed["name"]

        # Find source remote
        source_url = None
        for remote_name, remote_url in remotes.items():
            try:
                result = subprocess.run(
                    ["git", "ls-remote", remote_url, f"refs/tags/{ptype}/{pname}@v{new_version}"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if result.returncode == 0 and result.stdout.strip():
                    source_url = remote_url
                    break
            except Exception:
                continue

        if source_url is None:
            continue

        # Find existing install location
        type_paths = {"agent": "agents", "skill": "skills", "steering": "steering", "hook": "hooks"}
        install_path = workspace_root / type_paths[ptype] / pname

        with TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tag_name = f"{ptype}/{pname}@v{new_version}"
            clone_result = subprocess.run(
                ["git", "clone", "--depth", "1", "--branch", tag_name, source_url, str(tmp_path / "repo")],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            if clone_result.returncode != 0:
                continue

            primitive_src = tmp_path / "repo" / ptype / pname
            if primitive_src.exists():
                import shutil
                if install_path.exists():
                    shutil.rmtree(install_path)
                shutil.copytree(primitive_src, install_path)
                updated.append(u)

    # Update lockfile
    for u in updated:
        for entry in lock_data["installed"]:
            if entry["ref"] == u["ref"]:
                entry["version"] = u["to"]
                entry["installed-at"] = datetime.utcnow().isoformat() + "Z"
                break
    _save_lockfile(workspace_root, lock_data)

    if json_output:
        output = {
            "schema": 1,
            "updates": updated,
        }
        print(json.dumps(output, indent=2))
    else:
        if not updated:
            typer.echo("All installed primitives are up to date.")
        else:
            for u in updated:
                typer.echo(f"Updated {u['ref']} {u['from']} -> {u['to']}")


# ---------------------------------------------------------------------------
# `prim outdated` (consumer)
# ---------------------------------------------------------------------------


@app.command(name="outdated")
def consumer_outdated(
    lock: Annotated[bool, typer.Option("--lock", help="Check lockfile entries")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """Check if installed primitives are outdated."""
    workspace_root = discover_workspace()

    # Use lockfile entries
    lock_data = _load_lockfile(workspace_root)
    installed = lock_data.get("installed", [])

    if not installed:
        if json_output:
            output = {"schema": 1, "outdated": []}
            print(json.dumps(output, indent=2))
        else:
            typer.echo("No installed primitives.")
        return

    # Read prim.yaml for remotes
    prim_yaml = workspace_root / "prim.yaml"
    if prim_yaml.exists():
        with open(prim_yaml) as f:
            prim_config = yaml.safe_load(f) or {}
    else:
        prim_config = {}
    remotes = prim_config.get("remotes", {}) or {}

    outdated_list = []

    for entry in installed:
        entry_ref = entry["ref"]
        current_version = entry["version"]
        parsed = parse_ref(entry_ref)
        ptype = parsed["type"]
        pname = parsed["name"]

        latest_version = None
        for remote_name, remote_url in remotes.items():

            try:
                result = subprocess.run(
                    ["git", "ls-remote", remote_url, f"refs/tags/{ptype}/{pname}@v*"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if result.returncode != 0 or not result.stdout.strip():
                    continue
                versions = []
                for line in result.stdout.strip().split("\n"):
                    if not line:
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        tag_name = parts[1].split("/")[-1]
                        if "@v" in tag_name:
                            ver = tag_name.split("@v")[1]
                            versions.append(ver)
                if versions:
                    from packaging.version import parse as parse_version
                    versions.sort(key=lambda v: parse_version(v), reverse=True)
                    remote_latest = versions[0]
                    if latest_version is None or parse_version(remote_latest) > parse_version(latest_version):
                        latest_version = remote_latest
            except Exception:
                continue

        is_outdated = False
        if latest_version:
            from packaging.version import parse as parse_version
            if parse_version(latest_version) > parse_version(current_version):
                is_outdated = True

        outdated_list.append({
            "ref": entry_ref,
            "local": current_version,
            "latest": latest_version or "-",
            "outdated": is_outdated,
        })

    if json_output:
        output = {"schema": 1, "outdated": outdated_list}
        print(json.dumps(output, indent=2))
    else:
        if not outdated_list:
            typer.echo("No installed primitives.")
            return
        typer.echo(f"{'REF':<30} {'LOCAL':<12} {'LATEST':<12} OUTDATED")
        typer.echo("-" * 60)
        for entry in outdated_list:
            marker = "yes" if entry["outdated"] else "no"
            typer.echo(f"{entry['ref']:<30} {entry['local']:<12} {entry['latest']:<12} {marker}")


# ---------------------------------------------------------------------------
# `prim download` - download a primitive from a URL
# ---------------------------------------------------------------------------

ENTRY_FILES = {
    "agent": "AGENT.md",
    "skill": "SKILL.md",
    "steering": "STEERING.md",
    "hook": "HOOK.yaml",
}

# Reverse map: standard entry filename -> primitive type
ENTRY_FILENAME_TO_TYPE = {v: k for k, v in ENTRY_FILES.items()}

TYPE_DIRS = {
    "agent": "agents",
    "skill": "skills",
    "steering": "steering",
    "hook": "hooks",
}


def _is_github_url(url: str) -> bool:
    return "github.com" in url


def _github_zip_url(url: str) -> str:
    """Convert a GitHub repo URL to its main-branch zipball URL."""
    m = re.search(r"github\.com/([^/]+)/([^/]+?)(?:/.*)?$", url)
    if not m:
        raise ValueError(f"Cannot parse GitHub URL: {url}")
    owner, repo = m.group(1), m.group(2)
    return f"https://github.com/{owner}/{repo}/zipball/main"


def _github_raw_url(url: str) -> str:
    """Convert a GitHub blob URL to its raw.githubusercontent.com equivalent.

    https://github.com/owner/repo/blob/branch/path/to/file
    -> https://raw.githubusercontent.com/owner/repo/branch/path/to/file
    """
    m = re.search(r"github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", url)
    if not m:
        return None
    owner, repo, branch, path = m.group(1), m.group(2), m.group(3), m.group(4)
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"


def _is_single_entry_url(url: str) -> bool:
    """True if the URL points directly at an entry file (by extension/name)."""
    # Check the last path segment
    path = url.split("?")[0].split("#")[0]  # strip query/fragment
    name = Path(path).name
    return name in ENTRY_FILES.values() or name.endswith((".md", ".yaml", ".yml"))


def _detect_primitive_type_and_name(content: str, entry_filename: str) -> tuple[str, str] | None:
    """Parse frontmatter from entry file content to get (type, name).

    Returns None if detection fails.
    """
    import yaml as _yaml

    if entry_filename == "HOOK.yaml":
        # Hook: whole file is YAML
        data = _yaml.safe_load(content) or {}
        if not isinstance(data, dict):
            return None
        ptype = data.get("type")
        pname = data.get("name")
    else:
        # Markdown: YAML frontmatter between --- delimiters
        if not content.startswith("---\n"):
            return None
        try:
            close_idx = content.index("---\n", 4)
            fm_text = content[4:close_idx]
            data = _yaml.safe_load(fm_text) or {}
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        ptype = data.get("type")
        pname = data.get("name")

    if ptype not in TYPE_DIRS or not pname:
        return None
    return ptype, pname


def _find_entry_file(tmp_dir: Path) -> tuple[Path, str] | None:
    """Look for an entry file in a downloaded directory tree.

    Returns (path, filename) of the first entry file found, or None.
    """
    # Check root level first
    for ptype, fname in ENTRY_FILES.items():
        if (tmp_dir / fname).exists():
            return tmp_dir / fname, fname

    # Check one level deep (type/name/entry)
    for ptype, fname in ENTRY_FILES.items():
        for sub in tmp_dir.iterdir():
            if sub.is_dir() and (sub / fname).exists():
                return sub / fname, fname

    # Check deeper
    for entry in tmp_dir.rglob("*"):
        if entry.is_file() and entry.name in ENTRY_FILES.values():
            return entry, entry.name

    return None


def _download_url(url: str, dest: Path, verbose: bool = False) -> None:
    """Download *url* to *dest* (a file path), raising on failure."""
    import urllib.request
    import urllib.error

    def log(msg: str) -> None:
        if verbose:
            typer.echo(f"[download] {msg}", err=True)

    req = urllib.request.Request(url, headers={"User-Agent": "prim-cli/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            data = response.read()
    except urllib.error.HTTPError as e:
        typer.echo(f"error: E706: HTTP {e.code} downloading from {url}", err=True)
        raise typer.Exit(code=4)
    except urllib.error.URLError as e:
        typer.echo(f"error: E706: failed to download from {url}: {e}", err=True)
        raise typer.Exit(code=4)
    except Exception as e:
        typer.echo(f"error: E706: download failed: {e}", err=True)
        raise typer.Exit(code=4)

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


@app.command()
def download(
    url: Annotated[str, typer.Argument(help="URL to download a primitive from")],
    name: Annotated[
        str | None,
        typer.Option("--name", help="Primitive name override (kebab-case)"),
    ] = None,
    type_: Annotated[
        str | None,
        typer.Option("--type", "-t", help="Primitive type override (agent, skill, steering, hook)"),
    ] = None,
    target: Annotated[
        Path | None,
        typer.Option("--target", help="Install target path (default: workspace type folder)"),
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Print planned actions only")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    verbose: Annotated[bool, typer.Option("-v", "--verbose", help="Debug output")] = False,
):
    """Download a primitive from a URL and install it into the workspace.

    Supports GitHub repositories (clone/zipball), raw entry file URLs, and local
    file:// URLs. The primitive type and name are auto-detected from the entry
    file frontmatter unless overridden with --type/--name.
    """
    import tempfile
    import shutil
    import zipfile
    import io

    workspace_root = discover_workspace()

    actions = []

    def log(msg: str) -> None:
        if verbose:
            typer.echo(f"[download] {msg}", err=True)

    # Determine URL kind
    is_github = _is_github_url(url)
    raw_url = _github_raw_url(url) if is_github else None
    is_single_file = _is_single_entry_url(url)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)

        if dry_run:
            actions.append({"op": "download", "url": url, "to": str(target or workspace_root)})
            if json_output:
                output = {"schema": 1, "dry_run": True, "actions": actions}
                print(json.dumps(output, indent=2))
            else:
                typer.echo(f"would download {url}")
                typer.echo("Dry run: 1 action, nothing written.", err=True)
            return

        log(f"Downloading from {url}")

        entry_path: Path | None = None
        entry_filename: str | None = None

        try:
            if raw_url:
                # GitHub blob URL -> use raw.githubusercontent.com for single file
                log(f"GitHub raw URL: {raw_url}")
                single_file = tmp_path / "entry"
                _download_url(raw_url, single_file, verbose=verbose)
                entry_path = single_file
                entry_filename = single_file.name
                extract_root = tmp_path
            elif is_github:
                # GitHub repo URL -> download zipball and search for entry files
                zip_url = _github_zip_url(url)
                log(f"GitHub zipball: {zip_url}")
                zip_path = tmp_path / "downloaded.zip"
                _download_url(zip_url, zip_path, verbose=verbose)
                download_dir = tmp_path / "extracted"
                download_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(zip_path, "r") as zip_ref:
                    zip_ref.extractall(download_dir)
                zip_path.unlink()
                # GitHub extracts into owner-repo-hash folder
                subdirs = [d for d in download_dir.iterdir() if d.is_dir()]
                extract_root = subdirs[0] if subdirs else download_dir
            elif is_single_file:
                # Direct single entry file URL (any host)
                log(f"Single entry file URL: {url}")
                single_file = tmp_path / "entry"
                _download_url(url, single_file, verbose=verbose)
                entry_path = single_file
                entry_filename = single_file.name
                extract_root = tmp_path
            else:
                # Non-GHub, non-single-file URL: treat as raw file
                log(f"Raw file URL: {url}")
                single_file = tmp_path / "entry"
                _download_url(url, single_file, verbose=verbose)
                entry_path = single_file
                entry_filename = single_file.name
                extract_root = tmp_path

        except typer.Exit:
            raise

        # If we downloaded a directory tree (GitHub repo), find entry file
        if entry_path is None:
            found = _find_entry_file(extract_root)
            if not found:
                typer.echo(
                    "error: E707: no primitive entry file found in download "
                    f"(expected one of: {list(ENTRY_FILES.values())})",
                    err=True,
                )
                raise typer.Exit(code=2)
            entry_path, entry_filename = found

        content = entry_path.read_text(encoding="utf-8", errors="replace")

        # Auto-detect type/name from frontmatter, unless both are overridden.
        # When both --type and --name are given, detection is optional.
        if type_ and name:
            ptype = type_
            pname = name
        else:
            detected = _detect_primitive_type_and_name(content, entry_filename)
            if detected is None:
                missing = []
                if not type_:
                    missing.append("--type")
                if not name:
                    missing.append("--name")
                typer.echo(
                    "error: E708: could not detect primitive type and name from entry file frontmatter. "
                    f"Provide {' and '.join(missing)} to override.",
                    err=True,
                )
                raise typer.Exit(code=2)

            detected_type, detected_name = detected

            # Apply overrides (only the missing ones)
            ptype = type_ if type_ else detected_type
            pname = name if name else detected_name

        if ptype not in TYPE_DIRS:
            typer.echo(f"error: E709: invalid primitive type '{ptype}'", err=True)
            raise typer.Exit(code=2)

        from prim.core.primitive import is_valid_name
        if not is_valid_name(pname):
            typer.echo(f"error: E030: invalid primitive name '{pname}'", err=True)
            raise typer.Exit(code=2)

        # Determine target path
        if target is None:
            target = workspace_root / TYPE_DIRS[ptype] / pname
        else:
            target = target.resolve()

        # Determine ref for lockfile
        ref = f"{ptype}/{pname}"

        # Check if already installed
        lock_data = _load_lockfile(workspace_root)
        if _find_installed(lock_data, ref):
            typer.echo(f"error: E710: primitive {ref} already installed", err=True)
            raise typer.Exit(code=2)

        if target.exists():
            typer.echo(f"error: E704: install target already exists: {target}", err=True)
            raise typer.Exit(code=2)

        actions.append({"op": "download", "url": url, "to": str(target)})
        actions.append({"op": "detect", "type": ptype, "name": pname, "version": "0.1.0"})
        actions.append({"op": "record", "ref": ref, "file": "prim.lock"})

        if dry_run:
            if json_output:
                output = {"schema": 1, "dry_run": True, "actions": actions}
                print(json.dumps(output, indent=2))
            else:
                for a in actions:
                    typer.echo(f"would {a['op']} {a.get('url', a.get('ref', ''))}")
                typer.echo("Dry run: nothing written.", err=True)
            return

        # Build the primitive folder at target.
        # For a single file, copy just that file renamed to the standard entry name.
        # For a folder (GitHub repo), copy the folder containing the entry file.
        if entry_path.parent == extract_root and entry_path.name != ENTRY_FILES.get(ptype):
            # Single file downloaded: rename to standard entry file name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.mkdir(parents=True, exist_ok=True)
            standard_name = ENTRY_FILES[ptype]
            shutil.copy2(entry_path, target / standard_name)
        else:
            # Folder: copy the whole folder containing the entry file
            primitive_folder = entry_path.parent
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(primitive_folder, target)

        # Record in lockfile
        from datetime import datetime

        installed_list = lock_data.get("installed", [])
        installed_list = [e for e in installed_list if e.get("ref") != ref]
        installed_list.append({
            "ref": ref,
            "version": "0.1.0",
            "source": url,
            "installed-at": datetime.utcnow().isoformat() + "Z",
        })
        lock_data["installed"] = installed_list
        _save_lockfile(workspace_root, lock_data)

        if json_output:
            output = {
                "schema": 1,
                "ref": ref,
                "type": ptype,
                "name": pname,
                "source": url,
                "target": str(target),
                "status": "downloaded",
            }
            print(json.dumps(output, indent=2))
        else:
            typer.echo(f"Downloaded {ref} from {url}")
            typer.echo(f"Type: {ptype}, Name: {pname}")
            typer.echo(f"Installed to: {target}")
            typer.echo(f"Recorded in prim.lock")


# ---------------------------------------------------------------------------
# `prim changelog`
# ---------------------------------------------------------------------------


@app.command()
def changelog(
    ref: Annotated[str, typer.Argument(help="Primitive reference (type/name)")],
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """Show the changelog for an installed primitive."""
    workspace_root = discover_workspace()

    parsed = parse_ref(ref)
    ptype = parsed["type"]
    pname = parsed["name"]

    type_paths = {"agent": "agents", "skill": "skills", "steering": "steering", "hook": "hooks"}
    primitive_dir = workspace_root / type_paths[ptype] / pname
    changelog_path = primitive_dir / "CHANGELOG.md"

    if not changelog_path.exists():
        typer.echo(f"error: no CHANGELOG.md found for {ref}", err=True)
        raise typer.Exit(code=1)

    content = changelog_path.read_text()

    if json_output:
        output = {
            "schema": 1,
            "ref": ref,
            "changelog": content,
        }
        print(json.dumps(output, indent=2))
    else:
        typer.echo(content)


# ---------------------------------------------------------------------------
# `prim lock` (show lockfile)
# ---------------------------------------------------------------------------


@app.command()
def lock(
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
):
    """Show the prim.lock contents."""
    workspace_root = discover_workspace()
    lock_data = _load_lockfile(workspace_root)

    if json_output:
        output = {"schema": 1, "lockfile": lock_data}
        print(json.dumps(output, indent=2))
    else:
        installed = lock_data.get("installed", [])
        if not installed:
            typer.echo("No installed primitives.")
            return
        typer.echo(f"{'REF':<30} {'VERSION':<12} {'SOURCE':<15} INSTALLED-AT")
        typer.echo("-" * 70)
        for entry in installed:
            typer.echo(
                f"{entry['ref']:<30} {entry['version']:<12} "
                f"{entry.get('source', '-'):<15} {entry.get('installed-at', '-')}"
            )
