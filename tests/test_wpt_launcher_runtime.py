# -*- coding: utf-8 -*-
"""Launcher runtime contract: splash content, bridge watchdog, safe --stop."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_launcher as L  # noqa: E402


class SplashContentTests(unittest.TestCase):
    def test_two_coils_share_one_open_spiral_with_distinct_pads(self):
        path = L._splash_winding_path()
        self.assertEqual(path.upper().count("M"), 1)
        self.assertNotIn("Z", path.upper())
        self.assertTrue(path.startswith("M86 -56 "))
        self.assertTrue(path.endswith("20 8 H4"))
        self.assertEqual(path.count(" A"), 4 * 8)
        html = L._desktop_loading_html()
        self.assertEqual(html.count('<use href="#coil"'), 2)
        self.assertIn(f'<path d="{path}"/>', html)
        self.assertNotIn("<rect ", html)

    def test_splash_has_no_long_english_tagline(self):
        html = L._desktop_loading_html()
        self.assertNotIn("Wireless Power Transfer", html)
        self.assertNotIn("tagline", html)

    def test_splash_shows_only_supported_aedt_line(self):
        html = L._desktop_loading_html()
        self.assertIn("支持 ANSYS AEDT 2025 R2", html)
        self.assertNotIn("未安装", html)

    def test_chinese_name_and_build_version(self):
        from unittest.mock import patch
        with patch.object(L, "DISPLAY_VERSION", "2026 TEST"):
            html = L._desktop_loading_html()
        self.assertIn('<div class="cn">无线充电设计器</div>', html)
        self.assertNotIn('无线充设计器', html)
        self.assertIn('<span class="ver">2026 TEST</span>', html)
        self.assertLess(html.index('class="cn"'), html.index('class="meta"'))
        self.assertLess(html.index('class="support"'), html.index('class="ver"'))

    def test_restart_escapes_text_and_omits_initial_timeout(self):
        html = L._desktop_loading_html("A <B> & $hint", "<img>")
        self.assertIn("A &lt;B&gt; &amp; $hint", html)
        self.assertIn("&lt;img&gt;", html)
        self.assertNotIn("首次启动", L._desktop_loading_html("重启"))

    def test_logo_fallback_and_reduced_motion(self):
        from unittest.mock import patch
        with patch.object(L, "_brand_data_uri", return_value=""):
            html = L._desktop_loading_html()
        self.assertIn('class="logo fallback"', html)
        self.assertIn("prefers-reduced-motion:reduce", html)

    def test_splash_default_status(self):
        html = L._desktop_loading_html()
        self.assertIn(f"首次启动最长约 {L.START_TIMEOUT_S:g} 秒", html)
        self.assertIn("正在检测 AEDT 并启动桥接", html)

    def test_splash_status_is_replaceable(self):
        html = L._desktop_loading_html("桥接已停止，正在自动重启…")
        self.assertIn("桥接已停止，正在自动重启…", html)
        self.assertNotIn("__STATUS__", html)
        self.assertNotIn("__HINT__", html)
        self.assertNotIn("__LOGO__", html)

    def test_splash_has_shared_edges_and_status_region(self):
        html = L._desktop_loading_html()
        self.assertIn('<main class="box">', html)
        self.assertIn('<div class="row" role="status">', html)
        self.assertIn('<div class="b" aria-hidden="true">', html)
        self.assertIn("justify-content:space-between", html)

    def test_splash_has_no_capsule_support_badge(self):
        html = L._desktop_loading_html()
        self.assertIn('<div class="support">支持 ANSYS AEDT 2025 R2</div>', html)
        self.assertNotIn("border-radius:999px", html)
        self.assertNotIn('<div class="support"><i></i>', html)


class BridgeResilienceTests(unittest.TestCase):
    def test_url_port_parsing(self):
        self.assertEqual(L._url_port("http://127.0.0.1:8765/"), 8765)
        self.assertIsNone(L._url_port("http://127.0.0.1/"))

    def test_watchdog_and_restart_helpers_exist(self):
        for name in ("_bridge_watchdog", "_restart_bridge", "_pid_is_bridge"):
            self.assertTrue(callable(getattr(L, name, None)), name)

    def test_watchdog_reloads_branded_page_instead_of_browser_error(self):
        src = (HERE / "wpt_launcher.py").read_text(encoding="utf-8")
        self.assertIn("window.load_html(_desktop_loading_html(", src)
        self.assertIn("_restart_bridge(data_dir, args)", src)

    def test_watchdog_judges_liveness_by_tcp_port_not_health_latency(self):
        # a busy bridge (2D/3D solve) may answer /health slowly; it must never be restarted
        src = (HERE / "wpt_launcher.py").read_text(encoding="utf-8")
        self.assertIn("if port and port_listening(int(port)):", src)

    def test_warm_open_verifies_bridge_before_opening_window(self):
        src = (HERE / "wpt_launcher.py").read_text(encoding="utf-8")
        self.assertIn("if url and port and bridge_api_ok(health(int(port))):", src)
        self.assertIn("def bridge_api_ok(data)", src)
        self.assertIn("clear_runtime(data_dir)", src)

    def test_window_geometry_centers_inside_work_area(self):
        x, y, w, h = L._window_geometry(preferred=(1600, 1000), margin=40,
                                        work_area=(0, 0, 1920, 1040))
        self.assertEqual((w, h), (1600, 960))
        self.assertEqual((x, y), (160, 40))
        self.assertGreaterEqual(y + h, 0)
        self.assertLessEqual(y + h, 1040)

    def test_window_geometry_shrinks_on_small_screens(self):
        x, y, w, h = L._window_geometry(preferred=(1600, 1000), margin=40,
                                        work_area=(0, 0, 1366, 728))
        self.assertLessEqual(w, 1366)
        self.assertLessEqual(h, 728)
        self.assertGreaterEqual(x, 0)
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(x + w, 1366)
        self.assertLessEqual(y + h, 728)

    def test_old_bridge_without_api_version_is_not_reused(self):
        self.assertFalse(L.bridge_api_ok({"ok": True}))
        self.assertFalse(L.bridge_api_ok({"ok": True, "api_version": 1}))
        self.assertFalse(L.bridge_api_ok({"ok": True, "api_version": 2}))
        self.assertFalse(L.bridge_api_ok({"ok": True, "api_version": 3}))
        self.assertFalse(L.bridge_api_ok({"ok": True, "api_version": 4}))
        self.assertTrue(L.bridge_api_ok({"ok": True, "api_version": 5}))

    def test_calib_addr_normalizes_url_input(self):
        import wpt_bridge
        self.assertEqual(wpt_bridge._calib_norm("http://172.16.5.78:8088/"), "172.16.5.78:8088")
        self.assertEqual(wpt_bridge._calib_norm(" https://172.16.5.78:8088/// "), "172.16.5.78:8088")
        self.assertEqual(wpt_bridge._calib_norm("172.16.5.78:8088"), "172.16.5.78:8088")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_pid_guard_rejects_foreign_process(self):
        # our own python process is not the bridge -> must not be reported as bridge
        self.assertFalse(L._pid_is_bridge(os.getpid()))

    def test_stop_background_bridge_clears_stale_runtime(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            L.write_runtime(data_dir, {"pid": 999999, "port": 8765,
                                       "url": "http://127.0.0.1:8765/"})
            self.assertFalse(L.stop_background_bridge(data_dir))
            self.assertFalse((data_dir / "launcher.json").exists())


class CloseBridgeTests(unittest.TestCase):
    class _Proc:
        def poll(self):
            return None

    class _Server:
        def __init__(self):
            self.calls = []

        def shutdown(self):
            self.calls.append("shutdown")

        def server_close(self):
            self.calls.append("server_close")

    def test_track_bridge_distinguishes_process_and_server(self):
        st = {}
        proc = self._Proc()
        L._track_bridge(st, proc)
        self.assertIs(st["proc"], proc)
        self.assertTrue(st["spawned"])

        st2 = {}
        srv = self._Server()
        L._track_bridge(st2, srv)
        self.assertIs(st2["static"], srv)
        self.assertNotIn("proc", st2)

    def test_release_static_server_on_close(self):
        from types import SimpleNamespace
        srv = self._Server()
        st = {"static": srv}
        L._release_bridge(st, Path("."), SimpleNamespace(close_bridge=False))
        self.assertEqual(srv.calls, ["shutdown", "server_close"])
        self.assertIsNone(st["static"])

    def test_release_stops_background_bridge_only_with_close_bridge(self):
        from types import SimpleNamespace
        from unittest import mock
        with mock.patch.object(L, "stop_background_bridge") as stop:
            L._release_bridge({}, Path("."), SimpleNamespace(close_bridge=False))
            stop.assert_not_called()
            L._release_bridge({}, Path("."), SimpleNamespace(close_bridge=True))
            stop.assert_called_once_with(Path("."))

    def test_watchdog_tracks_restarted_bridge_and_releases_if_closed(self):
        src = (HERE / "wpt_launcher.py").read_text(encoding="utf-8")
        self.assertIn("url, handle = _restart_bridge(data_dir, args)", src)
        self.assertIn("_track_bridge(state, handle)", src)
        self.assertIn("_release_bridge(state, data_dir, args)", src)

    def test_warm_open_and_cleanup_honour_close_bridge(self):
        src = (HERE / "wpt_launcher.py").read_text(encoding="utf-8")
        self.assertIn('if args is not None and getattr(args, "close_bridge", False):', src)
        self.assertGreaterEqual(src.count("stop_background_bridge(data_dir)"), 3)


class StaticBridgeCalibTests(unittest.TestCase):
    def test_static_bridge_proxies_calibration_endpoints(self):
        import json
        import shutil
        import tempfile
        import threading
        import urllib.request
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        seen = []

        class Upstream(BaseHTTPRequestHandler):
            def _send(self, obj):
                body = json.dumps(obj).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                seen.append(("GET", self.path))
                if self.path == "/api/state":
                    self._send({"connected": True, "idn": "Mock,TH2830",
                                "latest": {"primary_fmt": "1.0 uH"}})
                elif self.path.startswith("/api/records"):
                    self._send({"ok": True, "records": []})
                else:
                    self._send({"error": "not found"})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(n)
                seen.append(("POST", self.path))
                self._send({"ok": True, "state": {"connected": True}})

            def log_message(self, *args):
                return

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        up_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        up_thread.start()
        tmp = tempfile.mkdtemp(prefix="wpt_static_calib_")
        srv, thread = L.start_static_bridge(0, Path(tmp))
        base = "http://127.0.0.1:%d" % srv.server_address[1]

        def get(path):
            with urllib.request.urlopen(base + path, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))

        def post(path, obj):
            req = urllib.request.Request(base + path, data=json.dumps(obj).encode("utf-8"),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))

        try:
            up_addr = "127.0.0.1:%d" % upstream.server_address[1]
            cfg = post("/calib/config", {"addr": "http://" + up_addr + "/"})
            self.assertEqual(cfg, {"ok": True, "addr": up_addr})
            self.assertEqual(json.loads((Path(tmp) / "calib_device.json").read_text(encoding="utf-8")),
                             {"addr": up_addr})
            st = get("/calib/state")
            self.assertTrue(st["connected"])
            self.assertEqual(st["latest"]["primary_fmt"], "1.0 uH")
            measured = post("/calib/measure", {})
            self.assertTrue(measured["ok"])
            self.assertIn(("POST", "/api/measure"), seen)
            recs = get("/calib/records?limit=5")
            self.assertTrue(recs["ok"])
            self.assertIn(("GET", "/api/records?limit=5"), seen)
            # 上游不可达时返回结构化错误 JSON（HTTP 200），而不是 404
            post("/calib/config", {"addr": "127.0.0.1:1"})
            bad = get("/calib/state")
            self.assertFalse(bad["ok"])
            self.assertIn("定标设备连接失败", bad["error"])
        finally:
            upstream.shutdown()
            upstream.server_close()
            up_thread.join(timeout=5)
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=5)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
