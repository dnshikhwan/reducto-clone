import itertools
import threading
import time

import pytest
from invoice_fixture import LABELS, NAMES, scripted

from ingest.invoice.form import process_invoice
from ingest.llm import ModelError
from ingest.parse import ParseError
from ingest.web.store import JobStore
from ingest.web.worker import Worker

from .fixtures import fixture_doc


class FakeModels:
    def __init__(self):
        self.entered = 0
        self.exited = 0
        self.fail_on_enter: str | None = None
        self.fail_on_ask_call: int | None = None
        self.on_exit: list[threading.Event] = []
        self._ask_calls = 0

    def __call__(self):
        parent = self
        delegate = scripted(itertools.cycle(LABELS), NAMES)

        class _Instance:
            def __enter__(self_inner):
                if parent.fail_on_enter:
                    raise ModelError(parent.fail_on_enter)
                parent.entered += 1
                return self_inner

            def __exit__(self_inner, *exc_info):
                parent.exited += 1
                for ev in parent.on_exit:
                    ev.set()

            def ask(self_inner, prompt: str, schema: dict) -> dict:
                parent._ask_calls += 1
                if parent.fail_on_ask_call == parent._ask_calls:
                    raise ModelError("llama-server crashed mid-job")
                return delegate(prompt, schema)

        return _Instance()


@pytest.fixture
def store(tmp_path) -> JobStore:
    return JobStore(tmp_path / "jobs")


@pytest.fixture
def models() -> FakeModels:
    return FakeModels()


@pytest.fixture
def worker(store, models) -> Worker:
    return Worker(
        store=store,
        model_factory=models,
        parse=lambda path: fixture_doc(),
        process=process_invoice,
        render=lambda src, out: 2,
    )


def add(store: JobStore, count: int):
    return [store.add(f"inv-{i}.pdf", ".pdf", b"%PDF-1") for i in range(count)]


def worker_pauses_during_processing(store: JobStore, worker: Worker | None = None):
    orig_set_questions = store.set_questions

    def pause_on_question(job_id: str, n: int):
        orig_set_questions(job_id, n)
        store.paused = True

    store.set_questions = pause_on_question


def process_blocks_until_stop(worker: Worker, models: FakeModels):
    stopped = threading.Event()
    models.on_exit.append(stopped)

    def blocking_process(doc, ask):
        ask("question 1", {"properties": {"vendor": {"type": "string"}}})
        stopped.wait(timeout=5.0)
        return process_invoice(doc, ask)

    worker._process = blocking_process


def wait_for_state(store: JobStore, expected: str, timeout: float = 3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        jobs = store.list()
        if jobs and jobs[0].state == expected:
            return
        time.sleep(0.02)
    raise AssertionError(f"Job did not reach state {expected!r}")


def test_model_is_loaded_once_for_a_queue_and_unloaded_after(worker, store, models):
    add(store, 2)
    while worker.step():
        pass
    assert (models.entered, models.exited) == (1, 1)
    assert worker.model_state == "not_loaded"
    assert [j.state for j in store.list()] == ["done", "done"]


def test_pause_finishes_the_running_job_then_unloads(worker, store, models):
    add(store, 2)
    worker_pauses_during_processing(store)
    worker.step()
    worker.step()
    assert [j.state for j in reversed(store.list())] == ["done", "queued"] and models.exited == 1


def test_missing_model_gives_a_done_job_with_reason_and_tables(worker, store, models):
    models.fail_on_enter = "model file missing"
    [job] = add(store, 1)
    worker.step()
    done = store.get(job.id)
    assert done.state == "done"
    assert done.status == "unverified"
    assert done.model_error == "model file missing"
    view = store.view(job.id)
    assert view["model_error"] == "model file missing"
    assert view["raw_tables"]


def test_model_dying_mid_job_loads_a_fresh_one_next_time(worker, store, models):
    models.fail_on_ask_call = 2
    j1, j2 = add(store, 2)
    worker.step()
    first = store.get(j1.id)
    assert first.state == "done" and first.model_error == "llama-server crashed mid-job"
    assert models.exited == 1

    worker.step()
    second = store.get(j2.id)
    assert second.state == "done" and second.model_error is None and second.status == "verified"
    assert (models.entered, models.exited) == (2, 2)


def test_unreadable_file_fails_the_job(store, models):
    def bad_parse(path):
        raise ParseError("corrupt.pdf: could not be parsed")

    w = Worker(store, model_factory=models, parse=bad_parse, render=lambda s, o: 1)
    [job] = add(store, 1)
    w.step()
    failed = store.get(job.id)
    assert failed.state == "failed" and "corrupt.pdf" in failed.error
    assert models.entered == 0


def test_any_other_error_fails_the_job_and_the_queue_continues(store, models):
    calls = 0

    def flaky_process(doc, ask):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("unexpected glitch")
        return process_invoice(doc, ask)

    w = Worker(
        store,
        model_factory=models,
        parse=lambda p: fixture_doc(),
        process=flaky_process,
        render=lambda s, o: 2,
    )
    j1, j2 = add(store, 2)
    while w.step():
        pass
    assert store.get(j1.id).state == "failed"
    assert "unexpected glitch" in store.get(j1.id).error
    assert store.get(j2.id).state == "done"


def test_stages_and_question_count_are_recorded(worker, store):
    stages: list[str | None] = []
    questions: list[int] = []
    orig_stage = store.set_stage
    orig_questions = store.set_questions

    def record_stage(job_id, stage):
        stages.append(stage)
        orig_stage(job_id, stage)

    def record_questions(job_id, n):
        questions.append(n)
        orig_questions(job_id, n)

    store.set_stage = record_stage
    store.set_questions = record_questions

    [job] = add(store, 1)
    worker.step()
    assert stages == ["reading", "loading_model", "labelling", "checking"]
    assert questions and questions == list(range(1, len(questions) + 1))
    assert store.get(job.id).questions == len(questions)


def test_stopping_mid_job_kills_the_model_and_records_no_result(worker, store, models):
    add(store, 1)
    process_blocks_until_stop(worker, models)
    worker.start()
    wait_for_state(store, "running")
    worker.stop()
    assert models.exited == 1
    [job] = store.list()
    assert job.state == "running" and store.view(job.id) is None
    assert store.recover() == 1
