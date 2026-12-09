"""Render ../WRITEUP.md and ../numbers.json into a static index.html for the Hugging Face Space.

    cd competition/writeup/space && uv run -q --no-project --with markdown python build.py

The page is laid out like a mutation-test report. The hero is the worked example from WRITEUP.md:
its diff, with one line of context from the stored mutant, beside the per-arm table, each cell
marked from the stored forge regrade. The stat strip and the charts are HTML rows built from the
same JSON that ../figures.py draws its SVGs from; figures.py is imported, so its drift checks run
here too. Every sentence of the writeup comes from WRITEUP.md. This script only rearranges and
marks it up, and it stops if the document and the stored files disagree.
"""
import html
import json
import re
import shutil
import sys
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
WRITEUP = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(WRITEUP))
import figures as fig  # noqa: E402  loads numbers.json, the 111-contract summary, frontier and funnel

esc = html.escape
nums = fig.nums
md_text = (WRITEUP / "WRITEUP.md").read_text()
d1_path = fig.SD / "stageD" / "d1_result.json"
d1 = json.loads(d1_path.read_text()) if d1_path.is_file() else None
mutants = json.loads((fig.SD / "audit" / "mutants_stageF.json").read_text())
regrade = [json.loads(l) for l in (fig.SD / "audit" / "regrade_stageF.jsonl").read_text().splitlines() if l.strip()]

# The SVG versions of the two charts (drawn by ../figures.py) stay next to index.html as static files.
for name in sorted(set(re.findall(r"\]\(([\w.-]+\.svg)\)", md_text))):
    shutil.copyfile(WRITEUP / name, HERE / name)


QUOTES = {"smarty": {"smart_dashes": False, "smart_ellipses": False, "smart_angled_quotes": False}}


def inline(text):
    """One line of Markdown as inline HTML, with typographic quotes."""
    out = markdown.markdown(text, extensions=["smarty"], extension_configs=QUOTES)
    assert out.startswith("<p>") and out.endswith("</p>"), out[:80]
    return out[3:-4]


def ext(fragment):
    """External links open in a new tab."""
    return re.sub(r'<a href="(https?://[^"]+)"', r'<a href="\1" target="_blank" rel="noopener"', fragment)


def pp_text(v):
    """A difference in points with one decimal and a real minus sign."""
    return f"{v:+.1f}".replace("-", "\u2212")


def ap(s):
    """Escape a plain label for HTML, with a typographic apostrophe."""
    return esc(s.replace("'", "\u2019"))


TICK = ('<svg class="mark kill" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">'
        '<path d="M2.5 8.5l3.5 3.5 7.5-8" fill="none" stroke="currentColor" stroke-width="2.4"/></svg>')
CROSS = ('<svg class="mark live" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">'
         '<path d="M3.5 3.5l9 9m0-9l-9 9" fill="none" stroke="currentColor" stroke-width="2.4"/></svg>')
NOSUITE = CROSS.replace('class="mark live"', 'class="mark none"')  # grey: no suite to run the mutant against
# Contents rail: mark the section in view. Progressive: without JS the rail is a plain list.
SPY = """<script>
(() => {
  const pairs = [...document.querySelectorAll('.toc a[href^="#"]')]
    .map(a => [document.getElementById(decodeURIComponent(a.hash.slice(1))), a]).filter(p => p[0]);
  if (!pairs.length || !('IntersectionObserver' in window)) return;
  let current = null;
  const update = () => {
    let pick = null;
    for (const [h, a] of pairs) { if (h.getBoundingClientRect().top < innerHeight * 0.3) pick = a; else break; }
    if (pick === current) return;
    if (current) current.removeAttribute('aria-current');
    if (pick) pick.setAttribute('aria-current', 'true');
    current = pick;
  };
  const io = new IntersectionObserver(update, { rootMargin: '0px 0px -70% 0px' });
  pairs.forEach(([h]) => io.observe(h));
  update();
})();
</script>"""

# ---------------------------------------------------------------- split the document
lines = md_text.splitlines()
title = lines[0].lstrip("# ").strip()
start = next(i for i, l in enumerate(lines) if l.startswith("## "))
body_md = "\n".join(lines[start:])

card, paras = [], []
for l in lines[1:start]:
    m = re.match(r"- \*\*([^*]+):\*\* (.+)", l)
    if m:
        card.append((m.group(1), m.group(2)))
    elif l.strip():
        paras.append(l.strip())
card = dict(card)
assert list(card) == ["Claim", "Numbers", "Repro", "Weakness", "Links"], list(card)
forest_img = next(p for p in paras if p.startswith("!["))
forest_alt = re.fullmatch(r"!\[(.*)\]\(forest\.svg\)", forest_img).group(1)
forest_cap = next(p for p in paras if p.startswith("*") and p.endswith("*"))
meta = [p for p in paras if p not in (forest_img, forest_cap)]
assert len(meta) == 2 and meta[1].startswith("Team lead:"), meta

links = re.findall(r"\[([^\]]+)\]\((https?://[^)]+)\)", card["Links"])
assert re.sub(r"\[[^\]]+\]\([^)]+\)", "", card["Links"]).replace("\u00b7", "").strip() == "", "Links line holds more than links"
code_url, adapter_url = dict(links)["code"], dict(links)["adapter"]

md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists", "smarty"],
                       extension_configs={"toc": {"toc_depth": "2-2"}, **QUOTES})
body_html = md.convert(body_md)
toc_html = re.sub(r'^<div class="toc">\s*|\s*</div>\s*$', "", md.toc.strip())
anchor = {t["name"]: t["id"] for t in md.toc_tokens}
we_name = next(n for n in anchor if n.startswith("A worked example"))

# ---------------------------------------------------------------- hero: the worked example
we = md_text[md_text.index("## A worked example"):]
we = we[:we.index("\n## ", 3)]
mut_id = re.search(r"Mutant `([\w.]+)` turns", we).group(1)
short = "." + mut_id.rsplit(".", 1)[1]
doc_diff = re.search(r"```diff\n(.*?)\n```", we, re.S).group(1).splitlines()
target = next(t for t, ms in mutants.items() if mut_id in ms)
mut = mutants[target][mut_id]
rows, old = [], None
for h in mut["diff"].splitlines():
    if h.startswith("@@"):
        old = int(re.search(r"@@ -(\d+)", h).group(1))
    if h.startswith(("---", "+++", "@@")):
        continue
    sign, text = h[:1], h[1:]
    if sign == "+" and text.lstrip().startswith("///"):
        continue  # the mutation tool's own comment line, which WRITEUP.md leaves out too
    rows.append((sign, text, None if sign == "+" else old))
    if sign != "+":
        old += 1
cut = next(i for i, r in enumerate(rows) if r[0] == "-")
assert [s + t for s, t, _ in rows[cut:]] == doc_diff, "hero diff drifted from WRITEUP.md"
assert rows[cut][2] == mut["line"], (rows[cut], mut["line"])
func = re.search(r"function (\w+)", rows[0][1]).group(1)
shown = rows[cut - 1:]
dent = min(len(t) - len(t.lstrip()) for _, t, _ in shown if t.strip())
SIGN = {" ": ("ctx", " ", ""), "-": ("del", "\u2212", "removed line: "), "+": ("ins", "+", "added line: ")}
diff_rows = "".join(
    f'<span class="dl {SIGN[s][0]}"><span class="ln" aria-hidden="true">{n or ""}</span>'
    f'<span class="sg" aria-hidden="true">{SIGN[s][1]}</span>'
    f'<span class="tx">{f"<span class=visually-hidden>{SIGN[s][2]}</span>" if SIGN[s][2] else ""}{esc(t[dent:])}</span></span>'
    for s, t, n in shown)

tbl = re.search(r"\n(\| arm \|[^\n]*\n\|[-:| ]+\|\n(?:\|[^\n]*\n?)+)", we).group(1).strip().splitlines()
cells = lambda r: [c.strip() for c in r.strip().strip("|").split("|")]
head = cells(tbl[0])
ARM = {"base": "base", "base + prompt": "prompted", "step 2 (submitted)": "e2_ep1"}


def graded(arm, seed):
    rs = [r for r in regrade if r["target_id"] == target and r["arm"] == arm and r["seed"] == seed]
    assert len(rs) <= 1
    return rs[0] if rs else None


matrix_rows = []
for r in tbl[2:]:
    arm, *seed_cells = cells(r)
    tds = []
    for seed, text in enumerate(seed_cells):
        g, m = graded(ARM[arm], seed), re.match(r"kills (\d+) of (\d+)", text)
        if m:  # the stored regrade must hold the kills the table reports
            assert g and len(g["killed"]) == int(m.group(1)) and g["n_graded"] == int(m.group(2)), (arm, seed)
            killed = mut_id in g["killed"]
            assert killed == (f"not `{short}`" not in text), (arm, seed)
            mark, state = (TICK, f"{short} killed: ") if killed else (CROSS, f"{short} survives: ")
        else:  # no suite that compiles and passes on the original, so nothing was graded
            assert g is None, (arm, seed)
            mark, state = NOSUITE, ""
        hidden = f'<span class="visually-hidden">{state}</span>' if state else ""
        tds.append(f'<td data-seed="{esc(head[seed + 1])}"><span class="cell">{mark}'
                   f'<span>{hidden}{inline(text).replace("not <code>", "not\u00a0<code>")}</span></span></td>')
    matrix_rows.append(f'<tr><th scope="row">{esc(arm)}</th>{"".join(tds)}</tr>')
matrix = ('<table class="matrix"><thead><tr>' + "".join(f'<th scope="col">{esc(h)}</th>' for h in head)
          + "</tr></thead><tbody>" + "".join(matrix_rows) + "</tbody></table>")

proof = f"""<section class="proof" aria-labelledby="proof-title">
      <p class="proof-id"><span>{esc(mut_id.rsplit(".", 1)[0])}.sol</span><span>{esc(func)}</span><span>line {mut["line"]}</span><span>{esc(mut["op"])}</span></p>
      <h2 class="proof-title" id="proof-title"><a href="#{anchor[we_name]}">{esc(we_name)}</a></h2>
      <figure class="diffbox">
        <figcaption>mutant <code>{esc(mut_id)}</code></figcaption>
        <pre class="diff hero-diff" tabindex="0" aria-label="Diff of mutant {esc(mut_id)}">{diff_rows}</pre>
      </figure>
      <div class="matrix-wrap" tabindex="0" role="region" aria-label="Outcome on mutant {esc(mut_id)} per arm and seed">{matrix}</div>
      <ul class="legend" aria-hidden="true"><li>{TICK}the suite kills <code>{short}</code></li><li>{CROSS}<code>{short}</code> survives the suite</li><li>{NOSUITE}no suite that compiles and passes on the original</li></ul>
    </section>"""

# ---------------------------------------------------------------- stat strip: three sets, Foundry-style tags
g2 = nums["stageE"]["gate2a"]
d111 = nums["defaultsplit_prompt"]["arms"]
f75 = nums["stageF"]["result"]["real_third_party_all"]["arms"]
kill = [(g2["mean"]["base"], g2["mean"]["e2_ep1"]),
        (d111["base"]["kill"]["mean"], d111["tuned"]["kill"]["mean"]),
        (f75["base"]["kill"], f75["e2_ep1"]["kill"])]
assert [s[0] for s in fig.SETS] == ["Gate 2A: 194 fresh contracts", "Default split: 111 contracts",
                                    "Stage F: 75 real third-party files"], [s[0] for s in fig.SETS]


def big(arm, v, cls):
    whole, frac = f"{v:.1f}".split(".")  # the point gets its own span so the mono figures can close up
    return (f'<span class="{cls}"><span class="n">{whole}<span class="dp">.</span>{frac}<span class="u">%</span></span>'
            f'<span class="c-arm">{arm}</span></span>')


counters = []
for (name, note, set_rows), (b, a) in zip(fig.SETS, kill):
    tests = []
    for label, pp, ci, colour in set_rows:
        if pp is None or colour == fig.INK2:  # the DeepSeek rows stay in the chart below
            continue
        ok = ci[0] > 0
        tests.append(f'<li><span class="tag {"pass" if ok else "fail"}">[{"PASS" if ok else "FAIL"}]</span>'
                     f'<span class="t-name">{esc(label)}</span>'
                     f'<span class="t-val">{fig.signed(pp)} [{fig.signed(ci[0])}, {fig.signed(ci[1])}]</span></li>')
    counters.append(
        f'<div class="counter"><h3 class="c-set">{ap(name)}</h3><p class="c-note">{ap(note)}</p>'
        f'<p class="c-big">{big("base", b, "c-from")}<span class="ar" aria-hidden="true">\u2192</span>{big("adapter", a, "c-to")}</p>'
        f'<ul class="tests">{"".join(tests)}</ul></div>')
strip = (f'<section class="strip" aria-labelledby="strip-title"><h2 class="visually-hidden" id="strip-title">Kill rate on three contract sets</h2>'
         f'<div class="counters">{"".join(counters)}</div>'
         '<p class="strip-key">Kill rate: share of mutants caught, mean of three decoding seeds. '
         'Each test line is a paired difference in points with its 95% bootstrap interval: '
         '<span class="tag pass">[PASS]</span> the interval clears zero, <span class="tag fail">[FAIL]</span> it does not.</p></section>')

# ---------------------------------------------------------------- forest chart (paired differences)
LO, HI = -10, 30
fx = lambda v: (v - LO) / (HI - LO) * 100
grid = "".join(f'<span class="g{" zero" if t == 0 else ""}" style="left:{fx(t):.2f}%"></span>' for t in range(LO, HI + 1, 10))
fsets = []
for name, note, set_rows in fig.SETS:
    frows = []
    for label, pp, ci, colour in set_rows:
        other = " other" if colour == fig.INK2 else ""
        if pp is None:
            frows.append(f'<div class="frow none{other}"><span class="flab">{esc(label)}</span>'
                         f'<span class="fval">not run on this set</span><span class="ftrack" aria-hidden="true"></span></div>')
            continue
        assert LO < ci[0] <= pp <= ci[1] < HI, (pp, ci)
        frows.append(
            f'<div class="frow{other}"><span class="flab">{esc(label)}</span>'
            f'<span class="fval">{fig.signed(pp)} <span class="ci">[{fig.signed(ci[0])}, {fig.signed(ci[1])}]</span></span>'
            f'<span class="ftrack" aria-hidden="true">{grid}<span class="bar" style="left:{fx(ci[0]):.2f}%;width:{fx(ci[1]) - fx(ci[0]):.2f}%"></span>'
            f'<span class="pt" style="left:{fx(pp):.2f}%"></span></span></div>')
    fsets.append(f'<div class="fset"><p class="fset-name">{ap(name)}</p><p class="fset-note">{ap(note)}</p>{"".join(frows)}</div>')
fticks = "".join(f'<span style="left:{fx(t):.2f}%">{"0" if t == 0 else fig.signed(t)[:-3]}</span>' for t in range(LO, HI + 1, 10))
axis_row = f'<div class="frow axis" aria-hidden="true"><span class="flab"></span><span class="ftrack ticks">{fticks}</span></div>'
# narrow screens stack each set's rows, so every set carries its own scale there; wide screens use the one below
set_axis = axis_row.replace("frow axis", "frow axis set-axis")
fsets = [s[:-len("</div>")] + set_axis + "</div>" for s in fsets]
forest = f"""<figure class="chart forest" aria-describedby="forest-alt">
        <p class="chart-title">Paired differences in kill rate with 95% intervals</p>
        {"".join(fsets)}
        {axis_row.replace("frow axis", "frow axis all-axis")}
        <p class="axis-title" aria-hidden="true">difference in kill rate, points: first named minus second</p>
        <p class="chart-foot">Dot: paired difference over contracts. Line: 95% bootstrap interval. Not pre-registered: the 111-contract rows and the DeepSeek rows (one decoding seed against the adapter\u2019s three-seed mean, reasoning off).</p>
        <p class="visually-hidden" id="forest-alt">{ap(forest_alt)}</p>
        <figcaption>{inline(forest_cap[1:-1])}</figcaption>
      </figure>"""


# ---------------------------------------------------------------- funnel chart (real files), in place of funnel.svg
def funnel(alt, cap):
    F75 = fig.F75
    eps = {F75[arm]["episodes"] for arm, _, _ in fig.ARMS}
    assert len(eps) == 1
    groups = []
    for key, step in fig.STEPS:
        bars = "".join(
            f'<div class="brow {arm}"><span class="blab">{esc(label)}</span>'
            f'<span class="btrack" aria-hidden="true"><span class="bfill" style="width:{F75[arm][key]}%"></span></span>'
            f'<span class="bval">{F75[arm][key]}%</span></div>' for arm, label, _ in fig.ARMS)
        groups.append(f'<div class="bstep"><p class="bstep-name">{esc(step)}</p>{bars}</div>')
    ticks = "".join(f'<span style="left:{t}%">{t}%</span>' for t in (0, 25, 50, 75, 100))
    return f"""<figure class="chart funnel" aria-describedby="funnel-alt">
<p class="chart-title">Stage F, 75 third-party files: how far episodes get, per arm</p>
{"".join(groups)}
<div class="brow axis" aria-hidden="true"><span class="blab"></span><span class="btrack ticks">{ticks}</span><span class="bval"></span></div>
<p class="chart-foot">Stage F: 75 real third-party files, three decoding seeds, {eps.pop()} episodes per arm. The first three bars are shares of episodes; kill rate counts failed episodes as zero.</p>
<p class="visually-hidden" id="funnel-alt">{alt}</p>
<figcaption>{cap}</figcaption>
</figure>"""


body_html, n_fun = re.subn(r'<p><img alt="([^"]*)" src="funnel\.svg"\s*/?></p>\s*<p><em>(.*?)</em></p>',
                           lambda m: funnel(m.group(1), m.group(2)), body_html, flags=re.S)
assert n_fun == 1, "funnel image or caption not found"
assert "<img" not in body_html, "an image this page does not draw"


# ---------------------------------------------------------------- dot charts inside the article
def dot_rows(fid, rows, lo, hi, ticks, legend, note):
    pos = lambda v: (v - lo) / (hi - lo) * 100
    out = []
    for name, sub, aria, seg, dots, end in rows:
        marks = "".join(f'<span class="dot {c}" style="left:{pos(v):.2f}%"></span>' for v, c in dots)
        out.append(f'<li><span class="dlab">{esc(name)} <span class="dsub">{esc(sub)}</span></span>'
                   f'<span class="dtrack" role="img" aria-label="{esc(aria)}">'
                   f'<span class="seg" style="left:{pos(min(seg)):.2f}%;width:{max(pos(max(seg)) - pos(min(seg)), 0.6):.2f}%"></span>{marks}</span>'
                   f'<span class="dend">{esc(end)}</span></li>')
    tk = "".join(f'<span style="left:{pos(t):.2f}%">{t}%</span>' for t in ticks)
    keys = "".join(f'<li><span class="dot {c}"></span>{esc(k)}</li>' for c, k in legend)
    return (f'<figure class="chart dots" id="{fid}"><ul class="drows">{"".join(out)}'
            f'<li class="axis" aria-hidden="true"><span class="dlab"></span><span class="dtrack ticks">{tk}</span><span class="dend"></span></li></ul>'
            f'<figcaption><ul class="keys" aria-hidden="true">{keys}</ul><p>{esc(note)}</p></figcaption></figure>')


if d1 is not None:
    rows_ = []
    for key, label, c in (("ck12", "Step 1 (ck12)", "a"), ("prompted", "Base + prompt", "p"), ("base", "Base model", "b")):
        seeds, avg = d1["per_seed"][key], d1["mean"][key]
        rows_.append((label, f"spread {max(seeds) - min(seeds):.1f} pp",
                      f"{label}: seeds " + ", ".join(f"{s:.1f}%" for s in seeds),
                      (min(seeds), max(seeds)), [(s, c) for s in seeds], f"mean {avg:.1f}%"))
    d1_fig = dot_rows("chart-d1", rows_, 30, 50, range(30, 51, 5), [("a", "step 1"), ("p", "base + prompt"), ("b", "base")],
                      "Each dot is one decoding seed across the same 191 fixed-grader contracts.")
    h = '<h2 id="fixed-grader-follow-up">Fixed-grader follow-up</h2>'
    assert h in body_html
    body_html = body_html.replace(h, h + "\n" + d1_fig, 1)

names = {"escrow_fsm": "Escrow state machine", "fixed_point": "Fixed-point math",
         "interval_map": "Interval map", "tally_vote": "Vote tally"}
fam = g2["per_family"]
rows_ = []
for k in sorted(fam, key=lambda k: fam[k]["e2_ep1"] - fam[k]["base"], reverse=True):
    b_, a, p = fam[k]["base"], fam[k]["e2_ep1"], fam[k]["prompted"]
    rows_.append((names[k], f'{fam[k]["n"]} contracts', f"{names[k]}: base {b_:.1f}%, adapter {a:.1f}%, base + prompt {p:.1f}%",
                  (b_, a), [(b_, "b"), (p, "p"), (a, "a")], pp_text(a - b_)))
fam_fig = dot_rows("chart-family", rows_, 20, 75, range(25, 76, 10), [("b", "base"), ("a", "adapter"), ("p", "base + prompt")],
                   f"Mean kill rate per held-out family, on the {g2['targets']} fresh contracts, three seeds each. "
                   "The number on the right is adapter minus base, in points.")
at = body_html.index('id="gate-2a-194-fresh-contracts"')
at = body_html.index("</table>", body_html.index("<td>fixed-point math</td>", at)) + len("</table>")
body_html = body_html[:at] + "\n" + fam_fig + body_html[at:]

# ---------------------------------------------------------------- article markup
body_html = ext(body_html)
NUM = re.compile(r"[\u2212+\-]?\d[\d.,]*%?(?: ?pp)?(?: (?:to|\u2013) [\u2212+\-]?\d[\d.,]*%?(?: ?pp)?)?")


def wrap_tables(fragment):
    """Tables scroll sideways inside a focusable region; cells that hold only a number get the mono face."""
    out, last = [], 0
    for m in re.finditer(r"<table>.*?</table>", fragment, re.S):
        heads = re.findall(r"<h[23][^>]*>(.*?)</h[23]>", fragment[:m.start()])
        label = re.sub(r"<[^>]+>", "", heads[-1]) if heads else "Table"
        t = m.group(0)
        t, kv = re.subn(r"<thead>\s*<tr>\s*(?:<th></th>\s*)+</tr>\s*</thead>\s*", "", t)
        if kv:
            t = t.replace("<table>", '<table class="kv">', 1)
        t = re.sub(r"<td( [^>]*)?>(.*?)</td>",
                   lambda c: f'<td class="num"{c.group(1) or ""}>{c.group(2)}</td>' if NUM.fullmatch(c.group(2).strip()) else c.group(0),
                   t, flags=re.S)
        out.append(fragment[last:m.start()])
        out.append(f'<div class="table-wrap" tabindex="0" role="region" aria-label="{esc(label, quote=True)}, table">{t}</div>')
        last = m.end()
    out.append(fragment[last:])
    return "".join(out)


body_html = wrap_tables(body_html)


def diff_lines(m):
    kind = lambda l: "del" if l.startswith("-") else "ins" if l.startswith("+") else "ctx"
    return '<pre class="diff" tabindex="0"><code>' + "".join(
        f'<span class="dl {kind(l)}"><span class="tx">{l}</span></span>' for l in m.group(1).split("\n") if l) + "</code></pre>"


body_html = re.sub(r'<pre><code class="language-diff">(.*?)</code></pre>', diff_lines, body_html, flags=re.S)
body_html = body_html.replace("<pre><code", '<pre tabindex="0"><code')

# ---------------------------------------------------------------- judge card
card_html = "".join(f'<div><dt>{k}:</dt> <dd>{ext(inline(card[k]))}</dd></div>' for k in ("Numbers", "Repro", "Weakness"))
card_html += ('<div><dt>Links:</dt> <dd><ul class="links">' + " ".join(
    f'<li><a href="{esc(u)}" target="_blank" rel="noopener">{esc(t)}</a></li>' for t, u in links) + "</ul></dd></div>")

page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="Gemma 4 26B-A4B trained with Halo to write Foundry test suites, scored by mutation testing. Kill rate on fresh held-out contracts: {g2["mean"]["base"]:.1f}% to {g2["mean"]["e2_ep1"]:.1f}%.">
<link rel="preload" href="fonts/schibsted-grotesk.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="fonts/jetbrains-mono.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="style.css">
</head>
<body>
<a class="skip" href="#article">Skip to the article</a>
<header class="topbar">
  <div class="wrap topbar-in">
    <a class="brand" href="#top">InvariantGym</a>
    <nav aria-label="Page"><a href="#contents">Contents</a><a href="{esc(code_url)}" target="_blank" rel="noopener">Code</a></nav>
  </div>
</header>
<main id="top">
  <div class="wrap">
    <div class="hero">
      <header class="hero-text">
        <h1>{esc(title).replace("Gemma 4 ", "Gemma\u00a04 ")}</h1>
        <p class="claim"><strong>Claim:</strong> {ext(inline(card["Claim"]))}</p>
        <p class="actions"><a href="{esc(code_url)}" target="_blank" rel="noopener">Code on GitHub</a><a href="{esc(adapter_url)}" target="_blank" rel="noopener">Adapter on Hugging Face</a></p>
      </header>
      {proof}
      <div class="hero-meta">{"".join(f"<p>{ext(inline(p))}</p>" for p in meta)}</div>
    </div>
    {strip}
    <section class="summary" aria-label="Judge card and the paired differences">
      <dl class="card">{card_html}</dl>
      {forest}
    </section>
  </div>
  <div class="wrap"><div class="layout">
    <div class="toc-wrap" id="contents">
      <nav class="toc" aria-label="Contents"><p>Contents</p>{toc_html}</nav>
      <details class="toc-m"><summary>Contents</summary>{toc_html}</details>
    </div>
    <article class="article" id="article">
{body_html}
    </article>
  </div></div>
</main>
<footer class="foot">
  <div class="wrap">
    <p>Every number on this page comes from stored eval rows. <code>writeup/numbers.py</code> in the code repo rebuilds step 1\u2019s and reads step 2\u2019s from the result files that the <code>selfdistill/stageE/</code> and <code>selfdistill/stageF/</code> scorers rebuild, and the audits from <code>selfdistill/audit/</code>. <code>writeup/figures.py</code> draws the two charts from the same files. On this page <code>writeup/space/build.py</code> lays them out as HTML from the same JSON; the drawn versions are <a href="forest.svg">forest.svg</a> and <a href="funnel.svg">funnel.svg</a>.</p>
    <p>Type: Schibsted Grotesk (copyright 2023 The Schibsted-Grotesk Project Authors) and JetBrains Mono (copyright 2020 The JetBrains Mono Project Authors), both under the SIL Open Font License 1.1. Licence texts: <a href="fonts/OFL-SchibstedGrotesk.txt">Schibsted Grotesk</a>, <a href="fonts/OFL-JetBrainsMono.txt">JetBrains Mono</a>.</p>
  </div>
</footer>
{SPY}
</body>
</html>
"""
(HERE / "index.html").write_text(page)
print("wrote", HERE / "index.html", len(page), "bytes")
