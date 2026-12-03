"""Count what the API's structured-output limits count in a response schema (no LLM calls)."""

from __future__ import annotations


def optional_and_union_fields(schema: dict) -> tuple[int, int]:
    """Fields not listed in `required`, and fields typed as anyOf or a type list, across the schema and its $defs as used."""
    defs = schema.get("$defs", {})
    optional = union = 0

    def walk(node) -> None:
        nonlocal optional, union
        if not isinstance(node, dict):
            return
        if "$ref" in node:
            walk(defs[node["$ref"].split("/")[-1]])
            return
        if node.get("type") == "object":
            required = set(node.get("required", []))
            for name, field in node.get("properties", {}).items():
                optional += name not in required
                union += "anyOf" in field or isinstance(field.get("type"), list)
                walk(field)
        for key in ("items", "anyOf"):
            for child in node.get(key, []) if isinstance(node.get(key), list) else [node.get(key)]:
                walk(child)

    walk(schema)
    return optional, union
