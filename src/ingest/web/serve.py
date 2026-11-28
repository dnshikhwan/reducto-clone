"""Single-instance file lock, localhost socket binding, and Uvicorn runner for `ingest serve`."""
import contextlib
import os
import socket
from pathlib import Path

import uvicorn

from ingest.llm import model_home
from ingest.web.app import create_app
from ingest.web.store import JobStore
from ingest.web.worker import Worker


@contextlib.contextmanager
def instance_lock(jobs_root: Path):
    """Acquire an exclusive non-blocking lock on `jobs_root / serve.lock`."""
    jobs_root.mkdir(parents=True, exist_ok=True)
    lock_path = jobs_root / "serve.lock"
    fh = open(lock_path, "a+b")
    fh.seek(0)
    if lock_path.stat().st_size == 0:
        fh.write(b"0")
        fh.flush()
    fh.seek(0)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        fh.close()
        raise OSError(f"Another dashboard server is already running in {jobs_root}") from exc

    try:
        yield
    finally:
        try:
            fh.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def bind_localhost_socket(port: int) -> socket.socket:
    """Bind a TCP socket strictly to 127.0.0.1."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
        sock.listen(128)
        return sock
    except BaseException:
        sock.close()
        raise


def default_site_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "web" / "out"


def serve(
    port: int = 8000,
    reports: Path = Path("out"),
    dev_origin: str | None = None,
    jobs_root: Path | None = None,
    site: Path | None = None,
    run_server=None,
) -> int:
    root = jobs_root if jobs_root is not None else (model_home() / "jobs")
    site_dir = site if site is not None else default_site_dir()
    with instance_lock(root):
        sock = bind_localhost_socket(port)
        try:
            actual_port = sock.getsockname()[1]
            store = JobStore(root)
            store.recover()
            worker = Worker(store)
            app = create_app(
                store=store,
                worker=worker,
                reports=reports,
                port=actual_port,
                site=site_dir,
                dev_origin=dev_origin,
            )
            worker.start()
            try:
                if run_server is not None:
                    run_server(app, sock)
                else:
                    config = uvicorn.Config(app, host="127.0.0.1", port=actual_port, log_level="info")
                    uvicorn.Server(config).run(sockets=[sock])
            finally:
                worker.stop()
        finally:
            sock.close()
    return 0
