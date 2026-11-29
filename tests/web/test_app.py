import io

import pytest
from fastapi.testclient import TestClient

from ingest.web.app import MAX_UPLOAD_BYTES, create_app
from ingest.web.store import JobStore
from ingest.web.worker import Worker

from .fixtures import fixture_doc

PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF"


@pytest.fixture
def store(tmp_path) -> JobStore:
    return JobStore(tmp_path / "jobs")


@pytest.fixture
def worker(store) -> Worker:
    return Worker(store, parse=lambda p: fixture_doc(), render=lambda s, o: 1)


@pytest.fixture
def client(store, worker, tmp_path) -> TestClient:
    app = create_app(
        store=store,
        worker=worker,
        reports=tmp_path / "reports",
        port=8000,
        site=tmp_path / "missing_site",
        gpu=lambda: None,
    )
    return TestClient(app, base_url="http://127.0.0.1:8000")


def upload(client: TestClient, filename: str, data: bytes, **kwargs):
    return client.post(
        "/api/jobs",
        files={"file": (filename, io.BytesIO(data), "application/octet-stream")},
        **kwargs,
    )


@pytest.mark.parametrize("data", [b"%PDF-1.7 x", PNG_BYTES, JPEG_BYTES])
def test_upload_queues_a_job(client, data):
    res = upload(client, "invoice.pdf", data)
    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "queued"
    assert body["queue_position"] == 1


def test_content_decides_the_type(client):
    assert upload(client, "invoice.pdf", b"MZ not a pdf").status_code == 400


def test_over_50_mb_is_refused(client, store):
    big = b"%PDF-1.7 " + b"x" * MAX_UPLOAD_BYTES
    res = upload(client, "huge.pdf", big)
    assert res.status_code == 413
    assert store.list() == []


@pytest.mark.parametrize("name", ["invois — Syarikat é.pdf", "../../x.pdf", "发票.pdf"])
def test_awkward_names_work_and_repeat(client, store, name):
    r1 = upload(client, name, b"%PDF-1.7 a")
    r2 = upload(client, name, b"%PDF-1.7 b")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["id"] != r2.json()["id"]
    expected_name = "x.pdf" if "/" in name else name
    assert r1.json()["name"] == expected_name
    assert r2.json()["name"] == expected_name
    for job in store.list():
        assert store.folder(job.id).parent == store.root


def test_foreign_host_is_refused(client):
    assert client.get("/api/jobs", headers={"host": "evil.example:8000"}).status_code == 403


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://127.0.0.1:9999"])
def test_foreign_origin_cannot_change_anything(client, origin):
    headers = {"origin": origin}
    assert upload(client, "a.pdf", b"%PDF-1.7", headers=headers).status_code == 403
    assert client.put("/api/queue", json={"paused": True}, headers=headers).status_code == 403
    assert client.delete("/api/jobs/abc", headers=headers).status_code == 403


def test_no_cross_origin_headers(client):
    res = client.get("/api/state", headers={"origin": "http://127.0.0.1:8000"})
    assert res.status_code == 200
    assert not any(k.lower().startswith("access-control-") for k in res.headers)


def test_running_job_delete_is_409(client, store):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    store.claim_next()
    res = client.delete(f"/api/jobs/{job.id}")
    assert res.status_code == 409


def test_page_number_outside_the_document_is_404(client, store):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    pages_dir = store.folder(job.id) / "pages"
    pages_dir.mkdir(parents=True)
    (pages_dir / "1.png").write_bytes(PNG_BYTES)

    assert client.get(f"/api/jobs/{job.id}/pages/1.png").status_code == 200
    assert client.get(f"/api/jobs/{job.id}/pages/2.png").status_code == 404
    assert client.get(f"/api/jobs/{job.id}/pages/0.png").status_code == 404


def test_state_without_a_gpu_reports_null(client):
    res = client.get("/api/state")
    assert res.status_code == 200
    body = res.json()
    assert body["gpu"] is None
    assert body["vision_model"] == "not used yet"


def test_missing_site_says_how_to_build(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "npm run build" in res.text


def finished_job(store, status="verified"):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    store.claim_next()
    store.finish(job.id, {"status": status, "to_check": 0, "model_error": None})
    return job


def decide(client, job_id, status, **kwargs):
    return client.patch(f"/api/jobs/{job_id}/approval", json={"approval_status": status}, **kwargs)


def test_every_job_payload_carries_its_approval_status(client, store):
    job = finished_job(store)
    assert client.get("/api/jobs").json()[0]["approval_status"] == "pending"
    assert client.get(f"/api/jobs/{job.id}").json()["approval_status"] == "pending"


@pytest.mark.parametrize("status", ["approved", "rejected", "pending"])
def test_approval_can_be_set(client, store, status):
    job = finished_job(store)
    res = decide(client, job.id, status)
    assert res.status_code == 200
    assert res.json()["id"] == job.id and res.json()["approval_status"] == status
    assert store.get(job.id).approval_status == status


@pytest.mark.parametrize("body", [{"approval_status": "paid"}, {"approval_status": None}, {}])
def test_an_unknown_approval_value_is_refused(client, store, body):
    job = finished_job(store)
    assert client.patch(f"/api/jobs/{job.id}/approval", json=body).status_code == 422
    assert store.get(job.id).approval_status == "pending"


def test_approving_a_missing_job_is_404(client):
    assert decide(client, "0" * 32, "approved").status_code == 404


def test_an_unfinished_job_cannot_be_approved(client, store):
    job = store.add("a.pdf", ".pdf", b"%PDF-1")
    assert decide(client, job.id, "approved").status_code == 409
    assert store.get(job.id).approval_status == "pending"


def test_a_foreign_origin_cannot_approve(client, store):
    job = finished_job(store)
    res = decide(client, job.id, "approved", headers={"origin": "http://evil.example"})
    assert res.status_code == 403
    assert store.get(job.id).approval_status == "pending"


def test_finance_expenses_follow_approval_decisions(client, store):
    assert client.get("/api/finance/expenses").json() == {"currencies": [], "items": []}
    job = finished_job(store)
    decide(client, job.id, "rejected")

    body = client.get("/api/finance/expenses").json()

    assert [(i["job_id"], i["approval_status"]) for i in body["items"]] == [(job.id, "rejected")]
    assert body["currencies"][0]["code"] == "UNSPECIFIED"
