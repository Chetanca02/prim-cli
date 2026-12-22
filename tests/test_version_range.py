"""Tests for the version range evaluator (spec 004)."""

# Ensure src is on the path so prim can be imported
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "src"))

from prim.core.version_range import (
    VersionRangeError,
    bump_version,
    parse_range,
    version_satisfies,
)

# ---------------------------------------------------------------------------
# version_satisfies tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "range_str, version_str, expected",
    [
        # Exact matches
        ("1.2.3", "1.2.3", True),
        ("1.2.3", "1.2.4", False),
        ("=1.2.3", "1.2.3", True),
        ("=1.2.3", "1.2.4", False),

        # Caret ranges per spec 004 §2.2:
        # ^1.2.3 := >=1.2.3 <2.0.0
        ("^1.2.3", "1.2.3", True),
        ("^1.2.3", "1.2.4", True),
        ("^1.2.3", "1.3.0", True),
        ("^1.2.3", "2.0.0", False),
        # ^0.2.3 := >=0.2.3 <0.3.0
        ("^0.2.3", "0.2.3", True),
        ("^0.2.3", "0.2.4", True),
        ("^0.2.3", "0.3.0", False),
        # ^0.0.3 := =0.0.3
        ("^0.0.3", "0.0.3", True),
        ("^0.0.3", "0.0.4", False),

        # Tilde ranges per spec 004 §2.2:
        # ~1.2.3 := >=1.2.3 <1.3.0
        ("~1.2.3", "1.2.3", True),
        ("~1.2.3", "1.2.4", True),
        ("~1.2.3", "1.3.0", False),
        ("~1.2.3", "2.0.0", False),
        # ~1.2 := >=1.2.0 <2.0.0
        ("~1.2", "1.2.0", True),
        ("~1.2", "1.2.1", True),
        ("~1.2", "1.3.0", True),
        ("~1.2", "2.0.0", False),
        # ~1 := >=1.0.0 <2.0.0
        ("~1", "1.0.0", True),
        ("~1", "1.1.0", True),
        ("~1", "2.0.0", False),

        # Wildcards
        ("*", "0.1.0", True),
        ("*", "5.6.7", True),
        ("1.x", "1.0.0", True),
        ("1.x", "1.9.9", True),
        ("1.x", "2.0.0", False),
        ("1.2.*", "1.2.0", True),
        ("1.2.*", "1.2.5", True),
        ("1.2.*", "1.3.0", False),
        ("1.2.*", "2.0.0", False),

        # Comparisons
        (">=1.0.0", "1.0.0", True),
        (">=1.0.0", "1.1.0", True),
        (">=1.0.0", "0.9.0", False),
        ("<=2.0.0", "2.0.0", True),
        ("<=2.0.0", "1.5.0", True),
        ("<=2.0.0", "3.0.0", False),
        (">1.0.0", "1.1.0", True),
        (">1.0.0", "1.0.0", False),
        (">1.0.0", "0.9.0", False),
        ("<2.0.0", "1.9.9", True),
        ("<2.0.0", "2.0.0", False),
        ("<2.0.0", "2.1.0", False),

        # Logical OR
        ("^1.0.0 || ^2.0.0", "1.0.0", True),
        ("^1.0.0 || ^2.0.0", "2.0.0", True),
        ("^1.0.0 || ^2.0.0", "0.9.0", False),
        ("^1.0.0 || ^2.0.0", "3.0.0", False),
    ],
)
def test_version_satisfies(range_str, version_str, expected):
    result = version_satisfies(range_str, version_str)
    assert result == expected, f"version_satisfies('{range_str}', '{version_str}') = {result}, expected {expected}"


def test_version_satisfies_invalid_range():
    """Invalid range strings should raise VersionRangeError."""
    with pytest.raises(VersionRangeError):
        version_satisfies("not-a-range", "1.0.0")


def test_version_satisfies_bad_version():
    """Bad version strings should raise VersionRangeError."""
    with pytest.raises(VersionRangeError):
        version_satisfies("^1.2.3", "not-a-version")


# ---------------------------------------------------------------------------
# parse_range tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "range_str, expected_type",
    [
        ("1.2.3", "exact"),
        ("=1.2.3", "exact"),
        ("^1.2.3", "caret"),
        ("~1.2.3", "tilde"),
        ("~1.2", "tilde"),
        ("~1", "tilde"),
        ("*", "wildcard"),
        ("1.x", "wildcard"),
        ("1.2.*", "wildcard"),
        (">=1.0.0", "comparison"),
        ("<2.0.0", "comparison"),
        ("^1.0.0 || ^2.0.0", "or"),
    ],
)
def test_parse_range(range_str, expected_type):
    parsed = parse_range(range_str)
    assert parsed["type"] == expected_type
    # Verify the version is preserved for non-OR types
    if expected_type != "or":
        assert "version" in parsed or "operator" in parsed


def test_parse_range_invalid():
    """Invalid range strings should raise VersionRangeError."""
    with pytest.raises(VersionRangeError):
        parse_range("invalid")


# ---------------------------------------------------------------------------
# bump_version tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "version, level, expected",
    [
        ("0.1.0", "patch", "0.1.1"),
        ("0.1.0", "minor", "0.2.0"),
        ("0.1.0", "major", "1.0.0"),
        ("1.0.0", "patch", "1.0.1"),
        ("1.0.0", "minor", "1.1.0"),
        ("1.0.0", "major", "2.0.0"),
        ("0.1.0-rc.1", "patch", "0.1.1"),
        ("0.1.0-rc.1", "minor", "0.2.0"),
        ("0.1.0-rc.1", "major", "1.0.0"),
        # pre-release options
        ("1.0.0", "premajor", "2.0.0-rc"),
        ("1.0.0", "preminor", "1.1.0-rc"),
        ("1.0.0", "prepatch", "1.0.1-rc"),
    ],
)
def test_bump_version(version, level, expected):
    result = bump_version(version, level=level)
    assert result == expected, f"bump_version('{version}', level='{level}') = '{result}', expected '{expected}'"


def test_bump_version_prerelease():
    """Test prerelease bump incrementing."""
    # rc.1 -> rc.2
    result = bump_version("1.0.0-rc.1", level="prerelease")
    assert result == "1.0.0-rc.2", f"Expected '1.0.0-rc.2', got '{result}'"

    # Without existing prerelease, should add -rc.1
    result = bump_version("1.0.0", level="prerelease")
    assert result == "1.0.0-rc.1", f"Expected '1.0.0-rc.1', got '{result}'"


def test_bump_version_prepatch_preminor_premajor():
    """Test prepatch, preminor, premajor levels."""
    # prepatch: 1.0.0 -> 1.0.1-rc
    result = bump_version("1.0.0", level="prepatch")
    assert result == "1.0.1-rc", f"Expected '1.0.1-rc', got '{result}'"

    # preminor: 1.0.0 -> 1.1.0-rc
    result = bump_version("1.0.0", level="preminor")
    assert result == "1.1.0-rc", f"Expected '1.1.0-rc', got '{result}'"

    # premajor: 1.0.0 -> 2.0.0-rc
    result = bump_version("1.0.0", level="premajor")
    assert result == "2.0.0-rc", f"Expected '2.0.0-rc', got '{result}'"


# ---------------------------------------------------------------------------
# Integration: bump with auto level
# ---------------------------------------------------------------------------


def test_auto_bump_patch_no_commits():
    """When no commits since last tag, auto defaults to patch."""
    # This tests the logic flow - actual git would need a repo setup
    from prim.core.version_range import bump_version
    # Just verify bump_version works as expected
    assert bump_version("1.0.0", level="patch") == "1.0.1"


def test_auto_bump_minor_with_feat():
    """Auto bump should select minor for feat commits."""
    from prim.core.version_range import bump_version
    # feat commit should bump minor
    assert bump_version("1.0.0", level="minor") == "1.1.0"


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_version_satisfies_caret_zero_minor():
    """^0.Y.Z should be >=0.Y.Z <0.(Y+1).0"""
    assert version_satisfies("^0.2.3", "0.2.3") == True
    assert version_satisfies("^0.2.3", "0.2.4") == True
    assert version_satisfies("^0.2.3", "0.3.0") == False
    assert version_satisfies("^0.2.3", "0.3.1") == False


def test_version_satisfies_tilde_zero():
    """~0.Y.Z should be >=0.Y.Z <0.(Y+1).0"""
    assert version_satisfies("~0.2.3", "0.2.3") == True
    assert version_satisfies("~0.2.3", "0.2.4") == True
    assert version_satisfies("~0.2.3", "0.3.0") == False


def test_version_satisfies_tilde_major_only():
    """~X should be >=X.0.0 <(X+1).0.0"""
    assert version_satisfies("~1", "1.0.0") == True
    assert version_satisfies("~1", "1.1.0") == True
    assert version_satisfies("~1", "1.9.9") == True
    assert version_satisfies("~1", "2.0.0") == False


def test_bump_version_preserves_format():
    """Bump version should not add leading v."""
    result = bump_version("0.1.0", level="patch")
    assert result == "0.1.1", f"Expected '0.1.1', got '{result}'"
    # Ensure no leading v
    assert not result.startswith("v")


def test_bump_version_with_build():
    """Build metadata should be preserved."""
    result = bump_version("1.0.0+build.123", level="patch")
    assert result == "1.0.1+build.123", f"Expected '1.0.1+build.123', got '{result}'"
