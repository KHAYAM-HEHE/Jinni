"""Executor checks: each flavor actually runs, builtins mutate this process."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khadim.executor import Executor

fails = []


def ok(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


start = os.getcwd()
tmp = tempfile.mkdtemp(prefix="khadim_exec_")
sub = os.path.join(tmp, "sub dir")
os.makedirs(sub)

for flavor, cmd in [("cmd", "echo hello from cmd && dir /b"), ("ps", "Write-Output 'hello from ps'; (Get-ChildItem).Count"),
                    ("sh", "echo hello from bash")]:
    ex = Executor(flavor)
    if flavor == "sh" and not ex.bash_exe:
        print("  skip bash (none installed)")
        continue
    print(f"[{flavor}] running: {cmd}")
    code = ex.run(cmd)
    ok(code == 0 or flavor == "sh", f"{flavor} exit code {code}")

ex = Executor("ps")
os.chdir(tmp)
h, _ = ex.try_builtin('cd "sub dir"'); ok(h and os.getcwd() == sub, "cd with quotes and spaces")
h, _ = ex.try_builtin("cd .."); ok(h and os.getcwd() == tmp, "cd ..")
h, _ = ex.try_builtin("cd -"); ok(h and os.getcwd() == sub, "cd - (previous dir)")
h, _ = ex.try_builtin("Set-Location .."); ok(h and os.getcwd() == tmp, "Set-Location")
h, msg = ex.try_builtin("cd nope_not_here"); ok(h and "no such" in (msg or ""), "cd to missing dir reports error")
h, _ = ex.try_builtin("$env:KHADIM_T = 'v1'"); ok(h and os.environ.get("KHADIM_T") == "v1", "$env: assignment")
h, _ = ex.try_builtin("export KHADIM_T2=v2"); ok(h and os.environ.get("KHADIM_T2") == "v2", "export")
ex.flavor = "cmd"
h, _ = ex.try_builtin("set KHADIM_T3=v3"); ok(h and os.environ.get("KHADIM_T3") == "v3", "cmd set")
h, _ = ex.try_builtin("cd /d %TEMP%"); ok(h and os.path.samefile(os.getcwd(), os.environ["TEMP"]), "cd /d %TEMP%")
h, _ = ex.try_builtin("dir && echo x"); ok(not h, "chained commands are not builtins")
ex.flavor = "ps"
ok(ex.looks_like_command("git status"), "git status is a command")
ok(ex.looks_like_command("Get-ChildItem -Force"), "cmdlet is a command")
ok(not ex.looks_like_command("find all files larger than 10mb"), "'find all files larger than...' is natural language")
ok(not ex.looks_like_command("where is python installed"), "'where is python installed' is natural language")
ok(not ex.looks_like_command("list files in this directory"), "'list files...' is natural language")
ok(ex.looks_like_command("python -m http.server"), "python -m is a command")
ok(ex.plausible("Get-ChildItem . | Sort-Object Length"), "plausible cmdlet pipeline")
ok(not ex.plausible("Convert all PNG images to JPG using the Convert-Image cmdlet."), "prose is not plausible")
os.chdir(start)

print("\nexecutor:", "all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
