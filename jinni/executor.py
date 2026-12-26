"""Running commands in the chosen shell flavor, plus in-process builtins."""

from __future__ import annotations

import base64
import contextlib
import functools
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from . import store
from .store import log

IS_WIN = os.name == "nt"

CMD_BUILTINS = set("""assoc break call cd chdir cls color copy date del dir echo endlocal erase exit for ftype goto if
md mkdir mklink move path pause popd prompt pushd rd rem ren rename rmdir set setlocal shift start time title type ver
verify vol""".split())
# understood by every flavor (jinni handles cd/exit itself)
UNIVERSAL = {"cd", "chdir", "exit", "quit", "cls", "clear", "echo", "pushd", "popd", "deactivate", "source"}
PS_ALIASES = set("""ls dir cat type rm del erase rmdir rd cp copy cpi mv move mi ren rni pwd gl sl mkdir md echo write
sort where ? % foreach select kill ps gps history h r gci gc sc ac ni ii iex iwr irm curl wget man help diff fc
measure tee start saps spps sleep popd pushd clc cli gcm gm gal""".split())
# real executables that are also everyday English words: need stronger evidence to be treated as commands
AMBIGUOUS_FIRST = set("""where find sort more type start time date help tree set open print copy move replace label
expand compact format shutdown cut make which show list kill wait run convert change close clear what how""".split())
SH_BUILTINS = set("""alias bg cd echo eval exec exit export fg history jobs kill pwd read set source test type ulimit
umask unalias unset wait""".split())


@functools.lru_cache(maxsize=512)
def which(name: str) -> str | None:
    try:
        return shutil.which(name)
    except (OSError, ValueError):
        return None


def wsl_distro() -> str | None:
    """First installed WSL distro that is a real Linux (skips docker-desktop helper distros)."""
    wsl = shutil.which("wsl")
    if not wsl:
        return None
    try:
        raw = subprocess.run([wsl, "-l", "-q"], capture_output=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        text = raw.decode("utf-16-le", errors="ignore") if b"\x00" in raw else raw.decode(errors="ignore")
    except (OSError, subprocess.SubprocessError) as ex:
        log.warning("could not list WSL distros: %s", ex)
        return None
    names = [n.strip().strip("\x00") for n in text.splitlines() if n.strip().strip("\x00")]
    for n in names:
        if not n.lower().startswith("docker-desktop"):
            return n
    return None


@functools.lru_cache(maxsize=1)
def detect_bash() -> tuple[str | None, str, str | None]:
    """Return (executable, style, wsl distro). style: 'wsl' (preferred), 'git' or 'native'."""
    if not IS_WIN:
        return shutil.which("bash"), "native", None
    distro = wsl_distro()
    if distro:
        return shutil.which("wsl"), "wsl", distro
    for p in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe"):
        if os.path.exists(p):
            return p, "git", None
    return None, "none", None


def _unquote(s: str, flavor: str) -> tuple[str, bool]:
    """Undo quoting.py: -> (text, was it in single quotes, so nothing in it expands)."""
    if flavor == "sh" and "'" in s and s[0] not in "\"$":
        try:
            parts = shlex.split(s)
            if len(parts) == 1:
                return parts[0], not s.startswith("~")
        except ValueError:
            pass
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        body = s[1:-1]
        if s[0] == "'":
            return body.replace("''", "'"), True
        return body, False
    return s.strip("\"'"), False


_EXPANDS = re.compile(r"[\\`*?\[{]|\$\(")


def _needs_bash(line: str) -> bool:
    """`cd My\\ Folder`, `cd $(git rev-parse --show-toplevel)`, `export A=1 B=2`, `export DAY=$(date)`: only bash can say
    what these mean. It runs them, and Jinni picks up the folder and the variables afterwards (Executor._follow)."""
    if re.match(r"cd\s", line):
        return bool(_EXPANDS.search(re.sub(r"'[^']*'|\\'", "_", line)))
    m = re.match(r"export\s+[A-Za-z_]\w*=(.*)", line, re.S)
    if not m:
        return False
    value = m.group(1)
    if re.fullmatch(r"'[^']*'(?:\\''[^']*')*", value):
        return False
    return not re.fullmatch(r'"[^"]*"|[^\s"\'~#]*', value) or bool(_EXPANDS.search(value)) \
        or any(name not in os.environ for name in re.findall(r"\$(\w+)", value))


def _exported(command: str) -> list[str]:
    """The variables an `export A=1 B="x y"` at the start of a command sets."""
    if not re.match(r"export\s", command.lstrip()):
        return []
    bare = re.sub(r"\\.|'[^']*'|\"(?:\\.|[^\"\\])*\"|\$\([^()]*\)|`[^`]*`", "_", command, flags=re.S)
    return re.findall(r"\s([A-Za-z_]\w*)=", re.split(r"[;&|\n]", bare.strip(), maxsplit=1)[0])


def detect_powershell() -> str:
    return shutil.which("pwsh") or shutil.which("powershell") or "powershell"


class Executor:
    def __init__(self, flavor: str):
        self.flavor = flavor
        self._here = os.environ.get("PWD") or os.path.expanduser("~")   # the last folder known to exist
        self.check_cwd()
        self.prev_dir = os.getcwd()
        self.ps_exe = detect_powershell() if IS_WIN else (shutil.which("pwsh") or "pwsh")
        self.bash_exe, self.bash_style, self.wsl_distro = detect_bash()
        from . import slots
        slots.BASH_STYLE = self.bash_style
        self.last_code = 0
        self.last_duration = 0.0
        self.dir_stack: list[str] = []   # pushd / popd
        self.my_vars: set[str] = set()   # variables you set at the prompt (see _native)
        self.ps_commands: set[str] = set()

    def load_ps_commands(self, cache_path: str):
        """Names of every cmdlet/function/alias PowerShell knows (cached for a week)."""
        try:
            if os.path.exists(cache_path) and time.time() - os.path.getmtime(cache_path) < 7 * 86400:
                with open(cache_path, encoding="utf-8") as f:
                    self.ps_commands = {l.strip().lower() for l in f if l.strip()}
                return
            out = subprocess.run([self.ps_exe, "-NoProfile", "-NonInteractive", "-Command",
                                  "Get-Command -CommandType Cmdlet,Function,Alias | ForEach-Object Name"],
                                 capture_output=True, text=True, timeout=60,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            names = {l.strip().lower() for l in out.splitlines() if l.strip()}
            if len(names) > 100:
                self.ps_commands = names
                store.save(cache_path, "\n".join(sorted(names)))
        except (OSError, ValueError, subprocess.SubprocessError) as ex:
            log.warning("could not list PowerShell commands: %s", ex)

    def check_cwd(self) -> str | None:
        """On Linux and macOS the folder you're in can be deleted, and then nothing works, not even `cd ..`.

        Moves to the closest folder that is still there and returns it, or None if nothing was wrong.
        """
        try:
            self._here = os.getcwd()
            return None
        except OSError:
            pass
        d = self._here
        while True:
            parent = os.path.dirname(d)
            try:
                os.chdir(d)
                break
            except OSError:
                if parent == d:
                    os.chdir(os.path.expanduser("~"))
                    break
                d = parent
        self._here = os.getcwd()
        return self._here

    # ------------------------------------------------ builtins
    def try_builtin(self, line: str) -> tuple[bool, str | None]:
        """Handle commands that must affect *this* process. Returns (handled, message)."""
        s = line.strip()
        if not s:
            return True, None
        bare = re.sub(r"'[^']*'|\"[^\"]*\"", "_", s.replace("\\'", "") if self.flavor == "sh" else s)  # `cd 'a; b'` is one command
        if "&&" in bare or "||" in bare or ";" in bare and not s.lower().startswith(("$env:", "set ")):
            return False, None
        low = s.lower()
        if self.flavor == "sh" and self.bash_style == "native":
            if _needs_bash(s):
                return False, None
            os.environ["PWD"] = os.getcwd()   # for `cd $PWD/x`

        m = re.fullmatch(r"(?:cd|chdir|set-location|sl|pushd)(?:\s+/d)?(?:\s+(?:-path\s+)?(.+))?", s, re.I)
        if m:
            target, literal = _unquote((m.group(1) or "").strip(), self.flavor)
            push = low.startswith("pushd") and self.flavor == "sh"
            if push and not target:   # a bare pushd swaps the two newest folders
                if not self.dir_stack:
                    return True, "pushd: no other directory"
                target, literal = self.dir_stack[-1], True
                push = "swap"
            if not target:
                if self.flavor == "cmd":
                    return True, os.getcwd()
                target = "~"
            if target == "-":
                target = self.prev_dir
            if not (literal and os.path.isdir(target)):
                target = self._expand_path(target)
            if not os.path.isdir(target):
                return True, f"cd: no such directory: {target}"
            here = os.getcwd()
            try:
                os.chdir(target)
            except OSError as ex:   # it exists, but you may not enter it
                return True, f"cd: {(ex.strerror or str(ex)).lower()}: {target}"
            self.prev_dir = here
            if push == "swap":
                self.dir_stack.pop()
            if push:
                self.dir_stack.append(here)
            return True, None
        if low == "popd" and self.flavor == "sh":
            if not self.dir_stack:
                return True, "popd: directory stack empty"
            here, target = os.getcwd(), self.dir_stack.pop()
            try:
                os.chdir(target)
            except OSError as ex:
                return True, f"popd: {(ex.strerror or str(ex)).lower()}: {target}"
            self.prev_dir = here
            return True, None
        if low in ("cd..", "cd\\"):
            self.prev_dir = os.getcwd()
            os.chdir(".." if low == "cd.." else os.path.splitdrive(os.getcwd())[0] + "\\")
            return True, None
        if re.fullmatch(r"[a-z]:", low) and IS_WIN:
            if os.path.isdir(low + "\\"):
                self.prev_dir = os.getcwd()
                os.chdir(low + "\\")
                return True, None

        # environment variables
        m = (re.fullmatch(r"set\s+\"([A-Za-z_]\w*)=(.*)\"", s, re.I) or re.fullmatch(r"set\s+([A-Za-z_][\w]*)=(.*)", s, re.I)
             if self.flavor == "cmd" else None) \
            or re.fullmatch(r"\$env:([A-Za-z_]\w*)\s*=\s*(.*)", s, re.I) \
            or re.fullmatch(r"export\s+([A-Za-z_]\w*)=(.*)", s)
        if m:
            val, literal = _unquote(m.group(2).strip(), self.flavor)
            os.environ[m.group(1)] = val if literal else os.path.expandvars(val)
            self.my_vars.add(m.group(1))
            which.cache_clear()   # PATH may be different now
            return True, None
        m = re.fullmatch(r"(?:unset(?:\s+-v)?\s|Remove-Item\s+env:)\s*([A-Za-z_]\w*(?:\s+[A-Za-z_]\w*)*)", s, re.I)
        if m:
            for name in m.group(1).split():
                os.environ.pop(name, None)
                self.my_vars.add(name)
            which.cache_clear()   # PATH may be different now
            return True, None

        # virtualenv activation (would otherwise die with the subprocess)
        m = re.fullmatch(r"(?:source\s+|\.\s+|&\s*)?[\"']?(.*?)[\\/](?:Scripts|bin)[\\/]activate(?:\.bat|\.ps1|\.fish)?[\"']?", s, re.I)
        if m:
            venv = os.path.abspath(self._expand_path(m.group(1) or "."))
            bindir = os.path.join(venv, "Scripts" if IS_WIN else "bin")
            if not os.path.isdir(bindir):
                return True, f"activate: no virtualenv at {venv}"
            os.environ["_JINNI_OLD_PATH"] = os.environ.get("_JINNI_OLD_PATH", os.environ.get("PATH", ""))
            os.environ["PATH"] = bindir + os.pathsep + os.environ["_JINNI_OLD_PATH"]
            os.environ["VIRTUAL_ENV"] = venv
            self.my_vars |= {"PATH", "VIRTUAL_ENV"}
            which.cache_clear()
            return True, f"activated {venv}"
        if low == "deactivate":
            if "_JINNI_OLD_PATH" in os.environ:
                os.environ["PATH"] = os.environ.pop("_JINNI_OLD_PATH")
            os.environ.pop("VIRTUAL_ENV", None)
            which.cache_clear()
            return True, None
        return False, None

    def _expand_path(self, p: str) -> str:
        p = os.path.expandvars(os.path.expanduser(p))
        if IS_WIN:
            p = re.sub(r"%([^%]+)%", lambda m: os.environ.get(m.group(1), m.group(0)), p)
            m = re.match(r"^/mnt/([a-z])(/.*)?$", p)
            if m:
                p = m.group(1).upper() + ":" + (m.group(2) or "\\").replace("/", "\\")
        return p

    # ------------------------------------------------ running
    def argv(self, command: str, flavor: str | None = None):
        flavor = flavor or self.flavor
        if flavor == "cmd":
            # /s + outer quotes: cmd strips them and runs the rest verbatim
            return f'cmd.exe /d /s /c "{command}"'
        if flavor == "ps":
            # pass a native program's real exit code through (powershell would otherwise report just 0/1)
            script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "
                      + command + "\n$__jinni_ok = $?; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
                      " elseif (-not $__jinni_ok) { exit 1 }")
            enc = base64.b64encode(script.encode("utf-16-le")).decode()
            return [self.ps_exe, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc]
        if flavor == "sh":
            if not self.bash_exe:
                raise RuntimeError("no bash found (install WSL or Git for Windows)")
            if self.bash_style == "wsl":
                return [self.bash_exe, "-d", self.wsl_distro, "-e", "bash", "-lc", command]
            return [self.bash_exe, "-lc", command]
        raise ValueError(flavor)

    def _native(self, command: str, report: str) -> tuple[str, dict]:
        """A command for bash on Linux or macOS -> (what bash gets, its environment).

        Every command starts a login shell, whose profile files may set variables again: Debian's /etc/profile and
        macOS's path_helper rebuild PATH, which would undo an activated virtualenv. So what you set at the prompt is
        put back after them. The values travel in the environment, because everyone can read a command line.
        On its way out bash writes the folder it ended up in to `report`, so `mkdir x && cd x` moves you too, followed
        by the variables an `export` set.
        """
        env, setup = dict(os.environ), []
        for name in sorted(self.my_vars):
            if name in env:
                env["_JINNI_" + name] = env[name]
                setup.append(f'export {name}="$_JINNI_{name}"; unset _JINNI_{name}; ')
            else:
                setup.append(f"unset {name}; ")
        # the profile may have moved; `cd - && ls` needs to know where you were
        setup.append(f"builtin cd -- {shlex.quote(os.getcwd())} 2>/dev/null; OLDPWD={shlex.quote(self.prev_dir)}; ")
        found = "".join(f' ${{{name}+"{name}=${name}"}}' for name in _exported(command))
        setup.append("trap " + shlex.quote(f"printf '%s\\0' \"$PWD\"{found} 2>/dev/null >| {shlex.quote(report)}") + " EXIT; ")
        return "".join(setup) + command, env

    def _follow(self, report: str):
        """Go where the command went, and keep what it exported. No report (it was killed, or `exec` replaced the
        shell): stay here."""
        try:
            with open(report, encoding="utf-8", errors="surrogateescape", newline="") as f:
                there, *found = f.read().split("\0")
            for item in found:
                name, eq, value = item.partition("=")
                if eq:
                    os.environ[name] = value
                    self.my_vars.add(name)
                    which.cache_clear()
            here = os.getcwd()
            if there and not os.path.samefile(there, here):
                os.chdir(there)
                self.prev_dir = here
        except OSError as ex:
            log.debug("staying in this folder: %s", ex)

    def run(self, command: str, flavor: str | None = None) -> int:
        t = time.time()
        env = report = None
        if (flavor or self.flavor) == "sh" and self.bash_style == "native":
            try:
                fd, report = tempfile.mkstemp(prefix="jinni_")
                os.close(fd)
            except OSError as ex:   # a full disk must not stop you from freeing space
                log.warning("cd inside a command won't be followed: %s", ex)
            command, env = self._native(command, report or os.devnull)
        try:
            p = subprocess.Popen(self.argv(command, flavor), cwd=os.getcwd(), env=env)
            while True:
                try:
                    code = p.wait()
                    break
                except KeyboardInterrupt:
                    # child received Ctrl+C too; wait for it to exit
                    continue
        except FileNotFoundError as ex:
            print(f"jinni: {ex}", file=sys.stderr)
            code = 127
        except RuntimeError as ex:
            print(f"jinni: {ex}", file=sys.stderr)
            code = 127
        if report:
            self._follow(report)
            with contextlib.suppress(OSError):
                os.unlink(report)
        self.last_code = code
        self.last_duration = time.time() - t
        return code

    # ------------------------------------------------ environment
    def available(self, word: str) -> bool:
        """Is `word` something this shell can run (program on PATH, builtin, cmdlet/alias)?"""
        low = word.lower()
        if self.flavor == "sh" and self.bash_style == "native":   # no `copy`, `move` or `del` here
            return low in UNIVERSAL or low in SH_BUILTINS or bool(which(word))
        if low in UNIVERSAL or low in CMD_BUILTINS or low in PS_ALIASES or low in self.ps_commands:
            return True
        if self.flavor == "sh" and low in SH_BUILTINS:
            return True
        return bool(which(word))

    def builtin_names(self) -> set[str]:
        """Words the shell itself understands: never a tool to learn about."""
        return UNIVERSAL | CMD_BUILTINS | PS_ALIASES | SH_BUILTINS | self.ps_commands

    def known_names(self) -> set[str]:
        """Every command name you could have meant (for typo fixes). Scanned once, lazily."""
        if getattr(self, "_known", None) is None:
            names = set(UNIVERSAL) | set(CMD_BUILTINS) | set(PS_ALIASES) | set(self.ps_commands)
            exts = {".exe", ".bat", ".cmd", ".com", ".ps1", ""} if IS_WIN else {""}
            for d in os.environ.get("PATH", "").split(os.pathsep):
                try:
                    for n in os.listdir(d):
                        stem, ext = os.path.splitext(n)
                        if ext.lower() in exts and stem:
                            names.add(stem.lower())
                except OSError:
                    continue
            self._known = names
        return self._known

    # ------------------------------------------------ classification
    def plausible(self, command: str) -> bool:
        """Is a generated string a real command for this flavor (vs. prose)?"""
        s = command.strip()
        if not s or len(s) > 400:
            return False
        words = s.split()
        if len(words) >= 5 and s.endswith(".") and not re.search(r"[|$=<>{}\\]|\s-\w", s):
            return False  # a sentence, not a command
        if self.flavor == "ps" and self.ps_commands:
            # every Verb-Noun cmdlet mentioned anywhere must actually exist (rejects Take-First, Kill-Process…)
            for tok in re.findall(r"(?<![\w$.-])([A-Za-z]+-[A-Za-z][A-Za-z0-9]+)(?![\w-])", s):
                if tok.lower() not in self.ps_commands and not tok.startswith("-"):
                    if re.match(r"(?i)(get|set|new|remove|add|clear|copy|move|rename|start|stop|restart|select|sort|where|"
                                r"format|out|write|read|invoke|measure|test|show|kill|take|find|search|convert|import|export|"
                                r"compare|group|resolve|split|join|enable|disable|update|install|uninstall)-", tok):
                        return False
        if self.flavor == "ps" and s[0] in "$([@.&":
            return True
        first = re.split(r"[\s|;<>]", s.lstrip("&. "), 1)[0].strip("\"'")
        low = first.lower()
        if self.flavor == "ps" and re.fullmatch(r"[a-z]+-[a-z][a-z0-9]+", low):
            return low in self.ps_commands if self.ps_commands else True
        if self.flavor == "ps" and low in self.ps_commands:
            return True
        if low in CMD_BUILTINS and self.flavor in ("cmd", "ps"):
            return True
        if low in SH_BUILTINS and self.flavor == "sh":
            return True
        if self.flavor == "sh" and low in {"ls", "grep", "find", "cat", "sed", "awk", "ps", "du", "df", "tar", "curl", "wget",
                                           "head", "tail", "sort", "uniq", "wc", "xargs", "chmod", "chown", "mv", "cp", "rm",
                                           "mkdir", "touch", "ln", "ssh", "scp", "git", "python3", "pip", "apt", "sudo",
                                           "systemctl", "journalctl", "kill", "pkill", "top", "free", "ip", "ss", "zip", "unzip"}:
            return True
        return bool(which(first))

    def looks_like_command(self, text: str) -> bool:
        """Heuristic: is this a raw shell command (run it) or natural language (suggest)?"""
        s = text.strip()
        if not s:
            return False
        if s[0] in "!.$&|<>\\/\"'(" or re.match(r"^[A-Za-z]:", s):
            return True
        first = re.split(r"[\s|&;<>]", s, 1)[0]
        low = first.lower()
        words = re.findall(r"[a-z']+", s.lower())
        nl_markers = {"the", "all", "this", "that", "than", "my", "me", "which", "are", "is", "with", "every", "larger",
                      "bigger", "older", "newer", "recently", "please", "how", "what", "where", "show", "files", "folder",
                      "folders", "directory", "using", "running", "named", "called", "containing", "a", "an", "of", "in",
                      "to", "for", "and", "from", "into", "i", "want", "can", "you", "it"}
        nl_score = sum(1 for w in words[1:] if w in nl_markers)
        has_flags = bool(re.search(r"(?:^|\s)(?:--?[A-Za-z]|/[A-Za-z?]\b)", s))
        has_syntax = bool(re.search(r"[|><$=*{}\[\]\\]|&&", s))
        known = low in UNIVERSAL or \
                (low in CMD_BUILTINS if self.flavor == "cmd" else False) or \
                (low in SH_BUILTINS if self.flavor == "sh" else False) or \
                (self.flavor == "ps" and (low in PS_ALIASES or low in self.ps_commands
                                          or re.fullmatch(r"[a-z]+-[a-z]+", low) is not None)) or \
                bool(which(first))
        if not known:
            return False
        if has_flags or has_syntax or len(words) <= 1:
            return True
        if low in AMBIGUOUS_FIRST or s.endswith("?"):
            rest = s.split()[1:]
            if rest and all(re.fullmatch(r"[A-Za-z]+", t) for t in rest):
                return False  # "kill chrome", "where python": plain words -> let suggestions handle it
            return nl_score == 0
        return nl_score < 2
