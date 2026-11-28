import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import setup_models
from ingest.llm import LocalModel, ModelError, model_home

SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}


def reply_with(content):
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


class FakeServer:
    """Stands in for llama-server: used as `popen`, it serves canned replies on the requested port."""

    def __init__(self):
        self.reply, self.status = reply_with('{"a": "b"}'), 200
        self.requests, self.killed, self.command, self.log_name = [], False, None, None
        self._http = None

    def __call__(self, command, stdout=None, stderr=None):
        self.command, self.log_name = command, stdout.name
        stdout.write("fake server started\n")
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self._send(200, b'{"status": "ok"}')

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append((self.path, json.loads(body)))
                self._send(fake.status, fake.reply)

            def _send(self, status, body):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        port = int(command[command.index("--port") + 1])
        self._http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=self._http.serve_forever, args=(0.01,), daemon=True).start()
        return self

    def poll(self):
        return None

    def kill(self):
        self.killed = True
        if self._http:
            self._http.shutdown()
            self._http.server_close()
            self._http = None

    def wait(self, timeout=None):
        return 0


class Dead:
    def __init__(self, command, **kwargs):
        pass

    def poll(self):
        return 1

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 1


class Silent(Dead):
    """Runs but never answers."""

    last = None

    def __init__(self, command, **kwargs):
        self.killed = False
        Silent.last = self

    def poll(self):
        return None

    def kill(self):
        self.killed = True


@pytest.fixture
def installed_home(tmp_path):
    for name in ("llama.cpp-b12823/llama-server.exe", "models/qwen3.5-4b/model.gguf"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"placeholder")
    return tmp_path


@pytest.fixture
def fake_server(installed_home):
    fake = FakeServer()
    fake.home = installed_home
    yield fake
    fake.kill()


def model_for(fake):
    return LocalModel(fake.home, popen=fake, timeout=10)


def test_model_home_prefers_ingest_home():
    env = {"INGEST_HOME": "D:/models", "LOCALAPPDATA": "C:/local"}
    assert model_home(env) == Path("D:/models") == setup_models.default_home(env)


def test_model_home_defaults_to_local_app_data():
    env = {"LOCALAPPDATA": "C:/local"}
    assert model_home(env) == Path("C:/local/ingest") == setup_models.default_home(env)


def test_model_home_without_either_variable_is_model_error():
    with pytest.raises(ModelError, match="LOCALAPPDATA"):
        model_home({})


def test_missing_model_is_model_error(tmp_path):
    with pytest.raises(ModelError, match="setup_models"):
        with LocalModel(tmp_path):
            pass


@pytest.mark.parametrize("name", ["llama.cpp-b12823/llama-server.exe", "models/qwen3.5-4b/model.gguf"])
def test_half_installed_model_is_model_error(installed_home, name):
    (installed_home / name).unlink()
    with pytest.raises(ModelError, match="setup_models"):
        with LocalModel(installed_home, popen=Dead):
            pass


def test_server_that_exits_is_model_error(installed_home):
    with pytest.raises(ModelError, match="exited"):
        with LocalModel(installed_home, popen=Dead):
            pass


def test_server_that_cannot_be_run_is_model_error(installed_home):
    def refuse(command, **kwargs):
        raise OSError("not a valid application")

    with pytest.raises(ModelError, match="not a valid application"):
        with LocalModel(installed_home, popen=refuse):
            pass


def test_server_never_ready_is_model_error_and_stopped(installed_home):
    with pytest.raises(ModelError, match="not ready"):
        with LocalModel(installed_home, popen=Silent, timeout=0.2):
            pass
    assert Silent.last.killed


def test_server_is_started_on_loopback_with_the_agreed_options(fake_server):
    with model_for(fake_server):
        pass
    command = fake_server.command
    assert command[0] == str(fake_server.home / "llama.cpp-b12823" / "llama-server.exe")
    options = " ".join(command[1:])
    assert f"-m {fake_server.home / 'models' / 'qwen3.5-4b' / 'model.gguf'} " in options
    assert "--host 127.0.0.1 " in options
    assert "-ngl 99 -np 1 -c 8192 --reasoning off" in options
    log = fake_server.home / "logs" / "pipeline.log"
    assert Path(fake_server.log_name) == log
    assert "fake server started" in log.read_text(encoding="utf-8")
    assert fake_server.killed


def test_ask_sends_schema_and_returns_dict(fake_server):
    with model_for(fake_server) as model:
        assert model.ask("What is a?", SCHEMA) == {"a": "b"}
    [(path, body)] = fake_server.requests
    assert path == "/v1/chat/completions"
    assert body == {
        "messages": [{"role": "user", "content": "What is a?"}],
        "temperature": 0,
        "max_tokens": 4000,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_schema", "json_schema": {"name": "r", "schema": SCHEMA}},
    }


def test_ask_ignores_proxy_settings(fake_server, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    with model_for(fake_server) as model:
        assert model.ask("What is a?", SCHEMA) == {"a": "b"}


@pytest.mark.parametrize("content", ['{"a": ', "not json", "", None, "[1]"])
def test_unreadable_answer_is_model_error(fake_server, content):
    fake_server.reply = reply_with(content)
    with model_for(fake_server) as model:
        with pytest.raises(ModelError, match="unreadable"):
            model.ask("What is a?", SCHEMA)


@pytest.mark.parametrize("reply", [b"<html>", b"{}", b'{"choices": []}', b"[]"])
def test_unexpected_reply_is_model_error(fake_server, reply):
    fake_server.reply = reply
    with model_for(fake_server) as model:
        with pytest.raises(ModelError, match="unreadable"):
            model.ask("What is a?", SCHEMA)


def test_refused_request_is_model_error(fake_server):
    fake_server.status = 500
    with model_for(fake_server) as model:
        with pytest.raises(ModelError, match="500"):
            model.ask("What is a?", SCHEMA)


def test_server_is_stopped_after_an_error(fake_server):
    with pytest.raises(RuntimeError, match="boom"):
        with model_for(fake_server):
            raise RuntimeError("boom")
    assert fake_server.killed
