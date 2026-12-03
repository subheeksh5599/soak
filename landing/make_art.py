"""Generate the landing's pictures for Soak (no people, no stock art).

- avatars: role icons in place of personal photos (same file names and sizes)
- app icon: Soak's drop
- four "call" tiles: the same real verdict sentence in Greek, Slovenian, Romanian, English,
  read live from the running Soak API (no invented sentences)
- hero / extend: captured separately from the running dashboard (capture.py)
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "landing" / "art"
API = "http://127.0.0.1:8000/api"
FONT = "/System/Library/Fonts/SFNS.ttf"

ROLES = {  # file -> (size, bg, glyph)
    "team/soak.jpeg": (460, "#171717", "S"),
    "team/farmer.jpg": (460, "#15803d", "F"),
    "team/pilot.jpg": (400, "#1d4ed8", "P"),
    "team/data-user.jpeg": (400, "#7c3aed", "D"),
    "team/agronomist.png": (224, "#b45309", "A"),
    "home/source-gr.jpg": (400, "#0f766e", "GR"),
    "home/source-ds2.jpg": (184, "#1d4ed8", "DS2"),
    "home/source-osu.jpg": (400, "#b45309", "OSU"),
}


def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, px)


def drop(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill: str) -> None:
    d.ellipse([cx - r, cy - r * 0.2, cx + r, cy + r * 1.8], fill=fill)
    d.polygon([(cx, cy - r * 1.6), (cx - r * 0.93, cy + r * 0.5), (cx + r * 0.93, cy + r * 0.5)], fill=fill)


def avatar(path: str, size: int, bg: str, glyph: str) -> None:
    im = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(im)
    f = font(int(size * (0.42 if len(glyph) == 1 else 0.28 if len(glyph) == 2 else 0.22)))
    d.text((size / 2, size / 2), glyph, font=f, fill="white", anchor="mm")
    out = ART / path
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=92) if out.suffix in (".jpg", ".jpeg") else im.save(out)


def app_icon() -> None:
    s = 1024
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([64, 64, s - 64, s - 64], radius=220, fill="#171717")
    drop(d, s / 2, s * 0.47, s * 0.2, "#4ade80")
    im.save(ART / "soak-icon.png")


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int, d: ImageDraw.ImageDraw) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def tiles() -> None:
    fields = json.load(urllib.request.urlopen(f"{API}/fields"))
    pick = None
    for f in fields:
        if f["judged"] == 0:
            continue
        d = json.load(urllib.request.urlopen(f"{API}/field/{f['field']}?lang=en"))
        good = [v for v in d["verdicts"] if v["verdict"] == "reached_roots" and v.get("resolution") == "hourly"]
        if good:
            pick = good[-1]
            break
    if not pick:
        sys.exit("no hourly-checked 'reached the roots' verdict yet")
    langs = [("el", "Ελληνικά", "#0f766e"), ("sl", "Slovenščina", "#1d4ed8"), ("ro", "Română", "#b45309"),
             ("en", "English", "#171717")]
    sizes = {1: (1100, 616), 2: (1456, 816), 3: (1456, 816), 4: (1456, 816)}
    for i, (lg, name, bg) in enumerate(langs, start=1):
        v = json.load(urllib.request.urlopen(f"{API}/watering/{pick['id']}?lang={lg}"))
        text = v["template"]
        w, h = sizes[i]
        im = Image.new("RGB", (w, h), bg)
        dr = ImageDraw.Draw(im)
        pad = int(w * 0.07)
        dr.text((pad, pad), name, font=font(int(h * 0.075)), fill=(255, 255, 255, 200))
        fb = font(int(h * 0.06))
        y = int(h * 0.30)
        for line in wrap(text, fb, w - 2 * pad, dr)[:6]:
            dr.text((pad, y), line, font=fb, fill="white")
            y += int(h * 0.085)
        drop(dr, w - pad * 1.1, pad * 1.25, h * 0.04, "#4ade80")
        out = ART / f"home/lang-{lg}.jpeg"
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, quality=90)
    print("tiles from watering", pick["id"], pick["date"])
    (ART / "tile-source.json").write_text(json.dumps(pick, ensure_ascii=False, indent=1))


def soak_avatar(path: str, size: int) -> None:
    im = Image.new("RGB", (size, size), "#14532d")
    d = ImageDraw.Draw(im)
    drop(d, size / 2, size * 0.47, size * 0.2, "#4ade80")
    out = ART / path
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=92)


def main() -> None:
    ART.mkdir(parents=True, exist_ok=True)
    for p, (s, bg, g) in ROLES.items():
        avatar(p, s, bg, g)
    soak_avatar("team/soak.jpeg", 460)
    app_icon()
    tiles()
    print("art ->", ART)


if __name__ == "__main__":
    main()
