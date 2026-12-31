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

import wpt_projects

APP_NAME = "WPT Pad"
VERSION = "1.4.6"
DISPLAY_VERSION = "2026 R1.4.6"
# Bump when the bridge HTTP contract changes; old warm bridges must not be reused.
API_VERSION = 5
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


def _window_icon():
    p = app_dir() / "brand" / "wpt.ico"
    return str(p) if p.is_file() else None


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


def bridge_api_ok(data) -> bool:
    """True only for a bridge that speaks the current project-library contract."""
    if not isinstance(data, dict) or not data.get("ok"):
        return False
    try:
        return int(data.get("api_version") or 1) >= API_VERSION
    except (TypeError, ValueError):
        return False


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
        if not bridge_api_ok(data):
            continue
        adir = data.get("app_dir")
        if not adir:
            continue
        try:
            if Path(adir).resolve() != app_dir().resolve():
                continue
        except OSError:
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
    # First polls are quick (bridge usually binds in <1 s); back off after that.
    delays = (0.15, 0.3, 0.5)
    attempt = 0
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError("桥接进程已退出（exit=%s），请查看日志。" % proc.returncode)
        data = health(port)
        if bridge_api_ok(data):
            return data
        if on_tick:
            on_tick()
        time.sleep(delays[min(attempt, len(delays) - 1)])
        attempt += 1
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
    calib_cfg = {"addr": "172.16.5.78:8088"}

    def _calib_norm(addr):
        s = str(addr or "").strip()
        if s.lower().startswith("http://"):
            s = s[7:]
        elif s.lower().startswith("https://"):
            s = s[8:]
        return s.strip().strip("/")

    def _calib_addr():
        try:
            d = json.loads((data_dir / "calib_device.json").read_text(encoding="utf-8") or "{}")
            if d.get("addr"):
                calib_cfg["addr"] = _calib_norm(d["addr"])
        except Exception:
            pass
        return _calib_norm(calib_cfg["addr"])

    def _calib_addr_save(addr):
        calib_cfg["addr"] = _calib_norm(addr)
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / "calib_device.json").write_text(
                json.dumps({"addr": calib_cfg["addr"]}), encoding="utf-8")
        except Exception:
            pass

    def _calib_proxy(path, payload=None, timeout=5.0):
        addr = _calib_addr()
        if not addr:
            return {"ok": False, "connected": False, "error": "未配置定标设备地址"}
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request("http://" + addr + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            return {"ok": False, "connected": False,
                    "error": "定标设备连接失败（%s）：%s" % (addr, e)}

    class Handler(BaseHTTPRequestHandler):
        def _allowed_origins(self):
            port = self.server.server_address[1]
            return ("http://127.0.0.1:%d" % port, "http://localhost:%d" % port)

        def _origin_ok(self, write=False):
            origin = self.headers.get("Origin")
            if origin is None:                 # CLI / curl / same-origin navigation
                return True
            if origin in self._allowed_origins():
                return True
            if origin == "null" and not write:  # file:// read-only page
                return True
            return False

        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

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
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path == "/projects" or path.startswith("/projects/"):
                if not self._origin_ok(write=False):
                    return self._json({"ok": False, "error": "origin not allowed"}, 403)
                query = urllib.parse.parse_qs(parsed.query)
                code, obj = wpt_projects.dispatch("GET", path, query, None, data_dir)
                return self._json(obj, code)
            if path == "/calib/config":
                return self._json({"ok": True, "addr": _calib_addr()})
            if path == "/calib/state":
                return self._json(_calib_proxy("/api/state", timeout=4.0))
            if path == "/calib/records":
                qs = urllib.parse.parse_qs(parsed.query)
                lim = str((qs.get("limit") or ["50"])[0])
                return self._json(_calib_proxy("/api/records?limit=" + lim, timeout=6.0))
            if path == "/health":
                return self._json({"ok": True, "busy": False, "job_active": False,
                                   "api_version": API_VERSION,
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
            if path == "/vendor/docx.umd.js":
                return self._file("vendor/docx.umd.js", "application/javascript; charset=utf-8")
            if path == "/favicon.ico":
                return self._json({}, 404)
            return self._json({"error": "not found: %s" % path}, 404)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            length = int(self.headers.get("Content-Length") or 0)
            raw = b""
            if length:
                try:
                    raw = self.rfile.read(length)
                except OSError:
                    raw = b""
            if path == "/projects" or path.startswith("/projects/"):
                if not self._origin_ok(write=True):
                    return self._json({"ok": False, "error": "origin not allowed"}, 403)
                try:
                    body = json.loads(raw.decode("utf-8") or "{}")
                except Exception as exc:
                    return self._json({"ok": False, "error": "请求体解析失败: %s" % exc}, 400)
                query = urllib.parse.parse_qs(parsed.query)
                code, obj = wpt_projects.dispatch("POST", path, query, body, data_dir)
                return self._json(obj, code)
            if path in ("/calib/config", "/calib/measure", "/calib/settings",
                        "/calib/record_now", "/calib/record/start", "/calib/record/stop"):
                if not self._origin_ok(write=True):
                    return self._json({"ok": False, "error": "origin not allowed"}, 403)
                try:
                    body = json.loads(raw.decode("utf-8") or "{}")
                except Exception as exc:
                    return self._json({"ok": False, "error": "请求体解析失败: %s" % exc}, 400)
                if path == "/calib/config":
                    _calib_addr_save(str(body.get("addr") or "").strip())
                    return self._json({"ok": True, "addr": _calib_addr()})
                remote = {"/calib/measure": "/api/measure", "/calib/settings": "/api/settings",
                          "/calib/record_now": "/api/record_now", "/calib/record/start": "/api/record/start",
                          "/calib/record/stop": "/api/record/stop"}[path]
                return self._json(_calib_proxy(remote, payload=body or {}, timeout=8.0))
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


def _pid_is_bridge(pid: int) -> bool:
    """True only when the PID really is our bridge process (a stale launcher.json
    may point at a recycled PID belonging to something else)."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "(Get-CimInstance Win32_Process -Filter \"ProcessId=%d\").CommandLine" % pid],
            capture_output=True, text=True, timeout=15)
        return "wpt_bridge.py" in (out.stdout or "")
    except Exception:
        return False


def stop_background_bridge(data_dir: Path) -> bool:
    """Stop the warm bridge; returns True when a bridge process was killed."""
    rt = read_runtime(data_dir)
    pid = rt.get("pid")
    killed = False
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        pid = 0
    if pid and _pid_is_bridge(pid):
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        killed = True
    clear_runtime(data_dir)
    return killed


def _app_menu(data_dir: Path, window):
    from webview.menu import Menu, MenuAction, MenuSeparator

    def open_data():
        try:
            os.startfile(str(data_dir))
        except Exception:
            pass

    def open_logs():
        try:
            os.startfile(str(data_dir / "logs"))
        except Exception:
            pass

    def about():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0,
                f"WPT Pad {DISPLAY_VERSION}\n无线充电设计器\n\n支持 ANSYS AEDT 2025 R2\n"
                "未安装 AEDT 时可使用本地解析计算。",
                "关于 WPT Pad", 0x40)
        except Exception:
            pass

    def quit_all():
        stop_background_bridge(data_dir)
        try:
            window.destroy()
        except Exception:
            pass

    return [
        Menu("文件", [
            MenuAction("打开数据目录", open_data),
            MenuAction("打开日志目录", open_logs),
            MenuSeparator(),
            MenuAction("完全退出（关闭桥接）", quit_all),
        ]),
        Menu("帮助", [MenuAction("关于 WPT Pad", about)]),
    ]


_NATIVE_TABLES = {}


def _rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _native_theme_palette(theme: str) -> dict:
    """Colors for the native title bar and WinForms menu strip."""
    if theme == "light":
        return {"dark": False, "bg": "#ffffff", "fg": "#1f2a36",
                "menu_bg": "#f5f8fc", "menu_fg": "#1f2a36",
                "menu_sel": "#e2eaf4", "menu_border": "#cbd5e1"}
    if theme == "tech":
        return {"dark": True, "bg": "#0a1628", "fg": "#e2e8f0",
                "menu_bg": "#0e1f33", "menu_fg": "#e2e8f0",
                "menu_sel": "#1e3a5f", "menu_border": "#1e3a5f"}
    return {"dark": True, "bg": "#0e1a16", "fg": "#d6e4dc",
            "menu_bg": "#0e1a16", "menu_fg": "#d6e4dc",
            "menu_sel": "#1a3028", "menu_border": "#2a3f35"}


def _native_color_table(pal):
    """ProfessionalColorTable so the WinForms menu strip follows the theme."""
    key = pal["menu_bg"]
    if key in _NATIVE_TABLES:
        return _NATIVE_TABLES[key]
    from System.Drawing import Color
    from System.Windows.Forms import ProfessionalColorTable

    bg = Color.FromArgb(*_rgb(pal["menu_bg"]))
    sel = Color.FromArgb(*_rgb(pal["menu_sel"]))
    bdr = Color.FromArgb(*_rgb(pal["menu_border"]))

    class _Table(ProfessionalColorTable):
        @property
        def ToolStripGradientBegin(self):
            return bg

        @property
        def ToolStripGradientMiddle(self):
            return bg

        @property
        def ToolStripGradientEnd(self):
            return bg

        @property
        def ToolStripDropDownBackground(self):
            return bg

        @property
        def MenuItemSelected(self):
            return sel

        @property
        def MenuItemSelectedGradientBegin(self):
            return sel

        @property
        def MenuItemSelectedGradientEnd(self):
            return sel

        @property
        def MenuItemBorder(self):
            return bdr

        @property
        def MenuBorder(self):
            return bdr

        @property
        def ImageMarginGradientBegin(self):
            return bg

        @property
        def ImageMarginGradientMiddle(self):
            return bg

        @property
        def ImageMarginGradientEnd(self):
            return bg

        @property
        def SeparatorDark(self):
            return bdr

        @property
        def SeparatorLight(self):
            return bdr

        @property
        def ButtonSelectedHighlight(self):
            return sel

        @property
        def ButtonSelectedHighlightGradientBegin(self):
            return sel

        @property
        def ButtonSelectedHighlightGradientEnd(self):
            return sel

    table = _Table()
    _NATIVE_TABLES[key] = table
    return table


def _apply_native_theme(window, theme: str) -> None:
    """Apply the web theme to the native title bar and menu strip."""
    try:
        form = getattr(window, "native", None)
        if form is None:
            return
    except Exception:
        return
    pal = _native_theme_palette(str(theme or "dark"))

    def apply_now():
        try:
            import ctypes
            from System.Drawing import Color
            from System.Windows.Forms import ToolStripProfessionalRenderer, ToolStripRenderMode
            hwnd = int(form.Handle.ToInt32())
            dark = 1 if pal["dark"] else 0
            try:
                from webview.platforms.winforms import DwmSetWindowAttribute
                DwmSetWindowAttribute(hwnd, 20, dark, 4)
            except Exception:
                try:
                    ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, 20, ctypes.byref(ctypes.c_int(dark)), 4)
                except Exception:
                    pass
            try:
                ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0037)
                ctypes.windll.user32.RedrawWindow(hwnd, None, None, 0x0001 | 0x0100 | 0x0400 | 0x0040)
            except Exception:
                pass
            for c in form.Controls:
                try:
                    if "MenuStrip" not in c.GetType().Name:
                        continue
                    c.RenderMode = ToolStripRenderMode.Professional
                    c.Renderer = ToolStripProfessionalRenderer(_native_color_table(pal))
                    c.BackColor = Color.FromArgb(*_rgb(pal["menu_bg"]))
                    c.ForeColor = Color.FromArgb(*_rgb(pal["menu_fg"]))
                    for item in c.Items:
                        item.BackColor = Color.FromArgb(*_rgb(pal["menu_bg"]))
                        item.ForeColor = Color.FromArgb(*_rgb(pal["menu_fg"]))
                except Exception:
                    pass
        except Exception:
            pass

    try:
        if form.InvokeRequired:
            from System import Action
            try:
                # BeginInvoke is non-blocking; Invoke can deadlock while
                # WebView2 is still initializing on the GUI thread.
                form.BeginInvoke(Action(apply_now))
            except Exception:
                pass
        else:
            apply_now()
    except Exception:
        pass


def _expose_native_theme(window) -> None:
    def set_native_theme(theme):
        _apply_native_theme(window, theme)

    try:
        window.expose(set_native_theme)
    except Exception:
        pass


def _expose_native_ui(window, data_dir: Path) -> None:
    """Expose native helpers to the page. Each one fails independently.

    Must be called before ``webview.start`` (``window.expose`` is only
    registered at window creation time).
    """

    def set_native_theme(theme):
        _apply_native_theme(window, theme)

    def open_data_dir():
        try:
            os.startfile(str(data_dir))
        except Exception:
            pass

    def open_logs():
        try:
            os.startfile(str(data_dir / "logs"))
        except Exception:
            pass

    def about_app():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0,
                f"WPT Pad {DISPLAY_VERSION}\n无线充电设计器\n\n支持 ANSYS AEDT 2025 R2\n"
                "未安装 AEDT 时可使用本地解析计算。",
                "关于 WPT Pad", 0x40)
        except Exception:
            pass

    def quit_app():
        try:
            window.destroy()
        except Exception:
            pass

    for func in (set_native_theme, open_data_dir, open_logs, about_app, quit_app):
        try:
            window.expose(func)
        except Exception:
            pass


def _native_theme_watcher(window) -> None:
    """Poll the page theme and keep native title/menu in sync (non-blocking)."""
    last = None
    for _ in range(3600):
        time.sleep(1.5)
        try:
            theme = window.evaluate_js("document.body.dataset.theme")
        except Exception:
            continue
        if theme in ("dark", "light", "tech") and theme != last:
            last = theme
            _apply_native_theme(window, theme)


def _on_gui_ready(window) -> None:
    """Compatibility hook; native theme is handled by the watcher thread."""
    _close_splash()


def _watch_native_theme_on_load(window) -> None:
    """Start theme polling only after the real bridge page has loaded."""
    started = {"done": False}

    def on_loaded():
        if started["done"]:
            return
        try:
            url = window.get_current_url() or ""
        except Exception:
            url = ""
        if "http://127.0.0.1" not in url:
            return
        started["done"] = True
        threading.Thread(target=_native_theme_watcher, args=(window,), daemon=True).start()

    try:
        window.events.loaded += on_loaded
    except Exception:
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
        self.root.title("%s %s" % (APP_NAME, DISPLAY_VERSION))
        self.root.geometry("560x300")
        self.root.minsize(520, 280)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        frm = ttk.Frame(self.root, padding=14)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="%s %s" % (APP_NAME, DISPLAY_VERSION),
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
    info = None if getattr(args, "force_static", False) else detect_aedt(args.root, refresh=args.refresh_aedt)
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


def _brand_data_uri() -> str:
    import base64
    p = app_dir() / "brand" / "wpt_512.png"
    try:
        return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")
    except Exception:
        return ""


def _splash_winding_path() -> str:
    """An open, rounded square spiral from the outer pad to the inner pad."""
    path = ["M86 -56 H82 Q76 -56 76 -50"]
    pitch = 6
    for turn in range(8):
        side = 76 - pitch * turn
        radius = 24 - 2 * turn
        tangent = side - radius
        # Step inward before the fourth corner. The next turn continues on
        # that same vertical, without closing a loop or crossing the feed.
        right = side - pitch
        arc = f"A{radius} {radius} 0 0 1"
        path.extend((
            f"V{tangent} {arc} {tangent} {side}",
            f"H{-tangent} {arc} {-side} {tangent}",
            f"V{-tangent} {arc} {-tangent} {-side}",
            f"H{right-radius} {arc} {right} {-tangent}",
        ))
    path.append("V0 Q28 8 20 8 H4")
    return " ".join(path)


def _desktop_loading_html(status: str | None = None, hint: str | None = None) -> str:
    """One layout for the frozen splash, WebView startup and bridge restarts."""
    from html import escape
    from string import Template

    uri = _brand_data_uri()
    logo = (f'<img class="logo" src="{uri}" alt="">' if uri else
            '<span class="logo fallback" aria-hidden="true">⚡</span>')
    page = Template("""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#081719;
color:#f2faf8;font:14px/1.5 'Segoe UI','Microsoft YaHei UI',sans-serif}
.box{position:relative;isolation:isolate;width:min(640px,100%);padding:48px;
background:radial-gradient(ellipse at 81% 17%,#164347 0%,transparent 51%),
linear-gradient(122deg,#11282f,#0a1e22 70%,#0a2325);overflow:hidden}
.art{position:absolute;z-index:-1;top:0;right:0;width:315px;height:205px;pointer-events:none}
header{height:100px;display:flex;gap:22px;align-items:center}
.logo{width:88px;height:88px;border-radius:22px;box-shadow:0 8px 24px #0003,0 0 0 1px #ffffff12}
.fallback{display:grid;place-items:center;background:#142535;font-size:44px;color:#ffd167}
.en{margin:0;font-size:40px;line-height:48px;font-weight:700;letter-spacing:-1px}
.cn{font:500 19px/32px 'Microsoft YaHei UI',sans-serif;letter-spacing:3px;color:#d2e9e7}
.meta,.row{display:flex;align-items:center;justify-content:space-between;gap:8px 20px;flex-wrap:wrap}
.meta{margin-top:43px;color:#b1cbcb;line-height:24px}
.ver{font-variant-numeric:tabular-nums;color:#d6e9e9;letter-spacing:.6px;font-weight:600}
.rule{margin:20px 0 32px;border-top:1px solid #b6f0f029}
.row{line-height:24px;overflow-wrap:anywhere}
.l{font-weight:500;font-size:15px}
.r{color:#9ebbbb;font-size:13px}
.r:empty{display:none}
.b{margin-top:16px;width:100%;height:4px;background:#25454a;border-radius:3px;overflow:hidden}
.b i{display:block;width:39%;height:100%;background:linear-gradient(90deg,#23ba9c,#78f7d8);
border-radius:3px;animation:scan 1.65s ease-in-out infinite alternate}
@keyframes scan{to{transform:translateX(156%)}}
@media(prefers-reduced-motion:reduce){.b i{animation:none}}
@media(min-width:681px) and (min-height:401px){
.box{border-radius:18px;box-shadow:0 20px 80px #0004,0 0 0 1px #a0dacf20}}
@media(max-width:609px){.box{padding:34px 28px}.art{width:42%;height:auto;top:14px}
.logo{width:70px;height:70px;border-radius:18px}header{gap:16px}.en{font-size:34px}.cn{font-size:17px}}
@media(max-width:489px){.art{display:none}.meta,.row{flex-direction:column;align-items:flex-start;gap:3px}
.meta{margin-top:24px}.rule{margin:18px 0}.box{padding:24px}.cn{letter-spacing:1px}}
@media(max-height:400px){.box:has(.r:empty) .rule{margin:12px 0 16px}}
@media(max-height:340px){.box{padding-top:16px;padding-bottom:16px}.rule{margin:12px 0}
.meta{margin-top:16px}.art{height:142px;width:auto}}
</style></head><body><main class="box">
<svg class="art" viewBox="0 0 315 205" fill="none" aria-hidden="true">
<defs>
 <pattern id="dots" width="14" height="14" patternUnits="userSpaceOnUse">
 <circle cx="7" cy="7" r=".85" fill="#a4f6dc" opacity=".23"/></pattern>
 <linearGradient id="fade" x1="0" x2="0" y1="0" y2="1">
 <stop stop-color="white"/><stop offset="1" stop-color="white" stop-opacity="0"/></linearGradient>
 <mask id="wash"><path fill="url(#fade)" d="M0 0h315v205H0z"/></mask>
 <linearGradient id="copper" x1="0" x2="1" y1="1" y2="0">
 <stop stop-color="#d89045"/><stop offset=".46" stop-color="#ffce83"/><stop offset="1" stop-color="#c98543"/></linearGradient>
 <g id="coil" stroke-width="1.8" stroke-linecap="round">
   <path d="$winding"/>
   <g fill="currentColor" stroke="none"><circle cx="86" cy="-56" r="3.9"/><circle cx="4" cy="8" r="3.9"/></g>
 </g>
</defs>
<path fill="url(#dots)" mask="url(#wash)" d="M0 0h315v205H0z"/>
<g transform="translate(162 56)">
 <g stroke="#8ddad2" stroke-dasharray="3 5" opacity=".54">
 <path d="M-99 0v86M99 0v86M0 -40v86M0 40v86"/></g>
 <use href="#coil" color="#80ffe0" stroke="#4de1c4" opacity=".85" transform="matrix(.72 .29 -.72 .29 0 86)"/>
 <use href="#coil" color="#ffcf82" stroke="url(#copper)" transform="matrix(.72 .29 -.72 .29 0 0)"/>
</g></svg>
<header>$logo<div><h1 class="en">WPT Pad</h1><div class="cn">无线充电设计器</div></div></header>
<div class="meta"><div class="support">支持 ANSYS AEDT 2025 R2</div><span class="ver">$version</span></div>
<div class="rule"></div>
<div class="row" role="status"><span class="l">$status</span><span class="r">$hint</span></div>
<div class="b" aria-hidden="true"><i></i></div></main></body></html>""")
    if hint is None:
        hint = "" if status else f"首次启动最长约 {START_TIMEOUT_S:g} 秒"
    return page.substitute(logo=logo, winding=_splash_winding_path(), version=escape(DISPLAY_VERSION),
                           status=escape(status or "正在检测 AEDT 并启动桥接…"), hint=escape(hint))


def _desktop_error_html(msg: str, data_dir: Path) -> str:
    import html
    return ("""<!doctype html><html><head><meta charset="utf-8">
<style>body{margin:0;background:#0e1a16;color:#d6e4dc;font-family:'Microsoft YaHei UI','Segoe UI',sans-serif;
display:flex;align-items:center;justify-content:center;height:100vh}.box{max-width:760px;padding:28px}
h1{font-size:22px;margin:0 0 12px}p{color:#a9c7bb;line-height:1.3;font-size:13px}
code{background:#182a22;padding:2px 5px;border-radius:4px}</style></head><body><div class="box">
<h1>WPT Pad 启动失败</h1><p>""" + html.escape(str(msg)) + """</p>
<p>日志目录：<code>""" + html.escape(str(data_dir / "logs")) + """</code></p>
<p>修正后请关闭本窗口并重新运行 <code>WPT Pad.exe</code>。</p></div></body></html>""")


def _url_port(url: str):
    try:
        return int(url.rsplit(":", 1)[1].split("/")[0])
    except (IndexError, ValueError):
        return None


def _restart_bridge(data_dir: Path, args):
    """Start a fresh bridge (or the parse-only server) and return (url, handle)."""
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    info = None if getattr(args, "force_static", False) else detect_aedt(getattr(args, "root", None))
    if info and info.get("python") and info.get("pyaedt"):
        port = pick_port(getattr(args, "port", None))
        proc, _, log = start_bridge(info["python"], port, data_dir)
        try:
            wait_ready(proc, port)
        except Exception:
            stop_bridge(proc)
            log.close()
            raise
        url = "http://127.0.0.1:%d/" % port
        write_runtime(data_dir, {"pid": proc.pid, "port": port, "url": url, "started": started})
        log.close()
        return url, proc
    port = pick_port(getattr(args, "port", None))
    srv, _ = start_static_bridge(port, data_dir)
    url = "http://127.0.0.1:%d/" % port
    write_runtime(data_dir, {"pid": None, "port": port, "mode": "static", "url": url,
                             "started": started})
    return url, srv


def _track_bridge(state: dict, handle) -> None:
    """Remember a restarted bridge so window close can release it."""
    if hasattr(handle, "poll"):
        state["proc"] = handle
        state["spawned"] = True
    else:
        state["static"] = handle


def _release_bridge(state: dict, data_dir: Path, args) -> None:
    """Apply the window-close policy to whatever bridge is running now."""
    static = state.get("static")
    if static is not None:
        try:
            static.shutdown()
            static.server_close()
        except Exception:
            pass
        state["static"] = None
    if getattr(args, "close_bridge", False):
        stop_background_bridge(data_dir)


def _bridge_watchdog(window, state: dict, data_dir: Path, args) -> None:
    """Keep the window usable: never let WebView2 show its own error page.

    When the bridge stops answering, load the branded WPT Pad page, restart the
    bridge in the background and reload the designer page.
    """
    fails = 0
    while not state.get("closing"):
        time.sleep(2.0)
        if state.get("closing"):
            return
        port = state.get("port")
        # 只看 TCP 端口：求解期间 /health 可能因为 AEDT 占满 CPU 而变慢，
        # 不能把“忙”当成“挂了”，否则会在 2D/3D 求解中误杀桥接。
        if port and port_listening(int(port)):
            fails = 0
            continue
        fails += 1
        if fails < 2:
            continue
        fails = 0
        try:
            window.load_html(_desktop_loading_html("桥接已停止，正在自动重启…"))
        except Exception:
            return
        try:
            url, handle = _restart_bridge(data_dir, args)
        except Exception as e:
            try:
                window.load_html(_desktop_error_html(
                    "桥接已停止，自动重启失败：%s" % e, data_dir))
            except Exception:
                pass
            return
        _track_bridge(state, handle)
        state["port"] = _url_port(url)
        if state.get("closing"):
            _release_bridge(state, data_dir, args)
            return
        try:
            window.load_url(url)
        except Exception:
            return


def _close_splash():
    """Close the PyInstaller splash once a real window is ready (frozen only)."""
    try:
        import pyi_splash  # type: ignore
        pyi_splash.close()
    except Exception:
        pass


def _on_window_shown(window):
    """窗口出现时：关闭启动图，并立即把标题栏/菜单栏设为深色。

    页面尚未加载时也先给深色，避免“启动白、切主题才黑”的延迟感；
    页面加载后若用户选的是浅色主题，会通过 set_native_theme 切回浅色。
    """
    _close_splash()
    try:
        _apply_native_theme(window, "dark")
    except Exception:
        pass


def _window_geometry(preferred=(1600, 1000), margin=40, work_area=None):
    """Return (x, y, width, height) centered inside the usable desktop area.

    The window must not be hidden behind the taskbar; use the Windows work area
    (screen minus taskbar) rather than the full screen.
    """
    if work_area is None:
        left, top, right, bottom = 0, 0, 1920, 1080
        if os.name == "nt":
            try:
                import ctypes
                from ctypes import wintypes
                rect = wintypes.RECT()
                if ctypes.windll.user32.SystemParametersInfoW(
                        0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
                    left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
            except Exception:
                pass
    else:
        left, top, right, bottom = work_area
    avail_w = max(640, int(right) - int(left))
    avail_h = max(480, int(bottom) - int(top))
    width = min(int(preferred[0]), max(640, avail_w - 2 * int(margin)))
    height = min(int(preferred[1]), max(480, avail_h - 2 * int(margin)))
    x = int(left) + (avail_w - width) // 2
    y = int(top) + (avail_h - height) // 2
    return x, y, width, height


def _enable_webview_downloads(webview_module) -> None:
    """Allow Word/JSON downloads inside the embedded WebView2 window."""
    try:
        webview_module.settings["ALLOW_DOWNLOADS"] = True
    except Exception:
        pass


def _open_native_url(url: str, data_dir: Path, args=None) -> int:
    import webview
    _enable_webview_downloads(webview)
    state = {"closing": False, "port": _url_port(url)}
    wx, wy, ww, wh = _window_geometry()
    window = webview.create_window(APP_NAME + " " + DISPLAY_VERSION, url, width=ww, height=wh,
                                   x=wx, y=wy, min_size=(min(1100, ww), min(700, wh)),
                                   background_color="#0e1a16", text_select=True)

    def on_closed():
        state["closing"] = True

    window.events.closed += on_closed
    _watch_native_theme_on_load(window)
    if args is not None:
        threading.Thread(target=_bridge_watchdog, args=(window, state, data_dir, args),
                         daemon=True).start()
    _expose_native_ui(window, data_dir)
    try:
        # 原生菜单由页面顶部工具条取代（文件/帮助/保存/撤销/重做/刷新），
        # 文件/帮助动作通过 _expose_native_ui 暴露给页面调用。
        webview.start(gui="edgechromium", private_mode=False,
                      storage_path=str(data_dir / "webview"), icon=_window_icon(),
                      menu=None, func=lambda: _on_window_shown(window))
    finally:
        state["closing"] = True
        if args is not None and getattr(args, "close_bridge", False):
            stop_background_bridge(data_dir)
    return 0


def run_desktop(args, data_dir: Path) -> int | None:
    """Start the embedded WebView2 window; return None to fall back to the Tk launcher."""
    try:
        import webview
    except Exception as e:
        print("pywebview unavailable, fallback to browser: %s" % e)
        _close_splash()
        return None
    _enable_webview_downloads(webview)
    existing = None if getattr(args, "force_static", False) else find_existing_bridge(data_dir)
    if existing:
        # Warm bridge: reopen the UI directly, typically 2-3 s.
        return _open_native_url("http://127.0.0.1:%d/" % existing, data_dir, args)
    # Reuse this probe in boot(); scanning 8765-8785 twice doubles startup time.
    probed_existing = existing
    wx, wy, ww, wh = _window_geometry()
    window = webview.create_window(APP_NAME + " " + DISPLAY_VERSION, html=_desktop_loading_html(),
                                   width=ww, height=wh, x=wx, y=wy,
                                   min_size=(min(1100, ww), min(700, wh)),
                                   background_color="#0e1a16", text_select=True)
    state = {"proc": None, "static": None, "spawned": False, "closing": False, "cleaned": False,
             "url": None, "port": None, "watchdog": False}

    def start_watchdog():
        if state["watchdog"] or state["closing"]:
            return
        state["watchdog"] = True
        threading.Thread(target=_bridge_watchdog, args=(window, state, data_dir, args),
                         daemon=True).start()

    def cleanup():
        if state["cleaned"]:
            return
        state["cleaned"] = True
        if state["static"] is not None:
            try:
                state["static"].shutdown()
                state["static"].server_close()
            except Exception:
                pass
            state["static"] = None
            clear_runtime(data_dir)
        if state["spawned"] and state["proc"] is not None:
            if getattr(args, "close_bridge", False):
                stop_bridge(state["proc"])
                clear_runtime(data_dir)
            state["proc"] = None
            state["spawned"] = False
        if getattr(args, "close_bridge", False):
            stop_background_bridge(data_dir)

    def boot():
        try:
            existing = probed_existing
            if existing:
                state["url"] = "http://127.0.0.1:%d/" % existing
                state["port"] = existing
                window.load_url(state["url"])
                start_watchdog()
                return
            info = None if getattr(args, "force_static", False) else detect_aedt(args.root, refresh=args.refresh_aedt)
            if info and info.get("python") and info.get("pyaedt"):
                port = pick_port(args.port)
                proc, _, log = start_bridge(info["python"], port, data_dir)
                state.update(proc=proc, spawned=True)
                if state["closing"]:
                    cleanup()
                    log.close()
                    return
                wait_ready(proc, port)
                state["url"] = "http://127.0.0.1:%d/" % port
                write_runtime(data_dir, {
                    "pid": proc.pid, "port": port, "url": state["url"],
                    "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                })
                log.close()
            else:
                port = pick_port(args.port)
                srv, _ = start_static_bridge(port, data_dir)
                state["static"] = srv
                state["url"] = "http://127.0.0.1:%d/" % port
                write_runtime(data_dir, {
                    "pid": None, "port": port, "mode": "static", "url": state["url"],
                    "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                })
            if state["closing"]:
                cleanup()
                return
            state["port"] = _url_port(state["url"])
            window.load_url(state["url"])
            start_watchdog()
        except Exception as e:
            if state["closing"]:
                cleanup()
                return
            try:
                window.load_html(_desktop_error_html(str(e), data_dir))
            except Exception:
                pass

    def on_closed():
        state["closing"] = True
        cleanup()

    shown = threading.Event()

    def on_shown():
        shown.set()

    window.events.shown += on_shown
    window.events.closed += on_closed

    def boot_after_splash():
        # 先让启动页显示出来，再做耗时的 AEDT 检测与桥接启动，
        # 避免双击后几十秒屏幕上什么都没有。
        shown.wait(timeout=10.0)
        boot()

    threading.Thread(target=boot_after_splash, daemon=True).start()
    _watch_native_theme_on_load(window)
    _expose_native_ui(window, data_dir)
    try:
        # 原生菜单由页面顶部工具条取代（文件/帮助/保存/撤销/重做/刷新），
        # 文件/帮助动作通过 _expose_native_ui 暴露给页面调用。
        webview.start(gui="edgechromium", private_mode=False,
                      storage_path=str(data_dir / "webview"), icon=_window_icon(),
                      menu=None, func=lambda: _on_window_shown(window))
    finally:
        state["closing"] = True
        cleanup()
    return 0


def _same_exe(a: str, b: str) -> bool:
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except Exception:
        return a == b


def ensure_desktop_shortcut(data_dir: Path | None = None):
    """Create or repair the desktop shortcut so it always points at this exe.

    The old onefile build lived in ``dist\\WPT Pad V1.0``; after switching to
    onedir the existing shortcut must be retargeted, otherwise users keep
    launching the stale exe.  A marker file (``data_dir/.shortcut.json``)
    records the link + exe so later launches skip the PowerShell call.
    """
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    exe = app_dir() / "WPT Pad.exe"
    if not exe.is_file():
        return
    data_dir = data_dir or default_data_dir()
    marker = data_dir / ".shortcut.json"
    try:
        prev = json.loads(marker.read_text(encoding="utf-8"))
    except Exception:
        prev = None
    if isinstance(prev, dict):
        link = prev.get("link")
        if (prev.get("version") == VERSION and link and os.path.exists(link)
                and _same_exe(str(prev.get("exe") or ""), sys.executable)):
            return
    e = str(exe).replace("'", "''")
    w = str(app_dir()).replace("'", "''")
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$l=Join-Path $d 'WPT Pad 2026 R1.4.6.lnk';"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($l);"
        "if($s.TargetPath -ne '" + e + "' -or $s.WorkingDirectory -ne '" + w + "'){"
        "$s.TargetPath='" + e + "';"
        "$s.WorkingDirectory='" + w + "';"
        "$s.IconLocation='" + e + ",0';"
        "$s.Description='WPT Pad 2026 R1.4.6';"
        "$s.Save()}"
        ";Write-Output $l"
    )
    link = None
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=20)
        for line in reversed((out.stdout or "").splitlines()):
            line = line.strip()
            if line:
                link = line
                break
    except Exception:
        return
    if not link:
        return
    # Atomic marker write: temp file in the same dir, then os.replace.
    try:
        tmp = marker.with_name(marker.name + ".tmp")
        tmp.write_text(json.dumps({"link": link, "exe": sys.executable,
                                   "version": VERSION}, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(str(tmp), str(marker))
    except Exception:
        pass


def focus_existing_window() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = ctypes.c_void_p
        hwnd = user32.FindWindowW(None, APP_NAME + " " + DISPLAY_VERSION)
        if not hwnd:
            return False
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="WPT Pad V1.0 launcher")
    ap.add_argument("--root", action="append", default=[], help="AEDT root (v252 or AnsysEM dir)")
    ap.add_argument("--port", type=int, default=None, help="preferred port")
    ap.add_argument("--data-dir", default=None, help="override data directory")
    ap.add_argument("--no-gui", action="store_true", help="headless mode for testing")
    ap.add_argument("--no-browser", action="store_true", help="do not open external browser")
    ap.add_argument("--browser", action="store_true", help="use external browser + Tk control window")
    ap.add_argument("--force-static", action="store_true", help="testing: force parse-only mode (no AEDT)")
    ap.add_argument("--close-bridge", action="store_true", help="stop bridge when the window closes")
    ap.add_argument("--stop", action="store_true", help="stop the warm background bridge and exit")
    ap.add_argument("--refresh-aedt", action="store_true", help="ignore AEDT cache")
    ap.add_argument("--check", action="store_true", help="print AEDT detection JSON and exit")
    args = ap.parse_args(argv)

    data_dir = Path(args.data_dir) if args.data_dir else default_data_dir()
    ensure_data_dirs(data_dir)

    if args.stop or args.check or args.no_gui:
        _close_splash()

    if args.stop:
        killed = stop_background_bridge(data_dir)
        print("WPT Pad background bridge stopped" if killed
              else "WPT Pad background bridge was not running")
        return 0
    if args.check:
        info = detect_aedt(args.root, refresh=args.refresh_aedt)
        print(json.dumps({"data_dir": str(data_dir), "aedt": info or {}}, ensure_ascii=False, indent=2))
        return 0 if info and info.get("python") and info.get("pyaedt") else 2

    if args.no_gui:
        return run_headless(args, data_dir)

    # Shortcut repair is best-effort; never block window startup on it.
    threading.Thread(target=ensure_desktop_shortcut, args=(data_dir,), daemon=True).start()

    mutex = acquire_single_instance()
    if mutex is None:
        if not args.browser and focus_existing_window():
            return 0
        rt = read_runtime(data_dir)
        url = rt.get("url")
        port = rt.get("port")
        if url and port and bridge_api_ok(health(int(port))):
            if not args.browser:
                try:
                    return _open_native_url(url, data_dir, args)
                except Exception:
                    pass
            open_page(url)
            return 0
        # 另一个启动器进程既没窗口也没可用桥接：
        # 清掉过期记录，按正常流程启动。
        clear_runtime(data_dir)

    if not args.browser:
        try:
            rc = run_desktop(args, data_dir)
            if rc is not None:
                return rc
        except Exception as e:
            print("embedded window unavailable, fallback to browser: %s" % e)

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
