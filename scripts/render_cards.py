"""Render the animated SVG cards for the GitHub profile README.

Every card is a self-contained SVG: fonts are subset and embedded as base64
WOFF, motion is CSS keyframes plus SMIL where CSS can't reach (gradient shine,
counting numbers). GitHub shows README SVGs through <img>, which blocks scripts
and external requests but still runs an SVG's own <style> and SMIL.

Run:  python scripts/render_cards.py            (fetches contributions with `gh`)
      STATIC=1 python scripts/render_cards.py   (end state, for screenshots)

Fonts are read from fonts-src/ (gitignored): Denton for display, Geist and
Geist Mono for small text.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import subprocess
from datetime import date, datetime
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "fonts-src"
OUT = ROOT / "cards"
STATIC = os.environ.get("STATIC") == "1"
LOGIN = "onedone-gohil"
W = 880

# Portfolio tokens (DESIGN.md in ~/Portfolio).
THEMES = {
    "light": dict(
        bg="#ffffff", card="#fafafa", border="#ededed", text="#393b3d", sub="#686d70",
        body="#55595c", primary="#5763ff", primary_sm="#4b55e6", mat="#f1f1f0", empty="#ededed", ink="#393b3d",
    ),
    "dark": dict(
        bg="#0d1117", card="#161718", border="#2a2c2e", text="#e7e8ea", sub="#9a9ea1",
        body="#b9bcbf", primary="#818bff", primary_sm="#818bff", mat="#1f2022", empty="#222426", ink="#e7e8ea",
    ),
}
FIXED = dict(blue="#5763ff", ink="#0e0e11", violet="#8b7bff", yellow="#ffd60a", green="#2fcb4f", pink="#ff8ac6")

# ---------------------------------------------------------------- fonts

FONT_FILES = {
    "Denton": FONTS / "DentonTest-Regular.otf",
    "Geist": FONTS / "geist-latin.woff2",
}
_font_cache: dict[str, TTFont] = {}


def font(name: str) -> TTFont:
    if name not in _font_cache:
        _font_cache[name] = TTFont(FONT_FILES[name])
    return _font_cache[name]


def measure(text: str, family: str, size: float, tracking: float = 0) -> float:
    f = font(family)
    cmap, hmtx = f.getBestCmap(), f["hmtx"]
    upm = f["head"].unitsPerEm
    w = 0.0
    for ch in text:
        g = cmap.get(ord(ch))
        w += (hmtx[g][0] if g else upm * 0.5) / upm * size + tracking
    return w


class Fonts:
    """Collects the characters a card uses, then embeds just those glyphs."""

    def __init__(self):
        self.used: dict[str, set[str]] = {}

    def use(self, family: str, text: str) -> str:
        self.used.setdefault(family, set()).update(text)
        return text

    def css(self) -> str:
        rules = []
        for family, chars in self.used.items():
            opts = subset.Options()
            opts.flavor = "woff"
            opts.layout_features = ["kern", "liga", "lnum", "pnum"]
            opts.name_IDs = []
            opts.notdef_outline = True
            sub = subset.Subsetter(opts)
            f = TTFont(FONT_FILES[family])
            sub.populate(text="".join(sorted(chars)) + " ")
            sub.subset(f)
            f.flavor = "woff"
            buf = io.BytesIO()
            f.save(buf)
            b64 = base64.b64encode(buf.getvalue()).decode()
            weight = "100 900" if family.startswith("Geist") else "400"
            rules.append(
                f"@font-face{{font-family:'{family}';font-weight:{weight};"
                f"src:url(data:font/woff;base64,{b64}) format('woff')}}"
            )
        return "".join(rules)


# ---------------------------------------------------------------- helpers

BASE_CSS = """
.dn{font-family:'Denton',Georgia,serif}
.gs{font-family:'Geist',system-ui,sans-serif}
.gm{font-family:'Geist',system-ui,sans-serif;font-weight:500;letter-spacing:.1em}
.r{animation:rise .9s cubic-bezier(.2,.8,.2,1) both}
.f{animation:fade .8s ease both}
@keyframes rise{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes pop{0%{opacity:0;transform:scale(.2)}70%{opacity:1;transform:scale(1.15)}100%{opacity:1;transform:scale(1)}}
@keyframes pulse{0%{transform:scale(1);opacity:.55}100%{transform:scale(3.2);opacity:0}}
@keyframes nudge{0%,100%{transform:translate(0,0)}50%{transform:translate(2px,-2px)}}
"""

REDUCED = """
@media (prefers-reduced-motion:reduce){*{animation:none!important}.fr{display:none}.final{opacity:1!important}}
"""


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def svg(width: float, height: float, label: str, css: str, body: str, fonts: Fonts) -> str:
    static = "*{animation-delay:-99s!important;animation-iteration-count:1!important}" if STATIC else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}" height="{height}" '
        f'viewBox="0 0 {width:.3f} {height}" role="img" aria-label="{esc(label)}">'
        f"<title>{esc(label)}</title>"
        f"<style>{fonts.css()}{BASE_CSS}{css}{REDUCED}{static}</style>"
        f"{body}</svg>"
    )


BASE = [0.0]  # per-card start, so the page plays top to bottom


def d(delay: float, extra: str = "") -> str:
    return f' style="animation-delay:{delay + BASE[0]:.3f}s{extra}"'


def arrow(x: float, y: float, size: float, color: str, cls: str = "n", width: float = 1.6) -> str:
    """An up-right arrow drawn as a path (none of the fonts carry one)."""
    s = size
    return (
        f'<g transform="translate({x} {y})"><g class="{cls}" style="transform-box:fill-box">'
        f'<path d="M0 {s} L{s} 0 M{s*0.3:.2f} 0 H{s} V{s*0.7:.2f}" fill="none" stroke="{color}" '
        f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/></g></g>'
    )


def write(name: str, content: str) -> None:
    (OUT / name).write_text(content)
    print(f"  {name:28s} {len(content)/1024:6.1f} KB")


# ---------------------------------------------------------------- hero

ROLES = [
    "obsesses over craft",
    "is cracked",
    "thrives in ambiguity",
    "loves to ship",
    "kills it on F1 sim racing",
    "has strong opinions",
]


AVATAR = ROOT / "art" / "avatar.webp"


def dotline(t: dict, cx: float, y0: float, height: float, step: float) -> tuple[str, float]:
    """The illustrated avatar redrawn on a grid: the black ink (outlines, beard,
    brows) becomes scan lines, the coloured fills (hair, skin, shading) become
    dots sized by how dark they are. The white backdrop is dropped."""
    rgba = Image.open(AVATAR).convert("RGBA")
    src = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("L")
    src = src.crop(src.point(lambda v: 255 if v < 215 else 0).getbbox())
    rows_n = int(height / step)
    cols_n = round(rows_n * src.width / src.height)
    px = src.resize((cols_n, rows_n), Image.BOX).load()
    x0 = cx - cols_n * step / 2
    out, last = [], 0.0
    for j in range(rows_n):
        y = y0 + j * step + step / 2
        segs, dots, run = [], [], None
        for i in range(cols_n + 1):
            lum = px[i, j] / 255 if i < cols_n else 1.0
            if lum < 0.11:
                run = i if run is None else run
                continue
            if run is not None:
                xa, xb = x0 + run * step + step / 2, x0 + (i - 1) * step + step / 2
                segs.append(f"M{xa:.1f} {y:.1f}H{xb:.1f}")
                run = None
            if i == cols_n or lum > 0.9:
                continue
            r = step * 0.5 * math.sqrt(max(0.0, min(1.0, (0.86 - lum) / 0.8)))
            if r >= 0.45:
                dots.append(f'<circle cx="{x0 + i*step + step/2:.1f}" cy="{y:.1f}" r="{r:.2f}"/>')
        if not segs and not dots:
            continue
        last = 0.3 + j * 0.016
        if segs:
            out.append(f'<path class="hl" d="{"".join(segs)}" stroke="{t["ink"]}" stroke-width="{step*0.62:.2f}" '
                       f'stroke-linecap="round"{d(last)}/>')
        if dots:
            out.append(f'<g class="hr" fill="{t["primary"]}" fill-opacity="{.4 if t is THEMES["dark"] else .6}"{d(last + 0.12)}>{"".join(dots)}</g>')
    return f'<g fill="none">{"".join(out)}</g>', last + 0.6


def hero(theme: str) -> str:
    t, fz = THEMES[theme], Fonts()
    H = 420
    roles_cycle = 2.6 * len(ROLES)
    slot = 100 / len(ROLES)
    css = f"""
.hr{{animation:fade .45s ease both}}
.hl{{transform-box:fill-box;transform-origin:0 50%;animation:sweep .5s cubic-bezier(.2,.8,.2,1) both}}
@keyframes sweep{{from{{opacity:0;transform:scaleX(0)}}to{{opacity:1;transform:none}}}}
.live{{transform-box:fill-box;transform-origin:center;animation:pulse 1.8s ease-out infinite}}
.role{{opacity:0;animation:role {roles_cycle}s cubic-bezier(.2,.8,.2,1) infinite both}}
@keyframes role{{0%{{opacity:0;transform:translateY(16px)}}{slot*0.12:.2f}%{{opacity:1;transform:none}}
{slot*0.86:.2f}%{{opacity:1;transform:none}}{slot:.2f}%{{opacity:0;transform:translateY(-14px)}}100%{{opacity:0}}}}
.caret{{animation:blink 1s steps(1) infinite}}
@keyframes blink{{50%{{opacity:0}}}}
"""
    # left column
    L = 38
    label = fz.use("Geist", "DESIGN ENGINEER  /  SAPLING CRM")
    first = fz.use("Denton", "Vandan")
    last = fz.use("Denton", "Gohil")
    lead = fz.use("Denton", "A designer who")
    for r in ROLES:
        fz.use("Denton", r)
    intro1 = fz.use("Geist", "I design AI-native products, ship them in React,")
    intro2 = fz.use("Geist", "and rebuild my own workflow every time the tools")
    intro3 = fz.use("Geist", "get better. Lately that is most weeks.")
    url = fz.use("Geist", "VANDANGOHIL.COM")
    city = fz.use("Geist", "OAKLAND, CA")

    lead_w = measure(lead, "Denton", 30, 0.4)
    url_w = measure(url, "Geist", 12, 12 * 0.1)
    portrait, portrait_end = dotline(t, 704, 62, 300, 4.6)

    roles = "".join(
        f'<text class="dn role" x="{L + lead_w + 9:.1f}" y="292" font-size="30" letter-spacing=".4" fill="{t["primary"]}"'
        f'{d(1.0 + i * 2.6)}>{esc(r)}</text>'
        for i, r in enumerate(ROLES)
    )
    if STATIC:
        roles = (
            f'<text class="dn" x="{L + lead_w + 9:.1f}" y="292" font-size="30" letter-spacing=".4" fill="{t["primary"]}">{ROLES[0]}</text>'
        )

    body = f"""
<defs>
  <linearGradient id="shine" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="420" y2="0">
    <stop offset="0" stop-color="{t['text']}"/><stop offset=".42" stop-color="{t['text']}"/>
    <stop offset=".5" stop-color="{t['primary']}"/><stop offset=".58" stop-color="{t['text']}"/>
    <stop offset="1" stop-color="{t['text']}"/>
    {'' if STATIC else '<animateTransform attributeName="gradientTransform" type="translate" values="-460 0;520 0;520 0" keyTimes="0;.42;1" dur="7s" begin="1.4s" repeatCount="2"/>'}
  </linearGradient>
  <clipPath id="card"><rect x="7" y="7" width="{W-14}" height="{H-14}" rx="18"/></clipPath>
</defs>
<rect x="6.5" y="6.5" width="{W-13}" height="{H-13}" rx="18" fill="{t['card']}" stroke="{t['border']}"/>
<g clip-path="url(#card)">{portrait}</g>
<g class="f"{d(0)}>
  <circle cx="{L+4}" cy="52" r="4" fill="{FIXED['green']}"/>
  <circle class="live" cx="{L+4}" cy="52" r="4" fill="{FIXED['green']}"/>
  <text class="gm" x="{L+18}" y="56.5" font-size="12" fill="{t['sub']}">{label}</text>
</g>
<text class="dn r" x="{L-4}" y="160" font-size="104" letter-spacing="-1" fill="{t['text']}"{d(.12)}>{first}</text>
<text class="dn r" x="{L-2}" y="246" font-size="104" letter-spacing="-1" fill="{t['text'] if STATIC else 'url(#shine)'}"{d(.26)}>{last}</text>
<text class="dn r" x="{L}" y="292" font-size="30" letter-spacing=".4" fill="{t['text']}"{d(.5)}>{lead}</text>
{roles}
<g class="r gs" font-size="15" fill="{t['body']}"{d(.7)}>
  <text x="{L}" y="332">{intro1}</text><text x="{L}" y="354">{intro2}</text><text x="{L}" y="376">{intro3}</text>
</g>
<g class="f"{d(max(1.1, portrait_end))}>
  <rect x="{W-38-url_w-40}" y="368" width="{url_w+40}" height="28" rx="14" fill="{t['bg']}" stroke="{t['border']}"/>
  <text class="gm" x="{W-38-url_w-26}" y="386.5" font-size="12" fill="{t['text']}">{url}</text>
  {arrow(W-38-22, 377, 7, t['primary'], width=1.5)}
</g>
"""
    alt = (
        "Vandan Gohil, design engineer at Sapling CRM, drawn in dots and lines. A designer who obsesses over craft, "
        "thrives in ambiguity and loves to ship. I design AI-native products and ship them in React."
    )
    return svg(W, H, alt, css, body, fz)


# ---------------------------------------------------------------- heatmap


def contributions() -> dict:
    cache = ROOT / "data" / "contributions.json"
    q = (
        '{user(login:"%s"){contributionsCollection{contributionCalendar{totalContributions '
        "weeks{contributionDays{date contributionCount}}}}}}" % LOGIN
    )
    try:
        raw = subprocess.run(
            ["gh", "api", "graphql", "-f", f"query={q}"], capture_output=True, text=True, check=True
        ).stdout
        cal = json.loads(raw)["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        cache.parent.mkdir(exist_ok=True)
        cache.write_text(json.dumps(cal))
    except Exception as e:  # offline or no gh: use the last snapshot
        print("  (using cached contributions:", e.__class__.__name__, ")")
        cal = json.loads(cache.read_text())
    return cal


def heatmap(theme: str, cal: dict) -> str:
    t, fz = THEMES[theme], Fonts()
    H = 254
    weeks = cal["weeks"]
    total = cal["totalContributions"]
    counts = sorted(c["contributionCount"] for w in weeks for c in w["contributionDays"] if c["contributionCount"])
    q = [counts[int(len(counts) * p)] if counts else 1 for p in (0.25, 0.5, 0.75)]

    def level(n: int) -> int:
        if n == 0:
            return 0
        return 1 + sum(n > v for v in q)

    alpha = {1: 0.28, 2: 0.5, 3: 0.75, 4: 1}
    L, top, pitch, cell = 38, 96, 14.9, 11.5
    css = """
.c{transform-box:fill-box;transform-origin:center;animation:pop .45s cubic-bezier(.2,.8,.2,1) both}
"""
    cells, months, prev_m = [], [], None
    for wi, wk in enumerate(weeks):
        for day in wk["contributionDays"]:
            dt = date.fromisoformat(day["date"])
            di = (dt.weekday() + 1) % 7
            lv = level(day["contributionCount"])
            fill = t["empty"] if lv == 0 else t["primary"]
            op = "" if lv == 0 else f' fill-opacity="{alpha[lv]}"'
            x, y = L + wi * pitch, top + di * pitch
            cells.append(
                f'<rect class="c" x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="3" fill="{fill}"{op}'
                f'{d(0.15 + wi * 0.018 + di * 0.012)}/>'
            )
            if di == 0 or wi == 0:
                if dt.month != prev_m and wi < len(weeks) - 2:
                    if prev_m is not None or dt.day <= 7:
                        m = fz.use("Geist", dt.strftime("%b").upper())
                        months.append(f'<text class="gm" x="{x:.1f}" y="{top-10}" font-size="9.5" fill="{t["sub"]}">{m}</text>')
                    prev_m = dt.month

    num = fz.use("Denton", f"{total:,}")
    rest = fz.use("Denton", "contributions")
    tail = fz.use("Geist", "in the last year, private work included")
    num_w = measure(num, "Denton", 40, -0.8)
    rest_w = measure(rest, "Denton", 40, -0.8)
    stamp = fz.use("Geist", "UPDATED " + datetime.now().strftime("%d %b %Y").upper())
    less, more = fz.use("Geist", "LESS"), fz.use("Geist", "MORE")
    lx = W - 38 - 5 * 15 - measure(more, "Geist", 9.5, .95) - 8
    legend = "".join(
        f'<rect x="{lx + i*15:.1f}" y="{H-36}" width="11" height="11" rx="3" fill="{t["empty"] if i == 0 else t["primary"]}"'
        f'{"" if i == 0 else f" fill-opacity={chr(34)}{alpha[i]}{chr(34)}"}/>'
        for i in range(5)
    )
    body = f"""
<rect x="6.5" y="6.5" width="{W-13}" height="{H-13}" rx="18" fill="{t['card']}" stroke="{t['border']}"/>
<g class="r"{d(0)}>
  <text class="dn" x="{L}" y="56" font-size="40" letter-spacing="-.8" fill="{t['text']}">{num}</text>
  <text class="dn" x="{L+num_w+10:.1f}" y="56" font-size="40" letter-spacing="-.8" fill="{t['primary']}">{rest}</text>
  <text class="gs" x="{L+num_w+rest_w+20:.1f}" y="55" font-size="14" fill="{t['sub']}">{tail}</text>
</g>
<text class="gm f" x="{W-38}" y="40" font-size="11" fill="{t['sub']}" text-anchor="end"{d(.2)}>{stamp}</text>
<g class="f"{d(.1)}>{''.join(months)}</g>
{''.join(cells)}
<g class="f"{d(1.3)}>
  <text class="gm" x="{lx-8:.1f}" y="{H-26.5}" font-size="9.5" fill="{t['sub']}" text-anchor="end">{less}</text>
  {legend}
  <text class="gm" x="{lx+5*15+4:.1f}" y="{H-26.5}" font-size="9.5" fill="{t['sub']}">{more}</text>
</g>
"""
    return svg(W, H, f"{total:,} GitHub contributions in the last year, as a purple contribution graph", css, body, fz)


# ---------------------------------------------------------------- shared

ART = ROOT / "art"
INSET = 6.5  # every card sits 6.5px in, so neighbours meet with a 13px gutter


def card(t: dict, w: float, h: float) -> str:
    return (
        f'<rect x="{INSET}" y="{INSET}" width="{w - 2*INSET:.3f}" height="{h - 2*INSET:.3f}" rx="18" '
        f'fill="{t["card"]}" stroke="{t["border"]}"/>'
    )


def label(fz: Fonts, text: str, x: float, y: float, color: str, anchor: str = "start", size: float = 12) -> str:
    return (
        f'<text class="gm" x="{x:.1f}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}">'
        f"{esc(fz.use('Geist', text))}</text>"
    )


def para(fz: Fonts, lines: list[str], x: float, y: float, size: float, lead: float, color: str, cls: str = "") -> str:
    body = "".join(f'<text x="{x:.1f}" y="{y + k*lead:.1f}">{esc(fz.use("Geist", ln))}</text>' for k, ln in enumerate(lines))
    return f'<g class="gs {cls}" font-size="{size}" fill="{color}">{body}</g>'


def pill(fz: Fonts, t: dict, text: str, x: float, y: float, anchor_end: bool = False, go: bool = False) -> str:
    """A dark button. With `go`, a round arrow chip sits at its right end."""
    h = 40
    w = measure(text, "Geist", 14) + (66 if go else 40)
    x0 = x - w if anchor_end else x
    fz.use("Geist", text)
    chip = ""
    if go:
        cx, cy = x0 + w - h / 2, y + h / 2
        chip = (
            f'<circle cx="{cx:.1f}" cy="{cy}" r="14" fill="{t["primary"]}"/>'
            f'<path d="M{cx-5.5:.1f} {cy}H{cx+5:.1f}M{cx+0.5:.1f} {cy-4.5}L{cx+5:.1f} {cy}L{cx+0.5:.1f} {cy+4.5}" '
            f'fill="none" stroke="#fff" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    return (
        f'<rect x="{x0:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="{h/2}" fill="{t["text"]}"/>'
        f'<text class="gs" x="{x0 + 20:.1f}" y="{y + 25}" font-size="14" font-weight="500" fill="{t["card"]}">{esc(text)}</text>'
        f"{chip}"
    )


def image_b64(path: Path, width: int = 1000) -> str:
    im = Image.open(path).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=74, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def slideshow(files: list[str], x: float, y: float, w: float, h: float, cid: str, t: dict, offset: float = 0.0,
              hold: float = 4.4) -> tuple[str, str]:
    """Real stills from the case study, cross-fading like a quiet video."""
    n = len(files)
    period = n * hold
    slot = 100 / n
    fade = 1.0 / period * 100
    css = (
        f".s{cid}{{opacity:0;animation:s{cid} {period}s ease-in-out infinite both}}"
        f"@keyframes s{cid}{{0%{{opacity:0}}{fade:.2f}%{{opacity:1}}{slot + fade:.2f}%{{opacity:1}}"
        f"{slot + fade + 0.05:.2f}%{{opacity:0}}100%{{opacity:0}}}}"
    )
    imgs = [image_b64(ART / f) for f in files]
    # A tinted mat, and the still inside it at 16:10 with a hairline frame.
    m = 14
    iw = min(w - 2 * m, (h - 2 * m) * 1.6)
    ih = iw / 1.6
    ix, iy = x + (w - iw) / 2, y + (h - ih) / 2
    attrs = f'x="{ix:.1f}" y="{iy:.1f}" width="{iw:.1f}" height="{ih:.1f}" preserveAspectRatio="xMidYMid meet"'
    layers = f'<image {attrs} href="{imgs[0]}"/>'
    if n > 1:
        layers += "".join(
            f'<image class="s{cid}" {attrs} href="{src}"{d(2.4 + offset + k * hold)}/>'
            for k, src in enumerate(imgs[1:] + imgs[:1])
        )
    body = (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{t["mat"]}"/>'
        f'<clipPath id="clip{cid}"><rect x="{ix:.1f}" y="{iy:.1f}" width="{iw:.1f}" height="{ih:.1f}" rx="8"/></clipPath>'
        f'<g clip-path="url(#clip{cid})">{layers}</g>'
        f'<rect x="{ix + .5:.1f}" y="{iy + .5:.1f}" width="{iw - 1:.1f}" height="{ih - 1:.1f}" rx="7.5" fill="none" stroke="{t["border"]}"/>'
    )
    return body, css


def counter(frames: list[str], x: float, y: float, start: float, step: float, size: float, color: str,
            suffix: str, suffix_color: str, suffix_size: float, suffix_family: str, fz: Fonts) -> str:
    """Numbers that count, one <text> per frame switched on by SMIL <set>."""
    fz.use(suffix_family, suffix)
    cls = "dn" if suffix_family == "Denton" else "gs"
    sfx = (
        f'<tspan class="{cls}" font-size="{suffix_size}" fill="{suffix_color}" dx="{8 if cls == "dn" else 4}" '
        f'letter-spacing="0" font-weight="300">{esc(suffix)}</tspan>'
    )
    out = []
    for i, f in enumerate(frames):
        fz.use("Denton", f)
        final = i == len(frames) - 1
        if STATIC:
            if final:
                out.append(f'<text class="dn" x="{x}" y="{y}" font-size="{size}" letter-spacing="-2" fill="{color}">{f}{sfx}</text>')
            continue
        t0 = start + BASE[0] + i * step
        sets = f'<set attributeName="opacity" to="1" begin="{t0:.3f}s" fill="freeze"/>'
        if not final:
            sets += f'<set attributeName="opacity" to="0" begin="{t0 + step:.3f}s" fill="freeze"/>'
        out.append(
            f'<text class="dn {"final" if final else "fr"}" x="{x}" y="{y}" font-size="{size}" letter-spacing="-2" '
            f'fill="{color}" opacity="0">{f}{sfx}{sets}</text>'
        )
    return "".join(out)


def eased(a: int, b: int, n: int) -> list[str]:
    vals: list[str] = []
    for i in range(n):
        p = i / (n - 1)
        v = str(round(a + (b - a) * (1 - (1 - p) ** 3)))
        if not vals or vals[-1] != v:
            vals.append(v)
    return vals


MOTION_CSS = """
.bx{transform-box:fill-box;transform-origin:0 50%;animation:bx 1.1s cubic-bezier(.2,.8,.2,1) both}
@keyframes bx{from{transform:scaleX(0)}to{transform:none}}
.by{transform-box:fill-box;transform-origin:50% 100%;animation:by .7s cubic-bezier(.2,.8,.2,1) both}
@keyframes by{from{transform:scaleY(0)}to{transform:none}}
.live{transform-box:fill-box;transform-origin:center;animation:pulse 1.8s ease-out infinite}
"""


# ---------------------------------------------------------------- impact

IMPACT = [
    dict(label="NONPROFIT ONBOARDING", frames=eased(0, 50, 16), suffix="min",
         before=("Before", "3 days"), after=("With AI import", "50 min"), ratio=0.03,
         caption=["Messy spreadsheets in,", "a clean CRM out."]),
    dict(label="DESIGN TO CODE", frames=["6", "5", "4", "3", "2"], suffix="days",
         before=("Before", "6 days"), after=("With design.md", "2 days"), ratio=0.33,
         caption=["A design system written", "for agents to read."]),
    dict(label="WEEKLY READERS", frames=eased(0, 60, 16), suffix="%", meter=6,
         caption=["of paying clients open", "my reports every week."]),
]


def impact(theme: str) -> str:
    t, fz = THEMES[theme], Fonts()
    H = 392
    top = 84
    col_w = (W - 2 * INSET) / 3
    css = MOTION_CSS
    cols = []
    for k, spec in enumerate(IMPACT):
        x0 = INSET + k * col_w
        x, xr = x0 + 32, x0 + col_w - 32
        bw = xr - x
        base = 0.25 + k * 0.18
        parts = [f'<g class="f"{d(base)}>{label(fz, spec["label"], x, top + 42, t["sub"], size=13)}</g>']
        parts.append(counter(spec["frames"], x, top + 118, base + .3, .05, 68, t["text"], spec["suffix"],
                             t["sub"], 30 if spec["suffix"] != "%" else 40,
                             "Denton" if spec["suffix"] != "%" else "Geist", fz))
        if "meter" in spec:
            gap, n = 6, 10
            mw = (bw - gap * (n - 1)) / n
            for i in range(n):
                on = i < spec["meter"]
                parts.append(
                    f'<rect class="by" x="{x + i*(mw+gap):.1f}" y="{top + 146}" width="{mw:.1f}" height="54" rx="5" '
                    f'fill="{t["primary"] if on else t["empty"]}"{d(base + .45 + i*0.05)}/>'
                )
        else:
            for r, (name, val) in enumerate([spec["before"], spec["after"]]):
                y = top + 154 + r * 44
                now = r == 1
                fz.use("Geist", name + val)
                parts.append(
                    f'<g class="f"{d(base + .4 + r*.25)}><text class="gs" x="{x}" y="{y}" font-size="13" fill="{t["sub"]}">{esc(name)}</text>'
                    f'<text class="gs" x="{xr}" y="{y}" font-size="13" font-weight="500" fill="{t["primary_sm"] if now else t["text"]}" text-anchor="end">{esc(val)}</text></g>'
                    f'<rect x="{x}" y="{y + 9}" width="{bw:.1f}" height="6" rx="3" fill="{t["empty"]}"/>'
                    f'<rect class="bx" x="{x}" y="{y + 9}" width="{max(8, bw * (spec["ratio"] if now else 1)):.1f}" height="6" rx="3" '
                    f'fill="{t["primary"] if now else t["sub"]}" fill-opacity="{1 if now else .45}"{d(base + .5 + r*.35)}/>'
                )
        parts.append(f'<g class="f"{d(base + 1.0)}>{para(fz, spec["caption"], x, top + 248, 16, 22, t["body"])}</g>')
        cols.append("".join(parts))
        if k:
            cols.append(f'<line x1="{x0:.1f}" y1="{top}" x2="{x0:.1f}" y2="{H - INSET:.1f}" stroke="{t["border"]}"/>')
    head = (
        f'<g class="f"{d(0)}><circle cx="38" cy="47" r="3.5" fill="{t["primary"]}"/>'
        f'{label(fz, "IMPACT AT SAPLING CRM", 50, 51.5, t["text"])}'
        f'{label(fz, "MEASURED IN PRODUCTION, 2025 TO 2026", W - 38, 51.5, t["sub"], "end")}</g>'
        f'<line class="bx" x1="{INSET}" y1="{top + .5}" x2="{W - INSET}" y2="{top + .5}" stroke="{t["border"]}"{d(.1)}/>'
    )
    body = card(t, W, H) + head + "".join(cols)
    alt = ("Impact at Sapling CRM: nonprofit onboarding down from 3 days to 50 minutes; design to code down from "
           "6 days to 2; 60% of paying clients read the reports every week.")
    return svg(W, H, alt, css, body, fz)


# ---------------------------------------------------------------- section title


def section(theme: str, text: str, note: str) -> str:
    t, fz = THEMES[theme], Fonts()
    H = 118
    css = MOTION_CSS
    body = (
        f'<text class="dn r" x="{INSET + 2}" y="78" font-size="46" letter-spacing=".4" fill="{t["text"]}"{d(0)}>'
        f'{esc(fz.use("Denton", text))}</text>'
        f'<g class="f"{d(.3)}>{label(fz, note, W - INSET - 26, 76, t["text"], "end")}'
        f'{arrow(W - INSET - 14, 67, 8, t["primary"], width=1.5)}</g>'
        f'<line class="bx" x1="{INSET}" y1="101.5" x2="{W - INSET}" y2="101.5" stroke="{t["border"]}"{d(.15)}/>'
    )
    return svg(W, H, text, css, body, fz)


# ---------------------------------------------------------------- work

FEATURE = dict(
    name=["Orchid, an AI", "for fundraisers"],
    lines=["Turned a help chatbot into an", "assistant that knows every donor,", "reads the numbers and tells",
           "fundraisers what to do next."],
    files=["orchid-1.jpg", "orchid-2.jpg", "orchid-3.jpg"],
)
HALVES = [
    dict(file="work-reports", name="Donor Reporting", meta="2026  /  REPORTING",
         lines=["Nine role-based reports and a custom", "builder, shipped in two weeks."],
         files=["reports-1.jpg", "reports-2.jpg", "reports-3.jpg"]),
    dict(file="work-sapling", name="Sapling CRM", meta="2026  /  NONPROFIT CRM",
         lines=["The whole CRM for fundraisers, designed", "and built end to end in React."],
         files=["sapling-1.jpg"]),
]


def feature(theme: str) -> str:
    t, fz = THEMES[theme], Fonts()
    H = 420
    px, py, pw = 392, 24.5, W - 392 - 24.5
    ph = H - 2 * py
    show, scss = slideshow(FEATURE["files"], px, py, pw, ph, "o", t)
    css = MOTION_CSS + scss
    x = 38
    body = (
        card(t, W, H)
        + f'<g class="f"{d(.3)}>{show}</g>'
        + "".join(
            f'<text class="dn r" x="{x - 2}" y="{96 + k*50}" font-size="48" letter-spacing=".6" '
            f'fill="{t["text"] if k == 0 else t["primary"]}"{d(.1 + k*.08)}>{esc(fz.use("Denton", ln))}</text>'
            for k, ln in enumerate(FEATURE["name"])
        )
        + f'<g class="r"{d(.25)}>{para(fz, FEATURE["lines"], x, 196, 17, 26, t["body"])}</g>'
        + f'<g class="f"{d(.5)}>{pill(fz, t, "Read the case study", x, H - 82)}</g>'
    )
    return svg(W, H, "Orchid, an AI for fundraisers: " + " ".join(FEATURE["lines"]), css, body, fz)


def half(i: int, spec: dict, theme: str) -> str:
    t, fz = THEMES[theme], Fonts()
    w, H = W / 2, 420
    pad = 24.5
    show, scss = slideshow(spec["files"], pad, pad, w - 2 * pad, 262, spec["file"][-3:], t, offset=1.4 * (i + 1))
    css = MOTION_CSS + scss
    base = i * 0.15
    x = 32
    body = (
        card(t, w, H)
        + f'<g class="f"{d(base + .2)}>{show}</g>'
        + f'<text class="dn r" x="{x - 1}" y="338" font-size="36" letter-spacing=".4" fill="{t["text"]}"{d(base + .1)}>'
        + esc(fz.use("Denton", spec["name"])) + "</text>"
        + f'<g class="f"{d(base + .2)}>{arrow(w - 48, 314, 11, t["primary"], width=1.7)}</g>'
        + f'<g class="r"{d(base + .25)}>{para(fz, spec["lines"], x, 372, 16, 23, t["body"])}</g>'
    )
    return svg(w, H, f"{spec['name']}: {' '.join(spec['lines'])}", css, body, fz)


# ---------------------------------------------------------------- footer


def footer(theme: str) -> str:
    t, fz = THEMES[theme], Fonts()
    H = 248
    css = MOTION_CSS
    x = 38
    body = (
        card(t, W, H)
        + f'<g class="f"{d(0)}><circle cx="{x + 4}" cy="56" r="4" fill="{FIXED["green"]}"/>'
        + f'<circle class="live" cx="{x + 4}" cy="56" r="4" fill="{FIXED["green"]}"/>'
        + label(fz, "OPEN TO NEW ROLES", x + 18, 60.5, t["sub"]) + "</g>"
        + f'<text class="dn r" x="{x - 2}" y="122" font-size="42" letter-spacing=".5" fill="{t["text"]}"{d(.1)}>'
        + esc(fz.use("Denton", "Design engineer, senior product designer")) + "</text>"
        + f'<text class="dn r" x="{x - 2}" y="170" font-size="42" letter-spacing=".5" fill="{t["primary"]}"{d(.2)}>'
        + esc(fz.use("Denton", "and founding designer roles.")) + "</text>"
        + f'<g class="f"{d(.4)}>{para(fz, ["AI tools, dev tools and B2B SaaS. Based in Oakland, CA."], x, 212, 15, 20, t["sub"])}'
        + pill(fz, t, "Say hello", W - 38, 180, anchor_end=True, go=True) + "</g>"
    )
    return svg(W, H, "Open to design engineer, senior product and founding designer roles in AI tools, dev tools and B2B SaaS.",
               css, body, fz)


# ---------------------------------------------------------------- main


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.svg"):
        old.unlink()
    print("rendering cards" + (" (static)" if STATIC else ""))
    cal = contributions()
    for theme in THEMES:
        # Each card starts a little later than the one above, so the page plays top to bottom.
        for start, name, fn in [
            (0.0, "hero", lambda: hero(theme)),
            (0.5, "heatmap", lambda: heatmap(theme, cal)),
            (0.9, "impact", lambda: impact(theme)),
            (1.3, "title-work", lambda: section(theme, "Recent work", "ALL CASE STUDIES")),
            (1.45, "work-orchid", lambda: feature(theme)),
            (1.7, "work-reports", lambda: half(0, HALVES[0], theme)),
            (1.7, "work-sapling", lambda: half(1, HALVES[1], theme)),
            (2.0, "footer", lambda: footer(theme)),
        ]:
            BASE[0] = start
            write(f"{name}-{theme}.svg", fn())
    BASE[0] = 0.0


if __name__ == "__main__":
    main()
