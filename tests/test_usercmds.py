"""Your own commands (:def combos with variables), :teach, per-folder memory and entry-file guessing."""

import io
import os
import sys
import tempfile
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["JINNI_HOME"] = tempfile.mkdtemp(prefix="jinni_uc_")

from jinni.usercmds import MissingArgs, UserCommandError, UserCommands, parse_definition  # noqa: E402
from jinni.slots import guess_entry_file  # noqa: E402

fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)
        print("FAIL", msg)


# ---------------- parsing
uc = parse_definition("go app mode=debug = npm run build -- --mode {mode} && node {app} --{mode}   # build and run", "ps")
check(uc.name == "go" and uc.params == ["app", "mode"] and uc.defaults == {"mode": "debug"}, f"params {uc}")
check(uc.steps == ["npm run build -- --mode {mode}", "node {app} --{mode}"], f"steps {uc.steps}")
check(uc.desc == "build and run", f"desc {uc.desc!r}")
auto = parse_definition("hi = echo {who} && echo {who} again", "ps")
check(auto.params == ["who"], f"auto params {auto.params}")
for bad in ("go", "go=echo x", "cd = echo hi", "9x = echo"):
    try:
        parse_definition(bad, "ps")
        check(False, f"should reject {bad!r}")
    except UserCommandError:
        pass

# ---------------- calling / expanding
store = UserCommands(os.path.join(os.environ["JINNI_HOME"], "commands.json"))
store.add(uc)
store.add(parse_definition("build = echo building", "ps"))
store.add(parse_definition("ship target = build && echo deploying {target}", "ps"))
store.add(parse_definition("loop = loop2", "ps"))
store.add(parse_definition("loop2 = loop", "ps"))

check(store.expand("go server") == [("npm run build -- --mode debug", "ps"), ("node server --debug", "ps")],
      f"positional+default {store.expand('go server')}")
check(store.expand("go server release")[1][0] == "node server --release", "second positional")
check(store.expand("go server mode=prod")[1][0] == "node server --prod", "named arg")
check(store.expand('go "my app"')[1][0] == 'node "my app" --debug', "quoted value")
check(store.expand("ship prod") == [("echo building", "ps"), ("echo deploying prod", "ps")], "nested combo")
try:
    store.expand("go")
    check(False, "missing arg should raise")
except MissingArgs as ex:
    check(ex.missing == ["app"], f"missing {ex.missing}")
check(store.fill_template("go") == "go <app>", f"template {store.fill_template('go')!r}")
try:
    store.expand("loop")
    check(False, "loop should raise")
except UserCommandError:
    pass
check(UserCommands(store.path).get("GO") is not None, "persisted + case-insensitive")

# ---------------- through the real shell (PowerShell on Windows, bash elsewhere)
from jinni.shell import Shell  # noqa: E402

FL, PY = ("ps", "python") if os.name == "nt" else ("sh", "python3")
sh = Shell(FL, ai=False, dense=False)
out = io.StringIO()
with redirect_stdout(out):
    sh.internal(":def greet who greeting=hello = echo '{greeting} {who}' && echo 'done {who}'   # say hi")
    sh.internal(f":def fail2 = echo one && {PY} -c 'exit(3)' && echo never")
    sh.internal(":mine")
check("defined greet" in out.getvalue(), out.getvalue())
check(sh.usercmds.get("greet") is not None, "greet stored")

check(sh.run_user("greet world") is True, "greet runs")
check(sh.run_user("fail2") is False and sh.executor.last_code == 3, "stops at failing step")

# :def from last N
sh.ran.clear()
sh.run_command("echo alpha")
sh.run_command("echo beta")
with redirect_stdout(io.StringIO()):
    sh.internal(":def ab from last 2")
check(sh.usercmds.get("ab") and sh.usercmds.get("ab").steps == ["echo alpha", "echo beta"],
      f"from last: {sh.usercmds.get('ab')}")

# typed call shows itself first in suggestions, with a preview comment
c = sh.suggest("greet bob")
check(c and c[0].source == "user" and "hello bob" in c[0].comment, f"call preview {c[:1]}")
# natural language finds your command
c = sh.suggest("say hi to someone")
check(any(x.source == "user" and x.command.startswith("greet") for x in c[:3]), f"NL -> user cmd {[x.command for x in c[:3]]}")

# ---------------- :teach
with redirect_stdout(io.StringIO()):
    sh.internal(":teach start my server = npm run dev")
c = sh.suggest("start my server")
check(c and c[0].command == "npm run dev", f"taught first {[x.command for x in c[:2]]}")

# ---------------- per-folder memory
a, b = (os.path.realpath(tempfile.mkdtemp()) for _ in range(2))  # macOS: /var is a link to /private/var
sh.memory.record("run it", "cargo run", FL, "", a)
sh.memory.record("run it", "python run.py", FL, "", b)
sh.retriever.refresh_memory()
old = os.getcwd()
os.chdir(a)
top_a = sh.suggest("run it")[0].command
os.chdir(b)
top_b = sh.suggest("run it")[0].command
os.chdir(old)
check(top_a == "cargo run" and top_b == "python run.py", f"per-folder: {top_a!r} / {top_b!r}")

# ---------------- entry-file guessing
d = tempfile.mkdtemp()
open(os.path.join(d, "run.py"), "w").close()
open(os.path.join(d, "helpers.py"), "w").close()
check(guess_entry_file("python {{file}}", d) == "run.py", "guess run.py")
check(guess_entry_file("cat {{file}}", d) is None, "no guess for non-runner")
os.chdir(d)
c = sh.suggest("start python program")
os.chdir(old)
check(c and c[0].command == f"{PY} run.py", f"start python program -> {[x.command for x in c[:2]]}")

print("usercmds:", "all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
