"""Render the UI into a virtual terminal (pyte) and print screen snapshots. Dev tool."""

import io
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("KHADIM_HOME", tempfile.mkdtemp(prefix="khadim_render_"))

import pyte
from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output.vt100 import Vt100_Output

from khadim.shell import Shell
from khadim.ui import ShellUI

RIGHT, LEFT, UP, DOWN = "\x1b[C", "\x1b[D", "\x1b[A", "\x1b[B"
COLS, ROWS = 110, 14


class Tap(io.StringIO):
    encoding = "utf-8"

    def isatty(self):
        return True


def snapshot(buf: Tap, title: str):
    screen = pyte.Screen(COLS, ROWS)
    stream = pyte.Stream(screen)
    stream.feed(buf.getvalue())
    print(f"── {title} " + "─" * (COLS - len(title) - 4))
    for line in screen.display:
        if line.strip():
            print("│" + line.rstrip())
    print()


def main(query="list files in this directory", flavor="ps", dense=False):
    sh = Shell(flavor, ai=False, dense=dense)
    if dense:
        sh.retriever.start_dense().join()
    tap = Tap()
    out = Vt100_Output(tap, lambda: Size(rows=ROWS, columns=COLS), term="xterm-256color")
    with create_pipe_input() as inp:
        ui = ShellUI(sh, input=inp, output=out)

        def drive():
            time.sleep(0.4)
            for keys, title in [(query, "PROMPT: user typed a request"), (RIGHT, "GHOST: → pressed"),
                                (DOWN, "GHOST: ↓ pressed"), (RIGHT, "SOLID: → pressed (editable, comment gone)"),
                                (LEFT, "GHOST again: ← pressed"), (LEFT, "PROMPT again: ← pressed")]:
                tap.seek(0); tap.truncate()
                out.write_raw("\x1b[2J\x1b[H"); out.flush()
                ui.app.renderer.reset()
                inp.send_text(keys)
                time.sleep(0.35)
                ui.app.invalidate()
                time.sleep(0.25)
                snapshot(tap, title)
            ui.app.exit(result=None)
        threading.Thread(target=drive, daemon=True).start()
        ui.read()


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["list files in this directory"]), flavor=(sys.argv[2] if len(sys.argv) > 2 else "ps"))
