import json

import pytest


@pytest.fixture
def tiny_dataset(tmp_path):
    (tmp_path / "one.pdf").write_bytes(b"placeholder")
    case = {"id": "one", "file": "one.pdf", "doc_type": "statement", "variant": "digital",
            "tables": [[["", "2025"], ["a", "11"], ["b", "19"], ["Total", "30"]]]}
    (tmp_path / "truth.json").write_text(json.dumps({"cases": [case]}), encoding="utf-8")
    return tmp_path
