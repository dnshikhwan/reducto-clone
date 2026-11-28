import pytest
from invoice_fixture import LABELS, TABLES, asked_rows, scripted

from ingest.invoice.labels import TableLabel, label_tables
from ingest.llm import LocalModel
from ingest.models import Table

HEADER = ["#", "Description", "Qty", "Unit Price", "Amount"]


def item_row(i):
    return [str(i), f"Part number {i}", "1", "5.00", "5.00"]


def recording(answers):
    """Wrap an `ask` and keep every (prompt, schema) it was given."""
    calls = []

    def ask(prompt, schema):
        calls.append((prompt, schema))
        return answers(prompt, schema)

    ask.calls = calls
    return ask


def kind_of(schema):
    properties = schema["properties"]
    if "role" in properties:
        return "role"
    if "column_0" in properties:
        return "columns"
    return "rows" if "kind" in properties["rows"]["items"]["properties"] else "fields"


def calls_of(ask, kind):
    return [(prompt, schema) for prompt, schema in ask.calls if kind_of(schema) == kind]


def all_items(role="line_items"):
    """An `ask` that calls every table `role` and every row an item."""

    def answers(prompt, schema):
        kind = kind_of(schema)
        if kind == "role":
            return {"description": "parts", "role": role}
        if kind == "columns":
            return {name: "empty" for name in schema["properties"]}
        return {"rows": [{"row": i, "starts_with": "x", "kind": "item"} for i in asked_rows(prompt)]}

    return recording(answers)


def test_labels_each_kind_of_table():
    got = label_tables(TABLES, scripted(LABELS))
    assert [t.role for t in got] == [
        "line_items", "line_items", "document_details", "tax_summary", "totals"]
    assert got[0].columns[6] == "net_amount" and got[0].rows == LABELS[0].rows
    assert got == LABELS


def test_only_item_tables_get_column_and_row_questions():
    ask = recording(scripted(LABELS))
    label_tables(TABLES, ask)
    assert [kind_of(schema) for _, schema in ask.calls] == [
        "role", "rows", "columns",
        "role", "rows", "columns",
        "role", "fields",
        "role",
        "role"]


def test_every_choice_is_from_a_fixed_list():
    ask = recording(scripted(LABELS))
    label_tables(TABLES, ask)
    role = calls_of(ask, "role")[0][1]["properties"]["role"]["enum"]
    assert role == ["line_items", "totals", "tax_summary", "document_details", "other"]
    columns = calls_of(ask, "columns")[0][1]
    assert columns["required"] == [f"column_{c}" for c in range(9)]
    assert columns["properties"]["column_0"]["enum"] == [
        "description", "quantity", "unit_price", "discount_percent", "net_amount", "tax_amount",
        "line_number", "product_code", "unit_of_measure", "tax_code", "empty"]
    row = calls_of(ask, "rows")[0][1]["properties"]["rows"]["items"]["properties"]
    assert row["kind"]["enum"] == [
        "column_header", "item", "section_heading", "section_subtotal", "other"]
    field = calls_of(ask, "fields")[0][1]["properties"]["rows"]["items"]["properties"]["field"]
    assert field["enum"] == [
        "invoice_number", "invoice_date", "due_date", "currency", "po_number", "other"]


def test_answers_outside_the_lists_are_not_kept():
    def answers(prompt, schema):
        kind = kind_of(schema)
        if kind == "role":
            return {"description": "x", "role": "line_items" if "Part" in prompt else "RM 9.00"}
        if kind == "columns":
            return {"column_0": "9.00", "column_1": "description"}
        return {"rows": [{"row": 0, "starts_with": "#", "kind": "9.00"},
                         {"row": 99, "starts_with": "?", "kind": "item"}]}

    got = label_tables([Table([HEADER, item_row(1)]), Table([["a", "b"]])], recording(answers))
    assert got[0] == TableLabel("line_items", {1: "description"}, ["other", "other"], {})
    assert got[1].role == "other"


def test_a_row_the_model_skips_is_other():
    def answers(prompt, schema):
        if kind_of(schema) == "rows":
            return {"rows": [{"row": 1, "starts_with": "1", "kind": "item"}]}
        return all_items()(prompt, schema)

    got = label_tables([Table([HEADER, item_row(1), item_row(2)])], answers)
    assert got[0].rows == ["other", "item", "other"]


def test_a_detail_row_the_model_skips_is_other():
    def answers(prompt, schema):
        if kind_of(schema) == "role":
            return {"description": "x", "role": "document_details"}
        return {"rows": [{"row": 1, "label": "Date", "field": "invoice_date"}]}

    got = label_tables([Table([["Terms", "30 days"], ["Date", "1 Jan 2030"]])], answers)
    assert got[0].fields == {0: "other", 1: "invoice_date"}


def test_long_table_is_labelled_in_batches_without_losing_rows():
    table = Table([HEADER] + [item_row(i) for i in range(1, 61)])
    ask = all_items()
    got = label_tables([table], ask)
    batches = [asked_rows(prompt) for prompt, _ in calls_of(ask, "rows")]
    assert [len(b) for b in batches] == [25, 25, 11]
    assert sum(batches, []) == list(range(61))
    assert got[0].rows == ["item"] * 61


def test_role_question_about_a_long_table_stays_short():
    ask = all_items("other")
    label_tables([Table([HEADER] + [item_row(i) for i in range(1, 61)])], ask)
    assert asked_rows(ask.calls[0][0]) == list(range(25))


def test_role_question_shows_the_table():
    ask = all_items("other")
    label_tables([Table([["GOODS", "GOODS"], ["A\nlong " + "x" * 80, "5.00"]])], ask)
    prompt = ask.calls[0][0]
    assert prompt.startswith("Here is one table taken from an invoice:\n\n"
                             "row 0: [0] GOODS\n"
                             "row 1: [0] A long " + "x" * 53 + " | [1] 5.00\n\n"
                             "First describe in one sentence what its rows contain.")


def test_row_question_shows_distinct_cells_only():
    ask = all_items()
    label_tables([Table([["GOODS", "GOODS", "GOODS"], ["x" * 80, "5.00", "5.00"]])], ask)
    prompt = calls_of(ask, "rows")[0][0]
    assert "row 0: GOODS\nrow 1: " + "x" * 50 + " | 5.00\n\n" in prompt


def test_column_question_gives_heading_and_up_to_four_data_rows():
    table = Table([["Our parts"] * 5, HEADER, ["Group"] * 5] + [item_row(i) for i in range(1, 7)])

    def answers(prompt, schema):
        if kind_of(schema) == "rows":
            kinds = ["section_heading", "column_header", "section_heading"] + ["item"] * 6
            return {"rows": [{"row": i, "starts_with": "x", "kind": kinds[i]}
                             for i in asked_rows(prompt)]}
        return all_items()(prompt, schema)

    ask = recording(answers)
    label_tables([table], ask)
    prompt = calls_of(ask, "columns")[0][0]
    assert "column_0: heading '#'; example values: 1 ; 2 ; 3 ; 4\n" in prompt


def test_item_table_without_a_heading_row_keeps_its_first_row_as_data():
    ask = all_items()
    label_tables([Table([item_row(1), item_row(2)])], ask)
    prompt = calls_of(ask, "columns")[0][0]
    assert "column_0: heading ''; example values: 1 ; 2" in prompt


def test_a_collapsed_first_row_is_not_used_as_the_column_heading():
    def answers(prompt, schema):
        if kind_of(schema) == "rows":
            kinds = ["section_heading", "item", "item"]
            return {"rows": [{"row": i, "starts_with": "x", "kind": kinds[i]}
                             for i in asked_rows(prompt)]}
        return all_items()(prompt, schema)

    ask = recording(answers)
    label_tables([Table([["LABOUR"] * 5, item_row(1), item_row(2)])], ask)
    prompt = calls_of(ask, "columns")[0][0]
    assert "column_0: heading ''; example values: 1 ; 2\n" in prompt


def test_empty_table_is_not_asked_about():
    ask = all_items()
    assert label_tables([Table([])], ask) == [TableLabel("other", {}, [], {})]
    assert ask.calls == []


@pytest.mark.slow
def test_real_model_finds_the_item_tables():
    with LocalModel() as model:
        got = label_tables(TABLES, model.ask)
    assert [t.role for t in got][:2] == ["line_items", "line_items"]
