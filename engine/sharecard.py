"""Share cards, drawn with Pillow in the site's own look (near black, one orange signal, Geist).

    card(day, "link" | "feed" | "story")        the day's closest call: 1200x630, 1080x1350, 1080x1920
    card(day, "link", p, rank)                  the preview image for one pass page
    week_card(week, "link" | "feed")            the weekly recap

Every function returns a Canvas. Canvas.texts records each string drawn, so
tests can prove the honesty lines are on every card.

Fonts are the site's own (site/public/fonts, SIL OFL), read straight from the
woff2 files. The picture is a schematic, never drawn to scale: two paths cross
over a dotted globe centred on where the pass happens, at the angle that
follows from the closing speed and the two orbits. The ring marks the pass;
the predicted miss distance is far too small to draw and is printed instead.
"""
import json
import math
import os
from datetime import date, timedelta

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import sharedata as sd

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "..", "site", "public", "fonts")
LAND_PATH = os.path.join(HERE, "..", "site", "public", "land.json")

BG = (8, 9, 12)
RAISED = (16, 19, 24)
T1 = (242, 244, 246)
T2 = (195, 200, 208)
T3 = (138, 144, 154)
T4 = (92, 98, 108)
STAR = (230, 238, 248)
SIGNAL = (244, 115, 59)
LINE2 = (36, 38, 43)
BOX_LINE = (62, 66, 74)

SIZES = {"link": (1200, 630), "feed": (1080, 1350), "story": (1080, 1920)}
# y positions of each block on the tall cards (feed 1080x1350, story 1080x1920).
# The story keeps its text inside the platform safe zones (top 250, bottom 330).
TALL = {
    "feed": dict(brand=72, eyebrow=214, num=494, names=590, gcy=940, R=330, facts=1156, honesty=1250, footer=1322),
    "story": dict(brand=262, eyebrow=404, num=724, names=840, gcy=1196, R=340, facts=1436, honesty=1528, footer=1596),
}

_FONTS = {}
_LAND = []


def font(kind, size, weight=None):
    key = (kind, int(size), weight)
    f = _FONTS.get(key)
    if f is None:
        name = {"sans": "geist.woff2", "mono": "geist-mono.woff2", "serif": "instrument-serif-italic.woff2"}[kind]
        f = ImageFont.truetype(os.path.join(FONT_DIR, name), int(size))
        if weight is not None and kind != "serif":
            f.set_variation_by_axes([weight])
        _FONTS[key] = f
    return f


def land():
    if not _LAND:
        with open(LAND_PATH, encoding="utf-8") as f:
            flat = json.load(f)
        _LAND.append(np.array(flat, dtype=np.float64).reshape(-1, 2))
    return _LAND[0]


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w, h), BG)
        self.draw = ImageDraw.Draw(self.img)
        self.texts = []

    # -- text
    def measure(self, s, f, track=0.0):
        if not track:
            return f.getlength(s)
        return sum(f.getlength(ch) for ch in s) + track * max(0, len(s) - 1)

    def text(self, x, y, s, f, fill, anchor="l", track=0.0, upper=False):
        """Draw s with its baseline at y. anchor is l, m or r (horizontal). Returns the width."""
        s = s.upper() if upper else s
        self.texts.append(s)
        w = self.measure(s, f, track)
        if anchor == "r":
            x -= w
        elif anchor == "m":
            x -= w / 2
        if not track:
            self.draw.text((x, y), s, font=f, fill=fill, anchor="ls")
            return w
        for ch in s:
            self.draw.text((x, y), ch, font=f, fill=fill, anchor="ls")
            x += f.getlength(ch) + track
        return w

    def says(self, text):
        """True when text was drawn (wrapped lines joined), ignoring case."""
        return text.upper() in " ".join(self.texts).upper()

    def fit(self, s, kind, weight, max_w, size, min_size=16, track=0.0):
        while size > min_size and self.measure(s, font(kind, size, weight), track * size) > max_w:
            size -= 2
        return font(kind, size, weight), size

    def wrap(self, s, f, max_w, track=0.0):
        lines, cur = [], ""
        for word in s.split(" "):
            t = f"{cur} {word}".strip()
            if cur and self.measure(t, f, track) > max_w:
                lines.append(cur)
                cur = word
            else:
                cur = t
        if cur:
            lines.append(cur)
        return lines

    # -- antialiased shapes: draw on a supersampled layer, shrink, composite
    def aa(self, box, fn, ss=4):
        x0, y0, x1, y1 = box
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(self.w, int(x1) + 1), min(self.h, int(y1) + 1)
        if x1 <= x0 or y1 <= y0:
            return
        w, h = x1 - x0, y1 - y0
        layer = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        fn(d, lambda px, py: ((px - x0) * ss, (py - y0) * ss), ss)
        layer = layer.resize((w, h), Image.LANCZOS)
        self.img.paste(layer, (x0, y0), layer)

    def line(self, p, q, color, width, alpha=255, cap=True):
        x0, x1 = sorted((p[0], q[0]))
        y0, y1 = sorted((p[1], q[1]))
        pad = width + 3

        def f(d, T, ss):
            d.line([T(*p), T(*q)], fill=color + (alpha,), width=max(1, int(width * ss)))
            if cap:
                r = width * ss / 2
                for pt in (p, q):
                    a, b = T(*pt)
                    d.ellipse([a - r, b - r, a + r, b + r], fill=color + (alpha,))
        self.aa((x0 - pad, y0 - pad, x1 + pad, y1 + pad), f)

    def circle(self, cx, cy, r, fill=None, outline=None, width=2.0, alpha=255):
        pad = r + width + 3

        def f(d, T, ss):
            a, b = T(cx, cy)
            rr = r * ss
            d.ellipse([a - rr, b - rr, a + rr, b + rr], fill=(fill + (alpha,)) if fill else None,
                      outline=(outline + (alpha,)) if outline else None, width=max(1, int(width * ss)))
        self.aa((cx - pad, cy - pad, cx + pad, cy + pad), f)

    def box(self, x0, y0, x1, y1, fill, outline, radius=8, width=1.5):
        def f(d, T, ss):
            a, b = T(x0, y0)
            c_, d_ = T(x1, y1)
            d.rounded_rectangle([a, b, c_, d_], radius=radius * ss, fill=fill + (255,), outline=outline + (255,), width=max(1, int(width * ss)))
        self.aa((x0 - 3, y0 - 3, x1 + 3, y1 + 3), f, ss=3)

    def scrim(self, y0, y1, strength=0.94):
        """Fade everything below y0 toward the background so footer text stays clean."""
        arr = np.asarray(self.img).astype(np.float32)
        t = np.clip((np.arange(self.h, dtype=np.float32) - y0) / max(1.0, (y1 - y0)), 0, 1) ** 1.2 * strength
        arr[:] = arr * (1 - t[:, None, None]) + np.array(BG, dtype=np.float32) * t[:, None, None]
        self.img = Image.fromarray(arr.round().astype(np.uint8))
        self.draw = ImageDraw.Draw(self.img)


# --- shared pieces ---------------------------------------------------------

def logo(c, x, y, size=36):
    k = size / 20.0

    def f(d, T, ss):
        a, b = T(x + 9 * k, y + 11 * k)
        r = 6.5 * k * ss
        d.ellipse([a - r, b - r, a + r, b + r], outline=T1 + (255,), width=max(1, int(1.6 * k * ss)))
        a, b = T(x + 16 * k, y + 4 * k)
        r = 2.4 * k * ss
        d.ellipse([a - r, b - r, a + r, b + r], fill=SIGNAL + (255,))
    c.aa((x - 2, y - 2, x + size + 2, y + size + 2), f)


def brand_bar(c, y, right_text, m, size=26):
    logo(c, m, y, int(size * 1.4))
    base = y + size * 1.05
    c.text(m + size * 1.4 + 14, base, "DODGE", font("mono", size, 600), T1, track=size * 0.22)
    c.text(c.w - m, base, right_text, font("mono", int(size * 0.78)), T3, anchor="r", track=size * 0.78 * 0.08, upper=True)


def eyebrow(c, x, y, text, size=22, color=T3):
    c.draw.rectangle([x, y - int(size * 0.38), x + int(size * 1.9), y - int(size * 0.38) + 1], fill=SIGNAL)
    return c.text(x + size * 1.9 + 14, y, text, font("mono", size, 500), color, track=size * 0.1, upper=True)


def honesty(c, x, y, w, size, color=T3):
    f = font("mono", size, 500)
    track = size * 0.04
    for ln in c.wrap(f"{sd.HONEST} {sd.ACCURACY}".upper(), f, w, track):
        c.text(x, y, ln, f, color, track=track)
        y += int(size * 1.5)
    return y


def footer(c, y, m, size=20):
    f = font("mono", size, 500)
    c.text(m, y, "dodge.gautamkhosla.com", f, T2, track=size * 0.04)
    c.text(c.w - m, y, sd.CREDIT_SHORT.upper(), f, T4, anchor="r", track=size * 0.04)


def disc(c, cx, cy, R):
    """Soft planet disc with a rim light, blended in numpy so it stays smooth."""
    x0, y0 = max(0, int(cx - R * 1.12)), max(0, int(cy - R * 1.12))
    x1, y1 = min(c.w, int(cx + R * 1.12)), min(c.h, int(cy + R * 1.12))
    if x1 <= x0 or y1 <= y0:
        return
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    r = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2) / R
    inside = np.clip((1.0 - r) * R / 1.3 + 0.5, 0, 1)
    body = np.zeros(r.shape + (3,), np.float32)
    t = np.clip(r, 0, 1) ** 2
    for i, (a, b) in enumerate(zip((22, 27, 38), (11, 14, 20))):
        body[..., i] = a + (b - a) * t
    rim = np.exp(-(((1 - r) / 0.045) ** 2)) * (r <= 1)
    halo = np.exp(-(((r - 1) / 0.04) ** 2)) * (r > 1) * 0.55
    glow = np.array((40, 56, 84), np.float32)
    body += rim[..., None] * glow * 0.55
    region = np.asarray(c.img.crop((x0, y0, x1, y1))).astype(np.float32)
    out = region * (1 - inside[..., None]) + body * inside[..., None]
    out += halo[..., None] * glow * 0.5
    c.img.paste(Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8)), (x0, y0))
    c.draw = ImageDraw.Draw(c.img)


def globe(c, cx, cy, R, lat0, lon0):
    """The site's land dots (land.json) in orthographic view, centred on (lat0, lon0)."""
    disc(c, cx, cy, R)
    pts = land()
    lat, lon = np.radians(pts[:, 0]), np.radians(pts[:, 1])
    la0, lo0 = math.radians(lat0), math.radians(lon0)
    dl = lon - lo0
    cosc = math.sin(la0) * np.sin(lat) + math.cos(la0) * np.cos(lat) * np.cos(dl)
    vis = cosc > 0.04
    x = np.cos(lat) * np.sin(dl)
    y = math.cos(la0) * np.sin(lat) - math.sin(la0) * np.cos(lat) * np.cos(dl)
    px, py, cz = (cx + R * x)[vis], (cy - R * y)[vis], cosc[vis]
    k = R / 400.0

    def f(d, T, ss):
        for a, b, z in zip(px, py, cz):
            col = mix(BG, (128, 142, 164), 0.18 + 0.82 * z ** 0.8)
            r = (0.9 + 1.1 * z) * k * ss * 1.15
            u, v = T(a, b)
            d.ellipse([u - r, v - r, u + r, v + r], fill=col + (255,))
    c.aa((cx - R - 4, cy - R - 4, cx + R + 4, cy + R + 4), f, ss=3)


def wireframe(c, cx, cy, R, lat0, lon0, step=30):
    """A light stand-in for globe(): thin graticule lines. Small files, so every pass page can have its own preview."""
    la0, lo0 = math.radians(lat0), math.radians(lon0)

    def proj(lat, lon):
        dl = lon - lo0
        z = math.sin(la0) * math.sin(lat) + math.cos(la0) * math.cos(lat) * math.cos(dl)
        x = math.cos(lat) * math.sin(dl)
        y = math.cos(la0) * math.sin(lat) - math.sin(la0) * math.cos(lat) * math.cos(dl)
        return cx + R * x, cy - R * y, z

    paths = [[(math.radians(la), math.radians(lo)) for lo in range(-180, 181, 3)] for la in range(-60, 61, step)]
    paths += [[(math.radians(la), math.radians(lo)) for la in range(-75, 76, 3)] for lo in range(-180, 180, step)]

    def f(d, T, ss):
        a, b = T(cx, cy)
        r = R * ss
        d.ellipse([a - r, b - r, a + r, b + r], outline=(150, 165, 190, 120), width=max(1, int(1.8 * ss)))
        for path in paths:
            seg = []
            for la, lo in path:
                x, y, z = proj(la, lo)
                if z > 0.0:
                    seg.append(T(x, y))
                    continue
                if len(seg) > 1:
                    d.line(seg, fill=(150, 165, 190, 44), width=max(1, int(1.3 * ss)))
                seg = []
            if len(seg) > 1:
                d.line(seg, fill=(150, 165, 190, 44), width=max(1, int(1.3 * ss)))
    c.aa((cx - R - 4, cy - R - 4, cx + R + 4, cy + R + 4), f, ss=3)


def _free_spot(cx, cy, dirs, w, h, bounds, margin, start, stop):
    """A box position near (cx, cy) that touches neither path. Tries the four gaps between the two paths."""
    angs = sorted(math.atan2(-dy, dx) % (2 * math.pi) for dx, dy in dirs + [(-dx, -dy) for dx, dy in dirs])
    bis = [angs[i] + ((angs[(i + 1) % 4] - angs[i]) % (2 * math.pi)) / 2 for i in range(4)]
    bis.sort(key=lambda b: -math.sin(b))  # prefer above the ring
    bx0, by0, bx1, by1 = bounds
    for b in bis:
        for d in range(int(start), int(stop), 10):
            mx, my = cx + d * math.cos(b), cy - d * math.sin(b)
            r = (mx - w / 2, my - h / 2, mx + w / 2, my + h / 2)
            if r[0] < bx0 or r[2] > bx1 or r[1] < by0 or r[3] > by1:
                continue
            ok = True
            for dx, dy in dirs:
                sides = [dx * (py - cy) - dy * (px - cx) for px, py in ((r[0], r[1]), (r[2], r[1]), (r[0], r[3]), (r[2], r[3]))]
                if not (all(s > margin for s in sides) or all(s < -margin for s in sides)):
                    ok = False
                    break
            if ok:
                return r
    return (cx - w / 2, cy - 110 - h, cx + w / 2, cy - 110)


def schematic(c, cx, cy, L, theta, seed, s=1.0, label=None, bounds=None):
    """Two paths crossing at (cx, cy). White: the Starlink satellite. Orange: the other object."""
    t = theta if 0 <= theta <= 180 else 72.0
    t = min(max(t, 16.0), 164.0)
    base = 14 + (seed * 7) % 38
    a1, a2 = math.radians(base), math.radians(base + t)
    dirs = [(math.cos(a1), -math.sin(a1)), (math.cos(a2), -math.sin(a2))]
    w = 3.0 * s
    for (dx, dy), col in zip(dirs, (STAR, SIGNAL)):
        n = 14
        for i in range(n):  # the path fades out toward both ends
            u0, u1 = -1 + 2 * i / n, -1 + 2 * (i + 1) / n
            alpha = int(255 * (0.16 + 0.84 * (1 - abs((u0 + u1) / 2)) ** 0.8))
            c.line((cx + dx * L * u0, cy + dy * L * u0), (cx + dx * L * u1, cy + dy * L * u1), col, w, alpha, cap=False)
        ax, ay = cx + dx * L, cy + dy * L  # arrowhead at the forward end
        for sgn in (-1, 1):
            ang = math.atan2(-dy, dx) + math.pi + sgn * math.radians(26)
            c.line((ax, ay), (ax + math.cos(ang) * 26 * s, ay - math.sin(ang) * 26 * s), col, w, 255)
        ox, oy = cx - dx * L * 0.42, cy - dy * L * 0.42  # the object itself, a little before the crossing
        c.circle(ox, oy, 22 * s, fill=col, alpha=36)
        c.circle(ox, oy, 9 * s, fill=col)
    c.circle(cx, cy, 44 * s, outline=SIGNAL, width=1.6 * s, alpha=90)
    c.circle(cx, cy, 24 * s, outline=SIGNAL, width=3.0 * s)
    if label:
        f = font("mono", int(21 * s), 500)
        wtxt = sum(c.measure(p, f) for p, _ in label) + 28 * s
        h = 38 * s
        bounds = bounds or (10, 10, c.w - 10, c.h - 10)
        r = _free_spot(cx, cy, dirs, wtxt, h, bounds, 16 * s, 70 * s, L * 1.5)
        nx, ny = min(max(cx, r[0]), r[2]), min(max(cy, r[1]), r[3])
        ln = math.hypot(nx - cx, ny - cy) or 1.0
        c.line((cx + (nx - cx) / ln * 30 * s, cy + (ny - cy) / ln * 30 * s), (nx, ny), (70, 74, 82), 1.6 * s)
        c.box(r[0], r[1], r[2], r[3], RAISED, BOX_LINE, radius=7 * s, width=1.5 * s)
        x = r[0] + 14 * s
        for txt, col in label:
            x += c.text(x, r[1] + h * 0.67, txt, f, col)


def names_block(c, x, y, p, w, size, sub_size):
    """Starlink (white dot), the other object (orange dot), then its type and owner. Returns the last baseline."""
    s = size / 50.0
    f1, _ = c.fit(p.starlink_name, "sans", 600, w - 40 * s, size, 22)
    c.circle(x + 9 * s, y - size * 0.3, 8.5 * s, fill=STAR)
    c.text(x + 34 * s, y, p.starlink_name, f1, T1)
    y2 = y + size * 1.28
    f2, _ = c.fit(p.other_name, "sans", 600, w - 40 * s, size, 22)
    c.circle(x + 9 * s, y2 - size * 0.3, 8.5 * s, fill=SIGNAL)
    c.text(x + 34 * s, y2, p.other_name, f2, T1)
    sub = f"{p.type} · {p.owner_name}"
    fs, ssz = c.fit(sub.upper(), "mono", 500, w - 34 * s, sub_size, 12, 0.06)
    c.text(x + 34 * s, y2 + sub_size * 1.9, sub, fs, T3, track=ssz * 0.06, upper=True)
    return y2 + sub_size * 1.9


def bignum(c, x, base, num, unit, size, unit_size, color=SIGNAL):
    w = c.text(x, base, num, font("mono", size, 500), color)
    uf = font("mono", unit_size, 500)
    words = unit.upper().split(" ")
    ux = x + w + unit_size * 0.9
    for i, word in enumerate(words):
        c.text(ux, base - (len(words) - 1 - i) * unit_size * 1.45, word, uf, T3, track=unit_size * 0.1)
    return w


def stat_block(c, xr, y, d, size=44):
    """Right aligned: next 24 hours, passes within 5 km and within 1 km."""
    c.text(xr, y, "Next 24 hours", font("mono", 20, 500), T4, anchor="r", track=2.0, upper=True)
    y += size + 14
    for n, lab in ((d.under_5km, "within 5 km"), (d.under_1km, "within 1 km")):
        c.text(xr, y, sd.fmt_int(n), font("mono", size, 500), T1, anchor="r")
        c.text(xr, y + 30, lab, font("mono", 19, 500), T3, anchor="r", track=1.9, upper=True)
        y += size + 62


def fact_cells(c, x, y, cells, size, gap):
    """Label over value, left to right."""
    lsz = int(size * 0.72)
    lf, vf = font("mono", lsz, 500), font("mono", size, 500)
    for label, value in cells:
        wl = c.text(x, y, label, lf, T4, track=lsz * 0.1, upper=True)
        wv = c.text(x, y + size * 1.4, value, vf, T1)
        x += max(wl, wv) + gap


def locate(p):
    return (p.lat, p.lon) if p is not None and p.has_place else (18.0, -30.0)


def facts_for(p):
    cells = [("Closing speed", f"{p.vrel_kms:.1f} km/s"), ("Closest approach", f"{sd.fmt_hhmm(p.tca)} UTC")]
    if p.has_place:
        cells.append(("Over", sd.fmt_latlon(p.lat, p.lon)))
    return cells


def label_for(p):
    return [("predicted miss ", T3), (sd.fmt_dist(p.miss_km), SIGNAL)]


# --- the day's cards ---------------------------------------------------------

def _eyebrow_text(d, p, rank):
    if d.scope == "none":
        return "No predicted passes within 5 km"
    if rank and rank > 1:
        return f"Predicted pass · No. {rank} of the day"
    return "Closest predicted pass of the day"


_NOTICE = "No predicted pass under 1 km in this screen"


def _notice_wanted(d, rank):
    return d.scope == "under-5km" and (not rank or rank == 1)


def card(d, kind, p=None, rank=1, lite=False):
    """The day's card, or with p given the card for that pass (rank: its place in the day's closest list).

    lite swaps the dotted globe for a thin graticule: the preview for each pass page, many a day, stays small.
    """
    c = Canvas(*SIZES[kind])
    p = p if p is not None else d.top
    if d.scope == "none":
        p = None
    if kind == "link":
        _link(c, d, p, rank, lite)
    else:
        _tall(c, d, p, kind)
    return c


def number_size(num, max_w, biggest, smallest=110):
    """Largest font size at which the big figure fits in max_w."""
    size = biggest
    while size > smallest and font("mono", size, 500).getlength(num) > max_w:
        size -= 4
    return size


def notice(c, x, y, w, size):
    """The 'nothing under 1 km' line, wrapped to the free column beside the globe."""
    f = font("mono", size, 500)
    for ln in c.wrap(_NOTICE.upper(), f, w, size * 0.06):
        c.text(x, y, ln, f, SIGNAL, track=size * 0.06)
        y += int(size * 1.5)
    return y


def _link(c, d, p, rank, lite=False):
    M = 60
    gx, gy, R = 930, 322, 318
    (wireframe if lite else globe)(c, gx, gy, R, *locate(p))
    if p is not None:
        schematic(c, gx, gy, 250, p.crossing_deg, p.starlink_id + p.other_id, s=0.95, label=label_for(p),
                  bounds=(640, 20, c.w - 14, c.h - 40))
    brand_bar(c, 40, f"Screen of {sd.fmt_date(d.day)}", M, size=22)
    if p is None:
        eyebrow(c, M, 168, _eyebrow_text(d, p, rank), 19)
        bignum(c, M, 352, "0", "predicted passes", 200, 26)
        c.text(M, 414, "within 5 km of a Starlink satellite", font("sans", 30, 500), T1)
        c.text(M, 458, f"{sd.fmt_int(d.starlinks)} Starlinks screened", font("mono", 20, 500), T3)
    else:
        eyebrow(c, M, 160, _eyebrow_text(d, p, rank), 19)
        num, unit = sd.big_number(p.miss_km)
        bignum(c, M, 340, num, unit, number_size(num, 330, 188), 24)
        names_block(c, M, 412, p, 560, 40, 17)
        if _notice_wanted(d, rank):
            fn = font("mono", 16, 500)
            c.text(M, 504, _NOTICE.upper(), fn, SIGNAL, track=1.0)
    honesty(c, M, 550, 600, 15, T3)
    footer(c, 608, M, 17)


def _tall(c, d, p, kind):
    W = c.w
    M = 72
    L = TALL[kind]
    brand_bar(c, L["brand"], f"Screen of {sd.fmt_date(d.day)}", M, size=26)
    gcx, gcy, R = W * 0.66, L["gcy"], L["R"]
    if p is None:
        gcy += 70  # nothing to point at: the globe sits lower, clear of the text
    globe(c, gcx, gcy, R, *locate(p))
    eyebrow(c, M, L["eyebrow"], _eyebrow_text(d, p, 1), 22)
    if p is None:
        bignum(c, M, L["num"], "0", "predicted passes", 300, 32)
        c.text(M, L["names"] + 10, "within 5 km of a Starlink satellite", font("sans", 44, 500), T1)
        c.text(M, L["names"] + 76, f"{sd.fmt_int(d.starlinks)} Starlinks screened", font("mono", 24, 500), T3)
        cells = [("Starlinks screened", sd.fmt_int(d.starlinks)), ("Other objects screened", sd.fmt_int(d.others))]
    else:
        num, unit = sd.big_number(p.miss_km)
        bignum(c, M, L["num"], num, unit, number_size(num, 470, 300), 32)
        stat_block(c, W - M, L["eyebrow"] + 40, d)
        names_block(c, M, L["names"], p, W - 2 * M, 52, 22)
        if _notice_wanted(d, 1):
            notice(c, M, L["names"] + 150, 340, 20)
        schematic(c, gcx, gcy, R * 0.60, p.crossing_deg, p.starlink_id + p.other_id, s=1.15, label=label_for(p),
                  bounds=(M, L["names"] + 150, W - M, L["facts"] - 80))
        cells = facts_for(p)
    c.scrim(L["facts"] - 110, L["footer"] + 30, 0.97)
    fact_cells(c, M, L["facts"], cells, 26, 46)
    honesty(c, M, L["honesty"], W - 2 * M, 21, T3)
    footer(c, L["footer"], M, 20)


# --- weekly recap ------------------------------------------------------------

WD = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def week_card(w, kind):
    """The weekly recap: passes within 1 km by day, the totals and the week's closest passes."""
    W, H = SIZES[kind]
    c = Canvas(W, H)
    link = kind == "link"
    M = 60 if link else 72
    t, n = w.totals, w.totals["days"]
    brand_bar(c, 40 if link else 72, "Weekly recap", M, size=22 if link else 26)
    eyebrow(c, M, 160 if link else 190, f"The week of {sd.fmt_range(w.start, w.end)}", 19 if link else 22)
    if link:
        base, sub1, sub2 = 300, 354, 390
        bignum(c, M, base, sd.fmt_int(t["under_1km"]), "predicted passes", 120, 20)
        c.text(M, sub1, "within 1 km of a Starlink satellite", font("sans", 28, 500), T1)
        c.text(M, sub2, f"{sd.fmt_int(t['under_5km'])} within 5 km  ·  sum of {n} daily screen{'s' if n != 1 else ''}", font("mono", 17, 500), T3)
    else:
        base, sub1, sub2 = 410, 478, 524
        bignum(c, M, base, sd.fmt_int(t["under_1km"]), "predicted passes", 172, 28)
        c.text(M, sub1, "within 1 km of a Starlink satellite", font("sans", 38, 500), T1)
        c.text(M, sub2, f"{sd.fmt_int(t['under_5km'])} within 5 km  ·  sum of {n} daily screen{'s' if n != 1 else ''}", font("mono", 24, 500), T3)
    # one bar per day: predicted passes within 1 km
    by = {x.day: x for x in w.days}
    mon = date.fromisoformat(w.start)
    days = [(mon + timedelta(days=i)).isoformat() for i in range(7)]
    mx = max([x.under_1km for x in w.days] + [1])
    if link:
        x0, x1, ybase, ymax = 660, W - M, 410, 190
    else:
        x0, x1, ybase, ymax = M, W - M, 790, 612
    bw = (x1 - x0) / 7
    lab, val = font("mono", 15 if link else 20, 500), font("mono", 14 if link else 19, 500)
    for i, ds in enumerate(days):
        x = x0 + i * bw
        bx0, bx1 = x + bw * 0.2, x + bw * 0.8
        c.text((bx0 + bx1) / 2, ybase + (26 if link else 34), WD[i], lab, T3, anchor="m", track=1.2, upper=True)
        dd = by.get(ds)
        if dd is None:
            c.draw.rectangle([bx0, ybase - 3, bx1, ybase], fill=LINE2)
            continue
        hh = max(4, (ybase - ymax) * dd.under_1km / mx)
        c.draw.rectangle([bx0, ybase - hh, bx1, ybase], fill=SIGNAL if dd is w.busiest else mix(BG, SIGNAL, 0.6))
        c.text((bx0 + bx1) / 2, ybase - hh - 12, sd.fmt_int(dd.under_1km), val, T1, anchor="m")
    c.text(x0, ybase + (54 if link else 76), "Passes within 1 km, by day (UTC)", font("mono", 13 if link else 18, 500), T4, track=1.0, upper=True)
    if link and w.closest:
        p, day = w.closest[0]
        c.text(M, 446, "Closest of the week", font("mono", 15, 500), T3, track=1.6, upper=True)
        wv = c.text(M, 492, sd.fmt_dist(p.miss_km), font("mono", 40, 500), SIGNAL)
        f, _ = c.fit(f"{p.starlink_name} and {p.other_name}", "sans", 500, 600 - wv - 30, 24, 14)
        c.text(M + wv + 26, 492, f"{p.starlink_name} and {p.other_name}", f, T1)
    if not link and w.closest:
        y = 930
        c.text(M, y, "Closest predicted passes of the week", font("mono", 20, 500), T3, track=2.0, upper=True)
        for p, day in w.closest:
            y += 48
            c.text(M, y, sd.fmt_dist(p.miss_km), font("mono", 30, 500), SIGNAL)
            nm = f"{p.starlink_name} and {p.other_name}"
            f, _ = c.fit(nm, "sans", 500, W - 2 * M - 190 - 210, 26, 16)
            c.text(M + 170, y, nm, f, T1)
            c.text(W - M, y, sd.fmt_date(p.tca.date()), font("mono", 17, 500), T4, anchor="r", track=1.0, upper=True)
    if w.missing:
        miss = len(w.missing)
        msg = (f"{n} of 7 days included. Not included: {', '.join(sd.fmt_date(d) for d in w.missing)} (no sealed screen)."
               if miss <= 2 else f"{n} of 7 days included. {miss} days not included (no sealed screen).")
        c.text(M, 526 if link else 1208, msg, font("mono", 13 if link else 17, 500), T4)
    if link:
        honesty(c, M, 558, W - 2 * M, 15, T3)
        footer(c, 612, M, 17)
    else:
        honesty(c, M, 1252, W - 2 * M, 21, T3)
        footer(c, 1326, M, 20)
    return c


def honesty_present(canvas):
    """Every card must say it is screening grade and how good public orbits are."""
    return all(canvas.says(m) for m in sd.MUST_APPEAR)


# --- output ------------------------------------------------------------------

def save_jpeg(canvas, path, quality=88):
    canvas.img.save(path, "JPEG", quality=quality, subsampling=0, optimize=True, progressive=True)
    return os.path.getsize(path)


def save_png8(canvas, path, colors=48):
    """Flat artwork with few colours: a palette PNG is a third of the size of a JPEG and has no ringing."""
    q = canvas.img.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q.save(path, "PNG", optimize=True)
    return os.path.getsize(path)
