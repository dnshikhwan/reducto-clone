from dataclasses import replace

import pytest
from invoice_fixture import LABELS, NAMES, scripted

from ingest.invoice.completeness import REQUIRED
from ingest.invoice.form import process_invoice
from ingest.web.facts import Check, Facts, PageBox, Value, facts_from, facts_without_model
from ingest.web.view import RULE_WORDING, build_view

from .fixtures import fixture_doc, fixture_form

PIPELINE_RULES = (
    "unreadable",
    "line_net",
    "line_tax",
    "section_subtotal",
    "line_numbers",
    "tax_taxable",
    "tax_rate",
    "blank_total",
    "net_total",
    "gross",
    "invoice_total",
    "balance_due",
    "tax_total",
    "model",
)


def all_required_values(po_number: str | None = "PO-100") -> list[Value]:
    return [
        Value("document.invoice_number", "EX-001"),
        Value("document.invoice_date", "1 Jan 2030"),
        Value("document.vendor", "Kedai Contoh Sdn Bhd"),
        Value("totals.invoice_total", "1235.02"),
        Value("document.po_number", po_number),
    ]


def facts_with(**overrides) -> Facts:
    doc = fixture_doc()
    form = fixture_form(doc)
    for k, v in overrides.items():
        if k in form["document"]:
            form["document"][k] = v
        elif k in form["totals"]:
            form["totals"][k] = v
    return facts_from(doc, form)


def facts_without_value(field_id: str) -> Facts:
    facts = facts_with(po_number="PO-100")
    facts.values = [replace(v, text=None) if v.id == field_id else v for v in facts.values]
    return facts


def facts_from_edited(table: int, row: int, column: int, text: str) -> Facts:
    doc = fixture_doc()
    tables = list(doc.tables)
    rows = [list(r) for r in tables[table].rows]
    rows[row][column] = text
    tables[table] = replace(tables[table], rows=rows)
    edited_doc = replace(doc, tables=tables)
    form = process_invoice(edited_doc, scripted(LABELS, NAMES))
    return facts_from(edited_doc, form)


def value(view: dict, value_id: str) -> dict:
    for group in (view["required"], view["document"], view["totals"]):
        for v in group:
            if v["id"] == value_id:
                return v
    for item in view["line_items"]:
        for v in item["values"]:
            if v["id"] == value_id:
                return v
    for charge in view["charges"]:
        if charge["value"]["id"] == value_id:
            return charge["value"]
    for row in view["tax_summary"]:
        for v in row:
            if v["id"] == value_id:
                return v
    raise KeyError(value_id)


def test_missing_po_number_is_listed_but_not_counted():
    view = build_view(facts_with(po_number=None))
    [finding] = view["findings"]["not_found"]
    assert finding["optional"] and "PO number" in finding["text"]
    assert view["to_check"] == 0


@pytest.mark.parametrize("field", REQUIRED)
def test_missing_required_field_is_counted(field):
    assert build_view(facts_without_value(field))["to_check"] == 1


def test_failed_check_is_listed_once_with_its_figures_highlighted():
    view = build_view(facts_from_edited(table=0, row=2, column=6, text="181.00"))
    assert view["findings"]["doesnt_add_up"]
    assert any(h["primary"] for h in view["findings"]["doesnt_add_up"][0]["highlights"])
    assert value(view, "line_items.0.net_amount")["outcome"] == "failed"


def test_names_and_dates_are_never_passed():
    view = build_view(facts_from(fixture_doc(), fixture_form()))
    assert value(view, "document.invoice_date")["outcome"] == "not_checked"
    assert value(view, "totals.invoice_total")["outcome"] == "passed"


def test_unconfirmed_figure_in_a_failed_check_is_not_repeated():
    cell = (0, 2, 6)
    box = PageBox(1, 0.1, 0.1, 0.1, 0.1)
    check = Check("line_net", "failed", "stated 181.00, computed 180.00", (cell,), cell)
    facts = Facts(
        status="low_confidence",
        values=[*all_required_values(), Value("line_items.0.net_amount", "181.00", cell, box)],
        checks=[check],
        unconfirmed=[cell],
        cell_boxes={cell: box},
        raw_tables=[],
    )
    view = build_view(facts)
    assert len(view["findings"]["doesnt_add_up"]) == 1
    assert view["findings"]["couldnt_check"] == []


@pytest.mark.parametrize("status", ["unverified", "low_confidence"])
def test_unexplained_status_is_never_nothing_to_check(status):
    view = build_view(Facts(status, all_required_values(), [], [], {}, []))
    assert view["to_check"] >= 1 and view["findings"]["couldnt_check"]


def test_no_model_never_says_not_found():
    view = build_view(facts_without_model(fixture_doc(), "not installed"))
    assert view["findings"]["not_found"] == []
    assert {v["outcome"] for v in view["required"]} == {"not_checked"}
    assert view["to_check"] == 1 and view["raw_tables"]


def test_every_rule_the_pipeline_emits_has_wording():
    for rule in PIPELINE_RULES:
        assert rule in RULE_WORDING and RULE_WORDING[rule]
