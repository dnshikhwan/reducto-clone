"""Install llama.cpp and the local models into a folder outside the repository."""
import argparse
import hashlib
import http.client
import os
import shutil
import socket
import subprocess
import sys
import urllib.request
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path


class SetupError(Exception):
    """A problem to report to the person running the setup."""


@dataclass(frozen=True)
class Asset:
    part: str
    url: str
    sha256: str
    size: int
    dest: str
    unzip_to: str | None = None


_LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b12823"
_HF = "https://huggingface.co"
_QWEN = f"{_HF}/ggml-org/Qwen3.5-4B-GGUF/resolve/8d43d974efc48399cb58957ad49c8b26bf5a109c"
_PADDLE = f"{_HF}/PaddlePaddle/PaddleOCR-VL-1.6-GGUF/resolve/511b09642bb324401f15f97cc23bc67e8f0a291d"
_GLM = f"{_HF}/ggml-org/GLM-OCR-GGUF/resolve/65a42de1148dbed2297e922b5dbc7d9b70c36578"

ASSETS = (
    Asset("llama", f"{_LLAMA}/llama-b12823-bin-win-cuda-12.4-x64.zip",
          "5e850de49760bf246dd6a080a3a8a6cbc5d230ba0fda315a97a0570312b6f1d8", 370264480,
          "downloads/llama.zip", "llama.cpp-b12823"),
    Asset("cuda", f"{_LLAMA}/cudart-llama-bin-win-cuda-12.4-x64.zip",
          "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6", 391443627,
          "downloads/cudart.zip", "llama.cpp-b12823"),
    Asset("qwen", f"{_QWEN}/Qwen3.5-4B-Q4_K_M.gguf",
          "217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14", 3032091584,
          "models/qwen3.5-4b/model.gguf"),
    Asset("paddle", f"{_PADDLE}/PaddleOCR-VL-1.6-GGUF.gguf",
          "f3ae46ec885050acf4b3d31944431e1fd90d50664fb09126af4a3c050ba14ee8", 935769056,
          "models/paddleocr-vl-1.6/model.gguf"),
    Asset("paddle", f"{_PADDLE}/PaddleOCR-VL-1.6-GGUF-mmproj.gguf",
          "204d757d7610d9b3faab10d506d69e5b244e32bf765e2bab2d0167e65e0a058a", 881770560,
          "models/paddleocr-vl-1.6/mmproj.gguf"),
    Asset("glm", f"{_GLM}/GLM-OCR-Q8_0.gguf",
          "45bc244a6446aff850521dc41f18bc8d7105ad5f0c2c8c28af04e7cc4f4d50b1", 950433408,
          "models/glm-ocr/model.gguf"),
    Asset("glm", f"{_GLM}/mmproj-GLM-OCR-Q8_0.gguf",
          "9c4b58e33e316ed142eb5dcb41abec3844d3e6e5dc361ffb782c3fa9d175141f", 484403648,
          "models/glm-ocr/mmproj.gguf"),
)


def select_assets(with_glm: bool) -> list[Asset]:
    return [a for a in ASSETS if with_glm or a.part != "glm"]


def default_home(env: Mapping[str, str]) -> Path:
    if env.get("INGEST_HOME"):
        return Path(env["INGEST_HOME"])
    if not env.get("LOCALAPPDATA"):
        raise SetupError("Windows only: LOCALAPPDATA is not set")
    return Path(env["LOCALAPPDATA"]) / "ingest"


def sha256_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def matches(path: Path, asset: Asset) -> bool:
    return path.is_file() and path.stat().st_size == asset.size and sha256_file(path) == asset.sha256


def find_in(folder: Path, asset: Asset) -> Path | None:
    return next((p for p in sorted(folder.rglob("*")) if matches(p, asset)), None)


def fetch(asset: Asset, target: Path, source: Path | None = None, open_url=urllib.request.urlopen) -> str:
    """Put a verified copy of the asset at target. A partial or wrong file never gets that name."""
    if matches(target, asset):
        return "skipped"
    found = find_in(source, asset) if source else None
    part = target.with_name(target.name + ".part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with (found.open("rb") if found else open_url(asset.url)) as incoming, part.open("wb") as out:
            shutil.copyfileobj(incoming, out, 1024 * 1024)
        if not matches(part, asset):
            raise SetupError(f"{asset.url}: the file does not match its expected size and SHA-256")
        os.replace(part, target)
    except (OSError, http.client.HTTPException) as e:
        raise SetupError(f"{asset.url}: {e}") from e
    finally:
        part.unlink(missing_ok=True)
    return "copied" if found else "downloaded"


def _marker(asset: Asset, home: Path) -> Path:
    return home / asset.unzip_to / f".installed-{asset.sha256}"


def is_installed(asset: Asset, home: Path) -> bool:
    if not asset.unzip_to:
        return matches(home / asset.dest, asset)
    marker = _marker(asset, home)
    if not marker.is_file():
        return False
    return all((marker.parent / name).exists() for name in marker.read_text(encoding="utf-8").splitlines())


def _unpack(asset: Asset, home: Path) -> None:
    archive = home / asset.dest
    folder = home / asset.unzip_to
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder)
            names = z.namelist()
        _marker(asset, home).write_text("\n".join(names), encoding="utf-8")
        archive.unlink()
    except (OSError, zipfile.BadZipFile) as e:
        raise SetupError(f"Could not unpack {archive} (is llama-server still running?): {e}") from e


def install(assets: list[Asset], home: Path, source: Path | None = None, open_url=urllib.request.urlopen) -> None:
    for asset in assets:
        name = asset.url.rsplit("/", 1)[-1]
        if is_installed(asset, home):
            print(f"{name}: already installed", flush=True)
            continue
        print(f"{name}: fetching {asset.size / 1e9:.2f} GB ...", flush=True)
        result = fetch(asset, home / asset.dest, source, open_url)
        if asset.unzip_to:
            _unpack(asset, home)
        print(f"{name}: {result}", flush=True)


def has_nvidia_gpu() -> bool:
    try:
        return subprocess.run(["nvidia-smi", "-L"], capture_output=True).returncode == 0
    except OSError:
        return False


def free_space(path: Path) -> int:
    existing = next(p for p in (path, *path.parents) if p.exists())
    return shutil.disk_usage(existing).free


def preflight(assets: list[Asset], home: Path, platform: str = sys.platform,
              gpu_ok: Callable[[], bool] = has_nvidia_gpu,
              free_bytes: Callable[[Path], int] = free_space) -> None:
    if platform != "win32":
        raise SetupError("Windows only: the pinned llama.cpp build is a Windows build")
    if not gpu_ok():
        raise SetupError("No NVIDIA GPU found (nvidia-smi -L failed)")
    # A zip needs room for itself and for its unpacked files.
    needed = sum(a.size * (3 if a.unzip_to else 1) for a in assets if not is_installed(a, home))
    if needed == 0:
        return
    free = free_bytes(home)
    if free < needed:
        raise SetupError(f"Not enough disk space in {home}: need {needed / 1e9:.1f} GB, "
                         f"{free / 1e9:.1f} GB free")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install llama.cpp and the local models.")
    parser.add_argument("--from", dest="source", type=Path, help="copy matching files from this folder")
    parser.add_argument("--with-glm", action="store_true", help="also install GLM-OCR")
    parser.add_argument("--skip-check", action="store_true", help="do not start the models afterwards")
    args = parser.parse_args(argv)
    socket.setdefaulttimeout(60)  # a stalled download fails instead of hanging
    try:
        if args.source and not args.source.is_dir():
            raise SetupError(f"--from folder does not exist: {args.source}")
        home = default_home(os.environ)
        assets = select_assets(args.with_glm)
        print(f"Installing into {home}", flush=True)
        preflight(assets, home)
        install(assets, home, args.source)
        if not args.skip_check:
            import check_models

            models = ["qwen", "paddle"] + (["glm"] if args.with_glm else [])
            if not check_models.check_all(home, models):
                return 1
    except SetupError as e:
        print(f"Setup failed: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
