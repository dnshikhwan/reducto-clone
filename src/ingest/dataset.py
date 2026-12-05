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
_MALAY_ITEMS = [
    "Kertas A4 80gsm (Kotak)", "Katrij toner pencetak", "Kerja penyelenggaraan rangkaian",
    "Kabel rangkaian Cat6", "Kerusi pejabat ergonomik", "Papan kekunci tanpa wayar",
]
_EN_ITEMS = [
    "Laser Printer Cartridge", "Managed Switch 24-Port", "Ergonomic Office Chair",
    "USB-C Docking Station", "Cat6 Patch Cable Pack", "Annual Support Renewal",
]
_HW_ITEMS = ["Workstation Monitor 27in", "NVMe SSD 2TB", "Mechanical Keyboard"]
_SVC_ITEMS = ["On-site Installation", "Network Configuration", "Staff Training Session"]
_UNITS = ["unit", "pcs", "box", "day", "set"]
_NON_CURRENT = ["Property, plant and equipment", "Right-of-use assets", "Investment properties",
                "Intangible assets", "Deferred tax assets"]
_CURRENT = ["Inventories", "Trade receivables", "Other receivables", "Tax recoverable",
            "Cash and bank balances"]

SUITES = ("default", "multi-layout")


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


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _fmt(value: Decimal) -> str:
    return f"{value:,.2f}"


def _build_pdf(path: Path, flowables: list):
    SimpleDocTemplate(str(path), invariant=1).build(flowables)


def _styled_table(rows: list[list[str]], widths: list[int], grid: bool = True,
                  right_from: int = 2, extra: list | None = None) -> Table:
    style: list = [
        ("ALIGN", (right_from, 0), (-1, -1), "RIGHT"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
    ]
    if grid:
        style.append(("GRID", (0, 0), (-1, -1), 0.5, colors.black))
    else:
        style += [
            ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
            ("LINEABOVE", (0, -1), (-1, -1), 0.5, colors.black),
            ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
        ]
    if extra:
        style.extend(extra)
    return Table(rows, colWidths=widths, style=TableStyle(style))


def _layout_table_details(rng: random.Random, seed: int) -> tuple[list, list[list[list[str]]], dict]:
    """English invoice with metadata inside a 2-column document_details table."""
    styles = getSampleStyleSheet()
    vendor = f"Meridian Office Supply {seed} Sdn Bhd"
    customer = f"Horizon Trading {seed} Bhd"
    inv_no = f"MS-2026-{1000 + seed}"
    inv_date = f"{10 + seed} Jan 2026"
    due_date = f"{10 + seed} Feb 2026"
    po_no = f"PO-MS-{400 + seed}"
    currency = "MYR"

    details = [
        ["Invoice No.", inv_no],
        ["Invoice Date", inv_date],
        ["Due Date", due_date],
        ["PO Number", po_no],
        ["Currency", currency],
    ]
    rows = [["No", "Description", "Qty", "Unit Price", "Amount"]]
    items_truth = []
    subtotal = Decimal(0)
    for num, name in enumerate(_EN_ITEMS[:5], 1):
        qty = rng.randint(1, 15)
        price = Decimal(rng.randint(1500, 45000)) / 100
        net = _money(qty * price)
        subtotal += net
        rows.append([str(num), name, str(qty), _fmt(price), _fmt(net)])
        items_truth.append({"qty": str(qty), "unit_price": format(price, "f"),
                            "net_amount": format(net, "f")})
    tax = _money(subtotal * Decimal("0.08"))
    total = subtotal + tax
    rows += [
        ["", "Subtotal", "", "", _fmt(subtotal)],
        ["", "SST 8%", "", "", _fmt(tax)],
        ["", "Grand Total", "", "", _fmt(total)],
    ]
    flow = [
        Paragraph(vendor, styles["Heading2"]),
        Paragraph("TAX INVOICE", styles["Heading4"]),
        Paragraph(f"Bill To: {customer}", styles["Normal"]),
        Spacer(1, 8),
        _styled_table(details, [120, 180], grid=True, right_from=1,
                      extra=[("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                             ("FONTNAME", (1, 0), (1, 0), "Helvetica"),
                             ("ALIGN", (1, 0), (1, -1), "LEFT")]),
        Spacer(1, 12),
        _styled_table(rows, [28, 195, 42, 85, 85], grid=True),
    ]
    fields = {
        "document.vendor": vendor,
        "document.customer": customer,
        "document.invoice_number": inv_no,
        "document.invoice_date": inv_date,
        "document.due_date": due_date,
        "document.po_number": po_no,
        "document.currency": currency,
        "totals.invoice_total": format(total, "f"),
    }
    return flow, [details, rows], fields, items_truth


def _layout_freetext_header(rng: random.Random, seed: int) -> tuple[list, list[list[list[str]]], dict]:
    """English invoice with free-text header details, line discounts, and separate totals table."""
    styles = getSampleStyleSheet()
    vendor = f"Apex Industrial Systems {seed} Inc."
    customer = f"Pacific Retail Group {seed} LLC"
    inv_no = f"APX-2026-{2000 + seed}"
    inv_date = f"{12 + seed} Mar 2026"
    due_date = f"{12 + seed} Apr 2026"
    po_no = f"PO-APX-{700 + seed}"
    currency = "USD"

    rows = [["#", "Description", "Qty", "Unit Price", "Disc %", "Net Amount"]]
    items_truth = []
    net_sum = Decimal(0)
    for num, name in enumerate(_EN_ITEMS[:5], 1):
        qty = rng.randint(2, 12)
        price = Decimal(rng.randint(2000, 35000)) / 100
        disc = Decimal(rng.choice([0, 5, 10]))
        net = _money(qty * price * (Decimal(1) - disc / Decimal(100)))
        net_sum += net
        rows.append([
            str(num), name, str(qty), _fmt(price),
            f"{int(disc)}%" if disc else "-", _fmt(net),
        ])
        items_truth.append({"qty": str(qty), "unit_price": format(price, "f"),
                            "net_amount": format(net, "f")})
    tax = _money(net_sum * Decimal("0.08"))
    total = net_sum + tax
    totals = [
        ["Net Total", _fmt(net_sum)],
        ["Sales Tax 8%", _fmt(tax)],
        ["Grand Total", _fmt(total)],
    ]
    flow = [
        Paragraph(vendor, styles["Heading2"]),
        Paragraph("INVOICE", styles["Heading4"]),
        Paragraph(f"Bill To: {customer}", styles["Normal"]),
        Spacer(1, 6),
        Paragraph(f"Invoice Number: {inv_no}", styles["Normal"]),
        Paragraph(f"Invoice Date: {inv_date}", styles["Normal"]),
        Paragraph(f"Due Date: {due_date}", styles["Normal"]),
        Paragraph(f"PO Number: {po_no}", styles["Normal"]),
        Paragraph(f"Currency: {currency}", styles["Normal"]),
        Spacer(1, 12),
        _styled_table(rows, [24, 170, 38, 72, 48, 82], grid=True),
        Spacer(1, 10),
        _styled_table(totals, [200, 100], grid=True, right_from=1,
                      extra=[("FONTNAME", (0, 0), (-1, 0), "Helvetica"),
                             ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")]),
    ]
    fields = {
        "document.vendor": vendor,
        "document.customer": customer,
        "document.invoice_number": inv_no,
        "document.invoice_date": inv_date,
        "document.due_date": due_date,
        "document.po_number": po_no,
        "document.currency": currency,
        "totals.invoice_total": format(total, "f"),
    }
    return flow, [rows, totals], fields, items_truth


def _layout_malay_freetext(rng: random.Random, seed: int) -> tuple[list, list[list[list[str]]], dict]:
    """Malay invoice with Malay free-text header labels and Malay line-item table."""
    styles = getSampleStyleSheet()
    vendor = f"Syarikat Maju Jaya {seed} Sdn Bhd"
    customer = f"Perniagaan Harmoni {seed} Enterprise"
    inv_no = f"INV-MY-{3000 + seed}"
    inv_date = f"{15 + seed} Ogos 2026"
    due_date = f"{15 + seed} September 2026"
    po_no = f"PO-MY-{800 + seed}"
    currency = "MYR"

    rows = [["Bil", "Perihalan", "Kuantiti", "Harga Seunit (RM)", "Jumlah (RM)"]]
    items_truth = []
    subtotal = Decimal(0)
    for num, name in enumerate(_MALAY_ITEMS[:5], 1):
        qty = rng.randint(1, 15)
        price = Decimal(rng.randint(1200, 40000)) / 100
        net = _money(qty * price)
        subtotal += net
        rows.append([str(num), name, str(qty), _fmt(price), _fmt(net)])
        items_truth.append({"qty": str(qty), "unit_price": format(price, "f"),
                            "net_amount": format(net, "f")})
    tax = _money(subtotal * Decimal("0.08"))
    total = subtotal + tax
    rows += [
        ["", "Jumlah Kecil", "", "", _fmt(subtotal)],
        ["", "Cukai SST 8%", "", "", _fmt(tax)],
        ["", "Jumlah Besar", "", "", _fmt(total)],
    ]
    flow = [
        Paragraph(vendor, styles["Heading2"]),
        Paragraph("INVOIS CUKAI", styles["Heading4"]),
        Paragraph(f"Kepada: {customer}", styles["Normal"]),
        Spacer(1, 6),
        Paragraph(f"No. Invois: {inv_no}", styles["Normal"]),
        Paragraph(f"Tarikh Invois: {inv_date}", styles["Normal"]),
        Paragraph(f"Tarikh Matang: {due_date}", styles["Normal"]),
        Paragraph(f"No. Pesanan (PO): {po_no}", styles["Normal"]),
        Paragraph(f"Mata Wang: {currency}", styles["Normal"]),
        Spacer(1, 12),
        _styled_table(rows, [28, 185, 48, 92, 82], grid=True),
    ]
    fields = {
        "document.vendor": vendor,
        "document.customer": customer,
        "document.invoice_number": inv_no,
        "document.invoice_date": inv_date,
        "document.due_date": due_date,
        "document.po_number": po_no,
        "document.currency": currency,
        "totals.invoice_total": format(total, "f"),
    }
    return flow, [rows], fields, items_truth


def _layout_sectioned_tax(rng: random.Random, seed: int) -> tuple[list, list[list[list[str]]], dict]:
    """English invoice with free-text header, 2 titled sections, tax summary, and freight charge."""
    styles = getSampleStyleSheet()
    vendor = f"Vertex Tech Systems {seed} Pte Ltd"
    customer = f"Harbour Logistics {seed} Pte Ltd"
    inv_no = f"VTX-2026-{5000 + seed}"
    inv_date = f"{5 + seed} Jun 2026"
    due_date = f"{5 + seed} Jul 2026"
    po_no = f"PO-SG-{900 + seed}"
    currency = "SGD"

    rows = [["#", "Description", "Qty", "Unit Price", "Net Amt", "Tax", "Tax Amt"]]
    items_truth = []
    extra: list = []
    line_num = 1
    hw_sub = Decimal(0)
    svc_sub = Decimal(0)
    sr_tax = Decimal(0)

    extra.append(("SPAN", (0, len(rows)), (-1, len(rows))))
    extra.append(("FONTNAME", (0, len(rows)), (-1, len(rows)), "Helvetica-Bold"))
    extra.append(("ALIGN", (0, len(rows)), (-1, len(rows)), "LEFT"))
    rows.append(["HARDWARE", "", "", "", "", "", ""])
    for name in _HW_ITEMS[:2]:
        qty = rng.randint(1, 6)
        price = Decimal(rng.randint(10000, 45000)) / 100
        net = _money(qty * price)
        tax = _money(net * Decimal("0.09"))
        hw_sub += net
        sr_tax += tax
        rows.append([str(line_num), name, str(qty), _fmt(price), _fmt(net), "SR", _fmt(tax)])
        items_truth.append({"qty": str(qty), "unit_price": format(price, "f"),
                            "net_amount": format(net, "f")})
        line_num += 1
    extra.append(("FONTNAME", (0, len(rows)), (-1, len(rows)), "Helvetica-Bold"))
    rows.append(["", "Section Subtotal - Hardware", "", "", _fmt(hw_sub), "", ""])

    extra.append(("SPAN", (0, len(rows)), (-1, len(rows))))
    extra.append(("FONTNAME", (0, len(rows)), (-1, len(rows)), "Helvetica-Bold"))
    extra.append(("ALIGN", (0, len(rows)), (-1, len(rows)), "LEFT"))
    rows.append(["SERVICES", "", "", "", "", "", ""])
    for name in _SVC_ITEMS[:2]:
        qty = rng.randint(1, 5)
        price = Decimal(rng.randint(8000, 30000)) / 100
        net = _money(qty * price)
        svc_sub += net
        rows.append([str(line_num), name, str(qty), _fmt(price), _fmt(net), "ZR", "0.00"])
        items_truth.append({"qty": str(qty), "unit_price": format(price, "f"),
                            "net_amount": format(net, "f")})
        line_num += 1
    extra.append(("FONTNAME", (0, len(rows)), (-1, len(rows)), "Helvetica-Bold"))
    rows.append(["", "Section Subtotal - Services", "", "", _fmt(svc_sub), "", ""])

    net_total = hw_sub + svc_sub
    freight = Decimal("45.00")
    grand = net_total + freight + sr_tax

    tax_rows = [
        ["Code", "Taxable", "Rate", "Tax"],
        ["SR", _fmt(hw_sub), "9%", _fmt(sr_tax)],
        ["ZR", _fmt(svc_sub), "0%", "0.00"],
    ]
    totals_rows = [
        ["Net Total", _fmt(net_total)],
        ["Freight", _fmt(freight)],
        ["Total Tax", _fmt(sr_tax)],
        ["Grand Total", _fmt(grand)],
    ]
    flow = [
        Paragraph(vendor, styles["Heading2"]),
        Paragraph("TAX INVOICE", styles["Heading4"]),
        Paragraph(f"Customer: {customer}", styles["Normal"]),
        Spacer(1, 6),
        Paragraph(f"Invoice No: {inv_no}", styles["Normal"]),
        Paragraph(f"Invoice Date: {inv_date}", styles["Normal"]),
        Paragraph(f"Due Date: {due_date}", styles["Normal"]),
        Paragraph(f"PO Ref: {po_no}", styles["Normal"]),
        Paragraph(f"Currency: {currency}", styles["Normal"]),
        Spacer(1, 10),
        _styled_table(rows, [22, 148, 34, 64, 68, 36, 62], grid=True, extra=extra),
        Spacer(1, 8),
        _styled_table(tax_rows, [60, 90, 60, 80], grid=True, right_from=1),
        Spacer(1, 8),
        _styled_table(totals_rows, [190, 100], grid=True, right_from=1,
                      extra=[("FONTNAME", (0, 0), (-1, 0), "Helvetica"),
                             ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")]),
    ]
    fields = {
        "document.vendor": vendor,
        "document.customer": customer,
        "document.invoice_number": inv_no,
        "document.invoice_date": inv_date,
        "document.due_date": due_date,
        "document.po_number": po_no,
        "document.currency": currency,
        "totals.invoice_total": format(grand, "f"),
    }
    return flow, [rows, tax_rows, totals_rows], fields, items_truth


def _layout_compact_prose(rng: random.Random, seed: int) -> tuple[list, list[list[list[str]]], dict]:
    """Borderless table + compact free-text header + quantity with unit + optional PO."""
    styles = getSampleStyleSheet()
    vendor = f"Nordic Office Solutions {seed} GmbH"
    customer = f"EuroTech Services {seed} BV"
    inv_no = f"EUR-2026-{6000 + seed}"
    inv_date = f"{20 + seed}/01/2026"
    due_date = f"{20 + seed}/02/2026"
    po_no = f"PO-EU-{500 + seed}" if seed % 2 == 1 else None
    currency = "EUR"

    rows = [["No", "Item Description", "Qty", "Unit Price", "Amount"]]
    items_truth = []
    subtotal = Decimal(0)
    for num, name in enumerate(_EN_ITEMS[1:6], 1):
        qty = rng.randint(1, 10)
        unit = _UNITS[(num + seed) % len(_UNITS)]
        price = Decimal(rng.randint(2500, 32000)) / 100
        net = _money(qty * price)
        subtotal += net
        rows.append([str(num), name, f"{qty} {unit}", _fmt(price), _fmt(net)])
        items_truth.append({"qty": str(qty), "unit_price": format(price, "f"),
                            "net_amount": format(net, "f")})
    tax = _money(subtotal * Decimal("0.10"))
    total = subtotal + tax
    rows += [
        ["", "Net Total", "", "", _fmt(subtotal)],
        ["", "VAT 10%", "", "", _fmt(tax)],
        ["", "Grand Total", "", "", _fmt(total)],
    ]
    flow = [
        Paragraph(vendor, styles["Heading2"]),
        Paragraph(f"Billed To: {customer}", styles["Normal"]),
        Spacer(1, 6),
        Paragraph(f"Inv #: {inv_no} | Invoice Date: {inv_date} | Due Date: {due_date}", styles["Normal"]),
        Paragraph(f"Currency: {currency}" + (f" | PO Number: {po_no}" if po_no else ""), styles["Normal"]),
        Spacer(1, 12),
        _styled_table(rows, [28, 185, 58, 82, 82], grid=False),
    ]
    fields = {
        "document.vendor": vendor,
        "document.customer": customer,
        "document.invoice_number": inv_no,
        "document.invoice_date": inv_date,
        "document.due_date": due_date,
        "document.po_number": po_no,
        "document.currency": currency,
        "totals.invoice_total": format(total, "f"),
    }
    return flow, [rows], fields, items_truth


_MULTI_LAYOUTS = (
    ("table-details", _layout_table_details),
    ("freetext-header", _layout_freetext_header),
    ("malay-freetext", _layout_malay_freetext),
    ("sectioned-tax", _layout_sectioned_tax),
    ("compact-prose", _layout_compact_prose),
)


def _generate_multi_layout(out_dir: Path, seeds: tuple[int, ...]) -> list[dict]:
    cases = []
    for seed in seeds:
        for layout_name, builder in _MULTI_LAYOUTS:
            rng = random.Random(f"{layout_name}-{seed}")
            flow, tables, fields, line_items = builder(rng, seed)
            digital = out_dir / f"{layout_name}-{seed}-digital.pdf"
            scan = out_dir / f"{layout_name}-{seed}-scan.pdf"
            _build_pdf(digital, flow)
            _write_scan(digital, scan, rng)
            for variant, path in (("digital", digital), ("scan", scan)):
                cases.append({
                    "id": path.stem,
                    "file": path.name,
                    "doc_type": "invoice",
                    "variant": variant,
                    "layout": layout_name,
                    "tables": tables,
                    "fields": fields,
                    "line_items": line_items,
                })
    return cases


def generate(out_dir: Path, seeds: tuple[int, ...] = (1, 2, 3), suite: str = "default") -> Path:
    """Write digital and scan-like PDFs plus truth.json; return the path of truth.json."""
    if suite not in SUITES:
        raise ValueError(f"Unknown dataset suite {suite!r}; expected one of {SUITES}")
    out_dir.mkdir(parents=True, exist_ok=True)
    if suite == "multi-layout":
        cases = _generate_multi_layout(out_dir, seeds)
    else:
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
        json.dumps({"generated": True, "suite": suite, "cases": cases}, indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    return truth
