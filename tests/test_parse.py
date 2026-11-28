from types import SimpleNamespace

import pytest
from docling_core.types.doc import BoundingBox, TableCell, TableData
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from ingest.cli import main
from ingest.models import Box
from ingest.parse import ParseError, _table, parse_file


def test_keeps_the_box_docling_gives_for_each_cell():
    cells = [
        TableCell(text="Item", start_row_offset_idx=0, end_row_offset_idx=1,
                  start_col_offset_idx=0, end_col_offset_idx=1,
                  bbox=BoundingBox(l=1, t=2, r=3, b=4, coord_origin="TOPLEFT")),
        TableCell(text="Amount", start_row_offset_idx=0, end_row_offset_idx=1,
                  start_col_offset_idx=1, end_col_offset_idx=2),
    ]
    data = TableData(table_cells=cells, num_rows=1, num_cols=2)
    table = _table(SimpleNamespace(data=data, prov=[]))
    assert table.rows == [["Item", "Amount"]]
    assert table.cell_boxes == [[Box(1, 2, 3, 4, "TOPLEFT"), None]]


@pytest.fixture
def simple_pdf(tmp_path):
    path = tmp_path / "simple.pdf"
    table = Table([["Item", "Amount"], ["Paper", "10.00"], ["Toner", "20.00"], ["Total", "30.00"]],
                  colWidths=[200, 100])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
    SimpleDocTemplate(str(path)).build([table])
    return path


@pytest.mark.slow
def test_parses_table(simple_pdf):
    doc = parse_file(simple_pdf)
    assert doc.page_count == 1
    assert doc.tables[0].rows[-1] == ["Total", "30.00"]
    assert "Toner" in doc.markdown
    assert set(doc.page_sizes) == {1}
    width, height = doc.page_sizes[1]
    assert width > 0 and height > 0
    assert isinstance(doc.texts, list)
    assert all(t.page == 1 and isinstance(t.bbox, Box) for t in doc.texts if t.bbox is not None)


def test_corrupt_pdf_raises_parse_error(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(ParseError, match="bad.pdf"):
        parse_file(bad)


def test_cli_reports_error_without_traceback(tmp_path, capsys):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    assert main(["parse", str(bad), "--out", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "bad.pdf" in err and "Traceback" not in err
