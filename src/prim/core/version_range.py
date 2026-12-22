"""Version range evaluator for prim 004.

Implements SemVer range evaluation per spec 004 §2.2 supporting:
- Exact: 1.2.3, =1.2.3
- Caret (^): allows changes that do not modify the leftmost non-zero digit
- Tilde (~): allows patch-level changes if minor is specified, minor-level if not
- Comparisons: >, >=, <, <=
- Wildcards: *, 1.x, 1.2.*
- Logical OR: ^1.0.0 || ^2.0.0

Invalid range string: error E301.
"""

from __future__ import annotations

import re
from typing import Any


class VersionRangeError(ValueError):
    """Raised when a version range string is invalid."""
    pass


def _parse_version(version_str: str) -> tuple[int, int, int]:
    """Parse a version string like '1.2.3' into a tuple of (major, minor, patch).

    Strip leading 'v' if present. Only the numeric part is used; anything after
    a hyphen (prerelease) or plus (build) is ignored for comparison purposes.

    Args:
        version_str: Version string, e.g. "1.2.3", "v1.2.3", "1.2.3-alpha.1"

    Returns:
        Tuple of (major, minor, patch) integers.

    Raises:
        VersionRangeError: If the version string cannot be parsed.
    """
    # Strip leading v
    v = version_str.lstrip("v")

    # Split on hyphen to ignore prerelease for comparison
    v = v.split("-")[0]

    parts = v.split(".")
    if len(parts) != 3:
        raise VersionRangeError(
            f"Invalid version format: '{version_str}'. Expected MAJOR.MINOR.PATCH"
        )

    try:
        major = int(parts[0])
        minor = int(parts[1])
        patch = int(parts[2])
    except ValueError:
        raise VersionRangeError(
            f"Invalid version format: '{version_str}'. "
            "MAJOR, MINOR, and PATCH must be non-negative integers"
        )

    return (major, minor, patch)


def _compare_versions(
    v1: tuple[int, int, int], v2: tuple[int, int, int], operator: str
) -> bool:
    """Compare two version tuples using the given operator.

    Supported operators: =, ==, !=, <, <=, >, >=

    Args:
        v1: First version tuple (major, minor, patch)
        v2: Second version tuple (major, minor, patch)
        operator: Comparison operator

    Returns:
        True if the comparison holds, False otherwise.

    Raises:
        VersionRangeError: If the operator is not supported.
    """
    # Compare major, then minor, then patch
    if v1[0] != v2[0]:
        result = v1[0] < v2[0]
    elif v1[1] != v2[1]:
        result = v1[1] < v2[1]
    else:
        result = v1[2] < v2[2]

    if operator in ("=", "=="):
        return v1 == v2
    elif operator == "!=":
        return v1 != v2
    elif operator == "<":
        return result
    elif operator == "<=":
        # v1 <= v2 iff v1 < v2 or v1 == v2
        return _compare_versions(v1, v2, "<") or v1 == v2
    elif operator == ">":
        # v1 > v2 iff not (v1 <= v2)
        return not _compare_versions(v1, v2, "<=")
    elif operator == ">=":
        # v1 >= v2 iff not (v1 < v2)
        return not _compare_versions(v1, v2, "<")
    else:
        raise VersionRangeError(f"Unsupported comparison operator: '{operator}'")


def evaluate_caret(range_version_str: str, version: tuple[int, int, int]) -> bool:
    """Evaluate a caret range (^).

    Per spec 004 §2.2:
    - ^1.2.3 := >=1.2.3 <2.0.0
    - ^0.2.3 := >=0.2.3 <0.3.0
    - ^0.0.3 := =0.0.3

    The range_version_str is the version string after stripping the '^' prefix.

    Args:
        range_version_str: The version string after '^', e.g. "1.2.3"
        version: The version tuple to check against

    Returns:
        True if the version satisfies the caret range.

    Raises:
        VersionRangeError: If the range string is invalid.
    """
    range_version = _parse_version(range_version_str)
    rmajor, rminor, rpatch = range_version

    # Special case: ^0.0.x means exact match =0.0.x
    if rmajor == 0 and rminor == 0:
        return _compare_versions(version, range_version, "==")

    # General caret logic:
    # ^X.Y.Z := >=X.Y.Z AND version < (X+1).0.0
    # But if X == 0, then ^0.Y.Z := >=0.Y.Z AND version < 0.(Y+1).0

    # Check lower bound: version >= range_version
    lower_ok = _compare_versions(version, range_version, ">=")

    # Check upper bound: version < upper bound
    # If major > 0, upper bound is (major+1).0.0
    # If major == 0, upper bound is 0.(minor+1).0
    if rmajor > 0:
        upper = (rmajor + 1, 0, 0)
    else:
        # rmajor == 0
        upper = (0, rminor + 1, 0)

    # version < upper bound means NOT (version >= upper)
    upper_ok = not _compare_versions(version, upper, ">=")

    return lower_ok and upper_ok


def evaluate_tilde(range_version_str: str, version: tuple[int, int, int]) -> bool:
    """Evaluate a tilde range (~).

    Per spec 004 §2.2:
    - ~1.2.3 := >=1.2.3 <1.3.0
    - ~1.2 := >=1.2.0 <2.0.0
    - ~1 := >=1.0.0 <2.0.0

    The range_version_str is the version string after stripping the '~' prefix.

    Args:
        range_version_str: The version string after '~', e.g. "1.2.3"
        version: The version tuple to check against

    Returns:
        True if the version satisfies the tilde range.

    Raises:
        VersionRangeError: If the range string is invalid.
    """
    range_version = _parse_version(range_version_str)
    rmajor, rminor, rpatch = range_version

    # General tilde logic:
    # ~X.Y.Z := >=X.Y.Z AND version < X.(Y+1).0
    # But if patch is specified and is 0, and minor is not specified...
    # Actually per spec:
    # - ~1.2.3 := >=1.2.3 <1.3.0  (fix patch, compare minor)
    # - ~1.2 := >=1.2.0 <2.0.0     (no patch, compare minor -> major boundary)
    # - ~1 := >=1.0.0 <2.0.0       (no minor or patch, compare major)

    # Check lower bound: version >= range_version
    lower_ok = _compare_versions(version, range_version, ">=")

    # Determine upper bound based on what components are "fixed"
    # Per spec: ~X.Y.Z fixes patch, so upper is X.(Y+1).0
    #          ~1.2 fixes minor+patch, so upper is 2.0.0
    #          ~1 fixes only major, so upper is 2.0.0

    # If patch is "fixed" (i.e., we have X.Y.Z format), upper minor = minor + 1
    # If only minor is "fixed" (X.Y format), upper major = major + 1
    # If nothing fixed (X format), upper major = major + 1

    # Per the spec examples:
    # - ~1.2.3 < 1.3.0 -> upper = (1, 3, 0)
    # - ~1.2 < 2.0.0 -> upper = (2, 0, 0)
    # - ~1 < 2.0.0 -> upper = (2, 0, 0)

    # So the rule is:
    # - If we have 3 components (X.Y.Z), upper = (X, Y+1, 0)
    # - If we have 2 components (X.Y), upper = (X+1, 0, 0)
    # - If we have 1 component (X), upper = (X+1, 0, 0)

    if rpatch == 0 and rminor > 0:
        # ~X.Y format (minor is fixed, patch is 0 or implied)
        # Upper: (X+1).0.0
        upper = (rmajor + 1, 0, 0)
    elif rminor > 0:
        # ~X.Y.Z format (all three specified)
        # Upper: X.(Y+1).0
        upper = (rmajor, rminor + 1, 0)
    else:
        # ~X format (only major)
        # Upper: (X+1).0.0
        upper = (rmajor + 1, 0, 0)

    # version < upper bound means NOT (version >= upper)
    upper_ok = not _compare_versions(version, upper, ">=")

    return lower_ok and upper_ok


def evaluate_wildcard(range_ver: str, version: tuple[int, int, int]) -> bool:
    """Evaluate a wildcard pattern.

    Supports:
    - * (matches any version)
    - 1.x (matches any 1.Y.Z)
    - 1.2.* (matches any 1.2.Z)

    Args:
        range_ver: The wildcard pattern string
        version: The version tuple to check against

    Returns:
        True if the version matches the wildcard pattern.
    """
    if range_ver == "*":
        return True

    # Match "1.x" pattern
    m = re.match(r"^(\d+)\.x$", range_ver)
    if m:
        major = int(m.group(1))
        return version[0] == major

    # Match "1.2.*" pattern
    m = re.match(r"^(\d+)\.(\d+)\.\*$", range_ver)
    if m:
        major = int(m.group(1))
        minor = int(m.group(2))
        return version[0] == major and version[1] == minor

    return False


def evaluate_comparison(operator: str, range_version: tuple[int, int, int], version: tuple[int, int, int]) -> bool:
    """Evaluate a comparison range (> , >=, <, <=).

    Args:
        operator: One of >=, <=, >, <
        range_version: The version tuple to compare against (already parsed)
        version: The version tuple to check

    Returns:
        True if the version satisfies the comparison.
    """
    return _compare_versions(version, range_version, operator)


def parse_range(range_str: str) -> dict[str, Any]:
    """Parse a version range string into an evaluable format.

    Per spec 004 §2.2, supports:
    - Exact: 1.2.3, =1.2.3
    - Caret (^): ^1.2.3, ^0.2.3, ^0.0.3
    - Tilde (~): ~1.2.3, ~1.2, ~1
    - Comparisons: >=1.0.0, <2.0.0
    - Wildcards: *, 1.x, 1.2.*
    - Logical OR: ^1.0.0 || ^2.0.0

    Args:
        range_str: The range string to parse

    Returns:
        Dict with 'type' and parsed components.

    Raises:
        VersionRangeError: If the range string is invalid.
    """
    range_str = range_str.strip()

    # Handle logical OR: ^1.0.0 || ^2.0.0
    if "||" in range_str:
        parts = [p.strip() for p in range_str.split("||")]
        if len(parts) != 2:
            raise VersionRangeError(
                f"Logical OR range must have exactly one '||', got '{range_str}'"
            )
        try:
            left = parse_range(parts[0])
            right = parse_range(parts[1])
        except VersionRangeError as e:
            raise VersionRangeError(
                f"Invalid OR range: '{range_str}'. {e}"
            )
        return {"type": "or", "left": left, "right": right}

    # Handle wildcard * separately
    if range_str == "*":
        return {"type": "wildcard", "version": "*"}

    # Handle wildcard patterns: 1.x, 1.2.*
    m = re.match(r"^(\d+)\.x$", range_str)
    if m:
        return {"type": "wildcard", "version": range_str}
    m = re.match(r"^(\d+)\.(\d+)\.\*$", range_str)
    if m:
        return {"type": "wildcard", "version": range_str}

    # Handle equals prefix: =1.2.3
    if range_str.startswith("="):
        try:
            return {"type": "exact", "version": _parse_version(range_str[1:].strip())}
        except VersionRangeError:
            raise VersionRangeError(f"Invalid exact range: '{range_str}'")

    # Check for exact version (no prefix, just "1.2.3")
    if not range_str.startswith(("^", "~", ">=", "<=", ">", "<")):
        try:
            parsed = _parse_version(range_str)
        except VersionRangeError:
            raise VersionRangeError(f"Invalid version: '{range_str}'")
        return {"type": "exact", "version": parsed}

    # Handle caret
    if range_str.startswith("^"):
        try:
            return {"type": "caret", "version": range_str[1:].strip()}
        except VersionRangeError:
            raise VersionRangeError(f"Invalid caret range: '{range_str}'")

    # Handle tilde
    if range_str.startswith("~"):
        version_part = range_str[1:].strip()
        # Handle ~X.Y and ~X formats (without patch)
        # Also handle ~X format (just major version)
        if version_part.count(".") == 0:
            # ~X format - just major version, treat as ~X.0.0
            range_version_str = f"{version_part}.0.0"
        elif version_part.count(".") == 1:
            # ~X.Y format
            parts = version_part.split(".")
            if len(parts) == 2:
                # Pad to 3 parts: ~X.Y.0
                range_version_str = f"{parts[0]}.{parts[1]}.0"
            else:
                raise VersionRangeError(f"Invalid tilde range: '{range_str}'")
        else:
            # ~X.Y.Z format
            range_version_str = version_part
        try:
            parsed = _parse_version(range_version_str)
        except VersionRangeError:
            raise VersionRangeError(f"Invalid tilde range: '{range_str}'")
        return {"type": "tilde", "version": range_version_str}

    # Handle comparison
    if range_str.startswith((">", "<", ">=", "<=")):
        m = re.match(r"^(>=|<=|>|<)(.+)$", range_str.strip())
        if not m:
            raise VersionRangeError(f"Invalid comparison range: '{range_str}'")
        operator = m.group(1)
        version_str = m.group(2).strip()
        try:
            parsed = _parse_version(version_str)
        except VersionRangeError:
            raise VersionRangeError(f"Invalid comparison range: '{range_str}'")
        return {"type": "comparison", "operator": operator, "version": parsed}

    raise VersionRangeError(f"Unsupported range format: '{range_str}'")

    raise VersionRangeError(f"Unsupported range format: '{range_str}'")


def version_satisfies(range_str: str, version: str | tuple[int, int, int]) -> bool:
    """Check if a version satisfies a range string.

    This is the main entry point. Takes a range string and a version (either
    as a string like "1.2.3" or a tuple like (1, 2, 3)) and returns True if
    the version satisfies the range.

    Args:
        range_str: The range string, e.g. "^1.2.3", "~1.2.0", ">=1.0.0", "*"
        version: The version to check, as a string or tuple

    Returns:
        True if the version satisfies the range, False otherwise.

    Raises:
        VersionRangeError: If the range string is invalid.
    """
    # Parse the version if it's a string
    if isinstance(version, str):
        parsed_version = _parse_version(version)
    elif isinstance(version, tuple):
        parsed_version = version
    else:
        raise VersionRangeError(f"Version must be a string or tuple, got {type(version)}")

    # Parse the range
    parsed_range = parse_range(range_str)

    # Evaluate based on type
    range_type = parsed_range.get("type")

    if range_type == "exact":
        return parsed_version == parsed_range["version"]

    elif range_type == "caret":
        # parsed_range["version"] is already the string after '^'
        return evaluate_caret(parsed_range["version"], parsed_version)

    elif range_type == "tilde":
        # parsed_range["version"] is already the string after '~'
        return evaluate_tilde(parsed_range["version"], parsed_version)

    elif range_type == "wildcard":
        # "*" and "1.x", "1.2.*" patterns
        range_ver = parsed_range.get("version", "")
        if range_ver == "*":
            return True
        # "1.x" pattern: matches any version with the same major
        m = re.match(r"^(\d+)\.x$", range_ver)
        if m:
            major = int(m.group(1))
            return parsed_version[0] == major
        # "1.2.*" pattern: matches any version with same major and minor
        m = re.match(r"^(\d+)\.(\d+)\.\*$", range_ver)
        if m:
            major = int(m.group(1))
            minor = int(m.group(2))
            return parsed_version[0] == major and parsed_version[1] == minor
        return False  # shouldn't happen if parse_range is correct

    elif range_type == "comparison":
        return evaluate_comparison(parsed_range["operator"], parsed_range["version"], parsed_version)

    elif range_type == "or":
        # Evaluate left and right sub-ranges directly
        left_type = parsed_range["left"].get("type")
        right_type = parsed_range["right"].get("type")

        def _eval(parsed: dict) -> bool:
            t = parsed.get("type")
            if t == "exact":
                return parsed_version == parsed["version"]
            elif t == "caret":
                return evaluate_caret(parsed["version"], parsed_version)
            elif t == "tilde":
                return evaluate_tilde(parsed["version"], parsed_version)
            elif t == "wildcard":
                range_ver = parsed.get("version", "")
                if range_ver == "*":
                    return True
                m = re.match(r"^(\d+)\.x$", range_ver)
                if m:
                    major = int(m.group(1))
                    return parsed_version[0] == major
                m = re.match(r"^(\d+)\.(\d+)\.\*$", range_ver)
                if m:
                    major = int(m.group(1))
                    minor = int(m.group(2))
                    return parsed_version[0] == major and parsed_version[1] == minor
                return False
            elif t == "comparison":
                return evaluate_comparison(parsed["operator"], parsed["version"], parsed_version)
            elif t == "or":
                return _eval(parsed["left"]) or _eval(parsed["right"])
            else:
                raise VersionRangeError(f"Unknown range type: {t}")

        return _eval(parsed_range["left"]) or _eval(parsed_range["right"])

    else:
        raise VersionRangeError(f"Unknown range type: {range_type}")


def bump_version(
    version: str, level: str | None = None, prerelease_id: str | None = None
) -> str:
    """Bump a SemVer version according to the given level.

    Args:
        version: Current version string (e.g. "1.0.0")
        level: Bump level - "patch", "minor", "major", or pre-release options
        prerelease_id: Prerelease identifier (e.g. "rc", "beta", "alpha")

    Returns:
        New bumped version string
    """
    # Strip leading v if present
    v = version.lstrip("v")

    # Parse into major.minor.patch and optional prerelease
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(-.*)?(\+.*)?$", v)
    if not match:
        raise ValueError(f"Invalid version format: {version}")

    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3))
    prerelease = match.group(4) or ""
    build = match.group(5) or ""

    # Remove existing prerelease for bump operations (except pre-* levels)
    if prerelease and level not in ("prepatch", "preminor", "premajor", "prerelease"):
        prerelease = ""

    if level == "patch":
        patch += 1
        prerelease = ""
    elif level == "minor":
        minor += 1
        patch = 0
        prerelease = ""
    elif level == "major":
        major += 1
        minor = 0
        patch = 0
        prerelease = ""
    elif level == "premajor":
        major += 1
        minor = 0
        patch = 0
        prerelease = "-rc"
    elif level == "preminor":
        minor += 1
        patch = 0
        prerelease = "-rc"
    elif level == "prepatch":
        patch += 1
        prerelease = "-rc"
    elif level == "prerelease":
        # Increment prerelease counter or add rc.1 to 1.0.0-rc.0 style
        pre_id = prerelease.lstrip("-") if prerelease else ""
        if pre_id:
            # Extract counter from existing prerelease (e.g. rc.1 -> rc.2)
            pre_match = re.match(r"^([a-zA-Z]+)\.(\d+)$", pre_id)
            if pre_match:
                prefix = pre_match.group(1)
                counter = int(pre_match.group(2)) + 1
                prerelease = f"-{prefix}.{counter}"
            else:
                # No counter found, append .1
                prerelease = f"-{pre_id}.1"
        else:
            prerelease = "-rc.1"
    elif level is None:
        # Default: patch bump
        patch += 1
        prerelease = ""
    else:
        raise ValueError(f"Unknown bump level: {level}")

    # Rebuild version string
    # prerelease and build are captured WITH their leading +/- by the regex
    # so we append them directly
    result = f"{major}.{minor}.{patch}"
    if prerelease:
        result += prerelease
    if build:
        result += build

    return result


def test_all_ranges():
    """Run comprehensive tests for the version range evaluator."""
    test_cases = [
        # (range_str, version_str, expected_result, description)
        # Exact matches
        ("1.2.3", "1.2.3", True, "Exact match"),
        ("1.2.3", "1.2.4", False, "Exact mismatch (patch)"),
        ("=1.2.3", "1.2.3", True, "Equals exact"),
        ("=1.2.3", "1.2.4", False, "Equals mismatch"),

        # Caret ranges
        ("^1.2.3", "1.2.3", True, "^1.2.3 exact"),
        ("^1.2.3", "1.2.4", True, "^1.2.3 patch bump"),
        ("^1.2.3", "1.3.0", False, "^1.2.3 minor bump"),
        ("^1.2.3", "2.0.0", False, "^1.2.3 major bump"),
        ("^0.2.3", "0.2.3", True, "^0.2.3 exact"),
        ("^0.2.3", "0.2.4", True, "^0.2.3 patch bump"),
        ("^0.2.3", "0.3.0", False, "^0.2.3 minor bump"),
        ("^0.0.3", "0.0.3", True, "^0.0.3 exact"),
        ("^0.0.3", "0.0.4", False, "^0.0.3 only exact"),

        # Tilde ranges
        ("~1.2.3", "1.2.3", True, "~1.2.3 exact"),
        ("~1.2.3", "1.2.4", True, "~1.2.3 patch bump"),
        ("~1.2.3", "1.3.0", False, "~1.2.3 minor bump"),
        ("~1.2.3", "2.0.0", False, "~1.2.3 major bump"),
        ("~1.2", "1.2.0", True, "~1.2 exact (0 patch)"),
        ("~1.2", "1.2.1", True, "~1.2 patch bump"),
        ("~1.2", "1.3.0", False, "~1.2 minor bump"),
        ("~1", "1.0.0", True, "~1 exact"),
        ("~1", "1.1.0", False, "~1 minor bump"),
        ("~1", "2.0.0", False, "~1 major bump"),

        # Wildcards
        ("*", "0.1.0", True, "* matches all"),
        ("*", "5.6.7", True, "* matches all"),
        ("1.x", "1.0.0", True, "1.x exact"),
        ("1.x", "1.9.9", True, "1.x max"),
        ("1.x", "2.0.0", False, "1.x cross major"),
        ("1.2.*", "1.2.0", True, "1.2.* exact"),
        ("1.2.*", "1.2.5", True, "1.2.* patch"),
        ("1.2.*", "1.3.0", False, "1.2.* cross minor"),
        ("1.2.*", "2.0.0", False, "1.2.* cross major"),

        # Comparisons
        (">=1.0.0", "1.0.0", True, ">=1.0.0 exact"),
        (">=1.0.0", "1.1.0", True, ">=1.0.0 higher"),
        (">=1.0.0", "0.9.0", False, ">=1.0.0 lower"),
        ("<=2.0.0", "2.0.0", True, "<=2.0.0 exact"),
        ("<=2.0.0", "1.5.0", True, "<=2.0.0 lower"),
        ("<=2.0.0", "3.0.0", False, "<=2.0.0 higher"),
        (">1.0.0", "1.1.0", True, ">1.0.0 higher"),
        (">1.0.0", "1.0.0", False, ">1.0.0 exact"),
        (">1.0.0", "0.9.0", False, ">1.0.0 lower"),
        ("<2.0.0", "1.9.9", True, "<2.0.0 lower"),
        ("<2.0.0", "2.0.0", False, "<2.0.0 exact"),
        ("<2.0.0", "2.1.0", False, "<2.0.0 higher"),

        # Logical OR
        ("^1.0.0 || ^2.0.0", "1.0.0", True, "OR: ^1.0.0 matches"),
        ("^1.0.0 || ^2.0.0", "2.0.0", True, "OR: ^2.0.0 matches"),
        ("^1.0.0 || ^2.0.0", "0.9.0", False, "OR: nothing matches"),
        ("^1.0.0 || ^2.0.0", "3.0.0", False, "OR: nothing matches"),
    ]

    failures = []
    for range_str, version_str, expected, desc in test_cases:
        try:
            result = version_satisfies(range_str, version_str)
            if result != expected:
                failures.append((range_str, version_str, expected, result, desc))
        except Exception as e:
            failures.append((range_str, version_str, expected, f"ERROR: {e}", desc))

    if failures:
        print(f"FAILURES ({len(failures)}):")
        for range_s, v_s, exp, got, desc in failures:
            print(f"  FAIL: {desc}")
            print(f"    range: {range_s}, version: {v_s}")
            print(f"    expected: {exp}, got: {got}")
        return False
    else:
        print(f"All {len(test_cases)} range tests passed!")
        return True


if __name__ == "__main__":
    test_all_ranges()
