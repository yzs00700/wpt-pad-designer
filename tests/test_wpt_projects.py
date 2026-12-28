# -*- coding: utf-8 -*-
"""Disk-backed project library: module contract + real static-bridge HTTP path."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_launcher  # noqa: E402
import wpt_projects as P  # noqa: E402


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _request(url, payload=None, timeout=10.0):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class ProjectLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wpt_projects_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_filename_rules(self):
        self.assertEqual(P.sanitize_filename("中文 空格+加号"), "中文 空格+加号.wptproj")
        self.assertEqual(P.sanitize_filename("CON"), "_CON.wptproj")
        for bad in ("../evil.wptproj", "C:\\Windows\\x.wptproj", "x.exe", "", "NUL.wptproj"):
            with self.assertRaises(P.ProjectError, msg=bad):
                P.validate_filename(bad)

    def test_crud_and_atomic_write(self):
        project = {"input": {"P": 100}, "results": {"fem": {"L": 12.3}},
                   "runs": [{"id": "r1"}, {"id": "r2", "locked": True}]}
        saved = P.save_project({"name": "测试工程", "project": project}, self.tmp)
        self.assertTrue(Path(saved["path"]).is_file())
        self.assertEqual(list(Path(self.tmp, "projects").glob("*.tmp-*")), [])
        listed = P.list_projects(self.tmp)
        item = [i for i in listed["items"] if i["file"] == saved["file"]][0]
        self.assertTrue(item["has_results"])
        self.assertEqual(item["runs"], 2)
        loaded = P.load_project(saved["file"], self.tmp)
        self.assertEqual(loaded["project"]["input"]["P"], 100)
        self.assertTrue(loaded["project"]["runs"][1]["locked"])
        P.delete_project(saved["file"], self.tmp)
        self.assertFalse(Path(saved["path"]).exists())
        with self.assertRaises(P.ProjectError) as ctx:
            P.load_project(saved["file"], self.tmp)
        self.assertEqual(ctx.exception.code, 404)

    def test_project_group_and_bulk_delete(self):
        seeded = {i["file"] for i in P.list_projects(self.tmp)["items"]}
        a1 = P.save_project({"name": "方案1", "project_name": "项目A",
                             "project": {"input": {"P": 1}}}, self.tmp)
        a2 = P.save_project({"name": "方案2", "project_name": "项目A",
                             "project": {"input": {"P": 2}}}, self.tmp)
        b1 = P.save_project({"name": "方案B", "project_name": "项目B",
                             "project": {"input": {"P": 3}}}, self.tmp)
        listed = {i["file"]: i for i in P.list_projects(self.tmp)["items"]}
        self.assertEqual(listed[a1["file"]]["project"], "项目A")
        self.assertEqual(listed[a2["file"]]["project"], "项目A")
        self.assertEqual(listed[b1["file"]]["project"], "项目B")
        self.assertEqual(P.load_project(a1["file"], self.tmp)["project"]["project"], "项目A")

        result = P.delete_project_group("项目A", self.tmp)
        self.assertEqual(result["count"], 2)
        self.assertEqual(sorted(result["deleted"]), sorted([a1["file"], a2["file"]]))
        remaining = {i["file"] for i in P.list_projects(self.tmp)["items"]}
        self.assertEqual(remaining, seeded | {b1["file"]})
        with self.assertRaises(P.ProjectError) as ctx:
            P.load_project(a1["file"], self.tmp)
        self.assertEqual(ctx.exception.code, 404)
        code, body = P.dispatch("POST", "/projects/delete-group", None,
                                {"project": "项目B"}, self.tmp)
        self.assertEqual(code, 200)
        self.assertEqual(body["count"], 1)

    def test_legacy_file_project_falls_back_to_name(self):
        directory = P.current_projects_dir(self.tmp)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "旧工程.wptproj"
        path.write_text(json.dumps({"name": "旧工程", "input": {}}, ensure_ascii=False),
                        encoding="utf-8")
        item = [i for i in P.list_projects(self.tmp)["items"] if i["file"] == path.name][0]
        self.assertEqual(item["project"], "旧工程")
        self.assertEqual(P.delete_project_group("旧工程", self.tmp)["count"], 1)
        self.assertFalse(path.exists())

    def test_old_name_map_is_unwrapped(self):
        saved = P.save_project({"name": "旧格式", "project": {
            "旧格式": {"input": {"P": 7}, "results": {}, "runs": []}
        }}, self.tmp)
        loaded = P.load_project(saved["file"], self.tmp)
        self.assertEqual(loaded["project"]["input"]["P"], 7)

    def test_invalid_payloads_are_rejected(self):
        bad = [
            {"name": "x", "project": {"name": "x"}},
            {"name": "x", "project": {"input": "str"}},
            {"name": "x", "project": {"input": {}, "runs": {"a": 1}}},
            {"name": "x", "project": {"input": {}, "results": [1, 2]}},
        ]
        for body in bad:
            with self.assertRaises(P.ProjectError, msg=repr(body)):
                P.save_project(body, self.tmp)

    def test_invalid_saved_at_is_replaced(self):
        saved = P.save_project({"name": "坏日期", "project": {
            "input": {}, "savedAt": "昨天"
        }}, self.tmp)
        self.assertNotEqual(saved["savedAt"], "昨天")
        self.assertGreater(P._parse_iso(saved["savedAt"]), 0)

    def test_documents_dir_uses_shell_folder(self):
        if os.name != "nt":
            self.skipTest("Windows only")
        try:
            import winreg
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                raw, _ = winreg.QueryValueEx(key, "Personal")
            expected = Path(os.path.expandvars(raw))
        except Exception:
            self.skipTest("registry Personal unavailable")
        self.assertEqual(P._documents_dir(), expected)
        self.assertEqual(P.default_projects_dir(), expected / "WPT Pad" / "工程")

    def test_overwrite_keeps_one_backup_and_delete_removes_it(self):
        saved = P.save_project({"name": "备份工程", "project": {"input": {"P": 1}}}, self.tmp)
        path = Path(saved["path"])
        backup = path.with_name(path.name + ".bak")
        self.assertFalse(backup.exists())
        P.save_project({"name": "备份工程", "file": saved["file"],
                        "project": {"input": {"P": 2}}}, self.tmp)
        self.assertTrue(backup.is_file())
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8"))["input"]["P"], 1)
        self.assertEqual(P.load_project(saved["file"], self.tmp)["project"]["input"]["P"], 2)
        P.delete_project(saved["file"], self.tmp)
        self.assertFalse(path.exists())
        self.assertFalse(backup.exists())

    def test_path_chars_are_stripped_from_display_name(self):
        saved = P.save_project({"name": "../evil", "project": {"input": {}}}, self.tmp)
        self.assertEqual(saved["file"], "_evil.wptproj")
        self.assertEqual(saved["name"], "_evil")
        listed = P.list_projects(self.tmp)
        item = [i for i in listed["items"] if i["file"] == saved["file"]][0]
        self.assertEqual(item["name"], "_evil")

    def test_settings_and_isolation(self):
        default = P.default_projects_dir(self.tmp)
        self.assertEqual(default, Path(self.tmp) / "projects")
        alt = Path(self.tmp) / "alt 工程"
        payload = P.save_settings({"dir": str(alt)}, self.tmp)
        self.assertTrue(payload["custom"])
        self.assertEqual(Path(payload["dir"]), alt)
        saved = P.save_project({"name": "新目录工程", "project": {"input": {}}}, self.tmp)
        self.assertEqual(Path(saved["path"]).parent, alt)
        with self.assertRaises(P.ProjectError):
            P.save_settings({"dir": "relative\\path"}, self.tmp)
        reset = P.save_settings({"dir": ""}, self.tmp)
        self.assertFalse(reset["custom"])
        self.assertEqual(Path(reset["dir"]), default)

    def test_seed_projects_import_once(self):
        first = P.list_projects(self.tmp)
        names = {item["name"] for item in first["items"]}
        self.assertIn("AGV-3kW-圆形-A", names)
        self.assertIn("裸线圈-100W-A", names)
        self.assertIn("单侧TX+线圈磁板-100W-A", names)
        second = P.list_projects(self.tmp)
        self.assertEqual(len(first["items"]), len(second["items"]))
        tx = [i for i in second["items"] if "TX" in i["name"]][0]
        project = P.load_project(tx["file"], self.tmp)["project"]
        self.assertTrue(project["results"]["fem3d"])
        self.assertEqual([r.get("locked") for r in project["runs"]], [False, True])

    def test_dispatch_rejects_traversal(self):
        code, body = P.dispatch("GET", "/projects/load",
                                {"file": ["../evil.wptproj"]}, None, self.tmp)
        self.assertEqual(code, 400)
        self.assertFalse(body["ok"])
        code, body = P.dispatch("POST", "/projects/save", None,
                                {"file": "C:\\Windows\\x.wptproj", "name": "x",
                                 "project": {"input": {}}}, self.tmp)
        self.assertEqual(code, 400)


class StaticBridgeProjectHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wpt_projects_http_")
        self.srv, self.thread = wpt_launcher.start_static_bridge(0, Path(self.tmp))
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        try:
            self.srv.shutdown()
            self.srv.server_close()
        finally:
            self.thread.join(timeout=5)
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_projects_endpoints(self):
        code, listing = _request(self.base + "/projects")
        self.assertEqual(code, 200)
        self.assertTrue(listing["ok"])
        self.assertIsInstance(listing["items"], list)
        code, health = _request(self.base + "/health")
        self.assertEqual(code, 200)
        self.assertEqual(health.get("api_version"), 5)

        code, saved = _request(self.base + "/projects/save", {
            "name": "HTTP 工程+1",
            "project_name": "HTTP 项目",
            "project": {"input": {"P": 55}, "results": {"fem": {"L": 1.0}},
                        "runs": [{"id": "r1", "locked": True}]},
        })
        self.assertEqual(code, 200, saved)
        self.assertEqual(saved["project"], "HTTP 项目")
        file = urllib.parse.quote(saved["file"])

        code, listing = _request(self.base + "/projects")
        item = [i for i in listing["items"] if i["file"] == saved["file"]][0]
        self.assertEqual(item["project"], "HTTP 项目")

        code, loaded = _request(self.base + "/projects/load?file=" + file)
        self.assertEqual(code, 200)
        self.assertEqual(loaded["project"]["input"]["P"], 55)
        self.assertEqual(loaded["project"]["project"], "HTTP 项目")
        self.assertTrue(loaded["project"]["runs"][0]["locked"])

        code, settings = _request(self.base + "/projects/settings")
        self.assertEqual(code, 200)
        self.assertTrue(settings["ok"])

        code, deleted = _request(self.base + "/projects/delete", {"file": saved["file"]})
        self.assertEqual(code, 200)
        self.assertTrue(deleted["ok"])

        for stem in ("批量1", "批量2"):
            code, _ = _request(self.base + "/projects/save", {
                "name": stem, "project_name": "批量项目",
                "project": {"input": {"P": 1}},
            })
            self.assertEqual(code, 200)
        code, grouped = _request(self.base + "/projects/delete-group",
                                 {"project": "批量项目"})
        self.assertEqual(code, 200)
        self.assertEqual(grouped["count"], 2)

        code, missing = _request(self.base + "/projects/load?file=" + file)
        self.assertEqual(code, 404)

    def test_origin_guard_blocks_foreign_write(self):
        req = urllib.request.Request(
            self.base + "/projects/delete",
            data=json.dumps({"file": "x.wptproj"}).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Origin": "http://evil.example"},
        )
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail("foreign Origin should be rejected")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 403)


class AedtBridgeProjectHTTPTests(unittest.TestCase):
    """The shipped app uses wpt_bridge.py (not the static server); verify /projects there too."""

    def test_projects_endpoints_on_real_bridge(self):
        tmp = tempfile.mkdtemp(prefix="wpt_bridge_projects_")
        port = _free_port()
        env = os.environ.copy()
        env["WPT_DATA_DIR"] = tmp
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.Popen(
            [sys.executable, str(HERE / "wpt_bridge.py"), str(port)],
            cwd=str(HERE), env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        base = "http://127.0.0.1:%d" % port
        try:
            listing = None
            for _ in range(60):
                try:
                    code, listing = _request(base + "/projects")
                    if code == 200:
                        break
                except Exception:
                    time.sleep(0.5)
            else:
                self.fail("wpt_bridge.py did not serve /projects in time")
            self.assertTrue(listing["ok"])
            self.assertGreaterEqual(len(listing["items"]), 3, "seed projects missing on AEDT bridge")
            with urllib.request.urlopen(base + "/vendor/docx.umd.js", timeout=5) as response:
                self.assertEqual("application/javascript", response.headers.get_content_type())
                self.assertEqual((HERE / "vendor/docx.umd.js").read_bytes(), response.read())

            code, saved = _request(base + "/projects/save", {
                "name": "桥接工程",
                "project": {"input": {"P": 42}, "runs": [{"id": "r1", "locked": True}]},
            })
            self.assertEqual(code, 200, saved)
            code, loaded = _request(base + "/projects/load?file=" + urllib.parse.quote(saved["file"]))
            self.assertEqual(code, 200)
            self.assertEqual(loaded["project"]["input"]["P"], 42)
            self.assertTrue(loaded["project"]["runs"][0]["locked"])

            code, deleted = _request(base + "/projects/delete", {"file": saved["file"]})
            self.assertEqual(code, 200)
            self.assertTrue(deleted["ok"])

            req = urllib.request.Request(
                base + "/projects/delete",
                data=b'{"file":"x.wptproj"}',
                headers={"Content-Type": "application/json", "Origin": "http://evil.example"},
            )
            try:
                urllib.request.urlopen(req, timeout=10)
                self.fail("foreign Origin should be rejected on AEDT bridge")
            except urllib.error.HTTPError as exc:
                self.assertEqual(exc.code, 403)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
