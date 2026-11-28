import pytest
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from ingest.cli import main
from ingest.parse import ParseError, parse_file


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
