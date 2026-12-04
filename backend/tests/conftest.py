from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app

API = "/api/v1"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.sqlite3")) as client:
        yield client


def new_session(client, budget=35, *, dataset="base-a-d", profile="preset", request_id=None):
    response = client.post(f"{API}/sessions", json={
        "request_id": request_id or str(uuid4()),
        "dataset_id": dataset, "profile": profile, "budget_minutes": budget,
    })
    assert response.status_code == 201, response.text
    view = response.json()
    return f"{API}/sessions/{view['session_id']}", view


def mutation(view, **fields):
    return {"request_id": str(uuid4()), "expected_revision": view["revision"], **fields}


def task_answer(client, url, view, answer, *, topic="B", kind="lesson"):
    task = client.get(f"{url}/{kind}/tasks/{topic}")
    assert task.status_code == 200, task.text
    return mutation(view, task_id=task.json()["task_id"], answer=answer)
