"""Drive the interactive UI with simulated keystrokes (no real terminal needed)."""

import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["JINNI_HOME"] = tempfile.mkdtemp(prefix="jinni_test_")

from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from jinni.shell import Shell
from jinni.ui import ShellUI, PROMPT, GHOST, SOLID

RIGHT, LEFT, UP, DOWN = "\x1b[C", "\x1b[D", "\x1b[A", "\x1b[B"
ENTER, ESC, TAB, BKSP = "\r", "\x1b", "\t", "\x7f"


def run_keys(ui, steps, timeout=60):
    """steps: list of (keys, check) - check(ui) runs after the keys were processed."""
    errors = []
    with create_pipe_input() as inp:
        ui2 = ShellUI(ui, input=inp, output=DummyOutput())
        result = {}

        def driver():
            try:
                time.sleep(0.3)
                for keys, check in steps:
                    inp.send_text(keys)
                    time.sleep(0.25)
                    if check:
                        end = time.time() + 8   # a busy machine is slow, not wrong
                        while True:
                            try:
                                check(ui2)
                                break
                            except AssertionError as ex:
                                if time.time() > end:
                                    errors.append(f"after {keys!r}: {ex}")
                                    break
                                time.sleep(0.1)
            finally:
                if ui2.app.is_running and "res" not in result:
                    # leave the app if the steps didn't
                    ui2.app.exit(result=None)

        th = threading.Thread(target=driver, daemon=True)
        th.start()
        result["res"] = ui2.read()
        th.join(timeout)
    return result["res"], errors


def check(cond_fn, msg):
    def f(ui):
        assert cond_fn(ui), msg + f" (mode={ui.mode}, text={ui.buffer.text!r}, sel={ui.sel})"
    return f


def main():
    sh = Shell("ps", ai=False, dense=False)
    sh.engine.available = lambda w: True   # this is about the keys, not about what is installed here
    ui = sh
    failures = []

    # 1. the spec flow: type -> → ghost -> ↓ -> → solid -> ← ghost -> ← prompt
    res, errs = run_keys(ui, [
        ("list files in this directory", check(lambda u: u.mode == PROMPT, "typing stays in prompt")),
        (RIGHT, check(lambda u: u.mode == GHOST and len(u.cands) > 1, "→ opens ghost suggestions")),
        (DOWN, check(lambda u: u.sel == 1, "↓ moves to 2nd suggestion")),
        (UP, check(lambda u: u.sel == 0, "↑ moves back to 1st")),
        (DOWN, check(lambda u: u.sel == 1, "↓ again")),
        (RIGHT, check(lambda u: u.mode == SOLID and u.buffer.text == u.cands[1].command, "→ makes it solid")),
        (LEFT, check(lambda u: u.mode == GHOST and u.sel == 1, "← back to ghost, same selection")),
        (LEFT, check(lambda u: u.mode == PROMPT and u.buffer.text == "list files in this directory", "← back to prompt")),
        (RIGHT, check(lambda u: u.mode == GHOST, "→ ghost again")),
        (RIGHT, check(lambda u: u.mode == SOLID, "→ solid again")),
        ("x", check(lambda u: u.mode == SOLID and u.buffer.text.endswith("x"), "solid text is editable")),
        (LEFT, check(lambda u: u.mode == SOLID, "← after editing moves cursor, stays solid")),
        (ESC, check(lambda u: u.mode == PROMPT, "esc → prompt")),
    ])
    failures += errs

    # 2. Enter on natural language opens suggestions; Enter in ghost accepts; Enter in solid runs
    res, errs = run_keys(ui, [
        ("show me the current folder path", None),
        (ENTER, check(lambda u: u.mode == GHOST, "⏎ on natural language opens ghost")),
        (ENTER, check(lambda u: u.mode == SOLID, "⏎ in ghost accepts")),
        (ENTER, None),
    ])
    failures += errs
    if not (res and res.kind == "run" and res.query == "show me the current folder path"):
        failures.append(f"expected a run result, got {res}")
    else:
        print("   run result:", res.text)

    # 3. raw commands run directly
    res, errs = run_keys(ui, [("git status", None), (ENTER, None)])
    if not (res and res.kind == "run" and res.text == "git status"):
        failures.append(f"raw command should run directly, got {res}")

    # 4. typing in ghost returns to prompt and inserts
    res, errs = run_keys(ui, [
        ("kill chrome", None),
        (RIGHT, check(lambda u: u.mode == GHOST, "ghost")),
        (" now", check(lambda u: u.mode == PROMPT and u.buffer.text == "kill chrome now", "typing in ghost edits query")),
        (BKSP * 4, check(lambda u: u.buffer.text == "kill chrome", "backspace")),
    ])
    failures += errs

    # 5. destructive commands need a second Enter
    res, errs = run_keys(ui, [
        ("kill chrome", None),
        (RIGHT, None),
        (RIGHT, check(lambda u: u.mode == SOLID and "Stop-Process" in u.buffer.text, "solid kill")),
        (ENTER, check(lambda u: u.confirm and u.mode == SOLID, "first ⏎ asks for confirmation")),
        (ENTER, None),
    ])
    failures += errs
    if not (res and res.kind == "run" and "Stop-Process" in res.text):
        failures.append(f"second ⏎ should run destructive command, got {res}")

    # 6. placeholders block running; tab jumps to them
    res, errs = run_keys(ui, [
        ("delete a file", None),
        (RIGHT, None),
        (RIGHT, check(lambda u: "<file>" in u.buffer.text, "placeholder present")),
        (ENTER, check(lambda u: u.mode == SOLID and "fill in" in u.flash, "⏎ refuses with placeholder")),
        (TAB, check(lambda u: "<file>" not in u.buffer.text, "tab removes placeholder")),
        ("junk.txt", check(lambda u: u.buffer.text.endswith("junk.txt"), "typed into slot")),
    ])
    failures += errs

    # 7. chatter gets a reply, nonsense gets an honest "not sure" - never an invented command
    res, errs = run_keys(ui, [
        ("thanks", None),
        (RIGHT, check(lambda u: u.mode == PROMPT and "anytime" in u.flash, "small talk answered in the flash line")),
        ("\x15asdkjhasd qwpoe", None),
        (RIGHT, check(lambda u: u.mode == PROMPT and "not sure" in u.flash, "nonsense -> no ghost, a hint")),
        ("\x15what is 6*7", None),
        (RIGHT, check(lambda u: "= 42" in u.flash, "arithmetic answered")),
        ("\x15instal requests", None),
        (RIGHT, check(lambda u: u.mode == GHOST and "requests" in u.cands[0].command and "read" in u.cands[0].comment,
                      "typo corrected, and the comment says so")),
    ])
    failures += errs

    # 8. :commands
    res, errs = run_keys(ui, [(":help", None), (ENTER, None)])
    if not (res and res.kind == "internal"):
        failures.append(f":help should be internal, got {res}")

    print()
    if failures:
        print("FAILURES:")
        for f in failures:
            print("  -", f)
        sys.exit(1)
    print("all UI flow checks passed")


if __name__ == "__main__":
    main()
