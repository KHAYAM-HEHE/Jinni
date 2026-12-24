"""The command library and :learn.

    python tests/test_library.py [ps|cmd|sh ...]

* every example that is offered in a shell is valid there, and still one plain command;
* hostile values stay values in the examples too;
* :learn reads a tool's help, survives tools that hang or print rubbish, and its commands are then suggested.
"""

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.environ["JINNI_HOME"] = tempfile.mkdtemp(prefix="jinni_lib_")

from test_quoting import nasty, ps_shapes  # noqa: E402

from jinni.executor import IS_WIN, Executor  # noqa: E402
from jinni.learn import LearnError, learn, parse_help  # noqa: E402
from jinni.library import _REDIRECT, Values, bind, fits, render  # noqa: E402
from jinni.shell import Shell  # noqa: E402

fails, count = [], 0


def ok(cond, msg):
    global count
    count += 1
    if not cond:
        fails.append(msg)
        if len(fails) <= 25:
            print("  FAIL", msg)


class Fixed(Values):
    """Puts the same value in every blank."""

    noun, wants_other, query = "", False, ""

    def __init__(self, v):
        self.v = v

    def pop(self, *keys):
        return None if keys == ("words",) else self.v

    def file(self, ext, guess):
        return self.v

    def said(self):
        return self.v


def fill(cmd, flavor, v):
    tmpl, vals, _ = bind(cmd, Fixed(v), set())
    return re.sub(r"<\w+>", "blank", render(tmpl, vals, flavor))   # blanks are filled by you before anything runs


def examples(lib, flavor, platform):
    for tool, where, _, ex in lib.pages:
        for _, c in ex:
            if fits(c, where, tool, flavor, platform):
                yield tool, c


def tricky(items, every):
    """The ones where a value lands inside quotes or next to special characters, and a sample of the others."""
    return [x for i, x in enumerate(items) if "{{" in x[1] and (re.search(r"['\"$`|;&(<>]", re.sub(r"\{\{.*?\}\}", "", x[1])) or i % every == 0)]


def shapes_of(cmds):
    """ps_shapes in four PowerShells at once: one of them would need minutes on a CI machine."""
    n = len(cmds) // 4 + 1
    parts = [cmds[i:i + n] for i in range(0, len(cmds), n)]
    with ThreadPoolExecutor(4) as pool:
        out = list(pool.map(ps_shapes, parts))
    for got, part in zip(out, parts):   # a short answer must not shift the ones after it
        ok(len(got) == len(part), f"PowerShell read {len(got)} of {len(part)} examples")
        got += ["? unread"] * (len(part) - len(got))
    return [s for got in out for s in got]


def test_ps(lib):
    items = list(examples(lib, "ps", "wsl"))
    shapes = shapes_of([fill(c, "ps", "value") for _, c in items])
    for (tool, c), s in zip(items, shapes):
        ok(s.startswith("0 "), f"ps {tool}: {fill(c, 'ps', 'value')!r} doesn't parse")
    hard = tricky(items, 12)
    pairs = [(t, fill(c, "ps", "a b"), fill(c, "ps", v)) for t, c in hard for v in nasty("ps")]
    shapes = shapes_of([c for _, a, b in pairs for c in (a, b)])
    for i, (t, a, b) in enumerate(pairs):
        if 2 * i + 1 < len(shapes):
            ok(shapes[2 * i] == shapes[2 * i + 1], f"ps {t}: {b!r}\n        {shapes[2 * i]} -> {shapes[2 * i + 1]}")
    print(f"  PowerShell: {len(items)} examples valid, {len(pairs)} hostile values")


def test_cmd(lib):
    if not IS_WIN:
        return
    items = [(t, c) for t, w, _, ex in lib.pages for _, c in ex if w not in ("linux", "mac") and _REDIRECT.fullmatch(c) or fits(c, w, t, "cmd", "wsl")]
    hard = [x for i, x in enumerate(tricky(items, 60)) if i % 3 == 0]
    base = tempfile.mkdtemp(prefix="jinni_cmdlib_")
    os.environ["BAD"] = '"&echo LEAK>CANARY&"'
    env = {"PATH": base, "PATHEXT": ".NONE", "TEMP": base, "TMP": base, "SystemRoot": os.environ["SystemRoot"], "BAD": os.environ["BAD"]}
    builtin = re.compile(r"^(?:start|del|erase|rd|rmdir|ren|rename|move|copy|pause|exit|set|date|time|format)\b", re.I)

    def run(job):
        t, c, v = job
        d = tempfile.mkdtemp(dir=base)
        line = fill(c, "cmd", v)
        subprocess.run(f'{os.environ["COMSPEC"]} /d /s /c "{line}"', cwd=d, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
        return t, line, any("CANARY" in f for _, _, f in os.walk(d))
    jobs = [(t, c, v) for t, c in hard if not builtin.match(c) for v in nasty("cmd")]
    with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as pool:
        for t, line, leak in pool.map(run, jobs):
            ok(not leak, f"cmd {t}: {line!r}")
    shutil.rmtree(base, ignore_errors=True)
    print(f"  cmd: {len(jobs)} hostile values")


def test_sh(lib):
    ex = Executor("sh")
    if not ex.bash_exe:
        print("  skip bash (not installed)")
        return
    d = tempfile.mkdtemp(prefix="jinni_shlib_")
    items = list(examples(lib, "sh", "linux")) + [x for x in examples(lib, "sh", "mac")]
    items = list(dict.fromkeys(items))
    with open(os.path.join(d, "syntax.sh"), "w", encoding="utf-8", newline="\n") as f:   # read, never run
        for i, (_, c) in enumerate(items):
            body = fill(c, "sh", "value").replace("'", "'\\''")
            f.write(f"eval 'if false; then\n{body}\nfi' 2>/dev/null || echo BAD {i}\n")
        f.write("echo DONE\n")
    # run for real, with nothing on PATH; leave out what could still act: builtins, redirections, programs given by path
    acts = re.compile(r"[<>]|(?:^|[\s;|&(])(?:\S*/bin/|kill|exec|eval|exit|trap|read|while|for|until|coproc|wait|suspend|source|\.|bg|fg|disown|logout|"
                      r"umask|ulimit|set|unset|cd|time|alias|export|history|fc|bind|complete|enable|builtin|command|declare|local|mapfile|popd|pushd|shopt)(?:\s|$)|:\(\)")
    hard = [(t, c) for t, c in tricky(items, 25) if not acts.search(re.sub(r"\{\{.*?\}\}", "x", c)) and not re.match(r"^(?:\S*/|\{\{)", c)]
    lines = ["command_not_found_handle() { :; }", "W=$(mktemp -d)", "export HOME=$W", "sudo() { :; }", "PATH=/nonexistent",
             "exec 3>&1 >/dev/null 2>&1 </dev/null", 'cd "$W"']
    runs = [(t, c, v) for t, c in hard for v in nasty("sh")[:8]]
    for i, (_, c, v) in enumerate(runs):
        body = fill(c, "sh", v).replace("'", "'\\''")
        lines.append(f"( eval '{body}' )\nif [ -e CANARY ]; then echo 'LEAK {i}' >&3; (PATH=/usr/bin:/bin; rm -f CANARY); fi")
    lines += ["PATH=/usr/bin:/bin", 'cd /; rm -rf -- "$W"', "echo DONE >&3"]
    with open(os.path.join(d, "hostile.sh"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda s: subprocess.run(ex.argv(f"bash ./{s}.sh", "sh"), cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=200).stdout.decode("utf-8", "replace"),
                        ("syntax", "hostile"))
    bad = [int(i) for i in re.findall(r"BAD (\d+)", a)]
    ok("DONE" in a and not bad, f"bash: {len(bad)} examples don't parse: " + "; ".join(fill(items[i][1], "sh", "value")[:90] for i in bad[:8]))
    leaks = [int(i) for i in re.findall(r"LEAK (\d+)", b)]
    ok("DONE" in b, "bash finished the hostile script: " + b[-200:])
    for i in leaks[:10]:
        ok(False, f"sh {runs[i][0]}: {fill(runs[i][1], 'sh', runs[i][2])!r}")
    global count
    count += len(items) + len(runs)
    shutil.rmtree(d, ignore_errors=True)
    print(f"  bash: {len(items)} examples valid, {len(runs)} hostile values")


HELP = """Acme control tool

Usage: acmectl <command> [flags]

Commands:
  users list             List every user account
  deploy <service>       Deploy a service to production
  rollback <service>     Undo the last deployment
  wipe                   Delete all data
  help                   Help about any command

Flags:
  -r, --region string    Region to talk to
      --json             Print machine-readable output
"""


def fake_tool(folder, name, body):
    src = os.path.join(folder, name + "_impl.py")
    with open(src, "w", encoding="utf-8") as f:
        f.write(body)
    if IS_WIN:
        with open(os.path.join(folder, name + ".cmd"), "w") as f:
            f.write(f'@"{sys.executable}" "{src}" %*\n')
    else:
        p = os.path.join(folder, name)
        with open(p, "w") as f:
            f.write(f'#!/bin/sh\nexec "{sys.executable}" "{src}" "$@"\n')
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)


def test_learn(sh):
    d = tempfile.mkdtemp(prefix="jinni_tools_")
    log = os.path.join(d, "calls.txt")
    fake_tool(d, "acmectl", f"import sys\nopen({log!r},'a').write(' '.join(sys.argv[1:])+'\\n')\nprint('''{HELP}''')\n")
    fake_tool(d, "hangctl", "import time\ntime.sleep(60)\n")
    fake_tool(d, "mutectl", "print('no idea')\n")
    fake_tool(d, "evilctl", "print('Commands:\\n  ok\\u202edo   Fine\\n  $(id)   Bad name\\n  a;b    Bad name\\n  good   Does good \\x1b[2J things\\n')\n")
    os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
    cmds = [c for _, c in parse_help("acmectl", HELP)[3]]
    ok("acmectl deploy {{service}}" in cmds and "acmectl --region {{string}}" in cmds and not any("help" in c for c in cmds), f"help is read: {cmds}")
    ok("acmectl" in sh.no_match_hint("acmectl zzz"), "an unknown tool gets a hint: " + sh.no_match_hint("acmectl zzz"))
    sh.learn("acmectl")
    calls = open(log).read().split("\n")
    ok(set(calls) - {""} <= {"--help", "-h"}, f"only --help is run, never a subcommand: {calls}")
    top = [c.command for c in sh.suggest("acmectl deploy a service called billing")]
    ok(top and top[0] == "acmectl deploy billing", f"learned commands are suggested: {top[:3]}")
    c = next((c for c in sh.suggest("delete all acmectl data") if c.command == "acmectl wipe"), None)
    ok(c is not None and c.danger, f"a learned command that deletes asks twice: {c}")
    from jinni.library import Library
    ok(Library(sh.retriever, sh.library.learned_path).knows("acmectl"), "learned tools are still there next time")
    t = time.time()
    try:
        from jinni import learn as mod
        page = mod.read_help(shutil.which("hangctl"), timeout=2)
        ok(False, f"a tool that hangs should be given up on: {page!r}")
    except LearnError:
        ok(time.time() - t < 12, "a tool that hangs is stopped")
    try:
        learn("mutectl", shutil.which("mutectl"))
        ok(False, "nothing to learn should be an error")
    except LearnError:
        ok(True, "")
    page = learn("evilctl", shutil.which("evilctl"))
    text = str(page)
    ok("evilctl good" in text and not re.search(r"\$\(|a;b|\\x1b|\\u202e|\x1b|\u202e", text), f"odd names and terminal codes are left out: {text}")
    for bad in ("rm", "format", "../x", "shutdown"):
        sh.learn(bad)
        ok(not any(p[0] == bad for p in sh.library.learned), f":learn {bad} is refused")
    ok(sh.library.forget_learned("acmectl") and not sh.library.knows("acmectl"), ":unlearn forgets it")
    shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    shell = Shell("ps" if IS_WIN else "sh", ai=False)
    shell.retriever.start_dense().join()
    ok(shell.library.load(), "the library loads")
    ok(len(shell.library.ex) > 30000, f"{len(shell.library.ex)} examples")
    wanted = sys.argv[1:] or ["ps", "cmd", "sh", "learn"]
    if "learn" in wanted:
        test_learn(shell)
    for fl, fn in (("ps", test_ps), ("cmd", test_cmd), ("sh", test_sh)):
        if fl in wanted and (fl != "ps" or shutil.which(Executor("ps").ps_exe)):
            fn(shell.library)
    print(f"library: {count - len(fails)}/{count} checks passed")
    sys.exit(1 if fails else 0)
