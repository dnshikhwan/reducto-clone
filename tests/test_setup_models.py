import hashlib
import io
import zipfile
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


def zipped(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buffer.getvalue()


def zip_asset(data, name="llama"):
    return asset(data, dest=f"downloads/{name}.zip", unzip_to="llama.cpp")


def test_zip_is_unpacked_and_removed(tmp_path):
    data = zipped({"llama-server.exe": "exe"})
    sm.install([zip_asset(data)], tmp_path, open_url=serves(data))
    assert (tmp_path / "llama.cpp" / "llama-server.exe").read_text() == "exe"
    assert not (tmp_path / "downloads" / "llama.zip").exists()
    sm.install([zip_asset(data)], tmp_path, open_url=no_network)


def test_removed_unpacked_file_is_reinstalled(tmp_path):
    data = zipped({"llama-server.exe": "exe", "ggml.dll": "dll"})
    sm.install([zip_asset(data)], tmp_path, open_url=serves(data))
    (tmp_path / "llama.cpp" / "ggml.dll").unlink()
    assert not sm.is_installed(zip_asset(data), tmp_path)
    sm.install([zip_asset(data)], tmp_path, open_url=serves(data))
    assert (tmp_path / "llama.cpp" / "ggml.dll").exists()


def test_bad_zip_is_not_unpacked(tmp_path):
    data = zipped({"llama-server.exe": "exe"})
    with pytest.raises(sm.SetupError):
        sm.install([zip_asset(data)], tmp_path, open_url=serves(data + b"junk"))
    assert not (tmp_path / "llama.cpp").exists()


@pytest.mark.parametrize("platform,gpu,free,message", [
    ("linux", True, 10**12, "Windows only"),
    ("win32", False, 10**12, "No NVIDIA GPU"),
    ("win32", True, 10, "Not enough disk space"),
])
def test_preflight_errors(tmp_path, platform, gpu, free, message):
    with pytest.raises(sm.SetupError, match=message):
        sm.preflight([asset()], tmp_path, platform=platform, gpu_ok=lambda: gpu, free_bytes=lambda p: free)


def test_installed_files_need_no_space(tmp_path):
    (tmp_path / "models" / "x").mkdir(parents=True)
    (tmp_path / "models" / "x" / "model.gguf").write_bytes(DATA)
    sm.preflight([asset()], tmp_path, platform="win32", gpu_ok=lambda: True, free_bytes=lambda p: 0)


def test_missing_from_folder_is_an_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("INGEST_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(sm, "install", lambda *a, **k: pytest.fail("install ran"))
    assert sm.main(["--from", str(tmp_path / "nope"), "--skip-check"]) == 1
    assert "nope" in capsys.readouterr().out


@pytest.mark.parametrize("extra,passed,code,checked", [
    ([], True, 0, ["qwen", "paddle"]),
    (["--with-glm"], False, 1, ["qwen", "paddle", "glm"]),
    (["--skip-check"], False, 0, None),
])
def test_main_runs_the_check(tmp_path, monkeypatch, extra, passed, code, checked):
    import check_models

    calls = []
    monkeypatch.setenv("INGEST_HOME", str(tmp_path))
    monkeypatch.setattr(sm, "preflight", lambda *a, **k: None)
    monkeypatch.setattr(sm, "install", lambda *a, **k: None)
    monkeypatch.setattr(check_models, "check_all", lambda home, models: calls.append(models) or passed)
    assert sm.main(extra) == code
    assert calls == ([] if checked is None else [checked])


def test_no_localappdata_is_a_message_not_a_crash(monkeypatch, capsys):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("INGEST_HOME", raising=False)
    assert sm.main(["--skip-check"]) == 1
    assert "Windows only" in capsys.readouterr().out
