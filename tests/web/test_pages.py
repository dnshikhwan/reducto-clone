from pathlib import Path

import pypdfium2
import pytest
from PIL import Image
from reportlab.lib import colors
from reportlab.platypus import PageBreak, SimpleDocTemplate, Table, TableStyle

from ingest.dataset import generate
from ingest.parse import build_converter, parse_file
from ingest.web.facts import page_box
from ingest.web.pages import render_pages


@pytest.fixture
def two_page_pdf(tmp_path) -> Path:
    path = tmp_path / "two.pdf"
    t1 = Table([["Item", "Amount"], ["Paper", "10.00"]], colWidths=[150, 80])
    t2 = Table([["Item", "Amount"], ["Toner", "20.00"]], colWidths=[150, 80])
    style = TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)])
    t1.setStyle(style)
    t2.setStyle(style)
    SimpleDocTemplate(str(path)).build([t1, PageBreak(), t2])
    return path


@pytest.fixture
def rotated_pdf(two_page_pdf, tmp_path) -> Path:
    path = tmp_path / "rotated.pdf"
    doc = pypdfium2.PdfDocument(two_page_pdf)
    doc[0].set_rotation(90)
    doc.save(path)
    doc.close()
    return path


def save_jpeg(path: Path, size: tuple[int, int], exif_orientation: int) -> None:
    img = Image.new("RGB", size, color=(255, 255, 255))
    exif = img.getexif()
    exif[0x0112] = exif_orientation
    img.save(path, "JPEG", exif=exif.tobytes())


def test_renders_every_pdf_page(two_page_pdf, tmp_path):
    out = tmp_path / "out"
    assert render_pages(two_page_pdf, out) == 2
    assert {p.name for p in out.glob("*.png")} == {"1.png", "2.png"}


def test_rotated_pdf_page_is_rendered_upright(rotated_pdf, tmp_path):
    out = tmp_path / "out"
    render_pages(rotated_pdf, out)
    with Image.open(out / "1.png") as img:
        assert img.width > img.height


def test_photo_orientation_tag_is_applied(tmp_path):
    save_jpeg(tmp_path / "p.jpg", size=(200, 100), exif_orientation=6)
    render_pages(tmp_path / "p.jpg", tmp_path / "out")
    with Image.open(tmp_path / "out" / "1.png") as img:
        assert img.size == (100, 200)


def _crop_cell(png_path: Path, box) -> Image.Image:
    with Image.open(png_path) as img:
        w, h = img.size
        left = max(0, int(box.x * w))
        top = max(0, int(box.y * h))
        right = min(w, int((box.x + box.w) * w))
        bottom = min(h, int((box.y + box.h) * h))
        return img.crop((left, top, right, bottom)).convert("L")


def _ink_fraction(crop: Image.Image) -> float:
    pixels = list(crop.getdata())
    if not pixels:
        return 0.0
    dark = sum(1 for p in pixels if p < 220)
    return dark / len(pixels)


@pytest.mark.slow
def test_highlights_align_on_generated_rotated_and_exif_photo_invoices(tmp_path):
    ds_dir = tmp_path / "ds"
    generate(ds_dir, seeds=(1,))
    digital_pdf = ds_dir / "invoice-1-digital.pdf"

    # 1. Upright generated PDF
    # 2. PDF with page rotation metadata (/Rotate 90 applied to a pre-rotated page, or rotated page)
    # 3. EXIF-rotated photo (orientation=6: stored rotated 90 deg CCW, viewed 90 deg CW)
    upright_out = tmp_path / "upright_pages"
    render_pages(digital_pdf, upright_out)
    upright_png = upright_out / "1.png"

    exif_jpg = tmp_path / "photo.jpg"
    with Image.open(upright_png) as img:
        # Rotate 90 degrees counter-clockwise (which orientation=6 undoes by rotating 90 CW)
        stored = img.convert("RGB").transpose(Image.Transpose.ROTATE_90)
        exif = stored.getexif()
        exif[0x0112] = 6
        stored.save(exif_jpg, "JPEG", quality=95, exif=exif.tobytes())

    rotated_pdf = tmp_path / "rotated_inv.pdf"
    pdf_doc = pypdfium2.PdfDocument(digital_pdf)
    pdf_doc[0].set_rotation(90)
    pdf_doc.save(rotated_pdf)
    pdf_doc.close()

    converter = build_converter()
    for name, source in (("upright", digital_pdf), ("rotated_pdf", rotated_pdf), ("exif_jpg", exif_jpg)):
        out = tmp_path / f"pages_{name}"
        render_pages(source, out)
        parsed = parse_file(source, converter=converter)
        assert parsed.tables, f"{name}: no table found"
        table = parsed.tables[0]
        size = parsed.page_sizes[table.page]
        # Find the Grand Total cell box (last row, last column)
        cell_box = table.cell_boxes[-1][-1]
        assert cell_box is not None, f"{name}: missing cell box"
        pbox = page_box(cell_box, table.page, size)
        assert pbox is not None
        crop = _crop_cell(out / "1.png", pbox)
        ink = _ink_fraction(crop)
        assert 0.01 < ink < 0.7, f"{name}: expected text ink inside highlight box, got {ink:.3f}"
