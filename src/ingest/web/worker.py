"""Background worker that processes one invoice job at a time and manages the local model."""
import threading
from collections.abc import Callable
from pathlib import Path

from ingest.invoice.form import process_invoice
from ingest.llm import Ask, LocalModel, ModelError
from ingest.models import ParsedDocument
from ingest.parse import ParseError, build_converter, parse_file
from ingest.web.facts import facts_from, facts_without_model
from ingest.web.pages import render_pages
from ingest.web.store import JobStore
from ingest.web.view import build_view


class Worker:
    """Runs queued jobs one at a time on a single thread and holds the model while work remains."""

    def __init__(
        self,
        store: JobStore,
        model_factory: Callable[[], LocalModel] = LocalModel,
        parse: Callable[..., ParsedDocument] = parse_file,
        process: Callable[[ParsedDocument, Ask], dict] = process_invoice,
        render: Callable[[Path, Path], int] = render_pages,
    ):
        self.store = store
        self._model_factory = model_factory
        self._parse = parse
        self._process = process
        self._render = render
        self._converter = None
        self._lock = threading.Lock()
        self._model_ctx = None
        self._model = None
        self._model_state = "not_loaded"
        self._stopping = False
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def model_state(self) -> str:
        return self._model_state

    def _ensure_model(self):
        with self._lock:
            if self._stopping:
                return None
            if self._model is not None:
                return self._model
            self._model_state = "loading"

        ctx = self._model_factory()
        try:
            entered = ctx.__enter__()
        except BaseException:
            with self._lock:
                self._model_state = "not_loaded"
            raise

        with self._lock:
            if self._stopping:
                try:
                    ctx.__exit__(None, None, None)
                finally:
                    self._model_state = "not_loaded"
                return None
            self._model_ctx = ctx
            self._model = entered
            self._model_state = "loaded"
            return entered

    def _unload_model(self) -> None:
        with self._lock:
            ctx, self._model_ctx = self._model_ctx, None
            self._model = None
            self._model_state = "not_loaded"
        if ctx is not None:
            ctx.__exit__(None, None, None)

    def _parse_doc(self, source_path: Path) -> ParsedDocument:
        if self._parse is parse_file:
            if self._converter is None:
                self._converter = build_converter()
            return self._parse(source_path, converter=self._converter)
        return self._parse(source_path)

    def step(self) -> bool:
        """Run at most one job; unload the model when paused or no queued work remains."""
        if self._stopping or self.store.paused:
            self._unload_model()
            return False

        job = self.store.claim_next()
        if job is None:
            self._unload_model()
            return False

        if not self._stopping:
            self.store.set_stage(job.id, "reading")

        job_dir = self.store.folder(job.id)
        source_path = job_dir / f"source{job.suffix}"
        pages_dir = job_dir / "pages"

        try:
            self._render(source_path, pages_dir)
            doc = self._parse_doc(source_path)
        except (ParseError, Exception) as exc:
            if not self._stopping:
                self.store.fail(job.id, str(exc))
            if self._stopping or self.store.paused or not self.store.has_queued():
                self._unload_model()
            return not self._stopping

        if self._stopping:
            self._unload_model()
            return False

        model = self._model
        if model is None:
            if not self._stopping:
                self.store.set_stage(job.id, "loading_model")
            try:
                model = self._ensure_model()
            except ModelError as exc:
                if not self._stopping:
                    self.store.set_stage(job.id, "checking")
                    view = build_view(facts_without_model(doc, str(exc)))
                    if not self._stopping:
                        self.store.finish(job.id, view)
                return not self._stopping
            except Exception as exc:
                if not self._stopping:
                    self.store.fail(job.id, str(exc))
                return not self._stopping

        if self._stopping or model is None:
            self._unload_model()
            return False

        questions = 0

        def counted_ask(prompt: str, schema: dict) -> dict:
            nonlocal questions
            if not self._stopping and questions == 0:
                self.store.set_stage(job.id, "labelling")
            answer = model.ask(prompt, schema)
            questions += 1
            if not self._stopping:
                self.store.set_questions(job.id, questions)
            return answer

        try:
            form = self._process(doc, counted_ask)
        except ModelError as exc:
            self._unload_model()
            if not self._stopping:
                self.store.set_stage(job.id, "checking")
                view = build_view(facts_without_model(doc, str(exc)))
                if not self._stopping:
                    self.store.finish(job.id, view)
        except Exception as exc:
            if not self._stopping:
                self.store.fail(job.id, str(exc))
        else:
            if not self._stopping:
                self.store.set_stage(job.id, "checking")
                view = build_view(facts_from(doc, form))
                if not self._stopping:
                    self.store.finish(job.id, view)

        if self._stopping or self.store.paused or not self.store.has_queued():
            self._unload_model()
        return not self._stopping

    def _run_loop(self) -> None:
        while not self._stopping:
            if self.step():
                continue
            self._wake_event.wait(timeout=0.2)
            self._wake_event.clear()
        self._unload_model()

    def wake(self) -> None:
        self._wake_event.set()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopping = False
        self._thread = threading.Thread(target=self._run_loop, name="ingest-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping = True
        self._unload_model()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
