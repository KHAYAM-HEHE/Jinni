"""Put values into shell commands without ever letting them become code.

File names, folder names and words from a request end up inside PowerShell, cmd and bash commands. A file can be
called `$(calc).txt` or `a & del b`, so every value is escaped for the exact spot it lands in: bare, inside '...',
inside "...", or inside a PowerShell script that cmd passes along in quotes.

* `quote(value, flavor)`          one value as one argument
* `render_template(template, flavor, get)`  fill {{slot}} / {{slot:fmt}} placeholders
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

PLACEHOLDER = re.compile(r"\{\{(\w+)(?::(\w+))?\}\}")

_SAFE = {
    "ps": re.compile(r"(?!@)[\w.\-+/\\:*?~=%!^@]+"),
    "sh": re.compile(r"[\w@%+=:,./\-~*?]+"),
    "cmd": re.compile(r"[\w.\-+/\\:*?~=@#$!%]+"),
}
_PS_SINGLE = "'\u2018\u2019\u201a\u201b"   # PowerShell treats typographic quotes as quotes
_PS_DOUBLE = "\"\u201c\u201d\u201e"
_CMD_DYNAMIC = {"CD", "DATE", "TIME", "RANDOM", "ERRORLEVEL", "CMDCMDLINE", "CMDEXTVERSION", "HIGHESTNUMANODENUMBER"}
# a variable the user typed on purpose at the start of a path ($HOME/x, $env:TEMP\x, %TEMP%\x) still expands
_VAR_PATH = {
    "sh": re.compile(r"\$(?:\w+|\{\w+\})(?:/[\w./\-]*)?"),
    "ps": re.compile(r"\$(?:env:\w+|HOME|PWD)(?:[\\/][\w.\\/\-]*)?", re.I),
    "cmd": re.compile(r"%\w+%(?:\\[\w.\\\-]*)?"),
}


@dataclass
class Val:
    text: str
    kind: str = "word"   # word | path | raw (a command the user asked for) | done (already safe, insert as is)


def _clean(v: str) -> str:
    return re.sub(r"[\x00\r\n]+", " ", v)


# ------------------------------------------------------------------ inside quotes

def ps_single(v: str) -> str:
    return "".join(c * 2 if c in _PS_SINGLE else c for c in v)


def ps_double(v: str) -> str:
    return "".join("`" + c if c in _PS_DOUBLE + "`$" else c for c in v)


def sh_single(v: str) -> str:
    return v.replace("'", "'\\''")


def sh_double(v: str) -> str:
    return re.sub(r'([\\"$`])', r"\\\1", v)


def _cmd_vars(v: str) -> bool:
    """Would cmd expand a %variable% in here?"""
    for m in re.finditer(r"%(?=([^%]+)%)", v):
        name = m.group(1).split(":", 1)[0].upper()
        if name in _CMD_DYNAMIC or name in {k.upper() for k in os.environ}:
            return True
    return False


def cmd_double(v: str) -> str:
    """Text inside "..." on a cmd line. % can't be escaped inside quotes, so step outside for it."""
    v = v.replace('"', '""')
    return v.replace("%", '"^%"') if _cmd_vars(v) else v


def cmd_bare(v: str) -> str:
    """Text for `echo`, which prints quotes: escape with carets instead."""
    v = re.sub(r'([\^&|<>()"])', r"^\1", v)
    if _cmd_vars(v):
        v = v.replace("%", "^%")
    return re.sub(r"(^|\s)(\d)$", r"\1^\2", v)  # `echo 2> f` would redirect stderr


# ------------------------------------------------------------------ one argument

def is_safe(v: str, flavor: str, path: bool = False) -> bool:
    if not _SAFE[flavor].fullmatch(v):
        return False
    return not (flavor == "cmd" and (_cmd_vars(v) or path and "=" in v))


def quote(v: str, flavor: str, path: bool = False, nested: bool = False) -> str:
    """`v` as exactly one argument. `nested`: PowerShell code that cmd carries inside "..." (single quotes only)."""
    v = _clean(v)
    if path and v.startswith("-"):   # a file called -rf is not an option
        v = ("./" if flavor == "sh" else ".\\") + v
    if v and is_safe(v, flavor, path) or path and _VAR_PATH[flavor].fullmatch(v):
        return v
    if path and flavor != "sh" and len(v) > 3:
        v = v.rstrip("\\") or v   # "C:\my dir\" would escape the closing quote for native programs
    if flavor == "sh":
        if path and v.startswith("~/"):
            return "~/" + quote(v[2:], "sh")
        return "'" + sh_single(v) + "'"
    if flavor == "ps":
        if nested or any(c in v for c in _PS_DOUBLE + "`$"):
            return "'" + ps_single(v) + "'"
        return '"' + v + '"'
    return '"' + cmd_double(v) + '"'


# ------------------------------------------------------------------ templates

_WORD_END = set(" \t;|&<>(){},'\"")
_PS_IN_CMD = re.compile(r'powershell[^"]*?-(?:Command|c)\s+"$', re.I)


class _State:
    """Where in the template are we: which quotes are open (for the shell, and for PowerShell carried by cmd)."""

    def __init__(self, flavor: str):
        self.flavor = flavor
        self.q = ""            # open quote in the shell's own eyes
        self.nested = False    # inside powershell -Command "..."
        self.inner = ""        # open quote inside that PowerShell script
        self.inner_dq = False  # bash: inside "..." written within '...' (a line for ~/.bashrc)
        self.seen = ""

    def feed(self, text: str):
        i = 0
        while i < len(text):
            c = text[i]
            self.seen += c
            f = self.flavor
            if f == "cmd":
                if self.nested and c == "\\" and text[i + 1:i + 2] == '"':  # \" = a quote for PowerShell
                    self.seen += '"'
                    self.q = "" if self.q else '"'
                    self._inner('"')
                    i += 2
                    continue
                if c == '"':
                    self.q = "" if self.q else '"'
                    if self.nested:
                        self.nested, self.inner = False, ""
                    elif self.q and _PS_IN_CMD.search(self.seen):
                        self.nested = True
                elif self.nested:
                    self._inner(c)
            elif self.q:
                if c == self.q:
                    self.q, self.inner_dq = "", False
                elif f == "sh" and self.q == '"' and c == "\\" or f == "ps" and self.q == '"' and c == "`":
                    self.seen += text[i + 1:i + 2]
                    i += 1
                elif f == "sh" and self.q == "'" and c == '"':
                    self.inner_dq = not self.inner_dq
            elif c in "'\"":
                self.q = c
            elif c == "\\" and f == "sh":
                self.seen += text[i + 1:i + 2]
                i += 1
            i += 1

    def _inner(self, c: str):
        if self.inner:
            if c == self.inner:
                self.inner = ""
        elif c in "'\"":
            self.inner = c


def _cmd_carry(v: str, in_quotes: bool) -> str:
    """PowerShell text carried on a cmd line."""
    return cmd_double(v) if in_quotes else cmd_bare(v.replace('"', '\\"'))


def _command_position(before: str) -> bool:
    return not before.strip() or before.rstrip()[-1] in ";|{"


def render_template(template: str, flavor: str, get) -> str:
    """Fill the placeholders. `get(slot, fmt) -> Val | None`; None leaves `<slot>` for the user to fill in."""
    parts: list = []     # literal strings and Val / placeholder names
    pos = 0
    for m in PLACEHOLDER.finditer(template):
        parts.append(template[pos:m.start()])
        v = get(m.group(1), m.group(2))
        parts.append(v if v is not None else Val(f"<{m.group(1)}>", "done"))
        pos = m.end()
    parts.append(template[pos:])

    st = _State(flavor)
    out = ""
    i = 0
    while i < len(parts):
        p = parts[i]
        if isinstance(p, str):
            st.feed(p)
            out += p
            i += 1
            continue
        if p.kind in ("raw", "done"):
            out += p.text
            st.seen += "x"
            i += 1
            continue
        text = _clean(p.text)
        lang = "ps" if st.nested else flavor
        q = st.inner if st.nested else st.q
        if q:
            if lang == "ps":
                s = ps_single(text) if q == "'" else ps_double(text)
            elif lang == "sh":
                s = sh_double(text) if q == '"' or st.inner_dq else text
                if q == "'":
                    s = sh_single(s)
            else:
                s = cmd_double(text)
            out += _cmd_carry(s, bool(st.q)) if st.nested else s
            st.seen += "x"
            i += 1
            continue
        # ---- bare: treat the whole word around the placeholder as one argument
        if flavor == "cmd" and not st.nested and re.search(r"(?:^|[&|]\s*)echo\s[^&|]*$", out):
            out += cmd_bare(text)
            st.seen += "x"
            i += 1
            continue
        n = len(out)
        while n and out[n - 1] not in _WORD_END:
            n -= 1
        head = out[n:]
        word = head
        is_path = False
        safe = True
        j = i
        while j < len(parts):  # following parts that belong to the same word
            q2 = parts[j]
            if isinstance(q2, str):
                k = 0
                while k < len(q2) and q2[k] not in _WORD_END:
                    k += 1
                word += q2[:k]
                if k < len(q2):
                    break
            elif q2.kind == "raw":
                break
            else:
                t = _clean(q2.text)
                if q2.kind == "path":
                    is_path = True
                    if t.startswith("-") and not word:   # a file called -rf is not an option
                        t = ("./" if lang == "sh" else ".\\") + t
                if q2.kind != "done" and not (is_safe(t, lang, q2.kind == "path")
                                              or q2.kind == "path" and not word and _VAR_PATH[lang].fullmatch(t)):
                    safe = False
                word += t
            j += 1
        k = 0
        rest = ""
        if j < len(parts):
            q2 = parts[j]
            if isinstance(q2, str):
                while k < len(q2) and q2[k] not in _WORD_END:
                    k += 1
                rest = q2[k:]
        if safe:
            new = word
        elif lang == "sh":  # quote only the values: *.txt and ~ around them must stay special
            new, w = head, head
            last = parts[j] if j < len(parts) else None
            for q2 in parts[i:j + 1]:
                if isinstance(q2, str):
                    new += q2[:k] if q2 is last else q2
                elif q2.kind == "done":
                    new += q2.text
                elif q2.kind != "raw":
                    t = _clean(q2.text)
                    if q2.kind == "path" and t.startswith("-") and not w:
                        t = "./" + t
                    new += quote(t, "sh", q2.kind == "path" and not w)
                w += "x"
        else:
            new = quote(word, lang, is_path, nested=st.nested)
            if lang == "ps" and new[:1] in "'\"" and _command_position(out[:n]) and not st.nested:
                new = "& " + new
        if st.nested:
            new = _cmd_carry(new, bool(st.q))
        out = out[:n] + new
        st.seen += "x"
        if j < len(parts) and isinstance(parts[j], str):
            parts[j] = rest
        i = j
    return out


# ------------------------------------------------------------------ text shown to people

_INVISIBLE = re.compile("[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def has_hidden(s: str) -> bool:
    """Control characters, or characters that make text look like something it isn't."""
    return bool(_INVISIBLE.search(s))


def printable(s: str) -> str:
    return _INVISIBLE.sub(" ", s)
