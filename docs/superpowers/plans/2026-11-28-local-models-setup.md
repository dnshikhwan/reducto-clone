# Local Models Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One repeatable command that installs llama.cpp and the local models on this machine and proves each model works.

**Architecture:** `scripts/setup_models.py` holds the pinned manifest and installs files, verified by SHA-256, into a folder outside the repo. `scripts/check_models.py` starts each installed model with `llama-server` and asks it one question. Neither touches the `ingest` package.

**Tech Stack:** Python 3.12, `uv`, standard library (`urllib`, `hashlib`, `zipfile`, `argparse`, `subprocess`), Pillow (already a dependency, only for the check's table image), pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-local-models-setup-design.md`

## Global Constraints

- Command: `uv run python scripts/setup_models.py`, with options `--from <folder>`, `--with-glm`, `--skip-check`.
- Location: `%LOCALAPPDATA%\ingest\`; `INGEST_HOME` overrides it.
- Folders: `llama.cpp-b12823\`, `models\qwen3.5-4b\`, `models\paddleocr-vl-1.6\`, `models\glm-ocr\`.
- Windows with an NVIDIA GPU only.
- Downloading uses the standard library only. No new dependencies.
- Chat model: context 8192, reasoning off, all layers on the GPU.
- Only one model is loaded at a time. Servers listen on `127.0.0.1`.
- Weights and binaries never go into git.
- Do not change anything under `src/ingest/` (issue #7 is open).
- Tests use small local files and no network.
- Commit messages are conventional commits. No push or pull request unless the owner asks.

## Review Focus

1. A download is cut off part way. Expected: no file appears under the final name, and a rerun downloads it again. (Task 1)
2. `--from` points at a folder that does not exist. Expected: stop with an error, not a silent multi-gigabyte download. (Task 2)
3. A model fails to load, for example too little free GPU memory. Expected: a fail line with the end of the server log, no hang, and the other models are still checked. (Task 3)
4. Another `llama-server` is already running. Expected: the check never talks to it. (Task 3)
5. An unpacked llama.cpp file was later removed, for example by antivirus. Expected: a rerun reinstalls it instead of reporting "installed". (Task 2)

## File Structure

| File | Responsibility |
|---|---|
| `scripts/setup_models.py` | Manifest, home folder, fetch and verify, unpack, preflight, command line |
| `scripts/check_models.py` | Start a model, ask one question, judge the answer, measure GPU memory |
| `tests/test_setup_models.py` | Installer tests |
| `tests/test_check_models.py` | Check tests |
| `docs/local-models.md` | How to install, where files go, how to start each model, licences |
| `pyproject.toml` | Add `pythonpath = ["scripts"]` under `[tool.pytest.ini_options]` |

---

### Task 1: Manifest and verified fetch

**Files:**
- Create: `scripts/setup_models.py`, `tests/test_setup_models.py`
- Modify: `pyproject.toml` (`[tool.pytest.ini_options]`)

**Interfaces:**
- Produces:
  - `class SetupError(Exception)`
  - `@dataclass(frozen=True) class Asset: part: str; url: str; sha256: str; size: int; dest: str; unzip_to: str | None = None`. `dest` is relative to the home folder. `part` is one of `llama`, `cuda`, `qwen`, `paddle`, `glm`.
  - `ASSETS: tuple[Asset, ...]`
  - `select_assets(with_glm: bool) -> list[Asset]`
  - `default_home(env: Mapping[str, str]) -> Path`
  - `matches(path: Path, asset: Asset) -> bool` (False if missing; compare size before hashing)
  - `find_in(folder: Path, asset: Asset) -> Path | None` (searches recursively, whatever the file is called)
  - `fetch(asset: Asset, target: Path, source: Path | None = None, open_url=urllib.request.urlopen) -> str`, returning `"skipped"`, `"copied"` or `"downloaded"`

Manifest values. `GH` is `https://github.com/ggml-org/llama.cpp/releases/download/b12823`, `HF` is `https://huggingface.co`.

| part | url | size | sha256 | dest | unzip_to |
|---|---|---|---|---|---|
| llama | `GH/llama-b12823-bin-win-cuda-12.4-x64.zip` | 370264480 | `5e850de49760bf246dd6a080a3a8a6cbc5d230ba0fda315a97a0570312b6f1d8` | `downloads/llama.zip` | `llama.cpp-b12823` |
| cuda | `GH/cudart-llama-bin-win-cuda-12.4-x64.zip` | 391443627 | `8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6` | `downloads/cudart.zip` | `llama.cpp-b12823` |
| qwen | `HF/ggml-org/Qwen3.5-4B-GGUF/resolve/8d43d974efc48399cb58957ad49c8b26bf5a109c/Qwen3.5-4B-Q4_K_M.gguf` | 3032091584 | `217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14` | `models/qwen3.5-4b/model.gguf` | |
| paddle | `HF/PaddlePaddle/PaddleOCR-VL-1.6-GGUF/resolve/511b09642bb324401f15f97cc23bc67e8f0a291d/PaddleOCR-VL-1.6-GGUF.gguf` | 935769056 | `f3ae46ec885050acf4b3d31944431e1fd90d50664fb09126af4a3c050ba14ee8` | `models/paddleocr-vl-1.6/model.gguf` | |
| paddle | `HF/PaddlePaddle/PaddleOCR-VL-1.6-GGUF/resolve/511b09642bb324401f15f97cc23bc67e8f0a291d/PaddleOCR-VL-1.6-GGUF-mmproj.gguf` | 881770560 | `204d757d7610d9b3faab10d506d69e5b244e32bf765e2bab2d0167e65e0a058a` | `models/paddleocr-vl-1.6/mmproj.gguf` | |
| glm | `HF/ggml-org/GLM-OCR-GGUF/resolve/65a42de1148dbed2297e922b5dbc7d9b70c36578/GLM-OCR-Q8_0.gguf` | 950433408 | `45bc244a6446aff850521dc41f18bc8d7105ad5f0c2c8c28af04e7cc4f4d50b1` | `models/glm-ocr/model.gguf` | |
| glm | `HF/ggml-org/GLM-OCR-GGUF/resolve/65a42de1148dbed2297e922b5dbc7d9b70c36578/mmproj-GLM-OCR-Q8_0.gguf` | 484403648 | `9c4b58e33e316ed142eb5dcb41abec3844d3e6e5dc361ffb782c3fa9d175141f` | `models/glm-ocr/mmproj.gguf` | |

- [ ] **Step 1: Write the failing tests**

Add `pythonpath = ["scripts"]` to `pyproject.toml`, then:

```python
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
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run pytest tests/test_setup_models.py -v`
Expected: collection error, `No module named 'setup_models'`

- [ ] **Step 3: Implement the interfaces above in `scripts/setup_models.py`**

Copy and download both write to `<target name>.part`, verify with `matches`, then `os.replace`. On any failure delete the `.part` file. Stream in chunks; never read a whole model into memory.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run pytest tests/test_setup_models.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml scripts/setup_models.py tests/test_setup_models.py
git commit -m "feat: fetch pinned model files and verify them"
```

---

### Task 2: Install, preflight and command line

**Files:**
- Modify: `scripts/setup_models.py`, `tests/test_setup_models.py`

**Interfaces:**
- Consumes: everything Task 1 produces.
- Produces:
  - `is_installed(asset: Asset, home: Path) -> bool`
  - `install(assets: list[Asset], home: Path, source: Path | None = None, open_url=urllib.request.urlopen) -> None`
  - `preflight(assets: list[Asset], home: Path, platform: str = sys.platform, gpu_ok: Callable[[], bool] = has_nvidia_gpu, free_bytes: Callable[[Path], int] = free_space) -> None`
  - `main(argv: list[str] | None = None) -> int`

For an asset with `unzip_to`: after the zip is fetched and verified, unpack it into `home / unzip_to`, write the member names to `home / unzip_to / f".installed-{sha256}"`, and delete the zip. `is_installed` is true when that marker exists and every file it lists exists. Without `unzip_to`, `is_installed` is `matches(home / dest, asset)`.

`preflight` raises `SetupError` in this order: platform is not `win32` ("Windows only"); `gpu_ok()` false ("No NVIDIA GPU found", from `nvidia-smi -L`); free space too small ("Not enough disk space", stating GB needed and free). Needed space counts only assets not yet installed: `size`, or `3 * size` for a zip. `free_space` uses the nearest existing parent of `home`.

`main` prints one line per asset (`skipped`, `copied`, `downloaded` or `already installed`) and the home folder. It returns 1 and prints the message on `SetupError`, without a traceback. A `--from` folder that does not exist is a `SetupError`.

- [ ] **Step 1: Write the failing tests**

Append (add `import zipfile` at the top):

```python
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
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run pytest tests/test_setup_models.py -v`
Expected: new tests FAIL with `module 'setup_models' has no attribute 'install'`

- [ ] **Step 3: Implement `is_installed`, `install`, `preflight` and `main`**

`argparse` with `dest="source"` for `--from`. `--skip-check` is accepted now and used in Task 3. Check the `--from` folder before `preflight`.

- [ ] **Step 4: Run the tests and see them pass**

Run: `uv run pytest tests/test_setup_models.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/setup_models.py tests/test_setup_models.py
git commit -m "feat: add local models setup command"
```

---

### Task 3: Check that each model works

**Files:**
- Create: `scripts/check_models.py`, `tests/test_check_models.py`
- Modify: `scripts/setup_models.py` (`main`)

**Interfaces:**
- Consumes: the home folder layout from Task 1.
- Produces:
  - `MODELS: dict[str, str]`: `{"qwen": "models/qwen3.5-4b", "paddle": "models/paddleocr-vl-1.6", "glm": "models/glm-ocr"}`
  - `server_command(home: Path, model: str, port: int) -> list[str]`
  - `free_port() -> int`
  - `answer_ok(model: str, text: str) -> bool`
  - `@dataclass class CheckResult: model: str; passed: bool; peak_mib: int | None; detail: str`
  - `run_check(home: Path, model: str, popen=subprocess.Popen, timeout: float = 300) -> CheckResult`
  - `check_all(home: Path, models: list[str], run=run_check) -> bool`

`server_command`: `<home>/llama.cpp-b12823/llama-server.exe -m <folder>/model.gguf --host 127.0.0.1 --port N -ngl 99 -np 1 -c 8192`, plus `--reasoning off` for `qwen`, or `--mmproj <folder>/mmproj.gguf --temp 0` for the vision models.

Questions, sent to `/v1/chat/completions` with temperature 0:
- `qwen`: "Answer only from this text. Invoice INV-0042 from Syarikat Contoh totals RM 1,744.00. What is the total?" Passes if the reply, with commas removed, contains `1744`.
- vision: a PNG drawn with Pillow (`ImageFont.load_default(size=20)`, bordered cells, headings aligned with their numbers) of rows `Item/2025/2024`, `Cash/12,345/11,002`, `Inventories/6,780/5,431`, sent with the prompt `Table Recognition:`. Passes if the reply, with commas removed, contains all of `12345`, `11002`, `6780`, `5431`.

`run_check` writes the server log to `home/logs/<model>.log`, waits for `/health`, and gives up at once if the process has exited or after `timeout`. A failure's `detail` ends with the last 15 log lines. It always stops the server before returning and never raises for a model that fails. Peak memory is the highest `nvidia-smi --query-gpu=memory.used` seen while the server ran (None if that command fails). `check_all` runs the models one after another, prints one line each (name, pass or fail, peak MiB), and returns True only if all passed.

`main` in `setup_models.py`: unless `--skip-check`, call `check_all(home, [m for m in ("qwen", "paddle", "glm") if m != "glm" or args.with_glm])` and return 1 if it is False.

- [ ] **Step 1: Write the failing tests**

```python
import check_models as cm


def test_chat_command(tmp_path):
    home = tmp_path / "my models"
    cmd = cm.server_command(home, "qwen", 1234)
    assert cmd[0] == str(home / "llama.cpp-b12823" / "llama-server.exe")
    joined = " ".join(cmd)
    for flag in ("--host 127.0.0.1", "--port 1234", "-ngl 99", "-c 8192", "--reasoning off"):
        assert flag in joined
    assert "--mmproj" not in cmd


def test_vision_command(tmp_path):
    cmd = cm.server_command(tmp_path, "paddle", 1234)
    assert str(tmp_path / "models" / "paddleocr-vl-1.6" / "mmproj.gguf") in cmd
    assert "--reasoning" not in cmd


def test_free_port_is_not_one_in_use():
    import socket
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        assert cm.free_port() != busy.getsockname()[1]


def test_answers():
    assert cm.answer_ok("qwen", "The total is RM 1,744.00.")
    assert not cm.answer_ok("qwen", "I do not know.")
    assert cm.answer_ok("paddle", "<fcel>12,345<fcel>11,002<nl><fcel>6,780<fcel>5,431<nl>")
    assert not cm.answer_ok("glm", "<td>12,345</td><td>11,002</td><td>6,780</td>")


def test_server_that_exits_is_a_failure_with_its_log(tmp_path):
    class Dead:
        def __init__(self, cmd, stdout, stderr):
            stdout.write("cudaMalloc failed: out of memory\n")
            stdout.flush()

        def poll(self):
            return 1

        def kill(self):
            pass

        def wait(self, timeout=None):
            return 1

    result = cm.run_check(tmp_path, "qwen", popen=Dead, timeout=5)
    assert not result.passed
    assert "out of memory" in result.detail


def test_every_model_is_checked_after_a_failure(tmp_path):
    seen = []

    def run(home, model):
        seen.append(model)
        return cm.CheckResult(model, model != "qwen", 100, "")

    assert cm.check_all(tmp_path, ["qwen", "paddle"], run=run) is False
    assert seen == ["qwen", "paddle"]
```

- [ ] **Step 2: Run the tests and see them fail**

Run: `uv run pytest tests/test_check_models.py -v`
Expected: collection error, `No module named 'check_models'`

- [ ] **Step 3: Implement `scripts/check_models.py` and the call in `main`**

Import Pillow inside the function that draws the image. A server that cannot be started at all (missing exe) is also a failed `CheckResult`.

- [ ] **Step 4: Run all tests**

Run: `uv run pytest -m "not slow" -q`
Expected: all pass, none of the 64 existing tests broken

- [ ] **Step 5: Commit**

```bash
git add scripts/check_models.py scripts/setup_models.py tests/test_check_models.py
git commit -m "feat: check each local model after setup"
```

---

### Task 4: Documentation and a real run

**Files:**
- Create: `docs/local-models.md`

**Interfaces:**
- Consumes: the command line from Task 2 and `server_command` from Task 3.

- [ ] **Step 1: Run the setup for real, reusing the spike files**

```powershell
uv run python scripts/setup_models.py --from "$env:TEMP\ingest-spike" --with-glm
```

Expected: every asset `copied`, then `qwen`, `paddle` and `glm` each pass with a peak memory figure; exit code 0. Qwen's peak should be near 5.1 GB.

- [ ] **Step 2: Run it again**

```powershell
uv run python scripts/setup_models.py --with-glm --skip-check
```

Expected: every asset `already installed`; exit code 0; nothing downloaded.

- [ ] **Step 3: Exercise a real download**

Fetch the two zip assets with no source into a new temporary home, then remove that folder:

```powershell
$env:PYTHONPATH = "scripts"
uv run python -c "import sys, setup_models as s; s.install([a for a in s.ASSETS if a.unzip_to], __import__('pathlib').Path(sys.argv[1]))" "$env:TEMP\ingest-download-test"
```

Expected: `llama-server.exe` and the CUDA DLLs under `llama.cpp-b12823`, no zip left. This proves the GitHub URLs and redirects work. Downloading the model files again is not worth 6 GB; check each Hugging Face URL answers a HEAD request with status 200 instead.

- [ ] **Step 4: Write `docs/local-models.md`**

Cover: the setup command and its three options; the home folder and `INGEST_HOME`; one `llama-server` command per model, matching `server_command`; that the vision and chat models cannot be loaded together; the server has no API key, so keep it on `127.0.0.1`; the licence table from the spec, including that the CUDA DLLs are not open source; the measured memory figures from Step 1.

- [ ] **Step 5: Confirm nothing large is tracked, then commit**

```bash
git status --short
git ls-files | grep -E "\.(gguf|zip|dll|exe)$" || echo "no binaries tracked"
git add docs/local-models.md
git commit -m "docs: explain local models setup"
```

Expected: `no binaries tracked`.
