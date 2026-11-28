"""Start the installed chat model with llama-server and ask it constrained questions."""
import http.client
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path


class ModelError(Exception):
    """The local model is not installed, did not start or gave no usable answer."""


Ask = Callable[[str, dict], dict]

_INSTALL = "install it with: uv run python scripts/setup_models.py"
# The server is on this machine; a proxy from the environment must never see the documents.
_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def model_home(env: Mapping[str, str] = os.environ) -> Path:
    """Where scripts/setup_models.py installs llama.cpp and the models."""
    if env.get("INGEST_HOME"):
        return Path(env["INGEST_HOME"])
    if not env.get("LOCALAPPDATA"):
        raise ModelError("Windows only: LOCALAPPDATA is not set")
    return Path(env["LOCALAPPDATA"]) / "ingest"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LocalModel:
    """Runs llama-server for as long as the `with` block lasts."""

    def __init__(self, home: Path | None = None, popen=subprocess.Popen, timeout: float = 300):
        self.home = home or model_home()
        self._popen = popen
        self._timeout = timeout
        self._server = self._log = None
        self._url = ""

    def __enter__(self) -> "LocalModel":
        program = self.home / "llama.cpp-b12823" / "llama-server.exe"
        model = self.home / "models" / "qwen3.5-4b" / "model.gguf"
        for path in (program, model):
            if not path.is_file():
                raise ModelError(f"{path} is missing; {_INSTALL}")
        log_path = self.home / "logs" / "pipeline.log"
        port = _free_port()
        command = [str(program), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
                   "-ngl", "99", "-np", "1", "-c", "8192", "--reasoning", "off"]
        self._url = f"http://127.0.0.1:{port}"
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = log_path.open("w", encoding="utf-8")
            self._server = self._popen(command, stdout=self._log, stderr=subprocess.STDOUT)
            self._wait_until_ready(log_path)
        except OSError as e:
            self._stop()
            raise ModelError(f"Could not start llama-server: {e}") from e
        except BaseException:  # including Ctrl+C while the model loads
            self._stop()
            raise
        return self

    def __exit__(self, *exc_info) -> None:
        self._stop()

    def ask(self, prompt: str, schema: dict) -> dict:
        """The model's answer to the prompt, as a dict that follows the JSON schema."""
        body = {
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 4000,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "r", "schema": schema}},
        }
        request = urllib.request.Request(self._url + "/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        try:
            with _HTTP.open(request, timeout=self._timeout) as response:
                reply = response.read()
        except urllib.error.HTTPError as e:
            raise ModelError(f"The model server refused the question: {e}") from e
        except (OSError, http.client.HTTPException) as e:
            raise ModelError(f"The model server did not answer: {e}") from e
        try:
            answer = json.loads(json.loads(reply)["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ModelError(f"The model's answer was unreadable: {reply[:300]!r}") from e
        if not isinstance(answer, dict):
            raise ModelError(f"The model's answer was unreadable: {reply[:300]!r}")
        return answer

    def _wait_until_ready(self, log_path: Path) -> None:
        deadline = time.monotonic() + self._timeout
        while time.monotonic() < deadline:
            if self._server.poll() is not None:
                raise ModelError(f"llama-server exited while loading; see {log_path}")
            try:
                with _HTTP.open(self._url + "/health", timeout=2):
                    return
            except (OSError, http.client.HTTPException):  # still loading
                time.sleep(0.1)
        raise ModelError(f"llama-server was not ready after {self._timeout:g} seconds; see {log_path}")

    def _stop(self) -> None:
        server, self._server = self._server, None
        log, self._log = self._log, None
        try:
            if server is not None:
                server.kill()
                server.wait(timeout=30)
        finally:
            if log is not None:
                log.close()
