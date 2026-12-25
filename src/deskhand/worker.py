"""Drafts replies in the background, one request at a time."""

import logging
import threading

from .agent import Agent
from .llm import ModelError
from .store import Conflict, Store

log = logging.getLogger("deskhand")


class Worker:
    def __init__(self, store: Store, agent: Agent) -> None:
        self.store = store
        self.agent = agent
        self._wake = threading.Event()
        self._stopping = False
        self._thread = threading.Thread(target=self._loop, name="deskhand-worker", daemon=True)

    def start(self) -> None:
        self.store.release_unfinished()
        self._thread.start()

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        self._thread.join(timeout=5)

    def wake(self) -> None:
        self._wake.set()

    def work_once(self) -> bool:
        """Handles one waiting request. Returns False when there is none."""
        request = self.store.claim()
        if request is None:
            return False
        try:
            draft, run = self.agent.draft(request)
            self.store.finish(request, draft, run)
        except Conflict:
            log.warning("%s changed while it was being drafted", request.id)
        except Exception as error:
            # One bad request must not stop the queue.
            known = isinstance(error, ModelError)
            log.error("%s failed: %s", request.id, error if known else type(error).__name__, exc_info=not known)
            self.store.fail(request, str(error) if known else "Something went wrong while drafting.")
        return True

    def _loop(self) -> None:
        while not self._stopping:
            self._wake.clear()
            try:
                while not self._stopping and self.work_once():
                    pass
            except Exception:
                log.exception("the worker hit a problem and will try again")
            self._wake.wait(timeout=30)
