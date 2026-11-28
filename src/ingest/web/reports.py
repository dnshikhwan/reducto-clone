"""List and read accuracy evaluation reports from a folder."""
import json
from datetime import datetime, timezone
from pathlib import Path


def _is_evaluation_report(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    summary = data.get("summary")
    cases = data.get("cases")
    if not isinstance(summary, dict) or not isinstance(cases, list):
        return False
    return "statuses" in summary and "cell_accuracy" in summary


def list_reports(folder: Path) -> list[dict]:
    """Return [{name, modified}] for valid evaluation JSON files in `folder`."""
    if not folder.is_dir():
        return []
    reports: list[tuple[float, dict]] = []
    for path in sorted(folder.glob("*.json")):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not _is_evaluation_report(data):
            continue
        mtime = path.stat().st_mtime
        iso = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
        reports.append((mtime, {"name": path.name, "modified": iso}))
    reports.sort(key=lambda item: (-item[0], item[1]["name"]))
    return [item[1] for item in reports]


def read_report(folder: Path, name: str) -> dict:
    """Read a report whose name appears in `list_reports(folder)`, or raise `KeyError`."""
    allowed = {entry["name"] for entry in list_reports(folder)}
    if name not in allowed:
        raise KeyError(name)
    path = folder / name
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("dataset", "unknown")
    data.setdefault("generated", False)
    return data
