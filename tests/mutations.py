"""Mutation map: maps each diagnostic code (spec 001–007) to a single change applied to a copy of the golden workspace.

Each mutation is identified by a diagnostic code and describes what workspace change
triggers that code. The actual mutation application logic lives in the test files.

Format: {code: {"description": str, "affects": str}}
"""

MUTATIONS = {
    # Spec 001 diagnostic codes
    "E010": {
        "description": "Layout/nesting error",
        "affects": "primitive folder structure",
    },
    "E011": {
        "description": "Folder name doesn't match primitive name",
        "affects": "primitive folder name vs frontmatter name",
    },
    "E020": {
        "description": "Missing or malformed frontmatter",
        "affects": "entry file frontmatter parsing",
    },
    "E030": {
        "description": "Invalid primitive name (not kebab-case)",
        "affects": "primitive name validation",
    },
    "E031": {
        "description": "Reserved name used (prim, all, none)",
        "affects": "primitive name validation",
    },
    "E032": {
        "description": "Build metadata in version",
        "affects": "version format validation",
    },
    "E050": {
        "description": "Missing required body (agent: system prompt, skill: instructions, etc.)",
        "affects": "primitive body requirement",
    },
    "W002": {
        "description": "Unknown top-level key in prim.yaml",
        "affects": "prim.yaml manifest",
    },
    "W030": {
        "description": "Unknown field (doesn't start with 'x-') in primitive frontmatter",
        "affects": "primitive frontmatter fields",
    },
    "W051": {
        "description": "Unresolved dependency in depends field",
        "affects": "primitive depends field",
    },
    "E060": {
        "description": "Skill relative link points outside the primitive folder",
        "affects": "skill relative links",
    },
    "E070": {
        "description": "Steering globs missing when inclusion is fileMatch",
        "affects": "steering inclusion globs",
    },
    "E080": {
        "description": "Hook matcher not allowed for this event",
        "affects": "hook event/matcher validation",
    },
    "E081": {
        "description": "Hook action must have exactly 'command' or 'prompt', not both",
        "affects": "hook action validation",
    },
    "E082": {
        "description": "Hook command path must be relative to hook folder and exist",
        "affects": "hook command path validation",
    },
    "W083": {
        "description": "Hook command not executable on POSIX",
        "affects": "hook command executable permission",
    },
    "W090": {
        "description": "Lightweight tag found (should be annotated)",
        "affects": "release tag type",
    },
    "W092": {
        "description": "Tag matching /*@v* that doesn't parse (ignored)",
        "affects": "tag parser",
    },
    "E091": {
        "description": "Tag version doesn't match frontmatter version at that commit",
        "affects": "tag version invariance",
    },
    # Spec 002 diagnostic codes
    "W111": {
        "description": "Placeholder description (TODO: describe...)",
        "affects": "primitive description field",
    },
    # Spec 003 diagnostic codes
    "E201": {
        "description": "Tag or ref not found",
        "affects": "Git tag/ref resolution",
    },
    "E210": {
        "description": "Uncommitted changes block restore",
        "affects": "primitive folder with uncommitted changes",
    },
    "E220": {
        "description": "No primitives given to commit command",
        "affects": "prim commit with no refs",
    },
    "W221": {
        "description": "Primitive given to commit has no changes",
        "affects": "prim commit with no changes",
    },
    "E231": {
        "description": "Git command failed",
        "affects": "Git command error",
    },
    "E301": {
        "description": "Invalid SemVer string or range syntax",
        "affects": "version/range parsing",
    },
    "E302": {
        "description": "Target version is not higher than current version",
        "affects": "bump/release version comparison",
    },
    "E303": {
        "description": "Release tag already exists in local or remote repository",
        "affects": "release tag creation",
    },
    "W301": {
        "description": "Bumping a primitive that has no commits since last tag",
        "affects": "bump auto-detection",
    },
    "W302": {
        "description": "Automated bump could not find conventional commits; defaulted to patch",
        "affects": "bump auto-detection",
    },
    "E310": {
        "description": "Validation failed during pre-release check",
        "affects": "pre-release validation",
    },
}
