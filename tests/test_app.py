import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from conftest import ROOT, Script
from fastapi.testclient import TestClient

from deskhand.agent import Agent
from deskhand.api import create_app
from deskhand.evals import run_evals
from deskhand.llm import KeywordModel
from deskhand.models import NewRequest
from deskhand.store import NotFound, Store, parse_article
from deskhand.worker import Worker

NEW = {"sender": "noah@lakeside.example", "subject": "Lost badge", "body": "I lost my badge."}


@pytest.fixture
def client(store: Store) -> Iterator[TestClient]:
    with TestClient(create_app(store, KeywordModel())) as client:
        yield client


def wait_ready(client: TestClient, request_id: str) -> dict[str, Any]:
    for _ in range(100):
        data: dict[str, Any] = client.get(f"/api/requests/{request_id}").json()
        if data["status"] not in ("new", "drafting"):
            return data
        time.sleep(0.02)
    raise AssertionError("no draft in time")


def test_from_request_to_sent_reply(client: TestClient, store: Store) -> None:
    request_id = client.post("/api/requests", json=NEW).json()["id"]
    ready = wait_ready(client, request_id)
    assert ready["status"] == "ready"
    assert ready["draft"]["sources"] == ["badge"]
    assert store.outbox() == []

    approval = {"version": ready["version"], "team": "accounts", "priority": "high", "reply": "Hello Noah"}
    done = client.post(f"/api/requests/{request_id}/approve", json=approval)
    assert done.json()["status"] == "approved"
    assert done.json()["decision"]["edited"] is True
    [mail] = store.outbox()
    assert (mail["recipient"], mail["body"]) == ("noah@lakeside.example", "Hello Noah")

    assert client.post(f"/api/requests/{request_id}/approve", json=approval).status_code == 409
    assert len(store.outbox()) == 1
    assert client.get("/api/summary").json()["approved"] == 1


def test_only_one_of_many_approvals_wins(client: TestClient, store: Store) -> None:
    request_id = client.post("/api/requests", json=NEW).json()["id"]
    version = wait_ready(client, request_id)["version"]
    body = {"version": version, "team": "accounts", "priority": "high", "reply": "Hi"}
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(lambda _: client.post(f"/api/requests/{request_id}/approve", json=body).status_code, range(8))
        )
    assert sorted(codes) == [200] + [409] * 7
    assert len(store.outbox()) == 1


def test_rejecting_sends_nothing(client: TestClient, store: Store) -> None:
    request_id = client.post("/api/requests", json=NEW).json()["id"]
    version = wait_ready(client, request_id)["version"]
    result = client.post(f"/api/requests/{request_id}/reject", json={"version": version, "reason": "I will call"})
    assert result.json()["status"] == "manual"
    assert store.outbox() == []


def test_bad_input(client: TestClient) -> None:
    assert client.post("/api/requests", json={**NEW, "sender": "nobody"}).status_code == 422
    assert client.post("/api/requests", json={**NEW, "sender": "a@b.ch\nBcc: all@b.ch"}).status_code == 422
    assert client.post("/api/requests", json={**NEW, "body": "  "}).status_code == 422
    assert client.get("/api/requests/R-1 OR 1=1").status_code == 404


def test_staff_pages_need_the_token(store: Store) -> None:
    with TestClient(create_app(store, KeywordModel(), token="secret")) as client:
        assert client.post("/api/requests", json=NEW).status_code == 201
        assert client.get("/api/requests").status_code == 401
        assert client.get("/api/requests", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/api/requests", headers={"Authorization": "Bearer secret"}).status_code == 200


def test_a_failure_is_shown_and_can_be_retried(store: Store) -> None:
    store.add(NewRequest(**NEW))
    broken = Worker(store, Agent(store, Script()))
    assert broken.work_once()
    failed = store.get("R-1")
    assert failed.status == "failed" and failed.error
    store.retry("R-1", failed.version)
    assert Worker(store, Agent(store, KeywordModel())).work_once()
    assert store.get("R-1").status == "ready"


def test_work_under_way_survives_a_restart(store: Store) -> None:
    store.add(NewRequest(**NEW))
    assert store.claim() is not None
    assert store.claim() is None
    store.release_unfinished()
    assert store.claim() is not None


def test_articles_are_replaced_and_checked(store: Store, tmp_path: Path) -> None:
    folder = tmp_path / "articles"
    folder.mkdir()
    (folder / "one.md").write_text("# One\nTeam: office\n\nText")
    assert store.load_articles(folder) == 1
    with pytest.raises(NotFound):
        store.article("badge")
    (folder / "two.md").write_text("no title")
    with pytest.raises(ValueError, match=r"two\.md"):
        parse_article(folder / "two.md")


def test_evals_run(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_evals(ROOT / "evals/cases.toml", ROOT / "knowledge", KeywordModel())
    assert "right team" in capsys.readouterr().out
