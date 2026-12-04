"""Prepare a downloaded copy of StudyPath and launch the local application."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import venv
from contextlib import contextmanager
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def launch_lock():
    directory = ROOT / ".venv"
    directory.mkdir(exist_ok=True)
    with (directory / ".studypath-launch.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("StudyPath уже запускается или работает из этой папки.") from error
        yield


def find_npm() -> str:
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not node or not npm:
        raise RuntimeError("Установите Node.js 22.12 или новее с npm, затем снова запустите StudyPath.")
    version = subprocess.check_output([node, "--version"], text=True).strip()
    major, minor = (int(part) for part in version.removeprefix("v").split(".")[:2])
    if (major, minor) < (22, 12):
        raise RuntimeError(f"Нужен Node.js 22.12 или новее. Установлена версия {version}.")
    return npm


def prepare_python() -> Path:
    environment = ROOT / ".venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print("Создаём локальное окружение Python…", flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    version_check = subprocess.run(
        [python, "-c", "import sys; sys.exit(sys.version_info[:2] != (3, 12))"],
        check=False,
    )
    if version_check.returncode:
        raise RuntimeError("Окружение .venv должно использовать Python 3.12. Переименуйте старое окружение и запустите снова.")

    requirements = ROOT / "backend" / "requirements.txt"
    revision = hashlib.sha256(requirements.read_bytes()).hexdigest()
    stamp = environment / ".studypath-requirements"
    if not stamp.is_file() or stamp.read_text(encoding="ascii") != revision:
        print("Устанавливаем зависимости Python…", flush=True)
        subprocess.run(
            [python, "-m", "pip", "--disable-pip-version-check", "--no-input", "install", "-r", requirements],
            cwd=ROOT,
            check=True,
        )
        stamp.write_text(revision, encoding="ascii")
    return python


def build_frontend(npm: str):
    frontend = ROOT / "frontend"
    modules = frontend / "node_modules"
    stamp = modules / ".studypath-dependencies"
    revision = hashlib.sha256(
        (frontend / "package.json").read_bytes() + (frontend / "package-lock.json").read_bytes()
    ).hexdigest()
    vite = modules / "vite" / "bin" / "vite.js"
    if not vite.is_file() or not stamp.is_file() or stamp.read_text(encoding="ascii") != revision:
        print("Устанавливаем зависимости интерфейса…", flush=True)
        subprocess.run(
            [npm, "ci", "--include=dev", "--no-audit", "--no-fund"],
            cwd=frontend,
            check=True,
        )
        stamp.write_text(revision, encoding="ascii")

    print("Собираем интерфейс StudyPath…", flush=True)
    subprocess.run(
        [npm, "run", "build"],
        cwd=frontend,
        env={**os.environ, "VITE_API_MODE": "http", "VITE_API_BASE_URL": "/api/v1"},
        check=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Запуск StudyPath")
    parser.add_argument("--no-browser", action="store_true", help="запустить сервер и вывести адрес в консоль")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error("Для запуска необходим Python 3.12")

    try:
        with launch_lock():
            npm = find_npm()
            python = prepare_python()
            build_frontend(npm)
            command = [python, "-m", "backend.demo"]
            if args.no_browser:
                command.append("--no-browser")
            return subprocess.call(command, cwd=ROOT)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Не удалось запустить StudyPath — {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
