"""Draw the Jinni icon (vscode-jinni/icon.png, docs/icon.png): a prompt with a faded ghost command and a sparkle."""

import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 512


def font(size, bold=False):
    for name in (("consolab.ttf" if bold else "consola.ttf"), "CascadiaMono.ttf", "DejaVuSansMono-Bold.ttf",
                 "DejaVuSansMono.ttf"):
        for d in (r"C:\Windows\Fonts", "/usr/share/fonts/truetype/dejavu", "/Library/Fonts"):
            p = os.path.join(d, name)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def sparkle(draw, cx, cy, r, fill):
    pts = []
    import math
    for i in range(8):
        ang = math.pi / 4 * i - math.pi / 2
        rad = r if i % 2 == 0 else r * 0.28
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    draw.polygon(pts, fill=fill)


def main():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # rounded tile with a violet -> deep-blue gradient
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / S
        gd.line([(0, y), (S, y)], fill=(int(58 + 10 * t), int(30 + 10 * t), int(110 - 40 * t), 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([16, 16, S - 16, S - 16], radius=110, fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    # glow behind the sparkle
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sparkle(ImageDraw.Draw(glow), 372, 150, 92, (255, 214, 120, 170))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(22)))
    d = ImageDraw.Draw(img)
    sparkle(d, 372, 150, 80, (255, 222, 140, 255))
    sparkle(d, 300, 96, 26, (255, 236, 190, 230))

    f = font(150, bold=True)
    d.text((70, 215), ">", font=f, fill=(240, 240, 255, 255))
    # the ghost: a faded command line + a fainter comment line
    d.rounded_rectangle([190, 262, 440, 300], radius=19, fill=(205, 200, 235, 120))
    d.rounded_rectangle([86, 360, 380, 388], radius=14, fill=(205, 200, 235, 70))

    for out in (os.path.join(ROOT, "vscode-jinni", "icon.png"), os.path.join(ROOT, "docs", "icon.png")):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        img.resize((256, 256), Image.LANCZOS).save(out)
        print("wrote", out)


if __name__ == "__main__":
    main()
