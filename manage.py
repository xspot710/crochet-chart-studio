"""Optional macOS background service for the local chart generator."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVICE_ID = "crochet-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
RUNTIME = ROOT / ".runtime"


def health(port: int) -> dict | None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=2) as response:
            data = json.load(response)
        if isinstance(data, dict) and data.get("service") == SERVICE_ID and data.get("status") == "ok":
            return data
    except (OSError, ValueError, urllib.error.URLError):
        pass
    return None


def label(port: int) -> str:
    return f"local.{SERVICE_ID}.{port}"


def launchctl(*args: str) -> subprocess.CompletedProcess:
    command = shutil.which("launchctl", path=os.defpath)
    if command is None:
        raise RuntimeError("找不到 launchctl。請改在終端執行 python app.py。")
    return subprocess.run([command, *args], capture_output=True, text=True, timeout=10)


def start(port: int) -> None:
    if health(port):
        return  # Do not spawn duplicate servers on repeated double-clicks.
    with socket.socket() as connection:
        connection.settimeout(1)
        if connection.connect_ex(("127.0.0.1", port)) == 0:
            raise RuntimeError(f"連接埠 {port} 已被其他程式使用，請改用 --port 指定其他連接埠。")
    if sys.platform != "darwin":
        raise RuntimeError("背景啟動器目前支援 macOS；其他系統請執行 python app.py，並保持終端開啟。")
    python = ROOT / ".venv" / "bin" / "python"
    if not python.exists():
        raise RuntimeError("找不到 .venv，請依 README 安裝 Python 環境。")
    RUNTIME.mkdir(exist_ok=True)
    # Remove only this project's stale job, never an unrelated process.
    if launchctl("list", label(port)).returncode == 0:
        removed = launchctl("remove", label(port))
        if removed.returncode:
            raise RuntimeError("無法清除先前的服務：" + removed.stderr.strip())
    log = str(RUNTIME / "server.log")
    result = launchctl("submit", "-l", label(port), "-o", log, "-e", log, "--",
                       str(python), "-u", str(ROOT / "app.py"), "--port", str(port))
    if result.returncode:
        raise RuntimeError("無法啟動背景服務：" + (result.stderr or result.stdout).strip())
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if health(port):
            return
        time.sleep(.2)
    raise RuntimeError(f"服務未能就緒，請查看 {log}。")


def stop(port: int) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("請在執行 app.py 的終端按 Ctrl+C 停止服務。")
    if launchctl("list", label(port)).returncode != 0:
        if health(port):
            raise RuntimeError("服務由其他終端啟動，請到該終端按 Ctrl+C。")
        return
    result = launchctl("remove", label(port))
    if result.returncode:
        raise RuntimeError("無法停止背景服務：" + result.stderr.strip())
    deadline = time.monotonic() + 5
    while health(port):
        if time.monotonic() > deadline:
            raise RuntimeError("停止服務尚未完成，請稍後檢查狀態。")
        time.sleep(.1)


def main() -> int:
    parser = argparse.ArgumentParser(description="一格一針本機服務管理")
    parser.add_argument("action", choices=("start", "stop", "status"), nargs="?", default="start")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="啟動後開啟瀏覽器")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("連接埠需介於 1024–65535。")
    try:
        if args.action == "start":
            start(args.port)
            url = f"http://127.0.0.1:{args.port}"
            print(f"一格一針已在背景執行：{url}\n可以關閉此終端視窗。")
            if args.open:
                webbrowser.open(url)
        elif args.action == "stop":
            stop(args.port)
            print("一格一針已停止。")
        else:
            data = health(args.port)
            print("一格一針正在執行。" if data else "一格一針尚未啟動。")
            return 0 if data else 1
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
