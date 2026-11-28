# Local models

llama.cpp and the models the project runs on this machine. Windows with an NVIDIA GPU only.

## Install

```powershell
uv run python scripts/setup_models.py
```

| Option | Effect |
|---|---|
| `--from <folder>` | Copy any file there whose SHA-256 matches, instead of downloading it. Files are copied, not moved |
| `--with-glm` | Also install GLM-OCR, the backup vision model |
| `--skip-check` | Do not start the models afterwards |

It downloads pinned versions, verifies every file, then starts each model, asks it one question and reports peak GPU memory. It is safe to run again: files already in place are skipped. A download that fails starts again from the beginning. The default install uses about 6.3 GB of disk, 7.7 GB with GLM-OCR. While unpacking llama.cpp it briefly needs more.

## Where files go

`%LOCALAPPDATA%\ingest\`, shared by every checkout of the repository. Set `INGEST_HOME` to use another folder.

```
ingest\
  llama.cpp-b12823\
  models\qwen3.5-4b\
  models\paddleocr-vl-1.6\
  models\glm-ocr\
  logs\              server logs from the check
```

Weights and binaries stay out of git.

## Start a model

Run one at a time: **the chat model and a vision model do not fit on a 6 GB card together.** The server has no API key, so keep it on `127.0.0.1`. Stop it with Ctrl+C.

```powershell
$h = "$env:LOCALAPPDATA\ingest"   # or $env:INGEST_HOME
```

Chat model (Qwen3.5 4B). Open <http://127.0.0.1:8080> for the built-in chat page, or call `/v1/chat/completions`.

```powershell
& "$h\llama.cpp-b12823\llama-server.exe" -m "$h\models\qwen3.5-4b\model.gguf" --host 127.0.0.1 --port 8080 -ngl 99 -np 1 -c 8192 --reasoning off
```

Vision model (PaddleOCR-VL-1.6). Send a table image with the prompt `Table Recognition:`.

```powershell
& "$h\llama.cpp-b12823\llama-server.exe" -m "$h\models\paddleocr-vl-1.6\model.gguf" --mmproj "$h\models\paddleocr-vl-1.6\mmproj.gguf" --host 127.0.0.1 --port 8080 -ngl 99 -np 1 -c 8192 --temp 0
```

For GLM-OCR, use the same command with `models\glm-ocr` in both paths.

## GPU memory

Peak for the whole card, measured by the setup check on a GTX 1060 6 GB on 2026-11-28, with about 1.7 GB already used by the desktop.

| Model | Peak |
|---|---|
| Qwen3.5 4B, context 8,192 | 5,127 MiB |
| PaddleOCR-VL-1.6 | 3,787 MiB |
| GLM-OCR Q8 | 3,960 MiB |

The check uses a very short question and one small table, so longer work can use somewhat more. With a nearly full 8,192 context, Qwen peaked at about 5.1 GB. At 16,384 it peaked at about 5.4 GB.

## Licences

| Part | Licence |
|---|---|
| llama.cpp b12823 | MIT |
| CUDA runtime DLLs | NVIDIA CUDA Toolkit EULA, **not open source**. Downloaded for local use, not redistributed |
| Qwen3.5 4B (`ggml-org` GGUF, Q4_K_M) | Apache-2.0 |
| PaddleOCR-VL-1.6 | Apache-2.0 |
| GLM-OCR Q8 | MIT, as declared by `zai-org/GLM-OCR`; the `ggml-org` GGUF repository declares none |
