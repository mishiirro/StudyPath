"""Serve the built StudyPath interface and its API on the same local address."""

import argparse
import socket
import time
import webbrowser
from pathlib import Path
from threading import Thread

import uvicorn
from fastapi.staticfiles import StaticFiles

from .catalog import ROOT
from .main import create_app


HOST = "127.0.0.1"
DEMO_PORTS = range(8765, 8775)


def create_demo_app(dist: Path = ROOT / "frontend" / "dist", db_path: Path | None = None):
    if not (dist / "index.html").is_file():
        raise RuntimeError("Интерфейс ещё не собран. Запустите run.bat в корне StudyPath.")
    app = create_app(db_path=db_path)
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


def reserve_port() -> socket.socket:
    for port in DEMO_PORTS:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind((HOST, port))
            listener.listen()
        except OSError:
            listener.close()
            continue
        return listener
    raise RuntimeError("Локальные порты 8765–8774 заняты. Закройте предыдущие окна StudyPath и попробуйте снова.")


def open_when_ready(server: uvicorn.Server, url: str):
    while not server.started and not server.should_exit:
        time.sleep(0.1)
    if server.started:
        webbrowser.open(url)


def main() -> int:
    parser = argparse.ArgumentParser(description="Локальный сервер StudyPath")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    try:
        app = create_demo_app()
        with reserve_port() as listener:
            port = listener.getsockname()[1]
            url = f"http://{HOST}:{port}/"
            print(f"StudyPath — {url}", flush=True)
            server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port))
            if not args.no_browser:
                Thread(target=open_when_ready, args=(server, url), daemon=True).start()
            server.run(sockets=[listener])
            return 0 if server.started else 1
    except RuntimeError as error:
        parser.exit(1, f"{error}\n")
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
