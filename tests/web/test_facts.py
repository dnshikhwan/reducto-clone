from ingest.models import Box
from ingest.web.facts import PageBox, facts_from, facts_without_model, page_box

from .fixtures import fixture_doc, fixture_form


def test_page_box_converts_both_origins():
    size = (600.0, 800.0)
    top = page_box(Box(60, 80, 120, 160, "TOPLEFT"), 1, size)
    bottom = page_box(Box(60, 720, 120, 640, "BOTTOMLEFT"), 1, size)
    assert top == bottom == PageBox(1, 0.1, 0.1, 0.1, 0.1)
    assert page_box(None, 1, size) is None


def test_every_printed_value_has_its_cell_and_box():
    facts = facts_from(fixture_doc(), fixture_form())
    values = {v.id: v for v in facts.values}
    assert values["line_items.0.net_amount"].text == "180.00"
    assert values["line_items.0.net_amount"].cell == (0, 2, 6)
    assert values["totals.invoice_total"].cell == (4, 7, 1)
    assert values["document.invoice_number"].cell == (2, 0, 1)
    assert all(v.box for v in facts.values if v.text and v.id != "document.customer")


def test_checks_point_at_their_cells():
    facts = facts_from(fixture_doc(), fixture_form())
    line = next(c for c in facts.checks if c.rule == "line_net")
    assert line.stated in line.cells and all(c in facts.cell_boxes for c in line.cells)


def test_vendor_box_is_the_text_block_with_the_phrase():
    facts = facts_from(fixture_doc(), fixture_form())
    values = {v.id: v for v in facts.values}
    vendor = values["document.vendor"]
    assert vendor.text == "Kedai Contoh Sdn Bhd"
    assert vendor.cell is None
    assert vendor.box == PageBox(1, 0.1, 0.1, 0.3, 0.1)
    customer = values["document.customer"]
    assert customer.text == "Example Buyer Bhd"
    assert customer.cell is None
    assert customer.box is None


def test_free_text_detail_fields_get_text_block_boxes():
    from dataclasses import replace
    from ingest.models import TextBlock

    doc = replace(
        fixture_doc(),
        texts=[
            TextBlock("Tax invoice — Kedai Contoh Sdn Bhd", 1, Box(60, 80, 240, 160, "TOPLEFT")),
            TextBlock("PO Number: PO-FREE-99", 1, Box(60, 200, 300, 240, "TOPLEFT")),
        ],
    )
    form = fixture_form(doc)
    form["document"]["po_number"] = "PO-FREE-99"
    facts = facts_from(doc, form)
    po = {v.id: v for v in facts.values}["document.po_number"]
    assert po.text == "PO-FREE-99"
    assert po.cell is None
    assert po.box == PageBox(1, 0.1, 0.25, 0.4, 0.05)


def test_empty_field_is_a_value_without_text():
    facts = facts_from(fixture_doc(), fixture_form())
    values = {v.id: v for v in facts.values}
    po = values["document.po_number"]
    assert po.text is None
    assert po.cell is None
    assert po.box is None


def test_without_model_has_tables_and_reason():
    doc = fixture_doc()
    facts = facts_without_model(doc, "not installed")
    assert facts.status == "unverified"
    assert facts.model_error == "not installed"
    assert facts.values == []
    assert facts.checks == []
    assert facts.unconfirmed == []
    assert facts.raw_tables == [t.rows for t in doc.tables]
