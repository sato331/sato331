"""Draws assets/dark.svg and assets/light.svg from data/history.json."""
import collections, datetime as dt, json, math, os, random

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 846, 660
THEMES = {
    "dark": dict(bg="#0d1117", ink="#f0f6fc", dim="#9198a1", bar="#30363d", up="#3fb950", down="#9198a1", other="#6e7681",
                 hues=["#338ced", "#00a888", "#e76624", "#9887ef", "#e24d8b", "#d28e05"]),
    "light": dict(bg="#ffffff", ink="#1f2328", dim="#59636e", bar="#d1d9e0", up="#1a7f37", down="#59636e", other="#8c959f",
                  hues=["#257de0", "#00b894", "#f47230", "#6a4ce2", "#ee7fac", "#f2a600"]),
}
# A model keeps its colour even when its rank changes.
SLOTS = ["claude-opus-5-6", "deepseek-flash", "gpt-6.3-astra", "claude-opus-5-5", "claude-sonnet-5-6"]
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,monospace"


def short(n):
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            return f"{n / size:.2f}{unit}" if size == 1e9 else f"{n / size:.1f}{unit}"
    return str(round(n))


def ink_on(fill):
    """Dark or white text, whichever contrasts more with the fill."""
    r, g, b = (((v / 255 + .055) / 1.055) ** 2.4 for v in bytes.fromhex(fill[1:]))
    lum = .2126 * r + .7152 * g + .0722 * b
    return "#ffffff" if 1.05 / (lum + .05) > (lum + .05) / .055 else "#0d1117"


def clip(poly, a, b, c):
    """Keeps the part of poly where a*x + b*y <= c."""
    out = []
    for p, q in zip(poly, poly[1:] + poly[:1]):
        dp, dq = a * p[0] + b * p[1] - c, a * q[0] + b * q[1] - c
        if dp <= 0:
            out.append(p)
        if dp * dq < 0:
            t = dp / (dp - dq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def area_centre(poly):
    a = cx = cy = 0
    for p, q in zip(poly, poly[1:] + poly[:1]):
        k = p[0] * q[1] - q[0] * p[1]
        a, cx, cy = a + k, cx + (p[0] + q[0]) * k, cy + (p[1] + q[1]) * k
    return (abs(a) / 2, (cx / (3 * a), cy / (3 * a))) if abs(a) > 1e-9 else (0, None)


def treemap(shares, w, h):
    """Weighted Voronoi cells whose areas match the shares. Returns (cells, worst error)."""
    best = None
    box = [(0, 0), (w, 0), (w, h), (0, h)]
    for seed in range(12):
        rnd = random.Random(seed)
        pts = [(rnd.uniform(.1, .9) * w, rnd.uniform(.1, .9) * h) for _ in shares]
        wt = [s * w * h / math.pi for s in shares]
        for step in range(400):
            cells = []
            for i, (x, y) in enumerate(pts):
                poly = box
                for j, (u, v) in enumerate(pts):
                    if i != j and poly:
                        poly = clip(poly, 2 * (u - x), 2 * (v - y), u * u + v * v - wt[j] - x * x - y * y + wt[i])
                cells.append(poly)
            info = [area_centre(c) if len(c) > 2 else (0, None) for c in cells]
            err = max(abs(a / (w * h) - s) for (a, _), s in zip(info, shares))
            if all(c for _, c in info) and (best is None or err < best[1]):
                best = (cells, err)
            if err < .001 and step > 60:
                break
            for i, (a, c) in enumerate(info):
                if c and step < 200:
                    pts[i] = c
                wt[i] += (shares[i] * w * h - a) * .25 / math.pi
        if best and best[1] < .001:
            break
    return best


def smooth(p):
    """Monotone curve: never swings above or below the real values."""
    s = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(p, p[1:])]
    m = [s[0]] + [0 if a * b <= 0 else 2 * a * b / (a + b) for a, b in zip(s, s[1:])] + [s[-1]]
    d = f"M{p[0][0]:.1f},{p[0][1]:.1f}"
    for i, (a, b) in enumerate(zip(p, p[1:])):
        k = (b[0] - a[0]) / 3
        d += f"C{a[0] + k:.1f},{a[1] + m[i] * k:.1f} {b[0] - k:.1f},{b[1] - m[i + 1] * k:.1f} {b[0]:.1f},{b[1]:.1f}"
    return d


def summarise(hist):
    models, daily, cost = collections.Counter(), collections.Counter(), 0
    for day, cells in hist["usage"].items():
        for key, (tokens, usd) in cells.items():
            models[key.split("/", 1)[1]] += tokens
            daily[day] += tokens
            cost += usd
    return models, daily, cost


def draw(hist, theme, layout):
    t = THEMES[theme]
    models, daily, cost = summarise(hist)
    commits = collections.Counter(hist["commits"])
    today = dt.date.fromisoformat(hist["updated"])
    days = [(today - dt.timedelta(i)).isoformat() for i in range(6, -1, -1)]
    o = []

    def text(x, y, s, size=13, fill="ink", weight=400, anchor="start", font=SANS, extra=""):
        o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{t.get(fill, fill)}" font-weight="{weight}" '
                 f'text-anchor="{anchor}" font-family="{font}" {extra}>{s}</text>')

    def tile(col, y, label, value, note="", mark=None):
        x = col * 218
        text(x, y, label, 13, "dim", 500, extra='letter-spacing="1.2"')
        text(x, y + 42, value, 36, "ink", 700)
        if note:
            if mark:
                o.append(f'<path d="{"M0,9 5,0 10,9Z" if mark == "up" else "M0,0 10,0 5,9Z"}" '
                         f'transform="translate({x},{y + 56})" fill="{t[mark]}"/>')
            text(x + (15 if mark else 0), y + 66, note, 13, "dim")

    total = sum(models.values())
    tile(0, 14, "TOKENS", short(total))
    tile(1, 14, "API COST", f"${cost:,.0f}")
    tile(2, 14, "MODELS", len(models))
    tile(3, 14, "ACTIVE DAYS", sum(1 for d in set(daily) | set(commits) if daily[d] or commits[d]))

    text(0, 98, "AREA = SHARE OF TOKENS", 10, "dim", font=MONO, extra='letter-spacing="2.5"')
    items, cells = layout
    vw, vh, top = 560, 220, 110
    for (name, n), cell in zip(items, cells):
        fill = t["other"] if name == "other" else t["hues"][SLOTS.index(name)] if name in SLOTS else t["hues"][5]
        o.append(f'<polygon points="{" ".join(f"{x:.1f},{y + top:.1f}" for x, y in cell)}" fill="{fill}" '
                 f'stroke="{t["bg"]}" stroke-width="3" stroke-linejoin="round"/>')
        a, (cx, cy) = area_centre(cell)
        xs = [x for x, _ in cell]
        # Label only where it fits; the legend names every model anyway.
        if max(xs) - min(xs) > len(name) * 8.5 + 24 and a > 9000:
            text(cx, cy + top - 3, name, 13, ink_on(fill), 700, "middle", MONO)
            text(cx, cy + top + 15, f"{n / total:.1%}", 13, ink_on(fill), 400, "middle", MONO)
        elif a > 3500:
            text(cx, cy + top + 5, f"{n / total:.1%}", 12, ink_on(fill), 700, "middle", MONO)
    for i, (name, n) in enumerate(items):
        y = top + 12 + i * 30
        fill = t["other"] if name == "other" else t["hues"][SLOTS.index(name)] if name in SLOTS else t["hues"][5]
        o.append(f'<rect x="588" y="{y - 11}" width="14" height="14" rx="3" fill="{fill}"/>')
        text(612, y + 1, name, 14)
        text(W, y + 1, short(n), 13, "dim", anchor="end", font=MONO)

    y = 382
    label = f"{today.day} {today:%b}".upper()
    for col, series, fmt, word in ((0, daily, short, "TOKENS"), (2, commits, str, "COMMITS")):
        week, now = sum(series[d] for d in days), series[days[-1]]
        avg = week / 7
        tile(col, y, f"7D {word}", fmt(week), f"avg {short(avg) if avg >= 1000 else f'{avg:.1f}'} / day")
        diff = now / avg - 1 if avg else 0
        tile(col + 1, y, f"{label} {word}", fmt(now), f"{abs(diff):.0%} vs 7d avg", "up" if diff >= 0 else "down")

    # Tokens and commits have different scales, so each gets its own band over shared days.
    step = W / 7
    xs = [step * (i + .5) for i in range(7)]
    hi = max(daily[d] for d in days) or 1
    pts = [(x, 556 - 62 * daily[d] / hi) for x, d in zip(xs, days)]
    ch = max(commits[d] for d in days) or 1
    base = 630
    for x, d in zip(xs, days):
        bh = 40 * commits[d] / ch
        if bh:
            o.append(f'<rect x="{x - step / 2 + 5:.1f}" y="{base - bh:.1f}" width="{step - 10:.1f}" height="{bh:.1f}" rx="3" fill="{t["bar"]}"/>')
        text(x, base - 6 if bh > 18 else base - bh - 5, commits[d], 11, "ink" if bh > 18 else "dim", 600, "middle")
        date = dt.date.fromisoformat(d)
        text(x, base + 17, f"{date.day} {date:%b}".upper(), 10, "dim", anchor="middle")
    o.append(f'<path d="{smooth(pts)}" fill="none" stroke="{t["ink"]}" stroke-width="2" stroke-linecap="round"/>')
    peak = max(range(7), key=lambda i: daily[days[i]])
    for i, (x, py) in enumerate(pts):
        o.append(f'<circle cx="{x:.1f}" cy="{py:.1f}" r="4" fill="{t["ink"] if i == peak else t["bg"]}" stroke="{t["ink"]}" stroke-width="2"/>')
    text(xs[peak], pts[peak][1] - 11, short(hi), 12, "ink", 700, "middle")
    text(0, 478, "LINE = TOKENS   BARS = COMMITS", 10, "dim", font=MONO, extra='letter-spacing="2.5" xml:space="preserve"')

    desc = f"{short(total)} tokens across {len(models)} models: " + ", ".join(f"{n} {short(v)}" for n, v in items)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
            f'aria-label="{desc}"><title>{desc}</title>{"".join(o)}</svg>')


def main():
    hist = json.load(open(os.path.join(HERE, "data", "history.json"), encoding="utf8"))
    models, _, _ = summarise(hist)
    total = sum(models.values())
    items, rest = [], 0
    for name, n in models.most_common():
        if n / total >= .01 and len(items) < 6 and (name in SLOTS or not any(i[0] not in SLOTS for i in items)):
            items.append((name, n))
        else:
            rest += n
    if rest:
        items.append(("other", rest))
    cells, err = treemap([n / total for _, n in items], 560, 220)
    print(f"treemap worst area error: {err:.2%}")
    for theme in THEMES:
        with open(os.path.join(HERE, "assets", theme + ".svg"), "w", encoding="utf8", newline="\n") as f:
            f.write(draw(hist, theme, (items, cells)))


if __name__ == "__main__":
    main()
