# -*- coding: utf-8 -*-
"""WPT Pad V1.0 portable launcher.

Double-click ``WPT Pad.exe`` (or run this file) to:
1. locate ANSYS Electronics Desktop and its CPython (auto scan + manual folder pick),
2. start ``wpt_bridge.py`` on the first free port (8765..8785),
3. open the default browser at the bridge URL,
4. stop the bridge process tree when the launcher is closed.

Data (logs, jobs, AEDT cache) goes to ``%LOCALAPPDATA%\\WPT Pad`` unless
``WPT_DATA_DIR`` / ``--data-dir`` overrides it.  No AEDT files are bundled.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_NAME = "WPT Pad"
VERSION = "1.0"
PORTS = list(range(8765, 8786))
START_TIMEOUT_S = 180.0


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def default_data_dir() -> Path:
    override = os.environ.get("WPT_DATA_DIR")
    if override:
        return Path(os.path.expandvars(os.path.expanduser(override)))
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME


def ensure_data_dirs(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in ("logs", "jobs_2d", "jobs_3d", "jobs_thermal", "simulation_outputs"):
        (data_dir / name).mkdir(parents=True, exist_ok=True)


def health(port: int, timeout: float = 1.5):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def port_listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def bridge_detect(port: int, timeout: float = 5.0):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/detect" % port, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def find_existing_bridge(data_dir: Path | None = None) -> int | None:
    for port in PORTS:
        data = health(port)
        if not data or not data.get("ok"):
            continue
        det = bridge_detect(port)
        if not det or not det.get("pyaedt"):
            continue
        outdir = det.get("outdir")
        if data_dir and outdir:
            try:
                if Path(outdir).resolve() != (data_dir / "jobs_2d").resolve():
                    continue
            except OSError:
                continue
        return port
    return None


def pick_port(preferred: int | None = None) -> int:
    if preferred:
        if preferred not in PORTS:
            PORTS.insert(0, preferred)
        if not port_listening(preferred):
            return preferred
    for port in PORTS:
        if not port_listening(port):
            return port
    raise RuntimeError("端口 8765–8785 都被占用，请关闭其它 WPT/ANSYS 服务后重试。")


def detect_aedt(roots=None, refresh=False):
    import wpt_find_aedt
    return wpt_find_aedt.find_aedt(extra_roots=roots or [], refresh=refresh)


def start_bridge(python_exe: str, port: int, data_dir: Path):
    bridge = app_dir() / "wpt_bridge.py"
    if not bridge.is_file():
        raise FileNotFoundError("缺少 wpt_bridge.py：%s" % bridge)
    if not Path(python_exe).is_file():
        raise FileNotFoundError("AEDT Python 不存在：%s" % python_exe)
    log_path = data_dir / "logs" / ("bridge_%d.log" % port)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["WPT_DATA_DIR"] = str(data_dir)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    log = open(log_path, "ab", buffering=0)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [python_exe, str(bridge), str(port)],
        cwd=str(log_path.parent), env=env,
        stdout=log, stderr=subprocess.STDOUT,
        creationflags=flags, close_fds=True,
    )
    return proc, log_path, log


def stop_bridge(proc) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=8)
    except Exception:
        pass


def wait_ready(proc, port: int, on_tick=None) -> dict:
    deadline = time.time() + START_TIMEOUT_S
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError("桥接进程已退出（exit=%s），请查看日志。" % proc.returncode)
        data = health(port)
        if data and data.get("ok"):
            return data
        if on_tick:
            on_tick()
        time.sleep(0.6)
    raise TimeoutError("桥接启动超时（%.0f s），请查看日志。" % START_TIMEOUT_S)


def open_page(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass


def start_static_bridge(port: int, data_dir: Path):
    """Parse-only HTTP server used when AEDT is not available.

    It serves the designer HTML and materials, answers /health and /detect,
    and returns a clear JSON error for every solve request.
    """
    root = app_dir()
    outdir = str(data_dir / "jobs_2d")

    class Handler(BaseHTTPRequestHandler):
        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _file(self, name: str, ctype: str):
            path = root / name
            try:
                body = path.read_bytes()
            except OSError:
                return self._json({"error": "%s not found" % name}, 404)
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/health":
                return self._json({"ok": True, "busy": False, "job_active": False,
                                   "mode": "static", "t": time.strftime("%H:%M:%S")})
            if path == "/detect":
                return self._json({
                    "found": False, "version": "2025 R2", "root": "", "exe": "",
                    "drive": "", "ok": True, "pyaedt": False, "outdir": outdir,
                    "mode": "static",
                    "note": "未检测到 AEDT，当前仅解析计算；2D/3D/热求解需要 AEDT。",
                })
            if path in ("/", "/index.html", "/wpt-pad-designer.html"):
                return self._file("wpt-pad-designer.html", "text/html; charset=utf-8")
            if path == "/materials.json":
                return self._file("materials.json", "application/json; charset=utf-8")
            if path == "/favicon.ico":
                return self._json({}, 404)
            return self._json({"error": "not found: %s" % path}, 404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                try:
                    self.rfile.read(length)
                except OSError:
                    pass
            return self._json({
                "error": "未检测到 AEDT，当前为解析模式。2D/3D/热求解需要安装 ANSYS AEDT 及其许可证。",
                "mode": "static",
            }, 503)

        def log_message(self, fmt, *args):
            return

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, thread


def acquire_single_instance():
    if os.name != "nt":
        return True
    try:
        import ctypes
        handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\WPT_Pad_Launcher_V1")
        if not handle:
            return True
        if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return None
        return handle
    except Exception:
        return True


def read_runtime(data_dir: Path) -> dict:
    try:
        return json.loads((data_dir / "launcher.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_runtime(data_dir: Path, payload: dict) -> None:
    try:
        (data_dir / "launcher.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def clear_runtime(data_dir: Path) -> None:
    try:
        (data_dir / "launcher.json").unlink()
    except OSError:
        pass


class LauncherApp:
    def __init__(self, data_dir: Path, roots, port_pref, no_browser=False):
        import tkinter as tk
        from tkinter import ttk, messagebox, filedialog

        self.tk = tk
        self.ttk = ttk
        self.messagebox = messagebox
        self.filedialog = filedialog
        self.data_dir = data_dir
        self.roots = list(roots)
        self.port_pref = port_pref
        self.no_browser = no_browser
        self.proc = None
        self.log = None
        self.url = None
        self.port = None
        self.spawned = False
        self.static_server = None
        self.static_mode = False
        self.busy = False

        self.root = tk.Tk()
        self.root.title("%s V%s" % (APP_NAME, VERSION))
        self.root.geometry("560x300")
        self.root.minsize(520, 280)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        frm = ttk.Frame(self.root, padding=14)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="%s V%s" % (APP_NAME, VERSION),
                  font=("Microsoft YaHei UI", 15, "bold")).pack(anchor="w")
        self.status = ttk.Label(frm, text="正在检查 AEDT…", wraplength=520)
        self.status.pack(anchor="w", pady=(8, 2))
        self.aedt_lbl = ttk.Label(frm, text="AEDT：未检测", wraplength=520, foreground="#555")
        self.aedt_lbl.pack(anchor="w", pady=2)
        self.data_lbl = ttk.Label(frm, text="数据目录：%s" % data_dir, wraplength=520, foreground="#555")
        self.data_lbl.pack(anchor="w", pady=2)

        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(12, 0))
        self.open_btn = ttk.Button(btns, text="打开页面", command=self.open_clicked, state="disabled")
        self.open_btn.pack(side="left")
        self.retry_btn = ttk.Button(btns, text="重新检测", command=self.boot)
        self.retry_btn.pack(side="left", padx=8)
        ttk.Button(btns, text="日志目录", command=self.open_logs).pack(side="left")
        ttk.Button(btns, text="退出", command=self.on_close).pack(side="right")

        self.root.after(200, self._drain)
        self.root.after(50, self.boot)
        self.queue = []

    # --- UI helpers -------------------------------------------------
    def set_status(self, text, color=None):
        self.queue.append(("status", text, color))

    def _drain(self):
        while self.queue:
            kind, *args = self.queue.pop(0)
            if kind == "status":
                text, color = args
                self.status.configure(text=text)
                if color:
                    self.status.configure(foreground=color)
            elif kind == "ready":
                url, port = args[0], args[1]
                static = bool(args[2]) if len(args) > 2 else False
                self.url, self.port = url, port
                self.static_mode = static
                self.open_btn.configure(state="normal")
                if static:
                    self.set_status("仅解析模式：未找到可用的 AEDT/PyAEDT。\n%s" % url, "#b54708")
                else:
                    self.set_status("桥接已就绪：%s" % url, "#1a7f37")
                if not self.no_browser:
                    open_page(url)
            elif kind == "aedt":
                info = args[0]
                self.aedt_lbl.configure(
                    text="AEDT：%s · %s\nPython：%s" % (
                        info.get("version", "?"), info.get("root", ""),
                        info.get("python") or "未找到"))
            elif kind == "error":
                self.set_status(args[0], "#b42318")
                self.busy = False
                self.retry_btn.configure(state="normal")
        self.root.after(200, self._drain)

    def open_logs(self):
        try:
            os.startfile(str(self.data_dir / "logs"))
        except Exception as e:
            self.messagebox.showerror("打开日志目录失败", str(e))

    def open_clicked(self):
        if self.url:
            open_page(self.url)

    # --- boot / cleanup ---------------------------------------------
    def boot(self):
        if self.busy:
            return
        self.busy = True
        self.open_btn.configure(state="disabled")
        self.retry_btn.configure(state="disabled")
        self.set_status("正在检查 AEDT 与端口…", "#555")
        threading.Thread(target=self._boot_worker, daemon=True).start()

    def _boot_worker(self):
        try:
            existing = find_existing_bridge(self.data_dir)
            if existing:
                self.port = existing
                self.spawned = False
                info = detect_aedt(self.roots)
                if info:
                    self.queue.append(("aedt", info))
                self.queue.append(("ready", "http://127.0.0.1:%d/" % existing, existing))
                self.busy = False
                return

            info = detect_aedt(self.roots)
            if info:
                self.queue.append(("aedt", info))
            if not info or not info.get("python") or not info.get("pyaedt"):
                self._start_static()
                return
            self.set_status("正在启动桥接（首次启动需初始化 AEDT，最长 180 s）…", "#555")
            port = pick_port(self.port_pref)
            self.port = port
            self.proc, log_path, self.log = start_bridge(info["python"], port, self.data_dir)
            self.spawned = True
            write_runtime(self.data_dir, {
                "pid": self.proc.pid, "port": port,
                "url": "http://127.0.0.1:%d/" % port,
                "started": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            wait_ready(self.proc, port, on_tick=lambda: None)
            self.queue.append(("ready", "http://127.0.0.1:%d/" % port, port))
            self.busy = False
        except Exception as e:
            self.queue.append(("error", "%s\n日志：%s" % (e, self.data_dir / "logs")))
            self._cleanup_spawned()

    def _start_static(self):
        port = pick_port(self.port_pref)
        self.port = port
        self.static_server, _ = start_static_bridge(port, self.data_dir)
        self.static_mode = True
        write_runtime(self.data_dir, {
            "pid": None, "port": port, "mode": "static",
            "url": "http://127.0.0.1:%d/" % port,
            "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        self.queue.append(("ready", "http://127.0.0.1:%d/" % port, port, True))
        self.busy = False

    def _cleanup_spawned(self):
        if self.static_server is not None:
            try:
                self.static_server.shutdown()
                self.static_server.server_close()
            except Exception:
                pass
            self.static_server = None
        if self.spawned and self.proc is not None:
            stop_bridge(self.proc)
            self.proc = None
            self.spawned = False
            clear_runtime(self.data_dir)
        elif self.static_mode:
            clear_runtime(self.data_dir)
            self.static_mode = False

    def on_close(self):
        try:
            self._cleanup_spawned()
        finally:
            try:
                self.root.destroy()
            except Exception:
                pass

    def run(self):
        self.root.mainloop()


def run_headless(args, data_dir: Path) -> int:
    existing = find_existing_bridge(data_dir)
    if existing:
        print("WPT Pad already running: http://127.0.0.1:%d/" % existing)
        if not args.no_browser:
            open_page("http://127.0.0.1:%d/" % existing)
        return 0
    info = detect_aedt(args.root, refresh=args.refresh_aedt)
    if not info or not info.get("python") or not info.get("pyaedt"):
        port = pick_port(args.port)
        srv, _ = start_static_bridge(port, data_dir)
        print("AEDT/PyAEDT not available: parse-only mode")
        print("Bridge: http://127.0.0.1:%d/  (static)" % port)
        if not args.no_browser:
            open_page("http://127.0.0.1:%d/" % port)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Stopping…")
        finally:
            srv.shutdown()
            srv.server_close()
        return 0
    print("AEDT  :", info.get("version"), info.get("root"))
    print("Python:", info.get("python"))
    port = pick_port(args.port)
    proc, log_path, log = start_bridge(info["python"], port, data_dir)
    print("Bridge: http://127.0.0.1:%d/  (log: %s)" % (port, log_path))
    try:
        wait_ready(proc, port)
        if not args.no_browser:
            open_page("http://127.0.0.1:%d/" % port)
        print("Ready. Press Ctrl+C to stop.")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping…")
    except Exception as e:
        print("ERROR:", e)
        return 1
    finally:
        stop_bridge(proc)
        log.close()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="WPT Pad V1.0 launcher")
    ap.add_argument("--root", action="append", default=[], help="AEDT root (v252 or AnsysEM dir)")
    ap.add_argument("--port", type=int, default=None, help="preferred port")
    ap.add_argument("--data-dir", default=None, help="override data directory")
    ap.add_argument("--no-gui", action="store_true", help="headless mode for testing")
    ap.add_argument("--no-browser", action="store_true", help="do not open browser")
    ap.add_argument("--refresh-aedt", action="store_true", help="ignore AEDT cache")
    ap.add_argument("--check", action="store_true", help="print AEDT detection JSON and exit")
    args = ap.parse_args(argv)

    data_dir = Path(args.data_dir) if args.data_dir else default_data_dir()
    ensure_data_dirs(data_dir)

    if args.check:
        info = detect_aedt(args.root, refresh=args.refresh_aedt)
        print(json.dumps({"data_dir": str(data_dir), "aedt": info or {}}, ensure_ascii=False, indent=2))
        return 0 if info and info.get("python") and info.get("pyaedt") else 2

    if args.no_gui:
        return run_headless(args, data_dir)

    mutex = acquire_single_instance()
    if mutex is None:
        rt = read_runtime(data_dir)
        url = rt.get("url")
        if url:
            open_page(url)
        return 0

    try:
        import tkinter  # noqa: F401
    except Exception as e:
        print("Tkinter unavailable: %s" % e)
        return 1
    app = LauncherApp(data_dir, args.root, args.port, args.no_browser)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
