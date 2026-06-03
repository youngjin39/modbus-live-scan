"""Test that all JSON Schema files in docs/templates/_schema/ self-validate."""
import json
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")


def test_all_schemas_self_validate():
    schema_dir = Path("docs/templates/_schema")
    if not schema_dir.exists():
        return
    schema_files = list(schema_dir.glob("*.schema.json"))
    assert schema_files, f"No *.schema.json files found in {schema_dir}"
    for schema_file in schema_files:
        with open(schema_file, encoding="utf-8") as schema_handle:
            schema = json.load(schema_handle)
        jsonschema.Draft202012Validator.check_schema(schema)


if __name__ == "__main__":
    test_all_schemas_self_validate()
    print("test_schema_validity: PASS")
