"""Run Docling and convert its result into our own types."""
import time
from pathlib import Path

from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

from ingest.models import ParsedDocument, Table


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


def _table(item) -> Table:
    rows = [[cell.text for cell in row] for row in item.data.grid]
    if not item.prov:
        return Table(rows)
    box = item.prov[0].bbox
    return Table(rows, item.prov[0].page_no, (box.l, box.t, box.r, box.b))


def parse_file(path: Path, converter: DocumentConverter | None = None) -> ParsedDocument:
    started = time.perf_counter()
    try:
        result = (converter or build_converter()).convert(path)
    except Exception as error:  # Docling raises many types for bad input
        raise ParseError(f"{path.name}: could not be parsed ({error})") from error
    document = result.document
    return ParsedDocument(
        source=path.name,
        markdown=document.export_to_markdown(),
        tables=[_table(item) for item in document.tables],
        page_count=len(document.pages),
        page_grades={n: page.mean_grade.value for n, page in result.confidence.pages.items()},
        seconds=time.perf_counter() - started,
    )
