"""Each agent's icon — its reactor design in its colour — for Discord avatars, agent pages and their app icons.
SVG needs nothing; PNG uses Pillow when it's installed (Discord needs a PNG)."""
from __future__ import annotations

import io
import math

BASE = "#8FE3FF"          # Edwin's own arc-reactor blue


def _poly(n: int, r: float, cx=50.0, cy=50.0, rot=-90.0) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(rot + i * 360 / n)), cy + r * math.sin(math.radians(rot + i * 360 / n)))
            for i in range(n)]


def _star(r1: float, r2: float, n=5) -> list[tuple[float, float]]:
    pts = []
    for i in range(n * 2):
        r = r1 if i % 2 == 0 else r2
        a = math.radians(-90 + i * 180 / n)
        pts.append((50 + r * math.cos(a), 50 + r * math.sin(a)))
    return pts


def shapes(design: str) -> list[tuple]:
    """Drawing ops on a 100×100 canvas: ('circle', r, width|None for fill), ('poly', pts, width), ('arc', r, a0, a1, w),
    ('ellipse', rx, ry, rot, w), ('line', x0, y0, x1, y1, w)."""
    d = design or "rings"
    if d == "hex":
        return [("poly", _poly(6, 40, rot=-90), 5), ("poly", _poly(6, 26, rot=-60), 3), ("circle", 11, None)]
    if d == "gauge":
        return [("arc", 38, 135, 405, 6), ("arc", 27, 135, 330, 4), ("line", 50, 50, 72, 30, 4), ("circle", 7, None)]
    if d == "atom":
        return [("ellipse", 40, 14, 0, 3), ("ellipse", 40, 14, 60, 3), ("ellipse", 40, 14, 120, 3), ("circle", 9, None)]
    if d == "orb":
        return [("circle", 36, None, 0.35), ("circle", 26, None, 0.6), ("circle", 15, None)]
    if d == "pulse":
        return [("circle", 40, 2), ("circle", 30, 3), ("circle", 20, 4), ("circle", 9, None)]
    if d == "star":
        return [("circle", 42, 2), ("poly", _star(34, 14), 0), ("circle", 6, None, 0.0)]
    if d == "radar":
        return [("circle", 40, 3), ("circle", 26, 2), ("line", 10, 50, 90, 50, 1.5), ("line", 50, 10, 50, 90, 1.5),
                ("line", 50, 50, 78, 22, 5), ("circle", 5, None)]
    if d == "minimal":
        return [("circle", 36, 6), ("circle", 10, None)]
    # rings: the arc reactor
    return [("circle", 42, 2), ("arc", 34, -60, 60, 6), ("arc", 34, 120, 240, 6), ("circle", 22, 4), ("circle", 11, None)]


def svg(design: str, color: str = "", core: str = "") -> str:
    c = color or BASE
    k = core or "#FFFFFF"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" rx="22" '
           f'fill="#04101c"/><g fill="none" stroke="{c}" stroke-linecap="round" stroke-linejoin="round">']
    for op in shapes(design):
        kind = op[0]
        if kind == "circle":
            r, w = op[1], op[2]
            op_ = op[3] if len(op) > 3 else 1
            if w is None:
                fill = k if op_ == 1 else c
                out.append(f'<circle cx="50" cy="50" r="{r}" fill="{fill}" fill-opacity="{op_ or 1}" stroke="none"/>')
            else:
                out.append(f'<circle cx="50" cy="50" r="{r}" stroke-width="{w}"/>')
        elif kind == "poly":
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in op[1])
            out.append(f'<polygon points="{pts}" stroke-width="{op[2]}"' + (f' fill="{c}"' if op[2] == 0 else "") + "/>")
        elif kind == "arc":
            r, a0, a1, w = op[1:]
            x0, y0 = 50 + r * math.cos(math.radians(a0)), 50 + r * math.sin(math.radians(a0))
            x1, y1 = 50 + r * math.cos(math.radians(a1)), 50 + r * math.sin(math.radians(a1))
            big = 1 if (a1 - a0) % 360 > 180 else 0
            out.append(f'<path d="M{x0:.1f} {y0:.1f} A{r} {r} 0 {big} 1 {x1:.1f} {y1:.1f}" stroke-width="{w}"/>')
        elif kind == "ellipse":
            rx, ry, rot, w = op[1:]
            out.append(f'<ellipse cx="50" cy="50" rx="{rx}" ry="{ry}" transform="rotate({rot} 50 50)" stroke-width="{w}"/>')
        elif kind == "line":
            out.append(f'<line x1="{op[1]}" y1="{op[2]}" x2="{op[3]}" y2="{op[4]}" stroke-width="{op[5]}"/>')
    out.append("</g></svg>")
    return "".join(out)


def png(design: str, color: str = "", core: str = "", size: int = 256) -> bytes | None:
    """PNG bytes, or None without Pillow."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    S = 4                                  # draw big, shrink: smooth edges
    W = size * S
    sc = W / 100
    col = _rgb(color or BASE)
    kc = _rgb(core or "#FFFFFF")
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle((0, 0, W - 1, W - 1), radius=int(22 * sc), fill=(4, 16, 28, 255))
    for op in shapes(design):
        kind = op[0]
        if kind == "circle":
            r, w = op[1] * sc, op[2]
            box = (W / 2 - r, W / 2 - r, W / 2 + r, W / 2 + r)
            if w is None:
                a = op[3] if len(op) > 3 else 1
                fill = kc + (255,) if a == 1 else col + (int(255 * (a or 1)),)
                layer = Image.new("RGBA", (W, W), (0, 0, 0, 0))
                ImageDraw.Draw(layer).ellipse(box, fill=fill)
                img.alpha_composite(layer)
                dr = ImageDraw.Draw(img)
            else:
                dr.ellipse(box, outline=col, width=max(1, int(w * sc)))
        elif kind == "poly":
            pts = [(x * sc, y * sc) for x, y in op[1]]
            if op[2] == 0:
                dr.polygon(pts, fill=col)
            else:
                dr.line(pts + [pts[0]], fill=col, width=max(1, int(op[2] * sc)), joint="curve")
        elif kind == "arc":
            r, a0, a1, w = op[1:]
            r *= sc
            dr.arc((W / 2 - r, W / 2 - r, W / 2 + r, W / 2 + r), a0, a1, fill=col, width=max(1, int(w * sc)))
        elif kind == "ellipse":
            rx, ry, rot, w = op[1:]
            pts = []
            for i in range(73):
                t = math.radians(i * 5)
                x, y = rx * math.cos(t), ry * math.sin(t)
                c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
                pts.append(((50 + x * c - y * s_) * sc, (50 + x * s_ + y * c) * sc))
            dr.line(pts, fill=col, width=max(1, int(w * sc)), joint="curve")
        elif kind == "line":
            dr.line([(op[1] * sc, op[2] * sc), (op[3] * sc, op[4] * sc)], fill=col, width=max(1, int(op[5] * sc)))
    img = img.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
