import copy
from datetime import date, datetime

import pytest
from reportlab.pdfgen import canvas

from ingest.numbers import mark_before
from ingest.web.facts import facts_from, facts_without_model
from ingest.web.finance import expense_report, normalize_currency, parse_invoice_date
from ingest.web.store import JobStore
from ingest.web.view import build_view

from .fixtures import fixture_doc, fixture_form


@pytest.fixture
def store(tmp_path) -> JobStore:
    return JobStore(tmp_path / "jobs")


@pytest.mark.parametrize(
    "text,expected",
    [
        ("27 Nov 2026", date(2026, 11, 27)),
        ("January 25, 2016", date(2016, 1, 25)),
        ("2026-11-27", date(2026, 11, 27)),
        ("2026/11/27", date(2026, 11, 27)),
        ("25/01/2016", date(2016, 1, 25)),
        ("25-01-16", date(2016, 1, 25)),
        ("03.04.2016", date(2016, 4, 3)),  # ambiguous: read day first, as in Malaysia
        ("01/25/2016", date(2016, 1, 25)),  # only month first makes sense
        ("27-Nov-2026", date(2026, 11, 27)),
        ("1st September 2026", date(2026, 9, 1)),
        ("Date: 5 Januari 2026", date(2026, 1, 5)),
        ("2 Februari 2026", date(2026, 2, 2)),
        ("31 Mac 2026", date(2026, 3, 31)),
        ("1 Mei 2026", date(2026, 5, 1)),
        ("7 Julai 2026", date(2026, 7, 7)),
        ("17 Ogos 2026", date(2026, 8, 17)),
        ("9 Okt 2026", date(2026, 10, 9)),
        ("31 Disember 2026", date(2026, 12, 31)),
        ("31 February 2026", None),
        ("on receipt", None),
        ("Net 30", None),
        ("", None),
        (None, None),
    ],
)
def test_invoice_dates_are_read_in_english_and_malay(text, expected):
    assert parse_invoice_date(text) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("MYR", "MYR"),
        ("RM", "MYR"),
        ("Ringgit Malaysia (MYR)", "MYR"),
        ("usd", "USD"),
        ("$", "USD"),
        ("US$", "USD"),
        ("S$", "SGD"),
        ("€", "EUR"),
        ("£", "GBP"),
        ("see overleaf", None),
        ("", None),
        (None, None),
    ],
)
def test_currency_names_and_marks_become_codes(text, expected):
    assert normalize_currency(text) == expected


@pytest.mark.parametrize(
    "figure,printed,expected",
    [
        ("93.50", "$93.50", "$"),
        ("1235.02", "RM 1,235.02", "RM"),
        ("-20.00", "(S$20.00)", "S$"),
        ("-20.00", "-€ 20.00", "€"),
        ("93.50", "93.50", None),
        ("93.50", "$193.50", None),  # another figure's mark
        ("93.50", "$93.505", None),
    ],
)
def test_the_mark_printed_before_a_figure_is_found(figure, printed, expected):
    assert mark_before(figure, printed) == expected


def make_view(document=None, totals=None, lines=(), charges=(), status="verified",
              to_check=0, **extra):
    """A stored result holding only what the expense report reads."""

    def value(value_id, text):
        return {"id": value_id, "label": value_id, "text": text, "outcome": "passed",
                "boxes": []}

    return {
        "status": status,
        "to_check": to_check,
        "model_error": None,
        "document": [value(f"document.{k}", v) for k, v in (document or {}).items()],
        "totals": [value(f"totals.{k}", v) for k, v in (totals or {}).items()],
        "line_items": [
            {"section": section, "values": [value(f"line_items.{i}.net_amount", net)]}
            for i, (section, net) in enumerate(lines)
        ],
        "charges": [
            {"label": label, "value": value(f"charges.{i}.amount", amount)}
            for i, (label, amount) in enumerate(charges)
        ],
    } | extra


def finished(store, view, name="a.pdf", data=b"%PDF-1"):
    job = store.add(name, ".pdf", data)
    store.claim_next()
    store.finish(job.id, view)
    return job


def only_item(store):
    (item,) = expense_report(store)["items"]
    return item


def test_a_checked_invoice_becomes_one_expense(store):
    doc = fixture_doc()
    job = finished(store, build_view(facts_from(doc, fixture_form(doc))), name="kedai.pdf")

    item = only_item(store)

    assert item["job_id"] == job.id and item["file_name"] == "kedai.pdf"
    assert item["invoice_number"] == "EX-001"
    assert item["vendor"] == "Kedai Contoh Sdn Bhd"
    assert item["customer"] == "Example Buyer Bhd"
    assert item["po_number"] is None
    assert (item["invoice_date_raw"], item["invoice_date_iso"], item["month"]) == (
        "1 Jan 2030", "2030-01-01", "2030-01")
    assert item["date_source"] == "invoice"
    assert item["currency"] == "MYR"
    assert item["net_total"] == 1100.00
    assert item["total_tax"] == 75.00
    assert item["invoice_total"] == 1235.02
    assert item["discounts"] == 20.00
    assert item["charges_total"] == 60.00
    assert item["categories"] == [
        {"name": "GOODS", "amount": 330.00},
        {"name": "LABOUR", "amount": 770.00},
        {"name": "Charges", "amount": 60.00},
    ]
    assert item["approval_status"] == "pending"


def test_missing_fields_fall_back_without_inventing_figures(store):
    job = finished(store, make_view(status="unverified", to_check=3))
    uploaded = datetime.fromtimestamp(job.queued_at).date()

    item = only_item(store)

    assert item["date_source"] == "uploaded"
    assert item["invoice_date_iso"] == uploaded.isoformat()
    assert item["month"] == uploaded.isoformat()[:7]
    assert item["currency"] == "UNSPECIFIED"
    assert item["vendor"] is None
    assert item["net_total"] is None and item["invoice_total"] is None
    assert item["charges_total"] is None
    assert item["categories"] == []


def test_an_unreadable_date_is_kept_as_printed_and_the_upload_date_used(store):
    finished(store, make_view(document={"invoice_date": "on receipt"}))
    item = only_item(store)
    assert item["invoice_date_raw"] == "on receipt" and item["date_source"] == "uploaded"


@pytest.mark.parametrize(
    "status,to_check,needs_review",
    [("verified", 0, False), ("verified", 1, True), ("unverified", 0, True),
     ("low_confidence", 2, True)],
)
def test_needs_review(store, status, to_check, needs_review):
    finished(store, make_view(status=status, to_check=to_check))
    item = only_item(store)
    assert item["verification_status"] == status
    assert item["needs_review"] is needs_review


def test_line_items_without_sections_are_grouped_as_uncategorized(store):
    finished(store, make_view(lines=[(None, "10.10"), (None, "20.20")]))
    assert only_item(store)["categories"] == [
        {"name": "General / Uncategorized", "amount": 30.30}]


def test_a_net_total_without_line_amounts_is_still_categorized(store):
    finished(store, make_view(totals={"net_total": "85.00"}))
    assert only_item(store)["categories"] == [
        {"name": "General / Uncategorized", "amount": 85.00}]


@pytest.mark.parametrize(
    "document,extra,expected",
    [
        ({"currency": "RM"}, {"currency_mark": "$"}, "MYR"),  # the printed field wins
        ({}, {"currency_mark": "S$"}, "SGD"),
        ({}, {}, "UNSPECIFIED"),
    ],
)
def test_currency_is_read_then_inferred(store, document, extra, expected):
    finished(store, make_view(document=document, totals={"invoice_total": "5.00"}, **extra))
    assert only_item(store)["currency"] == expected


def test_currency_is_inferred_from_a_figure_that_still_has_its_prefix(store):
    finished(store, make_view(totals={"invoice_total": "RM 99.00"}))
    item = only_item(store)
    assert item["currency"] == "MYR" and item["invoice_total"] == 99.00


def test_a_new_result_records_the_mark_printed_beside_its_figures():
    doc = fixture_doc()
    assert build_view(facts_from(doc, fixture_form(doc)))["currency_mark"] is None

    marked = copy.deepcopy(doc)  # the fixture's rows are shared between documents
    row = next(r for t in marked.tables for r in t.rows if r[0] == "TOTAL PAYABLE (MYR)")
    row[1] = "RM 1,235.02"
    view = build_view(facts_from(marked, fixture_form(marked)))

    assert view["currency_mark"] == "RM"
    assert build_view(facts_without_model(marked, "no model"))["currency_mark"] is None


def test_an_older_result_gets_its_currency_from_the_pdf_beside_each_figure(store, tmp_path):
    pdf = tmp_path / "usd.pdf"
    page = canvas.Canvas(str(pdf), pagesize=(600, 800))
    page.drawString(50, 700, "Memo: converted from RM 400.00")
    page.drawString(400, 400, "$93.50")
    page.save()
    view = make_view(totals={"invoice_total": "93.50"})
    view["totals"][0]["boxes"] = [
        {"page": 1, "x": 400 / 600, "y": (800 - 412) / 800, "w": 60 / 600, "h": 16 / 800}]
    finished(store, view, data=pdf.read_bytes())

    assert only_item(store)["currency"] == "USD"


def test_currencies_are_summed_apart_and_listed_by_invoice_count(store):
    for currency, total in (("USD", "10.00"), ("MYR", "0.10"), ("MYR", "0.20")):
        finished(store, make_view(
            document={"currency": currency},
            totals={"invoice_total": total, "net_total": total},
        ))
    finished(store, make_view(document={"currency": "USD"}, status="unverified"))
    finished(store, make_view(document={"currency": "MYR"}))

    currencies = expense_report(store)["currencies"]

    assert [(c["code"], c["count"]) for c in currencies] == [("MYR", 3), ("USD", 2)]
    myr, usd = currencies
    assert myr["total_spend"] == 0.30 and usd["total_spend"] == 10.00
    assert myr["pending"] == 3 and usd["needs_review"] == 1
    assert myr["missing_total"] == 1


def test_only_finished_jobs_are_expenses_newest_invoice_first(store):
    older = finished(store, make_view(document={"invoice_date": "1 Jan 2025"}))
    newer = finished(store, make_view(document={"invoice_date": "1 Jan 2026"}))
    failed = store.add("f.pdf", ".pdf", b"%PDF-1")
    store.claim_next()
    store.fail(failed.id, "boom")
    store.add("q.pdf", ".pdf", b"%PDF-1")

    assert [i["job_id"] for i in expense_report(store)["items"]] == [newer.id, older.id]


def test_a_damaged_result_file_does_not_break_the_report(store):
    bad = finished(store, make_view())
    good = finished(store, make_view())
    (store.folder(bad.id) / "result.json").write_text("{not json", encoding="utf-8")
    assert [i["job_id"] for i in expense_report(store)["items"]] == [good.id]
