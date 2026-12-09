"""Draw the writeup's two figures as SVG from stored result files.

    python3 competition/writeup/figures.py

forest.svg  paired kill-rate differences with 95% intervals on three contract sets
funnel.svg  how far episodes get on the 75 third-party Stage F files, per arm

Nothing is recomputed. Every plotted value is read from JSON that numbers.py, the stage
scorers and the audit scripts already wrote, and every label prints that value as stored.
Standard library only. The SVGs sit next to WRITEUP.md; space/build.py copies them next
to index.html.
"""
import json
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
SD = HERE.parent / "selfdistill"
OUT = HERE


def load(path):
    return json.loads(path.read_text())


nums = load(HERE / "numbers.json")
split111 = load(SD / "stageC" / "defaultsplit_prompt" / "summary.json")
frontier = load(SD / "frontier" / "frontier_result.json")
funnel = load(SD / "audit" / "funnel.json")

# numbers.json carries copies of these three files; stop if a copy has drifted from its source.
assert nums["defaultsplit_prompt"]["paired"] == split111["paired"], "111-contract summary drifted"
assert nums["frontier"] == frontier, "frontier result drifted"
assert nums["audits"]["funnel"] == funnel, "funnel audit drifted"

# Palette and type from space/style.css.
IVORY, INK, INK2, INK3 = "#faf9f5", "#141413", "#4d4c48", "#87867f"
LINE, LINE_SOFT, ACCENT, BASE = "#e8e6dc", "#f0eee6", "#c96442", "#b0aea5"
SANS = "'IBM Plex Sans', system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
HALO = f'stroke="{IVORY}" stroke-width="5" stroke-linejoin="round" paint-order="stroke"'


def signed(v):
    """A stored difference with its sign. Stored values have at most two decimals, so .2f is exact."""
    assert round(v, 2) == v, v
    return f"{v:+.2f}".replace("-", "\u2212")


def text(x, y, s, size, fill, anchor="start", weight=400, italic=False, halo=True):
    style = ' font-style="italic"' if italic else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}"{style} {HALO if halo else ""}>{escape(s)}</text>')


def svg(uid, width, height, title, desc, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="{uid}-t {uid}-d" font-family="{SANS}" '
            f'style="font-variant-numeric: tabular-nums">\n'
            f'<title id="{uid}-t">{escape(title)}</title>\n<desc id="{uid}-d">{escape(desc)}</desc>\n'
            f'<rect width="{width}" height="{height}" fill="{IVORY}"/>\n' + "\n".join(body) + "\n</svg>\n")


# ---------------------------------------------------------------- forest plot
DS = "deepseek-v4-pro-0813"
g2a = nums["stageE"]["gate2a"]["comparisons"]
real75 = nums["stageF"]["result"]["real_third_party_all"]["comparisons"]
p111 = split111["paired"]


def ds_minus_adapter(set_name, subset):
    c = frontier["sets"][set_name]["subsets"][subset]["models"][DS]["vs_arm_3seed_mean"]["e2_ep1"]
    return c["pp"], c["ci95"]


# (row label, difference in points, 95% CI, colour). The first-named model minus the second.
SETS = [
    ("Gate 2A: 194 fresh contracts", "held-out families, drawn after freezing; pre-registered", [
        ("adapter vs base", g2a["e2_ep1_minus_base"]["pp"], g2a["e2_ep1_minus_base"]["ci95"], ACCENT),
        ("adapter vs base + prompt", g2a["e2_ep1_minus_prompted"]["pp"], g2a["e2_ep1_minus_prompted"]["ci95"], ACCENT),
        ("DeepSeek V4 Pro vs adapter", *ds_minus_adapter("gate2a", "all"), INK2),
    ]),
    ("Default split: 111 contracts", "the unseen_families split; it picked step 1's checkpoint", [
        ("adapter vs base", p111["tuned-base"]["diff_pp"], p111["tuned-base"]["ci95"], ACCENT),
        ("adapter vs base + prompt", p111["tuned-pbase"]["diff_pp"], p111["tuned-pbase"]["ci95"], ACCENT),
        ("DeepSeek V4 Pro vs adapter", None, None, INK2),
    ]),
    ("Stage F: 75 real third-party files", "OpenZeppelin, Solady, solmate; pre-registered", [
        ("adapter vs base", real75["e2_ep1_minus_base"]["pp"], real75["e2_ep1_minus_base"]["ci95"], ACCENT),
        ("adapter vs base + prompt", real75["e2_ep1_minus_prompted"]["pp"], real75["e2_ep1_minus_prompted"]["ci95"], ACCENT),
        ("DeepSeek V4 Pro vs adapter", *ds_minus_adapter("stageF", "real_third_party"), INK2),
    ]),
]


def forest():
    W, PAD, LO, HI = 460, 16, -10, 30
    x = lambda v: PAD + (v - LO) / (HI - LO) * (W - 2 * PAD)
    for _, _, rows in SETS:
        for _, pp, ci, _ in rows:
            if pp is not None:
                assert LO < ci[0] <= pp <= ci[1] < HI, (pp, ci)
    ticks = range(LO, HI + 1, 10)
    grid, marks, labels = [], [], []
    y = 8
    for name, note, rows in SETS:
        labels.append(text(PAD, y + 17, name, 15, INK, weight=600))
        labels.append(text(PAD, y + 35, note, 12.5, INK3))
        y += 46
        for label, pp, ci, colour in rows:
            labels.append(text(PAD, y + 14, label, 14, INK2))
            if pp is None:
                labels.append(text(W - PAD, y + 14, "not run on this set", 13.5, INK3, "end", italic=True))
            else:
                labels.append(text(W - PAD, y + 14, f"{signed(pp)}  [{signed(ci[0])}, {signed(ci[1])}]", 14, INK, "end"))
                by = y + 27
                # Grid only in the band of the interval, so no line runs through a label.
                for t in ticks:
                    colour_t, width = (INK3, 1.2) if t == 0 else (LINE, 1)
                    grid.append(f'<line x1="{x(t):.1f}" y1="{by - 9}" x2="{x(t):.1f}" y2="{by + 9}" '
                                f'stroke="{colour_t}" stroke-width="{width}"/>')
                marks.append(f'<line x1="{x(ci[0]):.1f}" y1="{by}" x2="{x(ci[1]):.1f}" y2="{by}" stroke="{colour}" '
                             f'stroke-width="2.5" stroke-linecap="round"/>')
                marks.append(f'<circle cx="{x(pp):.1f}" cy="{by}" r="5.5" fill="{colour}"/>')
            y += 40
        y += 8
    axis = y + 4
    for t in ticks:
        grid.append(f'<line x1="{x(t):.1f}" y1="{axis - 10}" x2="{x(t):.1f}" y2="{axis - 4}" stroke="{INK3}" stroke-width="1"/>')
        anchor = "start" if t == LO else "end" if t == HI else "middle"
        labels.append(text(x(t), axis + 10, "0" if t == 0 else signed(t)[:-3], 12.5, INK3, anchor))
    labels.append(text(W / 2, axis + 31, "difference in kill rate, points: first named minus second", 12.5, INK2, "middle"))
    foot = ["Dot: paired difference over contracts. Line: 95% bootstrap",
            "interval. Not pre-registered: the 111-contract rows and the",
            "DeepSeek rows (one decoding seed against the adapter's",
            "three-seed mean, reasoning off)."]
    for i, line in enumerate(foot):
        labels.append(text(PAD, axis + 56 + 17 * i, line, 12, INK3))
    H = int(axis + 56 + 17 * (len(foot) - 1) + 14)
    desc = "; ".join(
        f"{name}, {label}: " + ("not run" if pp is None else f"{signed(pp)} points, 95% CI {signed(ci[0])} to {signed(ci[1])}")
        for name, _, rows in SETS for label, pp, ci, _ in rows)
    return svg("forest", W, H, "Paired differences in kill rate with 95% intervals", desc, grid + marks + labels)


# ---------------------------------------------------------------- real-file funnel
F75 = funnel["stageF_third_party75"]
ARMS = [("base", "base", BASE), ("prompted", "base + prompt", INK2), ("e2_ep1", "adapter", ACCENT)]
STEPS = [
    ("compiled_pct", "Ends with a file that compiles"),
    ("passes_original_pct", "Passes on the original contract"),
    ("kills_ge1_pct", "Kills at least one mutant"),
    ("kill_pct", "Kill rate: share of mutants caught"),
]


def funnel_svg():
    W, PAD, X0, X1 = 460, 16, 128, 404
    x = lambda v: X0 + v / 100 * (X1 - X0)
    episodes = {F75[arm]["episodes"] for arm, _, _ in ARMS}
    assert len(episodes) == 1
    body, y = [], 8
    for key, title in STEPS:
        body.append(text(PAD, y + 16, title, 14, INK, weight=600, halo=False))
        y0 = y + 26
        for t in (25, 50, 75, 100):
            body.append(f'<line x1="{x(t):.1f}" y1="{y0 - 2}" x2="{x(t):.1f}" y2="{y0 + 3 * 21 - 6}" stroke="{LINE}" stroke-width="1"/>')
        for i, (arm, label, colour) in enumerate(ARMS):
            v = F75[arm][key]
            ry = y0 + i * 21
            body.append(text(PAD, ry + 11, label, 13, INK2, halo=False))
            body.append(f'<rect x="{X0}" y="{ry}" width="{X1 - X0}" height="13" fill="{LINE_SOFT}"/>')
            body.append(f'<rect x="{X0}" y="{ry}" width="{x(v) - X0:.1f}" height="13" fill="{colour}"/>')
            body.append(text(x(v) + 6, ry + 11, f"{v}%", 13, INK, halo=False))
        y = y0 + 3 * 21 + 10
    for t in (0, 25, 50, 75, 100):
        body.append(text(x(t), y + 8, f"{t}%", 12, INK3, "middle", halo=False))
    n = episodes.pop()
    foot = ["Stage F: 75 real third-party files, three decoding seeds,",
            f"{n} episodes per arm. The first three bars are shares of",
            "episodes; kill rate counts failed episodes as zero."]
    for i, line in enumerate(foot):
        body.append(text(PAD, y + 34 + 17 * i, line, 12, INK3, halo=False))
    H = int(y + 34 + 17 * (len(foot) - 1) + 14)
    desc = "; ".join(f"{title}: " + ", ".join(f"{label} {F75[arm][key]}%" for arm, label, _ in ARMS)
                     for key, title in STEPS)
    return svg("funnel", W, H, "Stage F, 75 third-party files: how far episodes get, per arm", desc, body)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, make in (("forest.svg", forest), ("funnel.svg", funnel_svg)):
        (OUT / name).write_text(make())
        print("wrote", OUT / name)
    for name, _, rows in SETS:
        for label, pp, ci, _ in rows:
            print(f"  {name} | {label}: " + ("not run" if pp is None else f"{pp} [{ci[0]}, {ci[1]}]"))
    for key, title in STEPS:
        print(f"  {title}: " + ", ".join(f"{label} {F75[arm][key]}" for arm, label, _ in ARMS))
