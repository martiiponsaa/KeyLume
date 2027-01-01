"""Convierte un esquema de pydantic en la descripción de un formulario."""

from typing import Any

from pydantic import BaseModel, ValidationError

_COMMON = ("enabled",)  # tiene su propio interruptor
_ADVANCED = ("priority", "poll_s")


def describe(model: type[BaseModel], only: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    """Campos con título, en orden. Los que no tienen título solo se editan en el archivo."""
    fields = []
    for name, schema in model.model_json_schema()["properties"].items():
        field = model.model_fields[name]
        if field.title is None or name in _COMMON or (only is not None and name not in only):
            continue
        kind = {"boolean": "switch", "integer": "number", "number": "number"}.get(
            schema.get("type", ""), "text"
        )
        if schema.get("format") == "color":
            kind = "color"
        fields.append(
            {
                "name": name,
                "title": field.title,
                "description": field.description or "",
                "kind": schema.get("widget", kind),
                "unit": schema.get("unit", ""),
                "integer": schema.get("type") == "integer",
                "min": schema.get("minimum", schema.get("exclusiveMinimum")),
                "max": schema.get("maximum"),
                "advanced": name in _ADVANCED,
            }
        )
    return fields


_MESSAGES = {
    "greater_than_equal": "El mínimo es {ge:g}.",
    "greater_than": "Tiene que ser mayor que {gt:g}.",
    "less_than_equal": "El máximo es {le:g}.",
    "int_from_float": "Tiene que ser un número entero.",
}


def explain(error: ValidationError) -> dict[str, str]:
    """Errores por campo, escritos para quien usa la ventana."""
    errors = {}
    for item in error.errors():
        template = _MESSAGES.get(item["type"], "Este valor no es válido.")
        errors[str(item["loc"][0])] = template.format(**item.get("ctx", {}))
    return errors
