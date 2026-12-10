# -*- coding: utf-8 -*-
"""wpt_projects.py —— WPT Pad 磁盘工程库

页面 / 桥接服务共用的纯 Python 实现：
    * 工程保存为默认文件夹下的 ``*.wptproj``（UTF-8 JSON，原子写）
    * 默认文件夹可配置，默认 ``<Documents>\\WPT Pad\\工程``
    * 文件名只允许单段，拒绝路径穿越 / 绝对路径 / Windows 保留名
    * 首次启动把 ``seed_projects/`` 里的旧工程导入默认文件夹（幂等）

HTTP 层只负责解析请求体与 Origin 校验，业务全部走 :func:`dispatch`。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from wpt_structure import normalize_project

APP_NAME = "WPT Pad"
EXT = ".wptproj"
SETTINGS_NAME = "projects_settings.json"
SEED_MARKER = "projects_seeded_v1.json"

_BAD_CHARS = set('<>:"/\\|?*')
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}
_SEEDED: set[str] = set()


class ProjectError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = int(code)
        self.message = str(message)


def _expand(value) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(value))))


def standard_data_dir() -> Path:
    """Production data dir, ignoring WPT_DATA_DIR (used to detect portable/test mode)."""
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME


def resolve_data_dir(explicit=None) -> Path:
    if explicit:
        return _expand(explicit)
    env = os.environ.get("WPT_DATA_DIR")
    if env:
        return _expand(env)
    return standard_data_dir()


def _documents_dir() -> Path:
    """Resolve the real Documents folder.

    ``USERPROFILE\\Documents`` is wrong when the shell folder is redirected
    (OneDrive or another drive), which is common on Chinese Windows installs.
    Prefer the Explorer "Personal" shell folder and fall back to the profile.
    """
    if os.name == "nt":
        try:
            import winreg
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                raw, _ = winreg.QueryValueEx(key, "Personal")
            if isinstance(raw, str) and raw.strip():
                return _expand(raw)
        except Exception:
            pass
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    return home / "Documents"


def default_projects_dir(data_dir=None) -> Path:
    """Default project folder.

    Production: ``Documents\\WPT Pad\\工程`` (user-visible, easy to back up).
    Test / portable mode (data dir explicitly outside the standard location):
    ``<data_dir>\\projects`` so the harness never touches real user data.
    ``WPT_PROJECTS_DIR`` wins over both.
    """
    env = os.environ.get("WPT_PROJECTS_DIR")
    if env:
        return _expand(env)
    if data_dir is not None:
        try:
            if _expand(data_dir).resolve() != standard_data_dir().resolve():
                return _expand(data_dir) / "projects"
        except OSError:
            return _expand(data_dir) / "projects"
    return _documents_dir() / APP_NAME / "工程"


def _settings_path(data_dir=None) -> Path:
    return resolve_data_dir(data_dir) / SETTINGS_NAME


def load_settings(data_dir=None) -> dict:
    path = _settings_path(data_dir)
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return obj if isinstance(obj, dict) else {}


def current_projects_dir(data_dir=None) -> Path:
    raw = load_settings(data_dir).get("dir")
    if isinstance(raw, str) and raw.strip():
        p = _expand(raw.strip())
        if p.is_absolute():
            return p
    return default_projects_dir(data_dir)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _iso_from_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_iso(value: str) -> float:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _unwrap(project):
    """Accept both a flat project and the old ``{name: project}`` map."""
    if not isinstance(project, dict):
        return project
    if isinstance(project.get("input"), dict):
        return project
    if len(project) == 1:
        only = next(iter(project.values()))
        if isinstance(only, dict) and isinstance(only.get("input"), dict):
            return only
    return project


def _valid_stem(stem: str) -> bool:
    if not stem or stem in (".", ".."):
        return False
    if stem.split(".")[0].strip().upper() in _RESERVED:
        return False
    return True


def sanitize_filename(name: str) -> str:
    text = str(name or "").strip()
    text = re.sub(r"[\x00-\x1f]", "", text)
    for ch in _BAD_CHARS:
        text = text.replace(ch, "_")
    text = text.strip(" .")
    if text.lower().endswith(EXT):
        text = text[: -len(EXT)]
    text = text.strip(" .")[:80] or "project"
    if text.split(".")[0].strip().upper() in _RESERVED:
        text = "_" + text
    return text + EXT


def validate_filename(value: str) -> str:
    name = str(value or "").strip()
    if not name:
        raise ProjectError(400, "file 不能为空")
    if any(ch in name for ch in _BAD_CHARS) or ".." in name:
        raise ProjectError(400, "文件名不合法：%s" % name)
    if Path(name).is_absolute() or os.path.splitdrive(name)[0]:
        raise ProjectError(400, "文件名不能是绝对路径：%s" % name)
    if not name.lower().endswith(EXT):
        raise ProjectError(400, "仅支持 %s 工程文件" % EXT)
    stem = name[: -len(EXT)]
    if not _valid_stem(stem):
        raise ProjectError(400, "文件名不合法：%s" % name)
    return name


def _project_path(directory: Path, filename: str) -> Path:
    name = validate_filename(filename)
    directory = _expand(directory)
    path = directory / name
    try:
        if path.parent.resolve() != directory.resolve():
            raise ProjectError(400, "文件名越界：%s" % name)
    except OSError:
        pass
    return path


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_settings(data_dir, directory: Path | None) -> None:
    path = _settings_path(data_dir)
    if directory is None:
        payload = {}
    else:
        payload = {"dir": str(directory)}
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=1))


def _ensure_dir(path: Path) -> Path:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ProjectError(400, "无法创建文件夹 %s：%s" % (path, exc))
    if not path.is_dir():
        raise ProjectError(400, "不是文件夹：%s" % path)
    return path


def _settings_payload(data_dir=None) -> dict:
    settings = load_settings(data_dir)
    custom = isinstance(settings.get("dir"), str) and bool(settings.get("dir", "").strip())
    return {
        "ok": True,
        "dir": str(current_projects_dir(data_dir)),
        "default_dir": str(default_projects_dir(data_dir)),
        "custom": custom,
    }


def seed_dir() -> Path | None:
    """Locate bundled ``seed_projects`` in source, onedir (exe root) or onefile."""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "seed_projects")
    candidates.append(Path(__file__).resolve().parent / "seed_projects")
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "seed_projects")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def ensure_seed_projects(data_dir=None) -> int:
    """Import bundled old projects once per data dir. Returns number imported."""
    root = resolve_data_dir(data_dir)
    key = str(root.resolve()).lower()
    if key in _SEEDED:
        return 0
    marker = root / SEED_MARKER
    if marker.exists():
        _SEEDED.add(key)
        return 0
    seed_dir_path = seed_dir()
    imported = 0
    if seed_dir_path is not None:
        directory = _ensure_dir(current_projects_dir(data_dir))
        for src in sorted(seed_dir_path.glob("*.json")):
            try:
                project = _unwrap(json.loads(src.read_text(encoding="utf-8")))
            except Exception:
                continue
            if not isinstance(project, dict) or not isinstance(project.get("input"), dict):
                continue
            name = str(project.get("name") or src.stem)
            target = _project_path(directory, sanitize_filename(name))
            if target.exists():
                continue
            project = dict(project)
            project["name"] = name
            project.setdefault("savedAt", _iso_from_ts(src.stat().st_mtime))
            try:
                _atomic_write(target, json.dumps(project, ensure_ascii=False, indent=1))
                imported += 1
            except OSError:
                continue
    try:
        root.mkdir(parents=True, exist_ok=True)
        _atomic_write(marker, json.dumps({"seeded": imported, "at": _now_iso()}, ensure_ascii=False))
    except OSError:
        pass
    _SEEDED.add(key)
    return imported


def list_projects(data_dir=None) -> dict:
    ensure_seed_projects(data_dir)
    directory = current_projects_dir(data_dir)
    items = []
    try:
        files = list(directory.glob("*" + EXT))
    except OSError:
        files = []
    for file in files:
        try:
            stat = file.stat()
            project = _unwrap(json.loads(file.read_text(encoding="utf-8")))
        except Exception:
            continue
        if not isinstance(project, dict):
            continue
        results = project.get("results")
        project_name = project.get("project")
        if not isinstance(project_name, str) or not project_name.strip():
            project_name = str(project.get("name") or file.stem)
        items.append({
            "file": file.name,
            "name": str(project.get("name") or file.stem),
            "project": project_name,
            "savedAt": str(project.get("savedAt") or _iso_from_ts(stat.st_mtime)),
            "size": int(stat.st_size),
            "has_results": isinstance(results, dict) and bool(results),
            "runs": len(project.get("runs") or []) if isinstance(project.get("runs"), list) else 0,
        })
    items.sort(key=lambda it: (-_parse_iso(it["savedAt"]), it["name"].lower()))
    return {
        "ok": True,
        "dir": str(directory),
        "default_dir": str(default_projects_dir(data_dir)),
        "items": items,
    }


def load_project(filename: str, data_dir=None) -> dict:
    directory = current_projects_dir(data_dir)
    path = _project_path(directory, filename)
    if not path.is_file():
        raise ProjectError(404, "工程不存在：%s" % filename)
    try:
        project = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ProjectError(400, "工程文件无法解析：%s" % exc)
    project = _unwrap(project)
    if not isinstance(project, dict):
        raise ProjectError(400, "工程文件格式错误")
    # 旧工程只在内存迁移：补 structureType/coilShape，不写盘、不改几何。
    project = normalize_project(project)
    return {"ok": True, "file": path.name, "project": project}


def save_project(body, data_dir=None) -> dict:
    if not isinstance(body, dict):
        raise ProjectError(400, "请求体必须是 JSON 对象")
    project = body.get("project")
    if project is None and isinstance(body.get("input"), dict):
        project = body
    project = _unwrap(project)
    if not isinstance(project, dict):
        raise ProjectError(400, "工程数据缺失或不合法")
    if not isinstance(project.get("input"), dict):
        raise ProjectError(400, "工程缺少 input 对象")
    if project.get("runs") is not None and not isinstance(project["runs"], list):
        raise ProjectError(400, "runs 必须是数组")
    if project.get("results") is not None and not isinstance(project["results"], dict):
        raise ProjectError(400, "results 必须是对象")
    name = str(body.get("name") or project.get("name") or "").strip() or "未命名工程"
    raw_project_name = body.get("project_name")
    if not isinstance(raw_project_name, str) or not raw_project_name.strip():
        raw_project_name = project.get("project")
    if not isinstance(raw_project_name, str) or not raw_project_name.strip():
        raw_project_name = project.get("name")
    project_name = str(raw_project_name or "").strip() or name
    filename = body.get("file")
    if not filename:
        filename = sanitize_filename(name)
        # 显示名与磁盘文件名保持一致（例如 "../evil" → "_evil"），避免列表里出现路径字符
        stem = filename[: -len(EXT)]
        if name != stem:
            name = stem
    directory = _ensure_dir(current_projects_dir(data_dir))
    path = _project_path(directory, filename)
    project = dict(project)
    # 新字段在保存时落盘；旧工程首次另存后即升级为 schema_version=2。
    project = normalize_project(project, persist=True)
    project["name"] = name
    project["project"] = project_name
    if not project.get("savedAt") or _parse_iso(project["savedAt"]) <= 0:
        project["savedAt"] = _now_iso()
    text = json.dumps(project, ensure_ascii=False, indent=1)
    if path.is_file():
        # 覆盖保存前留一份滚动备份，误保存时还能找回上一版
        try:
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        except OSError:
            pass
    try:
        _atomic_write(path, text)
    except OSError as exc:
        raise ProjectError(400, "写入失败：%s" % exc)
    return {
        "ok": True,
        "file": path.name,
        "name": name,
        "project": project_name,
        "path": str(path),
        "savedAt": project["savedAt"],
        "size": len(text.encode("utf-8")),
    }


def delete_project(filename: str, data_dir=None) -> dict:
    directory = current_projects_dir(data_dir)
    path = _project_path(directory, filename)
    if not path.is_file():
        raise ProjectError(404, "工程不存在：%s" % filename)
    try:
        path.unlink()
    except OSError as exc:
        raise ProjectError(400, "删除失败：%s" % exc)
    try:
        path.with_name(path.name + ".bak").unlink()
    except OSError:
        pass
    return {"ok": True, "file": path.name}


def delete_project_group(project_name: str, data_dir=None) -> dict:
    """Delete every engineering file that belongs to one project name."""
    project_name = str(project_name or "").strip()
    if not project_name:
        raise ProjectError(400, "project 不能为空")
    directory = current_projects_dir(data_dir)
    deleted = []
    try:
        files = list(directory.glob("*" + EXT))
    except OSError:
        files = []
    for file in files:
        try:
            project = _unwrap(json.loads(file.read_text(encoding="utf-8")))
        except Exception:
            continue
        if not isinstance(project, dict):
            continue
        owner = project.get("project")
        if not isinstance(owner, str) or not owner.strip():
            owner = str(project.get("name") or file.stem)
        if owner != project_name:
            continue
        try:
            file.unlink()
        except OSError as exc:
            raise ProjectError(400, "删除失败：%s" % exc)
        try:
            file.with_name(file.name + ".bak").unlink()
        except OSError:
            pass
        deleted.append(file.name)
    return {"ok": True, "project": project_name, "deleted": deleted, "count": len(deleted)}


def save_settings(body, data_dir=None) -> dict:
    if not isinstance(body, dict):
        raise ProjectError(400, "请求体必须是 JSON 对象")
    raw = body.get("dir")
    if raw is None or str(raw).strip() == "":
        _write_settings(data_dir, None)
        return _settings_payload(data_dir)
    target = _expand(str(raw).strip())
    if not target.is_absolute():
        raise ProjectError(400, "工程文件夹必须是绝对路径")
    _ensure_dir(target)
    probe = target / (".wpt-write-test-%d" % os.getpid())
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise ProjectError(400, "文件夹不可写：%s" % exc)
    _write_settings(data_dir, target)
    return _settings_payload(data_dir)


def open_folder(body, data_dir=None) -> dict:
    raw = body.get("dir") if isinstance(body, dict) else None
    directory = _expand(str(raw).strip()) if raw else current_projects_dir(data_dir)
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    try:
        if os.name == "nt":
            os.startfile(str(directory))  # noqa: S606 - intentional shell open
        else:
            import subprocess
            subprocess.Popen(["xdg-open", str(directory)])
        return {"ok": True, "dir": str(directory), "opened": True}
    except Exception as exc:
        return {"ok": True, "dir": str(directory), "opened": False,
                "note": "无法打开文件夹：%s" % exc}


def dispatch(method: str, path: str, query=None, body=None, data_dir=None):
    """Route one project-library request. Returns ``(status_code, payload)``."""
    q = {}
    for key, value in (query or {}).items():
        q[key] = value[0] if isinstance(value, list) and value else value
    try:
        if method == "GET" and path == "/projects":
            return 200, list_projects(data_dir)
        if method == "GET" and path == "/projects/load":
            return 200, load_project(q.get("file", ""), data_dir)
        if method == "GET" and path == "/projects/settings":
            return 200, _settings_payload(data_dir)
        if method == "POST" and path == "/projects/save":
            return 200, save_project(body, data_dir)
        if method == "POST" and path == "/projects/delete":
            filename = (body or {}).get("file", "") if isinstance(body, dict) else ""
            return 200, delete_project(filename, data_dir)
        if method == "POST" and path == "/projects/delete-group":
            project_name = (body or {}).get("project", "") if isinstance(body, dict) else ""
            return 200, delete_project_group(project_name, data_dir)
        if method == "POST" and path == "/projects/settings":
            return 200, save_settings(body, data_dir)
        if method == "POST" and path == "/projects/open-folder":
            return 200, open_folder(body, data_dir)
        return 404, {"ok": False, "error": "not found: %s" % path}
    except ProjectError as exc:
        return exc.code, {"ok": False, "error": exc.message}
    except Exception as exc:  # keep the server alive on unexpected data
        return 500, {"ok": False, "error": "%s: %s" % (type(exc).__name__, str(exc)[:300])}
