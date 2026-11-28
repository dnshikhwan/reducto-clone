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
