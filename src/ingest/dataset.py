"""Generate invoices and financial statements whose correct values are known."""
import json
import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pypdfium2
from PIL import Image, ImageFilter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_ITEMS = ["Kertas A4 80gsm", "Toner cartridge HP 26A", "Perkhidmatan penyelenggaraan",
          "Network cable Cat6 (305m)", "Kerusi pejabat", "USB-C docking station",
          "Caj penghantaran", "Annual software support"]
_NON_CURRENT = ["Property, plant and equipment", "Right-of-use assets", "Investment properties",
                "Intangible assets", "Deferred tax assets"]
_CURRENT = ["Inventories", "Trade receivables", "Other receivables", "Tax recoverable",
            "Cash and bank balances"]


def _invoice(rng: random.Random) -> list[list[str]]:
    rows = [["No", "Description", "Qty", "Unit Price (RM)", "Amount (RM)"]]
    subtotal = Decimal(0)
    for number, name in enumerate(_ITEMS, 1):
        quantity = rng.randint(1, 25)
        price = Decimal(rng.randint(500, 150000)) / 100
        subtotal += quantity * price
        rows.append([str(number), name, str(quantity), f"{price:,.2f}", f"{quantity * price:,.2f}"])
    tax = (subtotal * Decimal("0.08")).quantize(Decimal("0.01"), ROUND_HALF_UP)
    for label, amount in (("Subtotal", subtotal), ("SST 8%", tax), ("Grand Total", subtotal + tax)):
        rows.append(["", label, "", "", f"{amount:,.2f}"])
    return rows


def _accounting(value: int) -> str:
    return f"({-value:,})" if value < 0 else f"{value:,}"


def _statement(rng: random.Random, per_section: int) -> list[list[str]]:
    rows = [["RM'000", "Note", "2025", "2024"]]
    grand = [0, 0]
    note = 4
    for title, names in (("non-current", _NON_CURRENT), ("current", _CURRENT)):
        subtotal = [0, 0]
        for i in range(per_section):
            values = [rng.randint(-9000, 99000), rng.randint(-9000, 99000)]
            subtotal = [a + b for a, b in zip(subtotal, values)]
            suffix = f" ({i // len(names) + 1})" if per_section > len(names) else ""
            rows.append([names[i % len(names)] + suffix, str(note), *map(_accounting, values)])
            note += 1
        rows.append([f"Total {title} assets", "", *map(_accounting, subtotal)])
        grand = [a + b for a, b in zip(grand, subtotal)]
    rows.append(["Total assets", "", *map(_accounting, grand)])
    return rows


def _write_pdf(path: Path, title: str, rows: list[list[str]], widths: list[int], grid: bool):
    style = [("ALIGN", (2, 0), (-1, -1), "RIGHT"), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    if grid:
        style.append(("GRID", (0, 0), (-1, -1), 0.5, colors.black))
    else:
        style += [("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                  ("LINEABOVE", (0, -1), (-1, -1), 0.5, colors.black)]
    table = Table(rows, colWidths=widths, style=TableStyle(style))
    heading = Paragraph(title, getSampleStyleSheet()["Heading2"])
    SimpleDocTemplate(str(path), invariant=1).build([heading, Spacer(1, 12), table])


def _write_scan(source: Path, target: Path, rng: random.Random):
    document = pypdfium2.PdfDocument(source)
    pages = []
    for page in document:
        image = page.render(scale=150 / 72).to_pil().convert("L")
        image = image.resize((image.width * 3 // 4, image.height * 3 // 4), Image.BILINEAR)
        image = image.rotate(1.1, expand=True, fillcolor=255, resample=Image.BICUBIC)
        image = image.filter(ImageFilter.GaussianBlur(0.6))
        noise = Image.frombytes("L", image.size, rng.randbytes(image.width * image.height))
        pages.append(Image.blend(image, noise, 0.07))
    document.close()
    pages[0].save(target, "PDF", resolution=112.5, save_all=True, append_images=pages[1:])


def generate(out_dir: Path, seeds: tuple[int, ...] = (1, 2, 3)) -> Path:
    """Write digital and scan-like PDFs plus truth.json; return the path of truth.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = []
    for seed in seeds:
        rng = random.Random(seed)
        statement_widths = [230, 40, 90, 90]
        documents = [
            ("invoice", "invoice", "Invoice / Invois", _invoice(rng), [30, 190, 40, 100, 90], True),
            ("statement", "statement", "Statement of financial position", _statement(rng, 5),
             statement_widths, False),
            ("statement-long", "statement", "Statement of financial position", _statement(rng, 15),
             statement_widths, False),
        ]
        for name, doc_type, title, rows, widths, grid in documents:
            digital = out_dir / f"{name}-{seed}-digital.pdf"
            scan = out_dir / f"{name}-{seed}-scan.pdf"
            _write_pdf(digital, title, rows, widths, grid)
            _write_scan(digital, scan, rng)
            for variant, path in (("digital", digital), ("scan", scan)):
                cases.append({"id": path.stem, "file": path.name, "doc_type": doc_type,
                              "variant": variant, "tables": [rows]})
    truth = out_dir / "truth.json"
    truth.write_text(
        json.dumps({"generated": True, "cases": cases}, indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    return truth
