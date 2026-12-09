"""Render ../WRITEUP.md and ../numbers.json into a static index.html for the Hugging Face Space."""
import html
import json
import re
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
md_text = (HERE.parent / "WRITEUP.md").read_text()
nums = json.loads((HERE.parent / "numbers.json").read_text())
d1_path = HERE.parent.parent / "selfdistill" / "stageD" / "d1_result.json"
d1 = json.loads(d1_path.read_text()) if d1_path.is_file() else None

# Title and the lines before "## Summary" become the hero; the rest is the article.
lines = md_text.splitlines()
title = lines[0].lstrip("# ").strip()
start = next(i for i, l in enumerate(lines) if l.startswith("## "))
lede = "\n".join(lines[1:start]).strip()
body = "\n".join(lines[start:])

md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"],
                       extension_configs={"toc": {"toc_depth": "2-2"}})
body_html = md.convert(body)
toc_html = md.toc
lede_html = markdown.markdown(lede)
# External links open in a new tab.
body_html = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', body_html)
lede_html = re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', lede_html)
# Wrap tables so they scroll on narrow screens instead of widening the page.
body_html = body_html.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")

# Inline Stage D1 seed-stability figure, injected right after the "Fixed-grader follow-up" heading.
if d1 is not None:
    dlo, dhi = 30, 50
    dpos = lambda v: (v - dlo) / (dhi - dlo) * 100
    d1_rows = []
    arm_meta = [
        ("ck12", "Step 1 (ck12)", "a", "a-band", ""),
        ("prompted", "Base + prompt", "p", "p", "muted"),
        ("base", "Base model", "b", "b", "subtle"),
    ]
    for key, label, dot_cls, seg_cls, dlt_cls in arm_meta:
        seeds = d1["per_seed"][key]
        mn, mx, avg = min(seeds), max(seeds), d1["mean"][key]
        spread = mx - mn
        dots = "".join(
            f'<span class="dot seed {dot_cls}" style="left:{dpos(s):.2f}%" title="seed {i}: {s:.1f}%"></span>'
            for i, s in enumerate(seeds)
        )
        d1_rows.append(
            f'<li><span class="fam">{label} <span class="n">mean {avg:.1f}% · spread {spread:.1f} pp</span></span>'
            f'<span class="track" role="img" aria-label="{label}: seeds {", ".join(f"{s:.1f}%" for s in seeds)}">'
            f'<span class="seg {seg_cls}" style="left:{dpos(mn):.2f}%;width:{max(dpos(mx)-dpos(mn), 0.6):.2f}%"></span>'
            f'{dots}'
            f'<span class="delta {dlt_cls}" style="left:{dpos(mx):.2f}%">{avg:.1f}%</span></span></li>'
        )
    dticks = "".join(f'<span style="left:{dpos(t):.2f}%">{t}%</span>' for t in range(dlo, dhi + 1, 5))
    d1_fig = (
        '<figure class="figure figure-inline">'
        '<ul class="dumbbell">' + "".join(d1_rows)
        + f'<li class="axis" aria-hidden="true"><span class="fam"></span><span class="track">{dticks}</span></li></ul>'
        '<figcaption><span class="key a"></span> step 1 &nbsp; <span class="key p"></span> base + prompt &nbsp; '
        '<span class="key b"></span> base &nbsp;·&nbsp; each dot is one decoding seed across the same 191 fixed-grader contracts</figcaption>'
        '</figure>'
    )
    body_html = body_html.replace(
        '<h2 id="fixed-grader-follow-up">Fixed-grader follow-up</h2>',
        '<h2 id="fixed-grader-follow-up">Fixed-grader follow-up</h2>\n' + d1_fig,
        1,
    )

# Hero: the submitted step-2 adapter on the 194 Gate 2A contracts (pre-registered, three decoding seeds),
# read from numbers.json["stageE"], which numbers.py copies from selfdistill/stageE/gate2a_result.json.
g2 = nums["stageE"]["gate2a"]
base_k, ad_k, pr_k = g2["mean"]["base"], g2["mean"]["e2_ep1"], g2["mean"]["prompted"]
pair = g2["comparisons"]["e2_ep1_minus_base"]
n_targets = g2["targets"]

# Signature figure: per-family dumbbell, base -> step 2, with the prompted base as a small marker.
names = {"escrow_fsm": "Escrow state machine", "fixed_point": "Fixed-point math",
         "interval_map": "Interval map", "tally_vote": "Vote tally"}
fam = g2["per_family"]
order = sorted(fam, key=lambda k: fam[k]["e2_ep1"] - fam[k]["base"], reverse=True)
lo, hi = 20, 75
pos = lambda v: (v - lo) / (hi - lo) * 100
rows = []
for k in order:
    b_, a, p = fam[k]["base"], fam[k]["e2_ep1"], fam[k]["prompted"]
    near = " near" if 0 < pos(p) - pos(a) < 30 else ""  # prompt dot just right of the label: lift the label on phones
    rows.append(
        f'<li><span class="fam">{names[k]} <span class="n">{fam[k]["n"]} contracts</span></span>'
        f'<span class="track" role="img" aria-label="{names[k]}: base {b_:.1f}%, adapter {a:.1f}%, base + prompt {p:.1f}%">'
        f'<span class="seg" style="left:{pos(b_):.2f}%;width:{pos(a)-pos(b_):.2f}%"></span>'
        f'<span class="dot b" style="left:{pos(b_):.2f}%"></span>'
        f'<span class="dot seed p" style="left:{pos(p):.2f}%" title="base + prompt: {p:.1f}%"></span>'
        f'<span class="dot a" style="left:{pos(a):.2f}%"></span>'
        f'<span class="delta{near}" style="left:{pos(a):.2f}%">+{a-b_:.1f}</span></span></li>')
ticks = "".join(f'<span style="left:{pos(t):.2f}%">{t}%</span>' for t in range(lo + 5, hi + 1, 10))
figure = '<ul class="dumbbell">' + "".join(rows) + f'<li class="axis" aria-hidden="true"><span class="fam"></span><span class="track">{ticks}</span></li></ul>'

page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="Gemma 4 26B-A4B trained with Halo to write Foundry test suites, scored by mutation testing. Kill rate on fresh held-out contracts: {base_k:.1f}% to {ad_k:.1f}%.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600&family=IBM+Plex+Sans:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="hero">
  <h1>{html.escape(title)}</h1>
  <div class="lede">{lede_html}</div>
  <div class="headline" aria-label="Kill rate on {n_targets} fresh held-out contracts">
    <div class="stats">
      <div class="stat"><span class="v">{base_k:.1f}%</span><span class="k">base model</span></div>
      <div class="arrow" aria-hidden="true">→</div>
      <div class="stat accent"><span class="v">{ad_k:.1f}%</span><span class="k">with the adapter</span></div>
    </div>
    <p class="cap">Share of injected bugs the model's test suite catches, on {n_targets} new contracts from four contract families it never trained on, three decoding seeds each.
    Paired difference +{pair['pp']:.1f} points, 95% CI +{pair['ci95'][0]:.1f} to +{pair['ci95'][1]:.1f}. The base model with a careful prompt gets {pr_k:.1f}%.</p>
  </div>
  <figure class="figure">
    {figure}
    <figcaption><span class="key b"></span> base &nbsp; <span class="key a"></span> adapter &nbsp; <span class="key p"></span> base + prompt &nbsp;·&nbsp; mean kill rate per held-out family, on the {n_targets} fresh contracts, three seeds each</figcaption>
  </figure>
</header>
<div class="layout">
  <nav class="toc" aria-label="Sections"><p>Contents</p>{toc_html}</nav>
  <main class="article">
{body_html}
  </main>
</div>
<footer class="foot">Every number on this page comes from stored eval rows. <code>writeup/numbers.py</code> in the code repo rebuilds step 1's and reads step 2's from the result files that the <code>selfdistill/stageE/</code> and <code>selfdistill/stageF/</code> scorers rebuild, and the audits from <code>selfdistill/audit/</code>.</footer>
</body>
</html>
"""
(HERE / "index.html").write_text(page)
print("wrote", HERE / "index.html", len(page), "bytes")
