"""Record docs/demo.gif: drive the real Jinni in a pseudo-console (pywinpty), capture the screen (pyte), draw the
frames (Pillow). Windows only; needs `pip install pywinpty pyte pillow`.

    python tools/make_demo_gif.py

The demo project lives in C:\\Users\\Public\\jinni-demo so no personal path shows up in the recording.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time

import pyte
from PIL import Image, ImageDraw, ImageFont
from winpty import PtyProcess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLS, ROWS = 104, 13
RIGHT, LEFT, UP, DOWN, ENTER, ESC, CTRL_C = "\x1b[C", "\x1b[D", "\x1b[A", "\x1b[B", "\r", "\x1b", "\x03"

BG = (16, 13, 30)
FG = (226, 224, 240)
NAMED = {"black": (40, 40, 50), "red": (247, 118, 142), "green": (158, 206, 106), "brown": (224, 175, 104),
         "yellow": (224, 175, 104), "blue": (122, 162, 247), "magenta": (187, 154, 247), "cyan": (125, 207, 255),
         "white": (200, 200, 210), "brightblack": (110, 110, 120), "brightred": (255, 140, 160),
         "brightgreen": (180, 230, 130), "brightyellow": (255, 210, 130), "brightblue": (150, 185, 255),
         "brightmagenta": (210, 180, 255), "brightcyan": (160, 230, 255), "brightwhite": (255, 255, 255)}


def font(size, bold=False):
    for name in (("consolab.ttf" if bold else "consola.ttf"), "CascadiaMono.ttf"):
        p = os.path.join(r"C:\Windows\Fonts", name)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


F, FB, FCAP = font(17), font(17, True), font(19, True)
CW = int(round(F.getlength("M")))
CH = 23
PAD, BAR, CAP = 22, 34, 46
W = PAD * 2 + COLS * CW
H = BAR + PAD + ROWS * CH + PAD + CAP


def color(c, default):
    if c in ("default", None, ""):
        return default
    if c in NAMED:
        return NAMED[c]
    try:
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, TypeError):
        return default


def render(screen, caption):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, BAR], fill=(30, 26, 50))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([16 + i * 22, 11, 28 + i * 22, 23], fill=c)
    title = "Jinni: a terminal you talk to"
    d.text(((W - FB.getlength(title)) / 2, 8), title, font=FB, fill=(200, 196, 225))
    y0 = BAR + PAD
    for y in range(ROWS):
        line = screen.buffer[y]
        x = 0
        while x < COLS:
            ch = line[x]
            fg = color(ch.fg, FG)
            if ch.reverse:
                fg = BG
            run, style = [], (fg, ch.bold, ch.italics)
            while x < COLS and (color(line[x].fg, FG), line[x].bold, line[x].italics) == style:
                run.append(line[x].data or " ")
                x += 1
            text = "".join(run)
            if text.strip():
                d.text((PAD + (x - len(run)) * CW, y0 + y * CH), text, font=FB if style[1] else F, fill=style[0])
    # cursor
    cx, cy = screen.cursor.x, screen.cursor.y
    if not screen.cursor.hidden:
        d.rectangle([PAD + cx * CW, y0 + cy * CH + 2, PAD + cx * CW + 2, y0 + cy * CH + CH - 3], fill=(255, 222, 140))
    # caption strip
    d.rectangle([0, H - CAP, W, H], fill=(36, 28, 64))
    d.text(((W - FCAP.getlength(caption)) / 2, H - CAP + 11), caption, font=FCAP, fill=(255, 222, 140))
    return img


def main():
    demo = os.path.join(r"C:\Users\Public", "jinni-demo", "my-app")
    shutil.rmtree(os.path.dirname(demo), ignore_errors=True)
    os.makedirs(demo)
    with open(os.path.join(demo, "package.json"), "w") as f:
        json.dump({"name": "my-app", "scripts": {"dev": "vite", "build": "vite build", "test": "vitest"},
                   "devDependencies": {"vite": "5"}}, f)
    os.makedirs(os.path.join(demo, "node_modules"))
    open(os.path.join(demo, "run.py"), "w").write("print('hello from run.py')\n")

    home = tempfile.mkdtemp(prefix="jinni_demo_home_")
    base = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR",)}
    env = dict(base, JINNI_HOME=home, PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8",
               PROMPT_TOOLKIT_COLOR_DEPTH="DEPTH_8_BIT")  # 256 colours: pyte renders those faithfully
    screen = pyte.Screen(COLS, ROWS)
    stream = pyte.Stream(screen)
    lock = threading.Lock()
    proc = PtyProcess.spawn([sys.executable, "-m", "jinni", "--no-ai"], cwd=demo, env=env, dimensions=(ROWS, COLS))

    def reader():
        while proc.isalive():
            try:
                data = proc.read(4096)
            except EOFError:
                break
            except Exception:
                time.sleep(0.02)
                continue
            with lock:
                stream.feed(data)
    threading.Thread(target=reader, daemon=True).start()

    frames: list[tuple[Image.Image, int]] = []
    caption = ""

    def snap(ms):
        time.sleep(0.12)
        with lock:
            img = render(screen, caption)
        frames.append((img, ms))

    def wait_for(text, timeout=40):
        t = time.time()
        while time.time() - t < timeout:
            with lock:
                if text in "\n".join(screen.display):
                    return True
            time.sleep(0.1)
        return False

    def type_(text, ms=55):
        for ch in text:
            proc.write(ch)
            snap(ms)

    def key(k, hold):
        with lock:
            before = "\n".join(screen.display) + str(screen.buffer[0][0].fg)
        proc.write(k)
        t = time.time()
        while time.time() - t < 4:  # wait for Jinni to actually redraw
            with lock:
                now = "\n".join(screen.display)
                fgs = "".join(str(screen.buffer[y][x].fg) for y in range(ROWS) for x in range(0, COLS, 7))
            if now + fgs[:1] != before and now != before.rsplit("\n", 0)[0][: len(now)] or time.time() - t > 1.5:
                break
            time.sleep(0.05)
        time.sleep(0.25)
        snap(hold)

    wait_for("my-app>")
    time.sleep(1.5)
    caption = "Type what you want, in plain English"
    snap(900)
    type_("start python program")
    snap(500)
    caption = "→  a faded ghost command, explained underneath"
    key(RIGHT, 2200)
    caption = "→  again: it becomes a real, editable command"
    key(RIGHT, 1400)
    caption = "Enter runs it"
    proc.write(ENTER)
    time.sleep(1.5)
    snap(1500)

    caption = "It reads your project (package.json, venvs, compose, Makefiles…)"
    type_("start the dev server")
    key(RIGHT, 2600)
    key(CTRL_C, 400)

    caption = "31,000+ commands, dozens of languages and tools"
    type_("new nextjs app called shop", 40)
    key(RIGHT, 2000)
    key(CTRL_C, 300)
    type_("create kubernetes namespace staging", 40)
    key(RIGHT, 2200)
    key(CTRL_C, 400)

    caption = "↑ ↓ swap in the next suggestion"
    type_("check git version")
    key(RIGHT, 1300)
    key(DOWN, 1300)
    key(UP, 1000)
    key(RIGHT, 600)
    proc.write(ENTER)
    time.sleep(1.5)
    snap(1400)

    caption = "Typos? Fixed before they run"
    type_("gti status")
    key(ENTER, 2400)
    key(CTRL_C, 400)

    caption = "Merge steps into your own commands, with variables"
    type_(":def hi who = echo hi-{who} && echo bye-{who}", 35)
    proc.write(ENTER)
    time.sleep(1.2)
    snap(900)
    type_("hi world")
    proc.write(ENTER)
    wait_for("bye-world", 15)
    time.sleep(0.6)
    snap(2200)
    caption = "100% local · learns your habits · find Jinni in the VS Code Marketplace"
    snap(3200)

    proc.write("exit\r")
    time.sleep(1)
    if proc.isalive():
        proc.terminate(force=True)
    shutil.rmtree(os.path.dirname(demo), ignore_errors=True)
    shutil.rmtree(home, ignore_errors=True)

    # drop consecutive duplicates (merge their durations)
    merged: list[list] = []
    for img, ms in frames:
        if merged and merged[-1][0].tobytes() == img.tobytes():
            merged[-1][1] += ms
        else:
            merged.append([img, ms])
    out = os.path.join(ROOT, "docs", "demo.gif")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    pal = [m[0].convert("P", palette=Image.ADAPTIVE, colors=64) for m in merged]
    pal[0].save(out, save_all=True, append_images=pal[1:], duration=[m[1] for m in merged], loop=0, optimize=True)
    merged[len(merged) // 3][0].save(os.path.join(ROOT, "docs", "demo-still.png"))
    print(f"wrote {out}: {len(merged)} frames, {sum(m[1] for m in merged) / 1000:.1f}s, "
          f"{os.path.getsize(out) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()



