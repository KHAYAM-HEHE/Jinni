"""Files in ~/.jinni: written atomically, shared safely between terminals, and never holding secrets by accident.

Also the local log (~/.jinni/jinni.log). It records errors only - never what you typed - and stays on this machine.
"""

from __future__ import annotations

import contextlib
import json
import logging
import logging.handlers
import os
import random
import re
import tempfile
import threading
import time

log = logging.getLogger("jinni")
log.addHandler(logging.NullHandler())
log.propagate = False


# ------------------------------------------------------------------ secrets

_KEYWORD = r"(?:password|passwd|pwd|passphrase|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credentials?)"
# a value that is only a reference: $PW, ${PW}, %PW%, <password>, {password}, *****
_REF = r"(?![\"']?(?:\$|%\w+%|<|\{|\*{3}))"
SECRET_RES = [re.compile(p, f) for p, f in [
    (r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_\w{20,}|\bglpat-[\w-]{16,}", 0),
    (r"\bpypi-[\w-]{20,}|\bnpm_[A-Za-z0-9]{20,}|\bhf_[A-Za-z0-9]{20,}|\bsk-[\w-]{16,}|\bsk_(?:live|test)_\w{10,}", 0),
    (r"\bxox[abposr]-[\w-]{10,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{30,}|\beyJ[\w-]{10,}\.[\w-]{10,}\.", 0),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY", 0),
    (r"://[^/\s:@]+:" + _REF + r"[^/\s@]+@", 0),
    (r"\b(?:bearer|basic)\s+" + _REF + r"[\w.~+/=-]{12,}", re.I),
    (r"(?<![A-Za-z])[\w-]*" + _KEYWORD + r"\w*[\"']?\s*(?:=|:\s)\s*" + _REF + r"[^\s\"']{4,}", re.I),
    (r"(?<![A-Za-z])[\w-]*" + _KEYWORD + r"\w*[\"']?\s*(?:=|:\s)\s*[\"']" + _REF + r"[^\"']{4,}", re.I),
    (r"--?" + _KEYWORD + r"\s+" + _REF + r"[^\s-]\S{3,}", re.I),
    (r"\b\w*" + _KEYWORD + r"\s+(?:to|is|as)\s+" + _REF + r"\S{4,}", re.I),
    (r"\bmysql\b.*\s-p" + _REF + r"\S+|\bsshpass\s+-p\s*" + _REF + r"\S+|\bcurl\b.*\s-u\s*[^\s:]+:" + _REF + r"\S+", re.I),
]]


def has_secret(text: str) -> bool:
    return any(r.search(text) for r in SECRET_RES)


def redact(text: str) -> str:
    for r in SECRET_RES:
        text = r.sub("[secret]", text)
    return text


# ------------------------------------------------------------------ log

class _Private(logging.Formatter):
    def format(self, record):
        s = redact(super().format(record))
        home = os.path.expanduser("~")
        return s.replace(home, "~").replace(home.replace("\\", "/"), "~") if len(home) > 3 else s


def setup_log(home: str):
    if any(isinstance(h, logging.handlers.RotatingFileHandler) for h in log.handlers):
        return
    try:
        h = logging.handlers.RotatingFileHandler(os.path.join(home, "jinni.log"), maxBytes=512_000, backupCount=1,
                                                 encoding="utf-8", delay=True)
    except OSError:
        return
    h.setFormatter(_Private("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.DEBUG if os.environ.get("JINNI_DEBUG") else logging.WARNING)


# ------------------------------------------------------------------ files

def _retry(fn):
    """Windows refuses to replace or lock a file for a moment while another program (antivirus, sync) reads it."""
    for wait in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            return fn()
        except PermissionError:
            time.sleep(wait)
    return fn()


def atomic_write(path: str, text: str):
    """All or nothing: a crash or full disk leaves the old file untouched."""
    path = os.path.realpath(path)   # keep a symlinked dotfile a symlink
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=d)  # 0600 on Linux/macOS
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        _retry(lambda: os.replace(tmp, path))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def save(path: str, text: str) -> bool:
    """atomic_write for data Jinni can live without: a failure is logged, not raised."""
    try:
        atomic_write(path, text)
        return True
    except OSError as ex:
        log.error("could not save %s: %s", os.path.basename(path), ex)
        return False


def keep_broken(path: str, why) -> str | None:
    """Move an unreadable file aside instead of overwriting it, so nothing you had is lost."""
    dst = f"{path}.broken-{time.strftime('%Y%m%d-%H%M%S')}"
    log.error("%s is damaged (%s); kept as %s", os.path.basename(path), why, os.path.basename(dst))
    try:
        _retry(lambda: os.replace(path, dst))
        return dst
    except OSError:
        return None


def read_text(path: str) -> str:
    """UTF-8, with or without the invisible marker (BOM) Windows editors add; UTF-16 from old PowerShell too."""
    def read():
        with open(path, "rb") as f:
            return f.read()
    b = _retry(read)
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16")
    return b.decode("utf-8-sig")


def read_json(path: str, kind: type = dict):
    """The parsed file, or None if there isn't a usable one (a damaged one is moved aside).

    Raises OSError if the file is there but can't be opened: that is not the same as empty, and must not be saved over.
    """
    try:
        data = json.loads(read_text(path))
        if not isinstance(data, kind):
            raise ValueError(f"expected {kind.__name__}")
        return data
    except FileNotFoundError:
        return None
    except ValueError as ex:   # includes bad JSON and bad UTF-8
        keep_broken(path, ex)
        return None


_local = threading.RLock()
_held: dict[str, int] = {}


@contextlib.contextmanager
def locked(path: str, timeout: float = 6.0):
    """One writer at a time, across terminals. If the lock can't be had, go on without it rather than hang."""
    lock = path + ".lock"
    with _local:
        if _held.get(lock):   # already ours
            yield
            return
        f = None
        got = False
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            f = open(lock, "a+b")
            end = time.monotonic() + timeout
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        f.seek(0)
                        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    got = True
                    break
                except OSError:
                    if time.monotonic() > end:
                        log.warning("lock on %s is busy", os.path.basename(path))
                        break
                    time.sleep(random.uniform(0.005, 0.03))  # uneven, so nobody is always too late
        except OSError as ex:
            log.warning("no lock for %s: %s", os.path.basename(path), ex)
        _held[lock] = 1
        try:
            yield
        finally:
            _held.pop(lock, None)
            if f:
                if got and os.name == "nt":
                    import msvcrt
                    with contextlib.suppress(OSError):
                        f.seek(0)
                        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                f.close()
