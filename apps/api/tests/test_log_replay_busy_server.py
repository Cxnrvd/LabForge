"""The log loader sends documents again when Elasticsearch is busy, and stops when that cannot help."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

import labforge_core

ENTRYPOINT = Path(labforge_core.__file__).parent / "docker_roles" / "log-replay" / "entrypoint.py"
PAIRS = [(json.dumps({"index": {"_index": "logs", "_id": str(i)}}), json.dumps({"n": i})) for i in range(5)]


@pytest.fixture
def loader(monkeypatch: pytest.MonkeyPatch):
    spec = importlib.util.spec_from_file_location("log_replay_entrypoint", ENTRYPOINT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    return module


def server(loader, monkeypatch: pytest.MonkeyPatch, answers: list):
    """A pretend Elasticsearch. Each answer is an HTTP status, or {document id: item status}."""
    asked: list[list[str]] = []

    def http(_method, _url, body=None, _headers=None, timeout=120):
        ids = [json.loads(line)["index"]["_id"] for line in body.decode().splitlines()[::2]]
        asked.append(ids)
        answer = answers.pop(0) if answers else {}
        if isinstance(answer, int):
            return answer, b"busy"
        items = [
            {"index": {"_id": i, "status": answer[i], "error": {"type": "refused", "reason": f"why {i}"}}}
            if i in answer else {"index": {"_id": i, "status": 201}}
            for i in ids
        ]
        return 200, json.dumps({"errors": bool(answer), "items": items}).encode()

    monkeypatch.setattr(loader, "http", http)
    return asked


def test_only_refused_documents_are_sent_again(loader, monkeypatch) -> None:
    asked = server(loader, monkeypatch, [{"1": 503, "3": 429}, {"3": 503}])
    loader.send_bulk(PAIRS)
    assert asked == [["0", "1", "2", "3", "4"], ["1", "3"], ["3"]]


def test_no_answer_and_server_errors_are_tried_again(loader, monkeypatch) -> None:
    asked = server(loader, monkeypatch, [0, 503])
    loader.send_bulk(PAIRS)
    assert len(asked) == 3


def test_a_document_that_can_never_be_taken_ends_the_load_with_its_reason(loader, monkeypatch) -> None:
    asked = server(loader, monkeypatch, [{"1": 503, "4": 400}])
    with pytest.raises(SystemExit, match="why 4"):
        loader.send_bulk(PAIRS)
    assert len(asked) == 1


def test_a_server_that_stays_busy_ends_the_load(loader, monkeypatch) -> None:
    asked = server(loader, monkeypatch, [503] * 100)
    with pytest.raises(SystemExit, match="after 20 tries"):
        loader.send_bulk(PAIRS)
    assert len(asked) == loader.TRIES
