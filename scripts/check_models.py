"""Start each installed model with llama-server, ask it one question and judge the answer."""
import base64
import io
import json
import socket
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

MODELS = {"qwen": "models/qwen3.5-4b", "paddle": "models/paddleocr-vl-1.6", "glm": "models/glm-ocr"}

QUESTION = ("Answer only from this text. Invoice INV-0042 from Syarikat Contoh totals RM 1,744.00. "
            "What is the total?")
TABLE = [["Item", "2025", "2024"], ["Cash", "12,345", "11,002"], ["Inventories", "6,780", "5,431"]]


@dataclass
class CheckResult:
    model: str
    passed: bool
    peak_mib: int | None
    detail: str


def server_command(home: Path, model: str, port: int) -> list[str]:
    folder = home / MODELS[model]
    command = [str(home / "llama.cpp-b12823" / "llama-server.exe"), "-m", str(folder / "model.gguf"),
               "--host", "127.0.0.1", "--port", str(port), "-ngl", "99", "-np", "1", "-c", "8192"]
    if model == "qwen":
        return command + ["--reasoning", "off"]
    return command + ["--mmproj", str(folder / "mmproj.gguf"), "--temp", "0"]


def free_port() -> int:
    """A port nothing is listening on, so the check never talks to another llama-server."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def answer_ok(model: str, text: str) -> bool:
    expected = ["1744"] if model == "qwen" else [v.replace(",", "") for row in TABLE[1:] for v in row[1:]]
    return all(value in text.replace(",", "") for value in expected)


def _table_png() -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    widths, height, margin = (220, 140, 140), 36, 20
    image = Image.new("RGB", (sum(widths) + 2 * margin, height * len(TABLE) + 2 * margin), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=20)
    for r, row in enumerate(TABLE):
        x, y = margin, margin + r * height
        for c, (text, width) in enumerate(zip(row, widths)):
            # Headings align with their numbers; both models misplace columns otherwise.
            left = x + 8 if c == 0 else x + width - 8 - draw.textlength(text, font=font)
            draw.text((left, y + 6), text, font=font, fill="black")
            draw.rectangle([x, y, x + width, y + height], outline="black")
            x += width
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def _ask(model: str, url: str) -> str:
    if model == "qwen":
        content = QUESTION
    else:
        image = "data:image/png;base64," + base64.b64encode(_table_png()).decode()
        content = [{"type": "image_url", "image_url": {"url": image}},
                   {"type": "text", "text": "Table Recognition:"}]
    body = {"temperature": 0, "max_tokens": 1000, "messages": [{"role": "user", "content": content}]}
    request = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)["choices"][0]["message"]["content"] or ""


def _gpu_mib() -> int | None:
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, check=True, timeout=10)
        return int(result.stdout.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _wait_until_ready(server, url: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError("llama-server exited while loading")
        try:
            with urllib.request.urlopen(url + "/health", timeout=2):
                return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError(f"llama-server was not ready after {timeout:.0f} seconds")


def run_check(home: Path, model: str, popen=subprocess.Popen, timeout: float = 300) -> CheckResult:
    log_path = home / "logs" / f"{model}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    readings: list[int] = []
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            mib = _gpu_mib()
            if mib is not None:
                readings.append(mib)
            stop.wait(0.25)

    watcher = threading.Thread(target=watch, daemon=True)
    server = None
    passed, detail = False, ""
    with log_path.open("w", encoding="utf-8") as log:
        try:
            port = free_port()
            watcher.start()
            server = popen(server_command(home, model, port), stdout=log, stderr=subprocess.STDOUT)
            url = f"http://127.0.0.1:{port}"
            _wait_until_ready(server, url, timeout)
            reply = _ask(model, url)
            passed = answer_ok(model, reply)
            if not passed:
                detail = f"unexpected answer: {reply[:300]}"
        except Exception as e:  # any failure of one model is a result, not a crash
            detail = f"{type(e).__name__}: {e}"
        finally:
            if server is not None:
                server.kill()
                server.wait(timeout=30)
            stop.set()
            if watcher.is_alive():
                watcher.join()
    if not passed:
        tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        detail = "\n".join([detail, f"log: {log_path}", *tail])
    return CheckResult(model, passed, max(readings, default=None), detail)


def check_all(home: Path, models: list[str], run=run_check) -> bool:
    all_passed = True
    for model in models:
        print(f"{model}: checking ...", flush=True)
        result = run(home, model)
        peak = "unknown" if result.peak_mib is None else f"{result.peak_mib} MiB"
        print(f"{model}: {'pass' if result.passed else 'FAIL'}, peak GPU memory {peak}", flush=True)
        if not result.passed:
            # The console may not be UTF-8; never let the log tail crash the report.
            print(result.detail.encode("ascii", "replace").decode(), flush=True)
            all_passed = False
    return all_passed
