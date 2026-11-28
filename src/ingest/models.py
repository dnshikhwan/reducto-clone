"""Our own document types, so nothing downstream depends on Docling."""
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Box:
    """A box on a page. `origin` says which corner of the page the numbers count from."""
    left: float
    top: float
    right: float
    bottom: float
    origin: str


@dataclass(frozen=True)
class TextBlock:
    """A block of ordinary page text with its position."""
    text: str
    page: int = 1
    bbox: Box | None = None


@dataclass(frozen=True)
class Table:
    rows: list[list[str]]
    page: int = 1
    bbox: tuple[float, float, float, float] | None = None
    cell_boxes: list[list[Box | None]] | None = None  # same shape as rows


@dataclass(frozen=True)
class Source:
    """Where a value was copied from. `table`, `row` and `column` count from 0."""
    page: int
    table: int
    row: int
    column: int
    bbox: Box | None = None  # None when no box is known for the cell


def source_of(tables: list[Table], table: int, row: int, column: int) -> Source:
    boxes = tables[table].cell_boxes
    box = None
    if boxes and row < len(boxes) and column < len(boxes[row]):
        box = boxes[row][column]
    return Source(tables[table].page, table, row, column, box)


@dataclass
class ParsedDocument:
    source: str
    markdown: str
    tables: list[Table]
    page_count: int
    page_grades: dict[int, str]
    seconds: float
    page_sizes: dict[int, tuple[float, float]] = field(default_factory=dict)
    texts: list[TextBlock] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)
