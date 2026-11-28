"""Required and optional fields for an invoice completeness check."""

REQUIRED: tuple[str, ...] = (
    "document.invoice_number",
    "document.invoice_date",
    "document.vendor",
    "totals.invoice_total",
)

OPTIONAL: tuple[str, ...] = (
    "document.po_number",
)


def missing_fields(values: dict[str, str | None]) -> list[tuple[str, bool]]:
    """Return (field_id, is_optional) for each required or optional field that is blank."""
    missing: list[tuple[str, bool]] = []
    for field_id in REQUIRED:
        if not values.get(field_id):
            missing.append((field_id, False))
    for field_id in OPTIONAL:
        if not values.get(field_id):
            missing.append((field_id, True))
    return missing
