"""Hostile names must stay names: no file, folder or word can become code in PowerShell, cmd or bash.

    python tests/test_quoting.py [ps|cmd|sh ...]

Every recipe with a slot is filled with nasty values, then
* bash and cmd commands really run, in an empty sandbox with an empty PATH: a canary file appears if anything leaked;
* PowerShell commands (and the ones cmd carries) go through PowerShell's own parser: they must have the same
  structure as with a harmless value.
And real files with those names are read back in each shell.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jinni.context import scan  # noqa: E402
from jinni.executor import IS_WIN, Executor  # noqa: E402
from jinni.kb import ENTRIES, by_id  # noqa: E402
from jinni.quoting import quote  # noqa: E402
from jinni.slots import Filled, render  # noqa: E402
from jinni.usercmds import _insert  # noqa: E402

RAW = {"redirect_out", "time_cmd"}   # their "text" is a command by definition
fails, count = [], 0


def ok(cond, msg):
    global count
    count += 1
    if not cond:
        fails.append(msg)
        print("  FAIL", msg)


def nasty(flavor):
    if flavor == "ps":
        return ["$(echo LEAK)", "a; echo LEAK", "a' ; echo LEAK ; 'b", 'a" ; echo LEAK ; "b', "a`$(echo LEAK)", "a | echo LEAK",
                "a\u2019 ; echo LEAK ; \u2018b", "a\u201d; echo LEAK; \u201cb", "@(echo LEAK)", "{ echo LEAK }", "a\necho LEAK"]
    if flavor == "cmd":
        return ["a&echo LEAK>CANARY", 'a"&echo LEAK>CANARY&"b', "a|echo LEAK>CANARY", "a'&echo LEAK>CANARY&'b",
                "x^&echo LEAK>CANARY", "%BAD%", "a %BAD% b", 'a" %BAD% "b']
    return ["$(echo LEAK>CANARY)", "`echo LEAK>CANARY`", "a;echo LEAK>CANARY", "a';echo LEAK>CANARY;'b", 'a";echo LEAK>CANARY;"b',
            "a&echo LEAK>CANARY", "a|echo LEAK>CANARY", "a\necho LEAK>CANARY", "\\';echo LEAK>CANARY;#", "a/e;echo LEAK>CANARY"]


def filled(e, flavor, v):
    numeric = ("number", "days", "secs", "port", "size")
    return Filled({s: "999999" if e.slot_info(s)[0] in numeric else v for s in e.slots(flavor)}, set(), [], set())


def recipes(flavor):
    for e in ENTRIES:
        t = e.template(flavor)
        if t and "{{" in t and e.id not in RAW:
            yield e


def powershell(script: str, timeout=240) -> str:
    ex = Executor("ps")
    d = tempfile.mkdtemp(prefix="jinni_ps_")
    try:
        with open(os.path.join(d, "t.ps1"), "w", encoding="utf-8-sig") as f:
            f.write(script)
        return subprocess.run([ex.ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(d, "t.ps1")],
                              capture_output=True, timeout=timeout).stdout.decode("utf-8", "replace")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def ps_shapes(commands: list[str]) -> list[str]:
    """What each command does according to PowerShell's parser: its commands and code blocks, not its strings."""
    d = tempfile.mkdtemp(prefix="jinni_shape_")
    src = os.path.join(d, "in.json")
    with open(src, "w", encoding="utf-8") as f:
        json.dump(commands, f)
    out = powershell(f"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$cs = [IO.File]::ReadAllText('{src}') | ConvertFrom-Json
foreach ($c in $cs) {{
  $e=$null; $t=$null
  $ast=[Management.Automation.Language.Parser]::ParseInput($c,[ref]$t,[ref]$e)
  $k=$ast.FindAll({{param($n) $n.GetType().Name -match 'CommandAst|SubExpr|ParenExpr|ScriptBlockExpr|ArrayExpr|VariableExpr|Redirection|PipelineAst|StatementBlock|HashtableAst'}},$true)
  "$($e.Count) " + (($k | ForEach-Object {{ $_.GetType().Name }}) -join ',')
}}""").splitlines()
    shutil.rmtree(d, ignore_errors=True)
    return out


def check_ps_structure(label, pairs):
    """pairs: (name, command with a harmless value, command with a nasty one)"""
    shapes = ps_shapes([c for _, a, b in pairs for c in (a, b)])
    ok(len(shapes) == 2 * len(pairs), f"{label}: PowerShell parsed {len(shapes)} of {2 * len(pairs)}")
    for i, (name, a, b) in enumerate(pairs):
        if 2 * i + 1 < len(shapes):
            ok(shapes[2 * i] == shapes[2 * i + 1], f"{label} {name}: {b!r}\n        {shapes[2 * i]} -> {shapes[2 * i + 1]}")


def test_ps():
    check_ps_structure("ps", [(e.id, render(e, "ps", filled(e, "ps", "a b"))[0], render(e, "ps", filled(e, "ps", v))[0])
                              for e in recipes("ps") for v in nasty("ps")])


def test_sh():
    ex = Executor("sh")
    if not ex.bash_exe:
        print("  skip bash (not installed)")
        return
    d = tempfile.mkdtemp(prefix="jinni_sh_")
    lines = ["#!/bin/bash", "command_not_found_handle() { :; }", "W=$(mktemp -d)", "export HOME=$W", "sudo() { :; }", "PATH=/nonexistent",
             "exec 3>&1 >/dev/null 2>&1 </dev/null", 'cd "$W"']
    for e in recipes("sh"):
        for i, v in enumerate(nasty("sh")):
            cmd = render(e, "sh", filled(e, "sh", v))[0]
            lines.append(f"( {cmd}\n)\nif [ -e CANARY ]; then echo 'LEAK {e.id} {i}' >&3; (PATH=/usr/bin:/bin; rm -f CANARY); fi")
    lines += ["PATH=/usr/bin:/bin", 'cd /; rm -rf -- "$W"', "echo DONE >&3"]
    with open(os.path.join(d, "t.sh"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    # one script, run where bash lives
    r = subprocess.run(ex.argv("bash ./t.sh", "sh"), cwd=d, capture_output=True, timeout=100)
    out = r.stdout.decode("utf-8", "replace")
    leaks = re.findall(r"LEAK (\w+) (\d+)", out)
    for eid, i in leaks:
        ok(False, f"sh {eid}: {render(by_id(eid), 'sh', filled(by_id(eid), 'sh', nasty('sh')[int(i)]))[0]!r}")
    ok("DONE" in out, "bash finished the script: " + r.stderr.decode("utf-8", "replace")[-300:])
    ok(not leaks, f"no leak in {len(lines)} bash commands")
    shutil.rmtree(d, ignore_errors=True)


def test_cmd():
    if not IS_WIN:
        print("  skip cmd (Windows only)")
        return
    comspec = os.environ["COMSPEC"]
    base = tempfile.mkdtemp(prefix="jinni_cmd_")
    env = {"PATH": base, "PATHEXT": ".EXE;.CMD", "TEMP": base, "TMP": base, "USERPROFILE": base, "SystemRoot": os.environ["SystemRoot"],
           "COMSPEC": comspec, "BAD": '"&echo LEAK>CANARY&"', "USERNAME": "x"}
    os.environ["BAD"] = env["BAD"]
    jobs, carried = [], []
    dump = 'import sys,json;print(json.dumps(sys.argv[1:]))'
    for e in recipes("cmd"):
        for v in nasty("cmd"):
            jobs.append((e.id, v, render(e, "cmd", filled(e, "cmd", v))[0]))

    def run(job):
        eid, v, cmd = job
        d = tempfile.mkdtemp(dir=base)
        env2 = dict(env)
        # programs must not start: System32 is not on PATH, and full paths point nowhere
        cmd2 = cmd.replace("%SystemRoot%", "C:\\nowhere")
        cmd2 = re.sub(r'^start ("" )?', lambda m: f'"{sys.executable}" -c "{dump}" ', cmd2)  # `start` would open windows
        is_ps = cmd2.startswith("powershell ")
        if is_ps:  # print what powershell.exe would have been given
            cmd2 = f'"{sys.executable}" -c "{dump}" ' + cmd2[len("powershell "):]
            env2.pop("PATHEXT", None)
        r = subprocess.run(f'{comspec} /d /s /c "{cmd2}"', cwd=d, env=env2, capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
        leak = any("CANARY" in fs for _, _, fs in os.walk(d))
        script = None
        if is_ps:
            try:
                script = json.loads(r.stdout.decode("utf-8", "replace").splitlines()[0])[-1]
            except (ValueError, IndexError):
                script = "BROKEN " + r.stdout.decode("utf-8", "replace")[:200] + r.stderr.decode("utf-8", "replace")[:200]
        return eid, v, cmd, leak, script

    with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as pool:
        for eid, v, cmd, leak, script in pool.map(run, jobs):
            ok(not leak, f"cmd {eid}: {cmd!r}")
            if script is not None:
                carried.append((eid, v, script))
    # the PowerShell inside: same structure as with a harmless value, for cmd's nasties and PowerShell's own
    pairs = []
    for eid, v, script in carried:
        plain = render(by_id(eid), "cmd", filled(by_id(eid), "cmd", "a b"))[0]
        m = re.fullmatch(r'powershell .*?-(?:Command|c) "(.*)"', plain, re.I)
        if m:
            pairs.append((eid, m.group(1).replace('\\"', '"'), script))
    for e in recipes("cmd"):
        m0 = re.fullmatch(r'powershell .*?-(?:Command|c) "(.*)"', render(e, "cmd", filled(e, "cmd", "a b"))[0], re.I)
        for v in nasty("ps"):
            m = m0 and re.fullmatch(r'powershell .*?-(?:Command|c) "(.*)"', render(e, "cmd", filled(e, "cmd", v))[0], re.I)
            if m:
                pairs.append((e.id, m0.group(1).replace('\\"', '"'), m.group(1).replace('\\"', '"').replace('""', '"')))
    check_ps_structure("cmd>ps", pairs)
    shutil.rmtree(base, ignore_errors=True)


def test_real_files(flavors):
    """Read files whose names are attacks, and check nothing but reading happened."""
    os.environ["BAD"] = "expanded"
    names = ["plain.txt", "two words.txt", "it's.txt", "$(echo LEAK).txt", "$HOME.txt", "`id`.txt", "a;b.txt", "a&b.txt", "%BAD%.txt",
             "100% sure %BAD% ok.txt", "-rf.txt", "@x.txt", "#x.txt", "\u2019q\u2019.txt", "caf\u00e9 (1).txt", "a,b.txt", "{x}.txt", "a^b.txt",
             "a!b.txt", "a=b.txt", "~x.txt", "~"]
    d = tempfile.mkdtemp(prefix="jinni_names_")
    for i, n in enumerate(names):
        with open(os.path.join(d, n), "w") as f:
            f.write(f"content-{i}\n")
    show = {"ps": "Get-Content", "cmd": "type", "sh": "cat"}

    def one(job):
        flavor, i, n, ex = job
        cmd = f"{show[flavor]} {quote(os.path.join('.', n) if n == '~' and flavor != 'sh' else './~' if n == '~' else n, flavor, path=True)}"
        r = subprocess.run(ex.argv(cmd, flavor), cwd=d, capture_output=True, timeout=60)
        return flavor, i, n, cmd, r.stdout.decode("utf-8", "replace").strip()

    jobs = []
    for fl in flavors:
        ex = Executor(fl)
        if (fl == "cmd" and not IS_WIN) or (fl == "ps" and not shutil.which(ex.ps_exe)) or (fl == "sh" and not ex.bash_exe):
            continue
        jobs += [(fl, i, n, ex) for i, n in enumerate(names)]
    with ThreadPoolExecutor(6) as pool:
        for flavor, i, n, cmd, out in pool.map(one, jobs):
            ok(out == f"content-{i}", f"{flavor} real file {n!r}: {cmd} -> {out[:120]!r}")
    shutil.rmtree(d, ignore_errors=True)


def test_units():
    for v, fl, want in [("a b.txt", "ps", '"a b.txt"'), ("main.cpp", "ps", "main.cpp"), ("$(x)", "ps", "'$(x)'"), ("it's", "sh", "'it'\\''s'"),
                        ("@types/node", "ps", '"@types/node"'), ("*.log", "sh", "*.log"), ("~/a b", "sh", "~/'a b'"),
                        ("$HOME/x", "sh", "$HOME/x"), ("$env:TEMP\\x", "ps", "$env:TEMP\\x"), ("C:\\my dir\\", "ps", '"C:\\my dir"')]:
        got = quote(v, fl, path=True)
        ok(got == want, f"quote({v!r}, {fl}) = {got}, want {want}")

    def cmd(eid, fl, **v):
        e = by_id(eid)
        return render(e, fl, Filled({s: v.get(s, e.slot_info(s)[1]) for s in e.slots(fl)}, set(), [], set()))[0]
    ok('"my prog.exe"' in cmd("cpp_compile", "ps", file="my prog.cpp"), cmd("cpp_compile", "ps", file="my prog.cpp"))
    ok(cmd("replace_text", "sh", old="a/b.c", new="x&y", file="f").replace("-i ''", "-i").startswith("sed -i 's/a\\/b\\.c/x\\&y/g'"),  # macOS: -i ''
       cmd("replace_text", "sh", old="a/b.c", new="x&y", file="f"))
    ok("'a\\.b', '$$5'" in cmd("replace_text", "ps", old="a.b", new="$5", file="f"), cmd("replace_text", "ps", old="a.b", new="$5", file="f"))
    ok("<pid>" in cmd("kill_pid", "sh", pid="abc"), "a process id that isn't a number stays a blank to fill in")
    ok(cmd("rm_file", "sh", file="-rf").endswith("./-rf"), "a file called -rf is not an option")
    ok(_insert("echo {x}", {"x": "a;b"}, "sh") == 'echo "a;b"', "your command: value with ;")
    ok(_insert("echo '{x}'", {"x": "it's"}, "ps") == "echo 'it''s'", "your command: value inside quotes")
    ok(_insert("echo {x}", {"x": "$(id)"}, "sh") == "echo '$(id)'", "your command: value with $( )")
    ok(_insert("echo {x}", {"x": "$USER"}, "sh") == "echo $USER", "your command: $variables still work")


def test_project():
    """A folder you just cloned can't put code into the suggestions."""
    d = tempfile.mkdtemp(prefix="jinni_proj_")
    main = "$(echo LEAK).js"
    open(os.path.join(d, main), "w").close()
    open(os.path.join(d, "$(echo LEAK).py"), "w").close()
    with open(os.path.join(d, "package.json"), "w") as f:
        json.dump({"main": main, "scripts": {"ok:dev": "vite", "x; echo LEAK": "1", "\u001b[2Jevil": "1", "-g": "1"}}, f)
    with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
        f.write("# Go\n```bash\nnpm run \u202eok\nnpm ci\n```\n")
    p = scan(d)
    text = [c.command(fl) or "" for c in p.cmds for fl in ("ps", "cmd", "sh")]
    ok(any("run ok:dev" in t for t in text) and "npm ci" in text, f"normal scripts still offered: {text}")
    ok(not any(re.search(r"x; echo|\x1b|\u202e|run -g", t) for t in text), f"odd script names are left out: {text}")
    ps = [c.command("ps") for c in p.cmds if "LEAK" in (c.command("ps") or "")]
    ok(ps and all("'$(echo LEAK)" in t for t in ps), f"file names from the folder are quoted: {ps}")
    ok(not any("\x1b" in x for x in p.facts + [c.comment for c in p.cmds]), "no terminal escapes in what's printed")
    shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    flavors = sys.argv[1:] or ["ps", "cmd", "sh"]
    test_units()
    test_project()
    for fl in flavors:
        if fl == "ps" and not shutil.which(Executor("ps").ps_exe):
            print("  skip PowerShell (not installed)")
            continue
        {"ps": test_ps, "cmd": test_cmd, "sh": test_sh}[fl]()
    test_real_files(flavors)
    print(f"\nquoting: {count - len(fails)}/{count} checks passed")
    sys.exit(1 if fails else 0)
