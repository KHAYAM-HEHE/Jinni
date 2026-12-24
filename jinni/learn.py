""":learn TOOL - pick up a command-line tool Jinni doesn't know, from that tool's own --help.

Only `TOOL --help` (or -h) is run, only when you ask for it, without input, in an empty folder and with a time limit.
Subcommands are never tried out: some tools would start doing the thing instead of explaining it.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile

from .quoting import has_hidden, printable

_HEAD = re.compile(r"^\s{0,3}(?:[\w /()-]*\s)?(?:sub)?(?:commands?|actions?|positional arguments|verbs)\b[^:.]{0,30}:?\s*$", re.I)
_OPT_HEAD = re.compile(r"^\s{0,3}[\w /()-]*(?:options?|flags?|switches|optional arguments)\b[^:.]{0,20}:?\s*$", re.I)
_CMD = re.compile(r"^(\s{1,8})([a-z][\w:.-]*(?: [a-z][\w:.-]*)?)((?:, ?[a-z][\w:.-]*)*)((?:\s(?:<[^>]+>|\[[^\]]+\]|[A-Z][A-Z_-]+|\.\.\.))*)(?:\s{2,}|\s+[-:]\s+|\t+)(\S.*)$")
_OPT = re.compile(r"^\s{1,10}(?:-\w,?\s+)?(--[a-z][\w-]*)(?:[ =](<[^>]+>|\[[^\]]+\]|[A-Z][A-Z_]+|(?:string|int|file|path|dir|strings|duration)\b))?(?:\s{2,}|\t+)(\S.*)$")
_SKIP = {"help", "completion", "completions", "version", "--help", "--version"}
MAX = 120


class LearnError(Exception):
    pass


def read_help(path: str, timeout: float = 8.0) -> str:
    """The tool's help text."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    best = ""
    with tempfile.TemporaryDirectory(prefix="jinni_learn_", ignore_cleanup_errors=True) as d:
        for arg in ("--help", "-h"):
            env = {**os.environ, "PAGER": "cat", "MANPAGER": "cat", "NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "160"}
            try:
                p = subprocess.Popen([path, arg], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     cwd=d, env=env, creationflags=flags)
            except OSError as ex:
                raise LearnError(f"couldn't start it: {ex.strerror or ex}")
            try:
                raw = p.communicate(timeout=timeout)[0]
            except subprocess.TimeoutExpired:
                _stop(p)
                raise LearnError(f"it didn't answer {arg} within {timeout:.0f} seconds")
            text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|.\x08", "", _decode(raw[:400_000])).replace("\r", "")
            if len(text) > len(best):
                best = text
            if p.returncode == 0 and len(text) > 80:
                break
    return best


def _decode(raw: bytes) -> str:
    return raw.decode("utf-16-le" if raw[:200].count(0) > len(raw[:200]) // 4 else "utf-8", "replace").lstrip("\ufeff")


def _stop(p):
    """End the help process and anything it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        p.kill()
    try:
        p.communicate(timeout=3)
    except subprocess.TimeoutExpired:
        pass


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _slot(arg: str) -> str:
    n = re.sub(r"\W+", "_", arg.strip("<>[]. ").lower()).strip("_")
    return "{{" + (n or "value") + "}}"


def parse_help(tool: str, text: str) -> list:
    """Help text -> a library page: [tool, "any", summary, [[description, command], ...]]"""
    ex: dict[str, str] = {}
    lines = text.splitlines()
    section, summary = "", ""
    for i, line in enumerate(lines):
        if _HEAD.match(line) and not _OPT_HEAD.match(line):
            section = "cmd"
            continue
        if _OPT_HEAD.match(line):
            section = "opt"
            continue
        if re.match(r"^\S.*:\s*$", line):   # another heading; tools like gh and docker group their commands under names of their own
            section = "cmd" if section == "cmd" else ""
            continue
        if i + 1 < len(lines) and re.match(r"^\s{2,8}-", line) and not re.search(r"\S\s{2,}\S", line) \
                and re.match(r"^\s+[A-Za-z]", lines[i + 1]) and _indent(lines[i + 1]) > _indent(line):
            line = line + "    " + lines[i + 1].strip()     # the explanation is on the next line
        m = _OPT.match(line)
        if m and section != "cmd":
            opt, val, desc = m.groups()
            if opt not in _SKIP:
                ex.setdefault(f"{tool} {opt}" + (f" {_slot(val)}" if val and not val.startswith("[") else ""), desc)
            continue
        m = _CMD.match(line)
        if m and section == "cmd":
            _, name, _, args, desc = m.groups()
            if name not in _SKIP and name.lower() != tool.lower():
                need = [a for a in re.findall(r"<[^>]+>|\[[^\]]+\]|[A-Z][A-Z_-]+", args or "") if not a.startswith("[")]
                ex.setdefault(" ".join([tool, name.rstrip(":"), *map(_slot, need)]), desc)
            continue
        if section == "cmd" and re.match(r"^\s+[a-z][\w-]*(?:,\s*[a-z][\w-]*){2,},?\s*$", line):   # npm: "access, adduser, audit, ..."
            for name in re.findall(r"[a-z][\w-]*", line):
                if name not in _SKIP:
                    ex.setdefault(f"{tool} {name}", f"{tool} {name.replace('-', ' ')}")
            continue
        s = line.strip()
        if not summary and re.match(r"[A-Z]", s) and len(s) > 12 and not re.match(r"(?i)usage|copyright|version|options|examples?\b", s) and not re.search(r"[A-Za-z]:\\|(?:^|\s)/\w|\bv?\d+\.\d+|https?:", s) and s.count("  ") == 0:
            summary = s
    out = []
    for cmd, desc in ex.items():
        desc = printable(re.sub(r"\s+", " ", desc)).strip().rstrip(".")[:140]
        if desc and len(cmd) < 120 and not has_hidden(cmd):
            out.append([desc, cmd])
    subs = [e for e in out if not e[1].split()[1].startswith("-")]
    return [tool, "any", printable(summary)[:140], (subs + [e for e in out if e not in subs])[:MAX]]


def learn(tool: str, path: str) -> list:
    page = parse_help(tool, read_help(path))
    if not page[3]:
        raise LearnError("its --help has no list of commands or options that I can read")
    return page
