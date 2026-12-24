"""Interactive line editor with three stages.

    PROMPT  - user types natural language (or a raw command).
              → at end of line (or ⏎ on natural language) opens suggestions.
    GHOST   - the selected suggestion is shown as dim ghost text with a # comment.
              ↑/↓ cycle suggestions, → accepts, ← (or esc) returns to PROMPT.
    SOLID   - the command is real, editable text; the comment disappears.
              ⏎ runs it, ← (at end of untouched text, or at column 0) returns to GHOST,
              tab jumps to the next <placeholder>.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass

from prompt_toolkit.application import Application
from prompt_toolkit.application.current import get_app
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import to_formatted_text
from prompt_toolkit.formatted_text.utils import fragment_list_width
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
from prompt_toolkit.key_binding.defaults import load_key_bindings
from prompt_toolkit.layout import ConditionalContainer, Float, FloatContainer, HSplit, Layout, Window
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.layout.processors import BeforeInput, Processor, Transformation
from prompt_toolkit.lexers import DynamicLexer, PygmentsLexer
from prompt_toolkit.styles import Style

from .danger import is_dangerous
from .engine import Candidate
from .quoting import quote
from .store import has_secret, log

PROMPT, GHOST, SOLID, DONE = "prompt", "ghost", "solid", "done"
PLACEHOLDER = re.compile(r"<(\w+)>")
FLAVOR_LABEL = {"cmd": "cmd", "ps": "pwsh", "sh": "bash"}
SOURCE_GLYPH = {"kb": "•", "lib": "◦", "memory": "★", "ai": "✦", "user": "⚙"}

STYLE = Style.from_dict({
    "prompt": "",
    "venv": "#9ece6a",
    "cwd": "#7aa2f7 bold",
    "branch": "#bb9af7",
    "arrow": "#9ece6a bold",
    "arrow.err": "#f7768e bold",
    "ghost": "#6e6e6e",
    "ghost-comment": "#6e6e6e",
    "danger": "#f7768e bold",
    "menu.query": "#7f849c",
    "menu.sel": "bg:#2a2e3f #e6e6e6",
    "menu.sel.cmd": "bg:#2a2e3f #e6e6e6 bold",
    "menu.sel.comment": "bg:#2a2e3f #73a87d",
    "menu.cmd": "#9aa0b8",
    "menu.comment": "#56705c",
    "menu.glyph.kb": "#7aa2f7",
    "menu.glyph.lib": "#7dcfff",
    "menu.glyph.memory": "#e0af68",
    "menu.glyph.ai": "#bb9af7",
    "menu.pos": "#565a6e",
    "hint": "#565a6e",
    "hint.key": "#8a8fa8",
    "flash": "#e0af68",
    "placeholder": "bg:#3b3320 #e0af68 bold",
    "status.ok": "#9ece6a",
    "status.wait": "#e0af68",
    "status.off": "#565a6e",
})


@dataclass
class Result:
    kind: str                 # run | internal | noop | eof
    text: str = ""
    query: str | None = None  # natural-language query this command came from
    cand: Candidate | None = None


def git_branch(cwd: str) -> str | None:
    d = cwd
    for _ in range(25):
        head = os.path.join(d, ".git", "HEAD")
        if os.path.isfile(head):
            try:
                with open(head, encoding="utf-8") as f:
                    s = f.read().strip()
                return s.rsplit("/", 1)[-1] if s.startswith("ref:") else s[:7]
            except OSError:
                return None
        nd = os.path.dirname(d)
        if nd == d:
            return None
        d = nd
    return None


def short_cwd(cwd: str) -> str:
    home = os.path.expanduser("~")
    if cwd.lower().startswith(home.lower()):
        cwd = "~" + cwd[len(home):]
    parts = re.split(r"[\\/]", cwd)
    if len(parts) > 4:
        cwd = os.sep.join([parts[0], "…"] + parts[-2:])
    return cwd


class PrivateHistory(FileHistory):
    """Up-arrow history. Lines with a password or token stay in this session and never reach the file."""

    def store_string(self, string: str) -> None:
        if not has_secret(string):
            try:
                super().store_string(string)
            except OSError as ex:
                log.error("history not saved: %s", ex)


class PathTokenCompleter(Completer):
    """Completes the last whitespace-separated token as a filesystem path."""

    def __init__(self, flavor=lambda: "ps"):
        self.flavor = flavor

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        tok = re.split(r"\s", text)[-1] if text else ""
        tok_clean = tok.strip("\"'")
        base, partial = os.path.split(tok_clean)
        d = os.path.expanduser(base) if base else "."
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        for n in names:
            if n.lower().startswith(partial.lower()):
                full = os.path.join(base, n) if base else n
                if os.path.isdir(os.path.join(d, n)):
                    full += os.sep
                disp = quote(full, self.flavor(), path=True)
                yield Completion(disp, start_position=-len(tok), display=n + (os.sep if full.endswith(os.sep) else ""))


class ModeProcessor(Processor):
    """In GHOST mode, replace the buffer's text with the ghost suggestion."""

    def __init__(self, ui: "ShellUI"):
        self.ui = ui

    def apply_transformation(self, ti):
        if self.ui.mode == GHOST and ti.lineno == 0:
            frags = self.ui.ghost_fragments()
            return Transformation(frags, source_to_display=lambda i: 0, display_to_source=lambda i: 0)
        frags = list(ti.fragments)
        if self.ui.mode == SOLID:
            # highlight <placeholders>
            text = ti.document.lines[ti.lineno]
            if PLACEHOLDER.search(text):
                chars = []
                for style, t, *rest in frags:
                    for ch in t:
                        chars.append([style, ch])
                for m in PLACEHOLDER.finditer(text):
                    for i in range(m.start(), min(m.end(), len(chars))):
                        chars[i][0] = chars[i][0] + " class:placeholder"
                frags = [(s, c) for s, c in chars]
        return Transformation(frags)


class ShellUI:
    def __init__(self, shell, input=None, output=None):
        self.shell = shell          # jinni.shell.Shell
        self._io = {"input": input, "output": output}
        self.mode = PROMPT
        self.query = ""
        self.cands: list[Candidate] = []
        self.sel = 0
        self.accepted = ""
        self.flash = ""
        self.confirm = False
        self.ai_pending = False
        self.gen_id = 0
        self.navigated = False
        self.app: Application | None = None

        hist_path = os.path.join(shell.home, "history")
        self.buffer = Buffer(multiline=False, history=PrivateHistory(hist_path),
                             completer=PathTokenCompleter(lambda: self.shell.flavor),
                             complete_while_typing=False)
        self.buffer.on_text_changed += self._on_text_changed
        self._lexers = {}
        self._build()

    # ------------------------------------------------------------ layout
    def _lexer(self):
        if self.mode not in (SOLID,) and not (self.mode == PROMPT and self.shell.executor.looks_like_command(self.buffer.text)):
            return None
        f = self.shell.flavor
        if f not in self._lexers:
            try:
                from pygments.lexers import BashLexer, BatchLexer, PowerShellLexer
                self._lexers[f] = PygmentsLexer({"cmd": BatchLexer, "ps": PowerShellLexer, "sh": BashLexer}[f])
            except ImportError:
                self._lexers[f] = None
        return self._lexers[f]

    def _build(self):
        input_window = Window(
            BufferControl(self.buffer, lexer=DynamicLexer(self._lexer),
                          input_processors=[ModeProcessor(self), BeforeInput(self.prompt_fragments)]),
            wrap_lines=True, dont_extend_height=True,
            always_hide_cursor=Condition(lambda: self.mode in (GHOST, DONE)),
        )
        # the prompt line, plus one faded "# comment" line under it (only while there is something to say)
        has_note = Condition(lambda: self.mode != DONE and bool(self.note_fragments()))
        note = ConditionalContainer(Window(FormattedTextControl(self.note_fragments), dont_extend_height=True,
                                           wrap_lines=True), filter=has_note)
        body = HSplit([input_window, note])
        root = FloatContainer(body, floats=[Float(xcursor=True, ycursor=True,
                                                  content=CompletionsMenu(max_height=8, scroll_offset=1))])
        self.app = Application(layout=Layout(root, focused_element=input_window),
                               key_bindings=merge_key_bindings([load_key_bindings(), self._bindings()]),
                               style=self._style(), full_screen=False, erase_when_done=False, mouse_support=False,
                               include_default_pygments_style=True,
                               **{k: v for k, v in self._io.items() if v is not None})
        self.app.ttimeoutlen = 0.05
        self.app.timeoutlen = 0.05

    @staticmethod
    def _style():
        if os.environ.get("NO_COLOR"):  # no colours allowed: keep the ghost recognisable with italics
            from prompt_toolkit.styles import merge_styles
            return merge_styles([STYLE, Style.from_dict({"ghost": "italic", "ghost-comment": "italic"})])
        return STYLE

    # ------------------------------------------------------------ rendering
    def prompt_fragments(self):
        frags = []
        venv = os.environ.get("VIRTUAL_ENV")
        if venv:
            frags.append(("class:venv", f"({os.path.basename(venv)}) "))
        frags.append(("class:prompt", os.getcwd() + ">"))
        frags.append(("", " "))
        return frags

    def ghost_fragments(self):
        if not self.cands:
            return [("class:ghost", self.query)]
        cmd = self.cands[self.sel].command
        room = self._width() - fragment_list_width(to_formatted_text(self.prompt_fragments())) - 1
        if len(cmd) > room:
            cmd = cmd[: max(1, room - 1)] + "…"
        return [("class:ghost", cmd)]

    def note_fragments(self):
        """The faded line under the prompt: the ghost's # comment, or a short message."""
        if self.flash:
            return [("class:ghost-comment", "# " + self.flash)]
        if self.mode == GHOST:
            if not self.cands:
                return [("class:ghost-comment", "# thinking…")] if self.ai_pending else []
            c = self.cands[self.sel]
            frags = [("class:ghost-comment", "# " + c.comment)]
            if c.danger:
                frags.append(("class:danger", "  ⚠ destructive"))
            return frags
        return []

    def _width(self) -> int:
        try:
            return get_app().output.get_size().columns
        except Exception:
            return 100

    def invalidate(self):
        if self.app and self.app.is_running:
            self.app.invalidate()

    # ------------------------------------------------------------ transitions
    def _on_text_changed(self, _):
        if self.mode in (PROMPT, SOLID):
            self.flash = ""
            self.confirm = False

    def _set_text(self, text: str, cursor: int | None = None):
        self.buffer.document = Document(text, len(text) if cursor is None else cursor)

    def enter_ghost(self, query: str | None = None) -> bool:
        q = (query if query is not None else self.buffer.text).strip()
        if not q:
            return False
        talk = self.shell.small_talk(q)
        if talk:  # "hi", "thanks", "tell me a joke": chat back, don't invent a command
            self.flash = talk
            return False
        self.query = q
        self.cands = self.shell.suggest(q)
        self.sel = 0
        self.navigated = False
        if not self.cands and not self.shell.generator_ready():
            self.flash = self.shell.no_match_hint(q)
            return False
        self.mode = GHOST
        self.flash = ""
        self.buffer.cancel_completion()
        self._start_ai(q)
        if not self.cands:
            self.cands = []
        return True

    def enter_predict(self) -> bool:
        """Empty line: ghost of what you'll probably run next."""
        cands = self.shell.predict_next()
        if not cands:
            self.flash = "no habits learned here yet - type what you want"
            return False
        self.query = ""
        self.cands = cands
        self.sel = 0
        self.navigated = False
        self.mode = GHOST
        self.flash = ""
        self.gen_id += 1
        self.ai_pending = False
        return True

    def _start_ai(self, q: str):
        if not self.shell.generator_ready():
            self.ai_pending = False
            return
        self.gen_id += 1
        my_id = self.gen_id
        self.ai_pending = True
        examples = self.shell.examples_for(self.cands)
        top = self.cands[0].score if self.cands else 0.0

        def run():
            res = None
            if my_id == self.gen_id:
                res = self.shell.generate(q, examples)
            if my_id != self.gen_id:
                return
            self.ai_pending = False
            if res and self.query == q and self.mode in (GHOST, SOLID):
                cmd, comment = res
                if all(c.command.strip() != cmd.strip() for c in self.cands):
                    cand = Candidate(cmd, comment, "ai", 0.0, "", is_dangerous(cmd, os.getcwd()), [])
                    if not self.cands or (top < 0.45 and not self.navigated and self.mode == GHOST):
                        self.cands.insert(0, cand)
                        self.sel = 0
                    elif top < 0.7:
                        self.cands.insert(1, cand)
                        if self.sel >= 1:
                            self.sel += 1
                    else:
                        self.cands.append(cand)
            if self.mode == GHOST and not self.cands:
                self.back_to_prompt()
                self.flash = self.shell.no_match_hint(q)
            self.invalidate()
        threading.Thread(target=run, daemon=True, name="jinni-gen").start()

    def back_to_prompt(self):
        self.mode = PROMPT
        self.gen_id += 1
        self.ai_pending = False
        self._set_text(self.query)
        self.confirm = False

    def accept_solid(self):
        if not self.cands:
            return
        c = self.cands[self.sel]
        self.accepted = c.command
        self.mode = SOLID
        self.confirm = False
        self._set_text(c.command)

    def back_to_ghost(self):
        self.mode = GHOST
        self.confirm = False
        self.buffer.cancel_completion()

    def move(self, delta: int):
        if not self.cands:
            return
        self.navigated = True
        self.sel = (self.sel + delta) % len(self.cands)

    def finish(self, event, result: Result):
        self.mode = DONE
        self.flash = ""
        self.gen_id += 1
        self.ai_pending = False
        event.app.exit(result=result)

    # ------------------------------------------------------------ key bindings
    def _bindings(self):
        kb = KeyBindings()
        in_prompt = Condition(lambda: self.mode == PROMPT)
        in_ghost = Condition(lambda: self.mode == GHOST)
        in_solid = Condition(lambda: self.mode == SOLID)
        completing = Condition(lambda: self.buffer.complete_state is not None)

        # ---- GHOST: any printable key drops back to the prompt and types it
        @kb.add("<any>", filter=in_ghost)
        def _(event):
            data = event.data
            if data and len(data) == 1 and data.isprintable():
                self.back_to_prompt()
                self.buffer.insert_text(data)

        @kb.add("backspace", filter=in_ghost)
        def _(event):
            self.back_to_prompt()
            self.buffer.delete_before_cursor()

        @kb.add("up", filter=in_ghost)
        def _(event):
            self.move(-1)

        @kb.add("down", filter=in_ghost)
        def _(event):
            self.move(1)

        @kb.add("right", filter=in_ghost)
        @kb.add("tab", filter=in_ghost)
        @kb.add("enter", filter=in_ghost)
        def _(event):
            self.accept_solid()

        @kb.add("left", filter=in_ghost)
        @kb.add("escape", filter=in_ghost, eager=True)
        def _(event):
            self.back_to_prompt()

        # ---- PROMPT
        @kb.add("right", filter=in_prompt & ~completing)
        def _(event):
            b = self.buffer
            if b.document.is_cursor_at_the_end:
                if b.text.strip():
                    self.enter_ghost()
                else:
                    self.enter_predict()
            else:
                b.cursor_right()

        @kb.add("enter", filter=in_prompt & ~completing)
        def _(event):
            text = self.buffer.text
            s = text.strip()
            if not s:
                self.finish(event, Result("noop"))
                return
            if s.startswith(":") or s.lower() in ("exit", "quit", "help", "?"):
                self.buffer.append_to_history()
                self.finish(event, Result("internal", s))
                return
            if s.startswith("!"):
                self._set_text(s[1:].lstrip())
                self.buffer.append_to_history()
                self.finish(event, Result("run", s[1:].lstrip()))
                return
            if s.startswith("?"):
                if not self.enter_ghost(s[1:]):
                    self.flash = self.flash or "no suggestions found"
                return
            uc = self.shell.usercmds
            if uc.is_call(s):
                r = uc.parse_call(s)
                if r and r[2]:  # missing variables -> solid line with <placeholders>
                    line = uc.fill_template(s)
                    self.query = s
                    self.cands = []
                    self.mode = SOLID
                    self.accepted = None
                    m = PLACEHOLDER.search(line)
                    self._set_text(line[: m.start()] + line[m.end():] if m else line, m.start() if m else None)
                    self.flash = f"{r[0].name} needs " + ", ".join(f"<{x}>" for x in r[2])
                    return
                self.buffer.append_to_history()
                self.finish(event, Result("run", s))
                return
            if self.shell.executor.looks_like_command(s):
                self.buffer.append_to_history()
                self.finish(event, Result("run", s))
                return
            if self.enter_ghost():
                self.flash = ""
            else:
                self.flash = "no suggestions — prefix with ! to run it as a raw command"

        @kb.add("up", filter=in_prompt & ~completing)
        def _(event):
            self.buffer.auto_up(count=event.arg)

        @kb.add("down", filter=in_prompt & ~completing)
        def _(event):
            self.buffer.auto_down(count=event.arg)

        @kb.add("c-d", filter=in_prompt)
        def _(event):
            if not self.buffer.text:
                self.finish(event, Result("eof"))
            else:
                self.buffer.delete()

        # ---- SOLID
        @kb.add("left", filter=in_solid & ~completing)
        def _(event):
            b = self.buffer
            at_end_untouched = b.document.is_cursor_at_the_end and b.text == self.accepted
            if at_end_untouched or b.cursor_position == 0:
                self.back_to_ghost()
            else:
                b.cursor_left()

        @kb.add("escape", filter=in_solid & ~completing, eager=True)
        def _(event):
            self.back_to_prompt()

        @kb.add("tab", filter=in_solid & ~completing)
        def _(event):
            b = self.buffer
            text = b.text
            m = PLACEHOLDER.search(text, b.cursor_position) or PLACEHOLDER.search(text)
            if m:
                self._set_text(text[: m.start()] + text[m.end():], m.start())
                self.accepted = None  # edited
            else:
                b.start_completion(select_first=False)

        @kb.add("enter", filter=in_solid & ~completing)
        def _(event):
            text = self.buffer.text.strip()
            if not text:
                return
            m = PLACEHOLDER.search(text)
            if m:
                self.flash = f"fill in <{m.group(1)}> first (tab jumps to it)"
                return
            danger = is_dangerous(text, os.getcwd()) or (self.cands and self.cands[self.sel].danger and text == self.accepted)
            if danger and not self.confirm:
                self.confirm = True
                self.flash = "⚠ this command is destructive — press ⏎ again to run it, esc to cancel"
                return
            self.buffer.append_to_history()
            cand = self.cands[self.sel] if self.cands else None
            self.finish(event, Result("run", text, self.query, cand))

        @kb.add("up", filter=in_solid & ~completing)
        def _(event):
            self.back_to_ghost()
            self.move(-1)

        @kb.add("down", filter=in_solid & ~completing)
        def _(event):
            self.back_to_ghost()
            self.move(1)

        # ---- everywhere
        @kb.add("c-c")
        def _(event):
            if self.mode in (GHOST, SOLID):
                self.back_to_prompt()
                self._set_text("")
                return
            if self.buffer.text:
                self._set_text("")
            else:
                self.finish(event, Result("noop"))

        @kb.add("c-l")
        def _(event):
            event.app.renderer.clear()

        return kb

    # ------------------------------------------------------------ main entry
    def read(self, prefill: str = "", ghost: list | None = None) -> Result:
        self.mode = GHOST if ghost else PROMPT
        self.cands = list(ghost or [])
        self.sel = 0
        self.flash = ""
        self.confirm = False
        self.ai_pending = False
        self.query = ""
        self.buffer.reset(Document(prefill, len(prefill)))
        result = self.app.run(pre_run=self.buffer.load_history_if_not_yet_loaded)
        return result or Result("noop")
