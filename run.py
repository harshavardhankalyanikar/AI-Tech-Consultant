"""One-command launcher starting Task 1, Task 2, Task 3, and the Unified Web UI."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent
load_dotenv(ROOT_DIR / ".env")


def _npx_cmd() -> str:
    return shutil.which("npx.cmd") or shutil.which("npx") or "npx"


def _npm_cmd() -> str:
    return shutil.which("npm.cmd") or shutil.which("npm") or "npm"


def wait_healthy(url: str, name: str, timeout_sec: float = 45.0) -> bool:
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code == 200:
                print(f"[OK] {name} healthy at {url}")
                return True
        except Exception:
            pass
        time.sleep(0.4)
    print(f"[WARN] {name} did not respond within {timeout_sec}s at {url}")
    return False


def main() -> None:
    t1_port = os.getenv("TASK1_PORT", "8001")
    t2_port = os.getenv("TASK2_PORT", "8002")
    t3_port = os.getenv("TASK3_PORT", "8003")
    ui_port = os.getenv("PORT") or os.getenv("UI_PORT", "3000")

    ui_client_js = ROOT_DIR / "ui" / "dist" / "client.js"
    if not (os.getenv("SKIP_UI_BUILD") == "1" and ui_client_js.exists()):
        print("Building UI TypeScript client...")
        subprocess.run([_npm_cmd(), "run", "build:client"], cwd=str(ROOT_DIR / "ui"), check=True)

    task2_dist = ROOT_DIR / "task2-inbox-agent" / "dist" / "index.js"
    ui_dist = ROOT_DIR / "ui" / "dist" / "server.js"
    task2_cmd = (
        ["node", "dist/index.js"]
        if (os.getenv("USE_COMPILED_JS") == "1" and task2_dist.exists())
        else [_npx_cmd(), "tsx", "src/index.ts"]
    )
    ui_cmd = (
        ["node", "dist/server.js"]
        if (os.getenv("USE_COMPILED_JS") == "1" and ui_dist.exists())
        else [_npx_cmd(), "tsx", "src/server.ts"]
    )

    procs: list[subprocess.Popen] = []

    def _handle_sigterm(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_sigterm)

    try:
        print("Starting Task 1 (Knowledge Brain - Python)...")
        procs.append(
            subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", t1_port],
                cwd=str(ROOT_DIR / "task1-knowledge-brain"),
            )
        )
        wait_healthy(f"http://127.0.0.1:{t1_port}/health", "Task 1 Knowledge Brain")

        print("Starting Task 2 (Inbox Agent - TypeScript)...")
        procs.append(
            subprocess.Popen(
                task2_cmd,
                cwd=str(ROOT_DIR / "task2-inbox-agent"),
            )
        )
        wait_healthy(f"http://127.0.0.1:{t2_port}/health", "Task 2 Inbox Agent")

        print("Starting Task 3 (Meeting to Scope - Python)...")
        procs.append(
            subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", t3_port],
                cwd=str(ROOT_DIR / "task3-meeting-to-scope"),
            )
        )
        wait_healthy(f"http://127.0.0.1:{t3_port}/health", "Task 3 Meeting to Scope")

        print("Starting Unified UI...")
        procs.append(
            subprocess.Popen(
                ui_cmd,
                cwd=str(ROOT_DIR / "ui"),
            )
        )
        wait_healthy(f"http://127.0.0.1:{ui_port}/health", "Unified Web UI")

        print(f"\nAll services running! Open http://127.0.0.1:{ui_port} in your browser. Press Ctrl+C to stop.\n")
        while True:
            time.sleep(1.0)
            for p in procs:
                if p.poll() is not None:
                    raise RuntimeError(f"Child process exited unexpectedly with code {p.returncode}")
    except KeyboardInterrupt:
        print("\nShutting down all services...")
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()


if __name__ == "__main__":
    main()
