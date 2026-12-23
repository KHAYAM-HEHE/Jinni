"""End-to-end: run the real `python -m jinni` in a Windows pseudo-console and drive it with keys.

Dev-only (needs `pip install pywinpty pyte`). Prints a screen snapshot after every step.
"""

import os
import sys
import tempfile
import threading
import time

import pyte
from winpty import PtyProcess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLS, ROWS = 120, 30
RIGHT, LEFT, UP, DOWN, ENTER, ESC = "\x1b[C", "\x1b[D", "\x1b[A", "\x1b[B", "\r", "\x1b"

screen = pyte.Screen(COLS, ROWS)
stream = pyte.Stream(screen)
lock = threading.Lock()


def reader(proc):
    while proc.isalive():
        try:
            data = proc.read(4096)
        except EOFError:
            break
        except Exception:
            time.sleep(0.05)
            continue
        with lock:
            stream.feed(data)


def snap(title):
    with lock:
        lines = [l.rstrip() for l in screen.display]
    while lines and not lines[-1]:
        lines.pop()
    print(f"── {title} " + "─" * max(0, COLS - len(title) - 4))
    for l in lines[-14:]:
        print("│" + l)
    print()
    return "\n".join(lines)


def wait_for(text, timeout=20):
    t = time.time()
    while time.time() - t < timeout:
        with lock:
            if text in "\n".join(screen.display):
                return True
        time.sleep(0.1)
    return False


def main():
    home = tempfile.mkdtemp(prefix="jinni_e2e_")
    env = dict(os.environ, JINNI_HOME=home, PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    env_block = "\0".join(f"{k}={v}" for k, v in env.items()) + "\0"
    args = sys.argv[1:] or ["--no-ai"]
    proc = PtyProcess.spawn([sys.executable, "-m", "jinni", *args], cwd=ROOT, env=env, dimensions=(ROWS, COLS))
    threading.Thread(target=reader, args=(proc,), daemon=True).start()
    fails = []
    if not wait_for(ROOT + ">", 30):
        snap("startup (no prompt!)")
        fails.append("prompt never appeared")

    def tail(txt, n):
        return txt.rstrip().splitlines()[-n:]

    def step(keys, title, expect=None, delay=0.8, ghost=False, single=False):
        proc.write(keys)
        time.sleep(delay)
        end = time.time() + 10   # a busy machine is slow, not wrong: wait for the screen to get there
        while time.time() < end:
            with lock:
                now = "\n".join(l.rstrip() for l in screen.display).rstrip()
            last = tail(now, 2) if now.count("\n") else ["", now]
            if (not expect or expect in now) and (not ghost or ">" in last[0] and last[1].startswith("# ")) \
                    and (not single or ">" in last[1]):
                break
            time.sleep(0.1)
        txt = snap(title)
        if expect and expect not in txt:
            fails.append(f"{title}: expected {expect!r}")
        if ghost:  # prompt line holds the faded command, the line under it the # comment - nothing else
            cmd_line, note = tail(txt, 2)
            if ">" not in cmd_line or not note.startswith("# "):
                fails.append(f"{title}: ghost layout wrong: {cmd_line!r} / {note!r}")
        if single and ">" not in tail(txt, 1)[0]:
            fails.append(f"{title}: expected just the prompt line, got {tail(txt, 1)[0]!r}")
        return txt

    time.sleep(1.0)
    step("list python files", "typed request", single=True)
    t = step(RIGHT, "-> ghost", expect="# List *.py files", ghost=True)
    if "list python files" in t:
        fails.append("ghost should replace the request on the line")
    step(DOWN, "down: next suggestion replaces it", ghost=True)
    t = step(RIGHT, "-> solid (comment gone)")
    if "# " in tail(t, 1)[0] or tail(t, 1)[0].startswith("#"):
        fails.append("solid line still shows a comment")
    step(LEFT, "<- back to ghost", ghost=True)
    step(LEFT, "<- back to prompt", expect="list python files", single=True)
    step(RIGHT + RIGHT, "->-> solid first suggestion", expect="Get-ChildItem . -Filter *.py", single=True)
    step(ENTER, "enter: run it", delay=4)
    step(":def hi who = Write-Output hi-{who} && Write-Output bye-{who}" + ENTER, ":def a combo", delay=1.5,
         expect="defined hi <who>")
    step("hi jinni" + ENTER, "run my combo", delay=6, expect="bye-jinni")
    step("cd tests" + ENTER, "raw builtin cd", delay=1.5, expect="tests>")
    step("echo hello-from-jinni" + ENTER, "raw command", delay=3, expect="hello-from-jinni")
    t = step("gti --version" + ENTER, "typo -> fix appears as a ghost", delay=4, ghost=True, expect="# did you mean git?")
    step(RIGHT + ENTER, "-> enter: run the fix", delay=4, expect="git version")
    step("echo one" + ENTER, "teach a sequence", delay=3)
    step("echo two" + ENTER, "teach a sequence", delay=3)
    step("echo one" + ENTER, "teach a sequence", delay=3)
    step(RIGHT, "-> on empty line predicts next", delay=1, ghost=True, expect="# you usually run this next")
    step(ESC, "esc", delay=0.5)
    step(":cmd" + ENTER, ":cmd switch", delay=1, expect="shell → cmd")
    step("show me the current folder path" + ENTER, "enter on english -> ghost", delay=1.2, ghost=True)
    step(ENTER, "enter: accept", delay=0.6)
    step(ENTER, "enter: run (cmd: cd)", delay=2.5)
    step("exit" + ENTER, "exit", delay=1.5)
    alive = proc.isalive()
    if alive:
        fails.append("process still alive after exit")
        proc.terminate(force=True)
    print("e2e:", "all passed" if not fails else fails)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
