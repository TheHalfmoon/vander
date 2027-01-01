"""Validate the restricted Firecracker request subset against its release contract."""
import json
from pathlib import Path

from supply.origin import LOCK

SPEC = json.loads((Path(__file__).parents[1] / "supply/firecracker/contract.json").read_text("utf8"))


def _validate(schema, value):
    if "$ref" in schema:
        schema = SPEC["definitions"][schema["$ref"].split("/")[-1]]
    kind = schema["type"]
    if type(value) is not {"object": dict, "integer": int, "string": str, "boolean": bool}[kind]:
        raise ValueError("unexpected request field type")
    if kind == "object":
        fields = schema["properties"]
        if not set(schema.get("required", [])) <= value.keys() <= fields.keys():
            raise ValueError("missing or unknown request fields")
        for key, item in value.items():
            _validate(fields[key], item)
    if kind == "integer" and not schema.get("minimum", value) <= value <= schema.get("maximum", value):
        raise ValueError("integer outside API bounds")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("invalid API enum")


def validate(method, path, body):
    if SPEC["source"] != LOCK["members"]["firecracker_spec-v1.19.0.yaml"]:
        raise ValueError("contract version mismatch")
    route = "/drives/{drive_id}" if path == "/drives/rootfs" else path
    operation = SPEC["routes"][method + " " + route]
    if operation["body"] is None:
        if body is not None:
            raise ValueError("unexpected request body")
    else:
        _validate(operation["body"], body)
    return operation["success"]
