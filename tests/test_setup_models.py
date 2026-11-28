import hashlib
import io
from pathlib import Path

import pytest

import setup_models as sm

DATA = b"model bytes" * 100


def asset(data=DATA, dest="models/x/model.gguf", unzip_to=None):
    return sm.Asset("x", "https://example.invalid/f", hashlib.sha256(data).hexdigest(), len(data), dest, unzip_to)


def serves(data):
    return lambda url: io.BytesIO(data)


def no_network(url):
    raise AssertionError("network used")


def test_default_home_and_override():
    assert sm.default_home({"LOCALAPPDATA": r"C:\L"}) == Path(r"C:\L") / "ingest"
    assert sm.default_home({"LOCALAPPDATA": r"C:\L", "INGEST_HOME": r"D:\my models"}) == Path(r"D:\my models")
    assert sm.default_home({"LOCALAPPDATA": r"C:\L", "INGEST_HOME": ""}) == Path(r"C:\L") / "ingest"


def test_glm_only_when_asked():
    assert {a.part for a in sm.select_assets(False)} == {"llama", "cuda", "qwen", "paddle"}
    assert {a.part for a in sm.select_assets(True)} == {"llama", "cuda", "qwen", "paddle", "glm"}


def test_manifest_is_pinned():
    for a in sm.ASSETS:
        assert len(a.sha256) == 64 and a.size > 0
        assert a.url.startswith("https://") and "/main/" not in a.url


def test_download_then_skip(tmp_path):
    target = tmp_path / "a" / "model.gguf"
    assert sm.fetch(asset(), target, open_url=serves(DATA)) == "downloaded"
    assert target.read_bytes() == DATA
    assert sm.fetch(asset(), target, open_url=no_network) == "skipped"


def test_wrong_file_is_replaced(tmp_path):
    target = tmp_path / "model.gguf"
    target.write_bytes(b"x" * len(DATA))
    assert sm.fetch(asset(), target, open_url=serves(DATA)) == "downloaded"
    assert target.read_bytes() == DATA


def test_copies_matching_file_under_any_name(tmp_path):
    source = tmp_path / "spike" / "deep"
    source.mkdir(parents=True)
    (source / "same-size.bin").write_bytes(b"y" * len(DATA))
    (source / "other.bin").write_bytes(DATA)
    target = tmp_path / "home" / "model.gguf"
    assert sm.fetch(asset(), target, source=tmp_path / "spike", open_url=no_network) == "copied"
    assert target.read_bytes() == DATA
    assert (source / "other.bin").exists()


def test_downloads_when_source_has_no_match(tmp_path):
    (tmp_path / "spike").mkdir()
    target = tmp_path / "model.gguf"
    assert sm.fetch(asset(), target, source=tmp_path / "spike", open_url=serves(DATA)) == "downloaded"


@pytest.mark.parametrize("served", [DATA[:50], b"z" * len(DATA)])
def test_bad_download_leaves_nothing(tmp_path, served):
    target = tmp_path / "model.gguf"
    with pytest.raises(sm.SetupError, match="does not match"):
        sm.fetch(asset(), target, open_url=serves(served))
    assert list(tmp_path.iterdir()) == []


def test_network_error_leaves_nothing(tmp_path):
    class Broken(io.BytesIO):
        def read(self, *args):
            raise OSError("connection reset")

    with pytest.raises(sm.SetupError, match="connection reset"):
        sm.fetch(asset(), tmp_path / "model.gguf", open_url=lambda url: Broken())
    assert list(tmp_path.iterdir()) == []
