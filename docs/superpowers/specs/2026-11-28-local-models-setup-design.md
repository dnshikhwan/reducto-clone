# Local models setup: design (issue #14)

Date: 2026-11-28
Status: waiting for the owner's approval

Items marked **(builder)** are the builder's choices. Change any of them.

## Intent

One repeatable command puts llama.cpp and the local models on this machine. Two later features depend on it: the vision fallback of the ingestion pipeline, and asking questions about saved chunks with a local chat model.

## Goals

- Download pinned versions and verify each file by SHA-256.
- Reuse files already in `%TEMP%\ingest-spike` instead of downloading them again.
- Finish with a check that each installed model loads on the GPU and gives a right answer.
- Work on a fresh machine of the same kind (Windows, NVIDIA GPU).

## Non-goals

- Calling the models from the pipeline.
- Chunking, embeddings, the vector database and question answering. These are the next piece of work, designed separately.
- Changing `src/ingest/cli.py`, to stay clear of issue #7.
- Linux, macOS, or running without an NVIDIA GPU.

Weights and binaries never go into git.

## What gets installed

| Part | Source | Download | Licence |
|---|---|---|---|
| llama.cpp b12823, CUDA 12.4 | GitHub release, `ggml-org/llama.cpp` | 0.37 GB | MIT |
| CUDA runtime DLLs | same release | 0.39 GB | NVIDIA CUDA Toolkit EULA, not open source |
| Qwen3.5 4B, Q4_K_M (chat) | `ggml-org/Qwen3.5-4B-GGUF` | 3.03 GB | Apache-2.0 |
| PaddleOCR-VL-1.6 (vision) | `PaddlePaddle/PaddleOCR-VL-1.6-GGUF` | 1.82 GB | Apache-2.0 |
| GLM-OCR Q8, only with `--with-glm` | `ggml-org/GLM-OCR-GGUF` | 1.43 GB | MIT (declared by `zai-org/GLM-OCR`; the GGUF repo declares none) |

The CUDA DLLs are the one part that is not open source. We download them for local use and do not redistribute them.

Pinned model revisions:

- Qwen: `8d43d974efc48399cb58957ad49c8b26bf5a109c`
- PaddleOCR-VL: `511b09642bb324401f15f97cc23bc67e8f0a291d`
- GLM-OCR: `65a42de1148dbed2297e922b5dbc7d9b70c36578`

The spike's llama.cpp zips and OCR model files match the upstream hashes. The Qwen file used for the test below matches too.

## Memory on the GTX 1060

Measured 2026-11-28, Qwen3.5 4B Q4_K_M, all 33 layers on the GPU, reasoning off. The desktop used about 1.7 GB of the 6 GB.

| Context | Peak, whole card | Model's share |
|---|---|---|
| 4,096 | 4.9 GB | 3.2 GB |
| 8,192 | 5.1 GB | 3.4 GB |
| 16,384 | 5.4 GB | 3.6 GB |

It read about 500 tokens per second and wrote about 25. It answered the test questions correctly, one of them in Malay. This shows that it runs, not how good it is at answering from real documents.

The vision model needs about 2.3 GB by itself (from the earlier spike), so **the two cannot be loaded together**. Whatever uses them must run one at a time.

Default for the chat model: context 8,192 **(builder)**. 16,384 fits, with less room if the desktop grows.

## Approaches

| Approach | Trade-off |
|---|---|
| **Python script, standard library for downloading (chosen)** | Same tooling as the repo, testable with pytest, leaves `cli.py` alone |
| PowerShell script | Native on Windows, but a second language with no tests here |
| `ingest setup` subcommand | One entry point, but edits `cli.py` while issue #7 is open |
| Only move the spike files and write down their origin | Quickest, not repeatable. Rejected by the owner |

The owner chose a repeatable script. Python is the builder's choice.

## How it works

`uv run python scripts/setup_models.py` **(builder)**

| Option | Effect |
|---|---|
| `--from <folder>` | Copy any file there whose hash matches, instead of downloading. Files are copied, not moved |
| `--with-glm` | Also install GLM-OCR |
| `--skip-check` | Do not start the models afterwards |

- **Location:** `%LOCALAPPDATA%\ingest\`, shared by all worktrees. `INGEST_HOME` overrides it.

  ```
  ingest\
    llama.cpp-b12823\
    models\qwen3.5-4b\
    models\paddleocr-vl-1.6\
    models\glm-ocr\
  ```

- **Safe to rerun:** a file with the right hash is skipped. A download is written under a temporary name and renamed only after its hash matches. A zip is unpacked only after its hash matches. A failed download starts again from the beginning **(builder)**.
- **Errors:** wrong hash, not enough disk space, no NVIDIA GPU, or not Windows stop the script with a message saying which.
- **Check:** start each installed model in turn on `127.0.0.1`. Chat model: ask one question about a short text. Vision models: read one small table image generated on the spot. Report pass or fail and peak GPU memory.
- **Documentation:** `docs/local-models.md` gives the setup command, where files go, how to start each model, and licences.
- **Tests:** pytest for hash checking, skipping, copying and partial downloads, using small local files and no network.

Disk use is about 6.3 GB by default and 7.7 GB with GLM-OCR.

## Left to the builder

Layout inside the script, the check's sample text and table, and message wording.

## Follow-up

The ingestion design doc (`2026-11-28-document-ingestion-design.md`) does not yet cover question answering. The next piece of work should add it, along with the choice of embedding model and vector database.
