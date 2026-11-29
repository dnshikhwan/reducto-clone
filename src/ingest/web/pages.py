"""Render PDF or image pages to upright PNG files."""
from pathlib import Path

import pypdfium2
from docling.utils.locks import pypdfium2_lock
from PIL import Image, ImageOps


def render_pages(source: Path, out_dir: Path, scale: float = 2.0) -> int:
    """Write `1.png`, `2.png`, ... into `out_dir` and return the page count."""
    out_dir.mkdir(parents=True, exist_ok=True)
    header = source.read_bytes()[:8]
    if header.startswith(b"%PDF-"):
        with pypdfium2_lock:  # PDFium is not thread-safe, and requests read PDFs too
            document = pypdfium2.PdfDocument(source)
            try:
                count = len(document)
                for index, page in enumerate(document, start=1):
                    image = page.render(scale=scale).to_pil()
                    image.save(out_dir / f"{index}.png", "PNG")
                return count
            finally:
                document.close()

    with Image.open(source) as img:
        upright = ImageOps.exif_transpose(img)
        upright.save(out_dir / "1.png", "PNG")
    return 1
