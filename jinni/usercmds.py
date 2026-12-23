"""Your own commands: named combos of steps, with variables.

Define one (inside Jinni):

    :def go app mode=debug = cargo build --profile {mode} && cargo run --profile {mode} -- {app}   # build and run an app

Call it like any command:

    go server              -> app=server, mode=debug
    go server release      -> mode=release (positional)
    go server mode=release -> same, by name

* Steps are separated by `&&`. They run one after another, and the combo stops at the first failing step.
* `{var}` anywhere in a step is a variable. Variables you don't declare in the header are added automatically
  (as required ones, in order of appearance).
* A step can call another of your commands, so combos can be built from combos:
      :def build = npm run build
      :def test  = npm test
      :def ship target = build && test && deploy {target}
* `:def NAME from last N` turns the last N commands you ran into a combo.
* A step keeps the shell it was defined in (PowerShell, cmd or bash), so a combo still works after `:shell bash`.

Everything is stored in ~/.jinni/commands.json (plain JSON, safe to hand-edit).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field

from . import store
from .quoting import _State, cmd_double, ps_single, quote, sh_single

NAME_RE = re.compile(r"[A-Za-z_][\w.-]*$")
VAR_RE = re.compile(r"\{(\w+)\}")
RESERVED = {"cd", "exit", "quit", "help", "cls", "clear"}


class UserCommandError(ValueError):
    pass


class MissingArgs(UserCommandError):
    def __init__(self, cmd: "UserCommand", missing: list[str], values: dict[str, str]):
        self.cmd, self.missing, self.values = cmd, missing, values
        super().__init__(f"{cmd.name} needs " + ", ".join(f"<{m}>" for m in missing))


@dataclass
class UserCommand:
    name: str
    steps: list[str]
    params: list[str] = field(default_factory=list)
    defaults: dict[str, str] = field(default_factory=dict)
    desc: str = ""
    flavor: str = "ps"

    def signature(self) -> str:
        parts = [self.name]
        for p in self.params:
            parts.append(f"[{p}={self.defaults[p]}]" if p in self.defaults else f"<{p}>")
        return " ".join(parts)

    def template_call(self) -> str:
        """What the ghost shows when suggesting this command: required vars as <placeholders>."""
        return " ".join([self.name] + [f"<{p}>" for p in self.params if p not in self.defaults])

    def summary(self) -> str:
        return self.desc or " → ".join(self.steps)

    def retrieval_text(self) -> str:
        words = re.sub(r"[_\-.]", " ", self.name)
        return f"{words} {self.desc} " + " ".join(VAR_RE.sub(r"\1", s) for s in self.steps)


# ------------------------------------------------------------------ parsing helpers

def _split_top(text: str, sep: str) -> list[str]:
    """Split on `sep` outside quotes."""
    out, buf, quote, i = [], [], None, 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == quote:
                quote = None
            buf.append(ch)
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif text.startswith(sep, i):
            out.append("".join(buf))
            buf = []
            i += len(sep)
            continue
        else:
            buf.append(ch)
        i += 1
    out.append("".join(buf))
    return out


def split_steps(body: str) -> list[str]:
    return [s.strip() for s in _split_top(body, "&&") if s.strip()]


def split_args(line: str) -> list[str]:
    """Whitespace split that keeps quoted chunks together (and keeps backslashes, for Windows paths)."""
    toks = re.findall(r'"[^"]*"|\'[^\']*\'|\S+', line)
    return toks


def _unquote(v: str) -> str:
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def _quote(v: str, flavor: str) -> str:
    """A value you typed, as one argument. $names still expand; anything that would *run* something doesn't."""
    if not re.search(r"[\s;&|<>()`'\"]", v):
        return v
    if not re.search(r"\$\(|[`\"\\]", v):
        return f'"{v}"'
    return quote(v, flavor)


def _insert(step: str, values: dict[str, str], flavor: str) -> str:
    """Fill {vars}, escaping each value for where it stands: inside '...', inside "...", or on its own."""
    st = _State(flavor)
    out, pos = "", 0
    for m in VAR_RE.finditer(step):
        lit = step[pos:m.start()]
        st.feed(lit)
        out += lit
        pos = m.end()
        v = values.get(m.group(1))
        if v is None:
            out += m.group(0)
        elif st.q == "'":
            out += sh_single(v) if flavor == "sh" else ps_single(v)
        elif st.q == '"' and flavor == "cmd":
            out += cmd_double(v)
        elif st.q == '"':
            esc = "\\" if flavor == "sh" else "`"
            out += re.sub(r'(["`]|\$\()', lambda x: esc + x.group(1), v)
        else:
            out += _quote(v, flavor)
        st.seen += "x"
    return out + step[pos:]


def parse_definition(text: str, flavor: str) -> UserCommand:
    """`name [p1 p2=default ...] = step && step   # description`"""
    text = text.strip()
    parts = _split_top(text, " = ")
    if len(parts) < 2:
        if "=" in text and not re.search(r"\s=\s", text):
            raise UserCommandError("put spaces around the = that starts the steps:  :def go x = cmd1 && cmd2 {x}")
        raise UserCommandError("usage:  :def NAME [var var=default …] = step1 && step2 {var}   # description")
    head, body = parts[0], " = ".join(parts[1:])
    desc = ""
    c = _split_top(body, " # ")
    if len(c) > 1:
        body, desc = c[0], " # ".join(c[1:]).strip()
    toks = head.split()
    if not toks:
        raise UserCommandError("the command needs a name")
    name = toks[0]
    if not NAME_RE.match(name):
        raise UserCommandError(f"bad name {name!r}: use letters, digits, _ - .")
    if name.lower() in RESERVED:
        raise UserCommandError(f"{name!r} is reserved")
    params, defaults = [], {}
    for t in toks[1:]:
        k, eq, v = t.partition("=")
        if not re.fullmatch(r"\w+", k):
            raise UserCommandError(f"bad variable {t!r}")
        params.append(k)
        if eq:
            defaults[k] = _unquote(v)
    steps = split_steps(body)
    if not steps:
        raise UserCommandError("no steps given")
    for s in steps:  # undeclared {vars} become required params
        for v in VAR_RE.findall(s):
            if v not in params:
                params.append(v)
    return UserCommand(name, steps, params, defaults, desc, flavor)


# ------------------------------------------------------------------ store

class UserCommands:
    def __init__(self, path: str):
        self.path = path
        self.items: dict[str, UserCommand] = {}
        self.version = 0
        try:
            self.load()
        except OSError as ex:
            store.log.error("could not read your commands: %s", ex)

    def load(self):
        data = store.read_json(self.path) or {}  # OSError: can't be opened now, so don't replace what's there
        self.items = {}
        for d in data.get("commands") or []:
            try:
                uc = UserCommand(**d)
                self.items[uc.name.lower()] = uc
            except (TypeError, AttributeError) as ex:
                store.log.warning("skipped one of your commands: %s", ex)
        self.version += 1

    def save(self):
        # these you wrote yourself: if they can't be saved, say so (OSError reaches the shell)
        store.atomic_write(self.path, json.dumps({"commands": [asdict(c) for c in self.items.values()]},
                                                 indent=2, ensure_ascii=False))
        self.version += 1

    def get(self, name: str) -> UserCommand | None:
        return self.items.get(name.lower())

    def add(self, uc: UserCommand):
        with store.locked(self.path):
            self.load()  # keep what another terminal defined
            self.items[uc.name.lower()] = uc
            self.save()

    def remove(self, name: str) -> bool:
        with store.locked(self.path):
            self.load()
            if self.items.pop(name.lower(), None):
                self.save()
                return True
        return False

    # -------------------------------------------------- calling
    def parse_call(self, line: str):
        """-> (command, values, missing) if the line starts with one of your commands, else None."""
        toks = split_args(line.strip())
        if not toks:
            return None
        uc = self.get(toks[0])
        if not uc:
            return None
        values: dict[str, str] = {}
        positional = []
        for t in toks[1:]:
            k, eq, v = t.partition("=")
            if eq and k in uc.params:
                values[k] = _unquote(v)
            else:
                positional.append(t)
        free = [p for p in uc.params if p not in values]
        for i, t in enumerate(positional):
            if i < len(free):
                values[free[i]] = _unquote(t)
            elif free:  # extra words go to the last variable ("go say hello world")
                last = free[-1]
                values[last] = values[last] + " " + _unquote(t)
        for p, d in uc.defaults.items():
            values.setdefault(p, d)
        missing = [p for p in uc.params if p not in values]
        return uc, values, missing

    def is_call(self, line: str) -> bool:
        toks = split_args(line.strip())
        return bool(toks) and self.get(toks[0]) is not None

    def expand(self, line: str, _depth: int = 0) -> list[tuple[str, str]]:
        """Flatten a call into [(step, flavor), ...]. Raises MissingArgs / UserCommandError."""
        if _depth > 8:
            raise UserCommandError("your commands call each other in a loop")
        r = self.parse_call(line)
        if r is None:
            raise UserCommandError("not one of your commands")
        uc, values, missing = r
        if missing:
            raise MissingArgs(uc, missing, values)
        out: list[tuple[str, str]] = []
        for step in uc.steps:
            s = _insert(step, values, uc.flavor)
            if self.is_call(s) and split_args(s)[0].lower() != uc.name.lower():
                out += self.expand(s, _depth + 1)
            elif self.is_call(s):
                raise UserCommandError(f"{uc.name} calls itself")
            else:
                out.append((s, uc.flavor))
        return out

    def preview(self, line: str) -> str:
        try:
            return " → ".join(s for s, _ in self.expand(line))
        except MissingArgs as ex:
            return f"needs {', '.join('<' + m + '>' for m in ex.missing)} · " + ex.cmd.summary()
        except UserCommandError as ex:
            return str(ex)

    def fill_template(self, line: str) -> str:
        """`go` -> `go <app>` (missing variables become placeholders the UI can tab to)."""
        r = self.parse_call(line)
        if not r:
            return line
        uc, values, missing = r
        return line.rstrip() + "".join(f" <{m}>" for m in missing)
