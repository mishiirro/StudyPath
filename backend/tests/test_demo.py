import socket

import pytest
from fastapi.testclient import TestClient

from backend import demo, launcher


def test_demo_serves_frontend_assets_and_api_from_one_origin(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<script src="/assets/main.js"></script>', encoding="utf-8")
    (dist / "assets" / "main.js").write_text("console.log('StudyPath')", encoding="utf-8")

    with TestClient(demo.create_demo_app(dist, db_path=tmp_path / "test.sqlite3")) as client:
        homepage = client.get("/")
        assert homepage.status_code == 200 and 'src="/assets/main.js"' in homepage.text
        assert "StudyPath" in client.get("/assets/main.js").text
        assert len(client.get("/api/v1/datasets").json()["datasets"]) == 2
        report = client.get("/api/v1/experiments").json()
        assert report["status"] == "ready" and len(report["report"]["runs"]) == 36
        assert client.get("/api/v1/unknown").status_code == 404


def test_demo_skips_an_occupied_port(monkeypatch):
    with socket.socket() as occupied, socket.socket() as available:
        occupied.bind((demo.HOST, 0))
        occupied.listen()
        available.bind((demo.HOST, 0))
        next_port = available.getsockname()[1]
        monkeypatch.setattr(demo, "DEMO_PORTS", (occupied.getsockname()[1], next_port))
        available.close()
        with demo.reserve_port() as listener:
            assert listener.getsockname() == (demo.HOST, next_port)


def test_launcher_serializes_dependency_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    with launcher.launch_lock():
        with pytest.raises(RuntimeError, match="StudyPath уже"):
            with launcher.launch_lock():
                pytest.fail("Concurrent launch acquired the lock")
    with launcher.launch_lock():
        assert (tmp_path / ".venv" / ".studypath-launch.lock").is_file()
