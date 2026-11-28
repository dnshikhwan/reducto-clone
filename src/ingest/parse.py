"""Run Docling and convert its result into our own types."""
import tempfile
import time
from pathlib import Path

from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption
from PIL import Image, ImageOps

from ingest.models import Box, ParsedDocument, Table, TextBlock


class ParseError(Exception):
    """A document could not be converted."""


def build_converter() -> DocumentConverter:
    options = PdfPipelineOptions()
    options.do_ocr = True
    options.do_table_structure = True
    options.accelerator_options = AcceleratorOptions(device=AcceleratorDevice.CPU)
    return DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=options),
        InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
    })


def _box(box) -> Box | None:
    return None if box is None else Box(box.l, box.t, box.r, box.b, box.coord_origin.value)


def _cell_box(cell) -> Box | None:
    return _box(cell.bbox)


def _text_block(item) -> TextBlock:
    if not getattr(item, "prov", None):
        return TextBlock(item.text)
    prov = item.prov[0]
    return TextBlock(item.text, prov.page_no, _box(prov.bbox))


def _table(item) -> Table:
    grid = item.data.grid
    rows = [[cell.text for cell in row] for row in grid]
    boxes = [[_cell_box(cell) for cell in row] for row in grid]
    if not item.prov:
        return Table(rows, cell_boxes=boxes)
    box = item.prov[0].bbox
    return Table(rows, item.prov[0].page_no, (box.l, box.t, box.r, box.b), boxes)


def _upright_image_copy(path: Path) -> Path | None:
    """If `path` is an image with an EXIF orientation tag, write an upright temporary copy."""
    try:
        header = path.read_bytes()[:8]
    except OSError:
        return None
    if header.startswith(b"%PDF-"):
        return None
    try:
        with Image.open(path) as img:
            orientation = img.getexif().get(0x0112, 1)
            if orientation in (None, 1):
                return None
            upright = ImageOps.exif_transpose(img)
            tmp = tempfile.NamedTemporaryFile(suffix=path.suffix or ".png", delete=False)
            tmp_path = Path(tmp.name)
            tmp.close()
            upright.save(tmp_path)
            return tmp_path
    except Exception:
        return None


def parse_file(path: Path, converter: DocumentConverter | None = None) -> ParsedDocument:
    started = time.perf_counter()
    upright_tmp = _upright_image_copy(path)
    target = upright_tmp or path
    try:
        result = (converter or build_converter()).convert(target)
    except Exception as error:  # Docling raises many types for bad input
        raise ParseError(f"{path.name}: could not be parsed ({error})") from error
    finally:
        if upright_tmp is not None:
            upright_tmp.unlink(missing_ok=True)
    document = result.document
    page_sizes = {
        n: (float(page.size.width), float(page.size.height))
        for n, page in getattr(document, "pages", {}).items()
        if getattr(page, "size", None) is not None
    }
    texts = [_text_block(item) for item in getattr(document, "texts", [])]
    return ParsedDocument(
        source=path.name,
        markdown=document.export_to_markdown(),
        tables=[_table(item) for item in document.tables],
        page_count=len(document.pages),
        page_grades={n: page.mean_grade.value for n, page in result.confidence.pages.items()},
        seconds=time.perf_counter() - started,
        page_sizes=page_sizes,
        texts=texts,
    )
