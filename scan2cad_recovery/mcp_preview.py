"""Bound geometry previews returned to MCP clients, leaving stored data intact."""

from typing import TypeAlias

JsonValue: TypeAlias = (
    str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
)


def bound_mcp_preview(
    result: dict[str, JsonValue], limit: int = 32
) -> dict[str, JsonValue]:
    """Evenly sample large preview arrays and expose their original sizes."""
    if not isinstance(result, dict):
        return result
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("Preview limit must be a positive integer")

    def compact(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        bounded: dict[str, JsonValue] = {}
        for key, child in value.items():
            is_preview_points = key.endswith("_preview") or key == "display_points"
            if is_preview_points and isinstance(child, list) and len(child) > limit:
                count = len(child)
                if limit == 1:
                    sample = [child[0]]
                else:
                    sample = [
                        child[(index * (count - 1)) // (limit - 1)]
                        for index in range(limit)
                    ]
                bounded[key] = sample
                bounded[f"{key}_total"] = count
                bounded[f"{key}_truncated"] = True
            else:
                bounded[key] = compact(child) if isinstance(child, dict) else child
        return bounded

    return compact(result)
