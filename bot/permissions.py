"""
Bot-level permission system.
─────────────────────────────
Owner   : HR_LY  (مقيّد في الكود — لا يمكن تغييره)
DJs     : قائمة يديرها المالك، محفوظة في bot/data/djs.json
Any DJ  : يقدر يشغّل أغاني ويتخطى ويرى القائمة
Owner   : يقدر يضيف/يزيل DJs
"""

import json
import logging
import os
import tempfile
from typing import Set

logger = logging.getLogger(__name__)

OWNER_USERNAME = "HR_LY"   # المالك الدائم — لا تغيّره

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
_DATA_FILE = os.path.join(_DATA_DIR, "djs.json")


def _load() -> Set[str]:
    """Load DJ usernames from disk (stored in lowercase)."""
    try:
        os.makedirs(_DATA_DIR, exist_ok=True)
        if os.path.exists(_DATA_FILE):
            with open(_DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return {u.lower() for u in data.get("djs", [])}
    except Exception as exc:
        logger.warning("Could not load DJ list: %s", exc)
    return set()


def _save(djs: Set[str]) -> bool:
    """Persist DJ set using atomic write (temp → rename). Returns True on success."""
    try:
        os.makedirs(_DATA_DIR, exist_ok=True)
        payload = json.dumps({"djs": sorted(djs)}, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(dir=_DATA_DIR, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, _DATA_FILE)   # atomic on POSIX
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
    except Exception as exc:
        logger.error("Could not save DJ list: %s", exc)
        return False
    return True


# ── In-memory set, loaded once at import ──────────────────────────────
_djs: Set[str] = _load()


def is_owner(username: str) -> bool:
    return username.lower() == OWNER_USERNAME.lower()


def is_allowed(username: str) -> bool:
    """Return True for the owner OR any added DJ."""
    return is_owner(username) or username.lower() in _djs


def add_dj(username: str) -> bool:
    """Add a DJ. Returns False if already in list, is owner, or save fails."""
    key = username.lower()
    if is_owner(username) or key in _djs:
        return False
    _djs.add(key)
    if not _save(_djs):
        _djs.discard(key)   # rollback in-memory on disk failure
        return False
    return True


def remove_dj(username: str) -> bool:
    """Remove a DJ. Returns False if not found or save fails."""
    key = username.lower()
    if key not in _djs:
        return False
    _djs.discard(key)
    if not _save(_djs):
        _djs.add(key)       # rollback in-memory on disk failure
        return False
    return True


def list_djs() -> list[str]:
    """Return sorted DJ list (lowercase names as stored)."""
    return sorted(_djs)
