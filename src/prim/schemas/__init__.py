"""JSON schemas for prim CLI output validation."""

from pathlib import Path

SCHEMA_DIR = Path(__file__).parent

SCHEMAS = {
    "status": "status.schema.json",
    "log": "log.schema.json",
    "versions": "versions.schema.json",
    "diff": "diff.schema.json",
    "restore": "restore.schema.json",
    "commit": "commit.schema.json",
}


def load_schema(name: str) -> dict:
    """Load a JSON schema by name."""
    import json

    if name not in SCHEMAS:
        raise ValueError(f"Unknown schema: {name}. Available: {list(SCHEMAS.keys())}")

    schema_path = SCHEMA_DIR / SCHEMAS[name]
    with open(schema_path) as f:
        return json.load(f)


def validate_output(name: str, data: dict) -> tuple[bool, list[str]]:
    """Validate output data against a schema.

    Returns (is_valid, errors).
    """
    try:
        import jsonschema
    except ImportError:
        # jsonschema not installed - skip validation
        return True, []

    schema = load_schema(name)
    try:
        jsonschema.validate(data, schema)
        return True, []
    except jsonschema.ValidationError as e:
        return False, [str(e)]
    except Exception as e:
        return False, [f"Validation error: {e}"]
