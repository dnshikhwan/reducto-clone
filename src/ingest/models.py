"""Our own document types, so nothing downstream depends on Docling."""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Table:
    rows: list[list[str]]
    page: int = 1
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class ParsedDocument:
    source: str
    markdown: str
    tables: list[Table]
    page_count: int
    page_grades: dict[int, str]
    seconds: float

    def to_dict(self) -> dict:
        return asdict(self)
