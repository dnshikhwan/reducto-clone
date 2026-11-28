import argparse
from types import SimpleNamespace

import pytest

from ingest.cli import main
from ingest.web.gpu import read_gpu
from ingest.web.serve import bind_localhost_socket, instance_lock, serve


def test_second_server_on_the_same_folder_is_refused(tmp_path):
    jobs_root = tmp_path / "jobs"
    started = False

    def fake_run(app, sock):
        nonlocal started
        started = True

    with instance_lock(jobs_root):
        with pytest.raises(OSError, match="already running"):
            serve(port=0, jobs_root=jobs_root, run_server=fake_run)
    assert started is False


def test_serve_binds_only_to_localhost(tmp_path):
    sock = bind_localhost_socket(0)
    try:
        host, port = sock.getsockname()
        assert host == "127.0.0.1"
        assert port > 0
    finally:
        sock.close()

    with pytest.raises(SystemExit):
        main(["serve", "--host", "0.0.0.0"])


def test_read_gpu_parses_nvidia_smi():
    def ok_run(*args, **kwargs):
        return SimpleNamespace(returncode=0, stdout="5234, 6144\n")

    assert read_gpu(run=ok_run) == {"used_mib": 5234, "total_mib": 6144}

    def bad_run(*args, **kwargs):
        raise FileNotFoundError("nvidia-smi")

    assert read_gpu(run=bad_run) is None
