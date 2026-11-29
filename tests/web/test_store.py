import contextlib
import shutil
import sqlite3

import pytest

from ingest.web.store import JobStore


@pytest.fixture
def store(tmp_path) -> JobStore:
    return JobStore(tmp_path / "jobs")


def fail_rmtree(monkeypatch):
    def boom(path, *args, **kwargs):
        raise PermissionError("file held open by another process")

    monkeypatch.setattr(shutil, "rmtree", boom)


def test_jobs_are_claimed_oldest_first_and_only_once(store):
    first = store.add("first.pdf", ".pdf", b"%PDF-1")
    second = store.add("second.pdf", ".pdf", b"%PDF-2")
    assert [j.id for j in store.list()] == [second.id, first.id]

    claimed1 = store.claim_next()
    assert claimed1 is not None and claimed1.id == first.id and claimed1.state == "running"
    claimed2 = store.claim_next()
    assert claimed2 is not None and claimed2.id == second.id and claimed2.state == "running"
    assert store.claim_next() is None


def test_name_is_never_used_as_a_path(store):
    job = store.add("..\\..\\évil — invois.pdf", ".pdf", b"%PDF-1")
    assert store.folder(job.id).parent == store.root
    assert [p.name for p in store.folder(job.id).iterdir()] == ["source.pdf"]


def test_running_job_cannot_be_deleted(store):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    store.claim_next()
    assert store.delete(job.id) is False
    assert store.get(job.id) is not None


def test_delete_removes_the_files(store):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    folder = store.folder(job.id)
    assert folder.exists()
    assert store.delete(job.id) is True
    assert not folder.exists()
    assert store.get(job.id) is None


def test_delete_that_cannot_remove_files_keeps_the_job(store, monkeypatch):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    fail_rmtree(monkeypatch)
    with pytest.raises(OSError):
        store.delete(job.id)
    kept = store.get(job.id)
    assert kept is not None and kept.state == "queued"


def test_recover_fails_interrupted_jobs(store):
    j1 = store.add("a.pdf", ".pdf", b"%PDF-1")
    j2 = store.add("b.pdf", ".pdf", b"%PDF-2")
    store.claim_next()
    assert store.recover() == 1
    recovered = store.get(j1.id)
    assert recovered is not None and recovered.state == "failed" and recovered.error == "interrupted"
    assert store.get(j2.id).state == "queued"


@pytest.mark.parametrize(
    "state,model_error,allowed",
    [
        ("failed", None, True),
        ("done", "no model", True),
        ("done", None, False),
        ("running", None, False),
    ],
)
def test_retry(store, state, model_error, allowed):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    later = store.add("b.pdf", ".pdf", b"%PDF-2")
    store.claim_next()
    pages_dir = store.folder(job.id) / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    (pages_dir / "1.png").write_bytes(b"png")

    if state == "failed":
        store.fail(job.id, "boom")
    elif state == "done":
        store.finish(job.id, {"status": "unverified" if model_error else "verified",
                              "to_check": 1, "model_error": model_error})

    assert store.retry(job.id) is allowed
    if allowed:
        updated = store.get(job.id)
        assert updated.state == "queued"
        assert updated.error is None and updated.model_error is None and updated.status is None
        assert store.view(job.id) is None
        assert not pages_dir.exists()
        # Should be queued at the back, after `later`
        assert store.claim_next().id == later.id
        assert store.claim_next().id == job.id


def test_paused_survives_reopening(tmp_path):
    root = tmp_path / "jobs"
    s1 = JobStore(root)
    assert s1.paused is False
    s1.paused = True
    s2 = JobStore(root)
    assert s2.paused is True
    s2.paused = False
    assert JobStore(root).paused is False


def _columns(root):
    with contextlib.closing(sqlite3.connect(root / "jobs.db")) as conn:
        return [row[1] for row in conn.execute("PRAGMA table_info(jobs)")]


def test_an_older_database_gains_pending_approval_and_keeps_its_jobs(tmp_path):
    root = tmp_path / "jobs"
    first = JobStore(root).add("old.pdf", ".pdf", b"%PDF-1")
    with contextlib.closing(sqlite3.connect(root / "jobs.db")) as conn:
        conn.execute("ALTER TABLE jobs DROP COLUMN approval_status")
        conn.commit()
    assert "approval_status" not in _columns(root)

    upgraded = JobStore(root)
    JobStore(root)  # opening again must not try to add the column twice

    assert _columns(root).count("approval_status") == 1
    job = upgraded.get(first.id)
    assert job.name == "old.pdf" and job.approval_status == "pending"


def done_job(store):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    store.claim_next()
    store.finish(job.id, {"status": "verified", "to_check": 0, "model_error": None})
    return job


def test_a_finished_job_can_be_approved_rejected_and_reopened(store, tmp_path):
    job = done_job(store)
    assert store.get(job.id).approval_status == "pending"
    for status in ("approved", "rejected", "pending", "approved"):
        assert store.set_approval(job.id, status).approval_status == status
    assert JobStore(store.root).get(job.id).approval_status == "approved"


def test_an_unknown_approval_status_is_refused(store):
    job = done_job(store)
    with pytest.raises(ValueError):
        store.set_approval(job.id, "paid")
    assert store.get(job.id).approval_status == "pending"


def test_only_a_finished_job_can_be_decided_on(store):
    queued = store.add("a.pdf", ".pdf", b"%PDF-1")
    assert store.set_approval(queued.id, "approved") is None
    assert store.set_approval("0" * 32, "approved") is None
    assert store.get(queued.id).approval_status == "pending"


def test_retry_discards_the_decision_made_on_the_old_result(store):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    store.claim_next()
    store.finish(job.id, {"status": "unverified", "to_check": 1, "model_error": "no model"})
    store.set_approval(job.id, "approved")
    assert store.retry(job.id)
    assert store.get(job.id).approval_status == "pending"
