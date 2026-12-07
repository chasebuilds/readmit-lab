"""Self-contained HTML report: no CDN, no external assets, inline SVG chart."""

from __future__ import annotations

import math
from html import escape

from readmit_lab import __version__
from readmit_lab.analysis import ALL, EXCLUSION_LABELS, Analysis
from readmit_lab.quality import RULES
from readmit_lab.reports import NOTE, ci, n_display, num, pct

CSS = """
:root{--ink:#2b1d16;--muted:#6f5648;--panel:rgba(255,250,244,.58);--edge:rgba(255,255,255,.7);
--shadow:0 10px 40px rgba(120,60,20,.18);--accent:#c2551f;--accent2:#e08a2c;--ok:#4f8a4b;
--warn:#c98a12;--bad:#b8322a;--track:rgba(80,40,20,.12);--pill:rgba(255,255,255,.55);
--pill-on:#2b1d16;--pill-on-ink:#fff7ef;
--bg:radial-gradient(1200px 700px at 8% 0%,#ffd3a8 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#ffb3a1 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#ffe2a6 0,transparent 60%),
radial-gradient(700px 500px at 0% 90%,#f7b7c8 0,transparent 55%),#fbe9da}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--ink:#f6e8dc;--muted:#c9ab98;
--panel:rgba(40,24,22,.55);--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);
--accent:#ff9a5c;--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;
--track:rgba(255,230,210,.12);--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}}
:root[data-theme=dark]{--ink:#f6e8dc;--muted:#c9ab98;--panel:rgba(40,24,22,.55);
--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);--accent:#ff9a5c;
--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;--track:rgba(255,230,210,.12);
--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}
*{box-sizing:border-box}
html{background:var(--bg);background-attachment:fixed;min-height:100%}
body{margin:0;min-height:100vh;color:var(--ink);background:transparent;
font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:24px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;
margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:-.01em}
h2{font-size:18px;margin:0 0 12px}
.sub{color:var(--muted);font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:6px;border-radius:999px;background:var(--panel);
border:1px solid var(--edge);backdrop-filter:blur(16px) saturate(140%);
-webkit-backdrop-filter:blur(16px) saturate(140%);box-shadow:var(--shadow)}
nav a,nav button{border:0;font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;
color:var(--ink);background:transparent;text-decoration:none;cursor:pointer}
nav a.on{background:var(--pill-on);color:var(--pill-on-ink)}
.panel{background:var(--panel);border:1px solid var(--edge);border-radius:22px;padding:20px;
margin-bottom:18px;backdrop-filter:blur(18px) saturate(140%);
-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:var(--shadow)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:12px}
.tile{padding:14px 16px;border-radius:18px;background:var(--pill);border:1px solid var(--edge)}
.tile .k{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.tile .v{font-size:22px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.tile.hi .v{color:var(--accent)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 8px;text-align:left;border-bottom:1px solid var(--track);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
td.id{white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sev{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff}
.sev.error{background:var(--bad)}.sev.warning{background:var(--warn);color:#2b1d16}
.sig-above{color:var(--bad);font-weight:600}.sig-below{color:var(--ok);font-weight:600}
.note{color:var(--muted);font-size:13px;margin:0 0 10px}
.mono{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:12px}
.detail{color:var(--muted);font-size:12px}
.filters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.filters button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.filters button.on{background:var(--pill-on);color:var(--pill-on-ink)}
svg text{fill:var(--ink);font:12px "Segoe UI",system-ui,sans-serif}
svg .muted{fill:var(--muted)}
.chart{display:block;min-width:640px}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-top:8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;
vertical-align:-1px}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:24px}
@media (max-width:640px){h1{font-size:21px}.tile .v{font-size:20px}}
"""


JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=['overview','facilities','flags','model'];
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function wire(box,table,attr){document.querySelectorAll(box+' button').forEach(function(b){
b.addEventListener('click',function(){var r=b.getAttribute('data-k');
document.querySelectorAll(box+' button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll(table+' tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute(attr)===r);});});});}
wire('#gfilter','#ftable','data-g');wire('#rfilter','#flagtable','data-rule');
})();
"""


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _thead(*cols: str) -> str:
    """Column headers; a leading '#' marks a right-aligned numeric column."""
    cells = "".join(
        f'<th scope="col" class="n">{_e(c[1:])}</th>' if c.startswith("#")
        else f'<th scope="col">{_e(c)}</th>' for c in cols)
    return f"<thead><tr>{cells}</tr></thead>"


MARKS = {"above expected": "▲", "below expected": "▼"}  # so colour is not the only cue
FACILITY_HEAD = _thead("Facility", "Group", "#Index", "#Readm", "#Expected", "#Rate (CI)",
                       "#O/E (CI)", "#ERR-style", "Signal")
FLAG_HEAD = _thead("ID", "Severity", "Flag", "#Line", "Encounter", "Facility", "Detail")


def _tiles(an: Analysis) -> str:
    t = an.totals
    items = [
        ("Index stays", f"{t['index_stays']:,}", True),
        ("Readmissions", f"{t['readmissions']:,}", True),
        ("Readmission rate", pct(t["readmission_rate"]), True),
        ("Stays", f"{t['stays']:,}", False),
        ("Chained transfers", f"{t['chained_stays']:,}", False),
        ("Planned skipped", f"{t['planned_skipped']:,}", False),
        ("Flags", f"{t['flags']:,}", False),
    ]
    return "".join(
        f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
        f'<div class="v">{_e(v)}</div></div>' for k, v, hi in items)


def _exclusion_table(an: Analysis) -> str:
    rows = "".join(
        f'<tr><td>{_e(label)}</td><td class="n">{an.exclusions[key]:,}</td></tr>'
        for key, label in EXCLUSION_LABELS.items() if key in an.exclusions)
    return (f'<div class="scroll"><table>{_thead("Stay is not an index stay because", "#Stays")}'
            f'<tbody>{rows or "<tr><td>none</td><td></td></tr>"}</tbody></table></div>')


def _rule_table(an: Analysis) -> str:
    rows = []
    for rule, (title, sev) in RULES.items():
        n = sum(1 for f in an.flags if f.rule == rule)
        rows.append(f'<tr><td class="mono">{rule}</td><td>{_e(title)}</td>'
                    f'<td><span class="sev {sev}">{sev}</span></td><td class="n">{n}</td></tr>')
    return (f'<div class="scroll"><table>{_thead("Rule", "What", "Severity", "#Flags")}'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _forest(an: Analysis) -> str:
    rows = [r for r in an.rows if r.group == ALL]
    lo_axis, hi_axis = 0.4, 1.8
    label_w, plot_w, row_h = 190, 560, 30
    width, height = label_w + plot_w + 160, row_h * len(rows) + 44

    def x(v: float) -> float:
        v = min(max(v, lo_axis), hi_axis)
        return label_w + plot_w * (v - lo_axis) / (hi_axis - lo_axis)

    parts = [f'<div class="scroll"><svg class="chart" viewBox="0 0 {width} {height}" '
             'width="100%" role="img" '
             'aria-label="Observed over expected readmissions by facility, with intervals" '
             'xmlns="http://www.w3.org/2000/svg">']
    for tick in (0.5, 0.75, 1.0, 1.25, 1.5):
        parts.append(f'<line x1="{x(tick):.1f}" y1="18" x2="{x(tick):.1f}" y2="{height - 8}" '
                     f'stroke="{"var(--ink)" if tick == 1.0 else "var(--track)"}"/>')
        parts.append(f'<text x="{x(tick):.1f}" y="12" class="muted" text-anchor="middle">'
                     f"{tick:g}</text>")
    for i, r in enumerate(rows):
        y = 40 + i * row_h
        parts.append(f'<text x="0" y="{y + 4}">{_e(r.facility)}</text>')
        if r.suppressed or r.oe is None:
            parts.append(f'<text x="{label_w + 8}" y="{y + 4}" class="muted">suppressed '
                         f"(n&lt;{an.policy.min_cell})</text>")
            continue
        color = {"above expected": "var(--bad)", "below expected": "var(--ok)"}.get(
            r.signal, "var(--accent)")
        parts.append(f'<line x1="{x(r.oe_lo):.1f}" y1="{y}" x2="{x(r.oe_hi):.1f}" y2="{y}" '
                     f'stroke="{color}" stroke-width="3" stroke-linecap="round"/>')
        parts.append(f'<circle cx="{x(r.oe):.1f}" cy="{y}" r="6" fill="{color}"><title>'
                     f"O/E {num(r.oe)} {ci(r.oe_lo, r.oe_hi)}</title></circle>")
        mark = MARKS.get(r.signal, "")
        parts.append(f'<text x="{label_w + plot_w + 14}" y="{y + 4}" class="muted">'
                     f"{num(r.oe)} {ci(r.oe_lo, r.oe_hi)}{' ' + mark if mark else ''}</text>")
    parts.append("</svg></div>")
    return "".join(parts) + ('<div class="legend"><span>dot = observed / expected, line = interval '
                             "(Wilson on the observed rate, scaled by expected)</span>"
                             '<span>1.0 = as many as the risk model expects</span>'
                             f'<span>{MARKS["above expected"]} above expected, '
                             f'{MARKS["below expected"]} below expected (interval excludes 1)'
                             '</span></div>')


def _facility_table(an: Analysis) -> str:
    groups = [ALL] + list(an.policy.cohorts)
    buttons = '<button class="on" data-k="all">All groups</button>' + "".join(
        f'<button data-k="{_e(g)}">{_e(g)}</button>' for g in groups)
    rows = []
    for r in an.rows:
        cls = {"above expected": "sig-above", "below expected": "sig-below"}.get(r.signal, "")
        if r.suppressed:
            cells = (f'<td class="n">{_e(n_display(r, an.policy.min_cell))}</td>'
                     '<td></td><td></td><td></td><td></td><td></td>')
        else:
            cells = (f'<td class="n">{r.n_index:,}</td><td class="n">{r.observed}</td>'
                     f'<td class="n">{num(r.expected, 1)}</td>'
                     f'<td class="n">{pct(r.rate)} {ci(r.rate_lo, r.rate_hi, 1, True)}</td>'
                     f'<td class="n">{num(r.oe)} {ci(r.oe_lo, r.oe_hi)}</td>'
                     f'<td class="n">{num(r.err)}</td>')
        rows.append(f'<tr data-g="{_e(r.group)}"><td>{_e(r.facility)}</td>'
                    f'<td class="mono">{_e(r.group)}</td>{cells}'
                    f'<td class="{cls}">{_e(r.signal)}</td></tr>')
    return (f'<div class="filters" id="gfilter">{buttons}</div><div class="scroll">'
            f'<table id="ftable">{FACILITY_HEAD}<tbody>{"".join(rows)}</tbody></table></div>')


def _flag_table(an: Analysis) -> str:
    rules = sorted({f.rule for f in an.flags})
    buttons = '<button class="on" data-k="all">All</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in rules)
    rows = "".join(
        f'<tr data-rule="{f.rule}"><td class="mono id">{_e(f.id)}</td>'
        f'<td><span class="sev {f.severity}">{f.severity}</span></td>'
        f'<td>{_e(RULES[f.rule][0])}</td><td class="n">{f.row}</td>'
        f'<td class="mono">{_e(f.encounter_id)}</td><td>{_e(f.facility)}</td>'
        f'<td class="detail">{_e(f.message)}</td></tr>' for f in an.flags)
    return (f'<div class="filters" id="rfilter">{buttons}</div><div class="scroll">'
            f'<table id="flagtable">{FLAG_HEAD}<tbody>{rows}</tbody></table></div>')


def _model_table(an: Analysis) -> str:
    groups = list(an.models)
    names = an.models[ALL].names[1:]
    head = _thead("Term", *("#" + g for g in groups))
    rows = []
    for j, name in enumerate(names, start=1):
        cells = "".join(
            f'<td class="n">{math.exp(an.models[g].coefs[j]):.2f}</td>' for g in groups)
        rows.append(f'<tr><td class="mono">{_e(name)}</td>{cells}</tr>')
    n_cells = "".join(f'<td class="n">{an.models[g].n:,}</td>' for g in groups)
    e_cells = "".join(f'<td class="n">{an.models[g].events:,}</td>' for g in groups)
    return ('<p class="note">Odds ratios from a ridge-penalized logistic regression fitted '
            "per group on all index stays. Association in synthetic data, not a clinical "
            f'finding.</p><div class="scroll"><table>{head}'
            f'<tbody>{"".join(rows)}<tr><td>index stays</td>{n_cells}</tr>'
            f"<tr><td>readmissions</td>{e_cells}</tr></tbody></table></div>")


def to_html(an: Analysis) -> str:
    p = an.policy
    sub = (f"As of {an.as_of} &middot; {p.window_days}-day window &middot; min age {p.min_age} "
           f"&middot; suppression n&lt;{p.min_cell} &middot; {p.ci_level:.0%} intervals")
    title = f"Readmissions: {an.org}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<div><h1>{_e(title)}</h1><div class="sub">{sub}</div></div>
<nav aria-label="Sections"><a href="#overview" class="on">Overview</a>
<a href="#facilities">Facilities</a><a href="#flags">Flags</a><a href="#model">Model</a>
<button id="theme" type="button" aria-label="Toggle theme">Theme</button></nav>
</header>
<main>
<section id="overview">
<div class="panel"><p class="note">{_e(NOTE)}</p><div class="tiles">{_tiles(an)}</div></div>
<div class="panel"><h2>All-cause observed / expected, by facility</h2>{_forest(an)}</div>
<div class="panel"><h2>Why stays are not index stays</h2>{_exclusion_table(an)}</div>
</section>
<section id="facilities"><div class="panel"><h2>Facilities and conditions</h2>
<p class="note">Condition groups are modeled on HRRP with illustrative code lists. ERR-style =
(observed + k) / (expected + k) with k = {p.shrinkage:g}; it is not the CMS ratio.</p>
{_facility_table(an)}</div></section>
<section id="flags"><div class="panel"><h2>Data-quality flags ({len(an.flags)})</h2>
{_rule_table(an)}</div><div class="panel"><h2>Flagged rows</h2>{_flag_table(an)}</div>
</section>
<section id="model"><div class="panel"><h2>Risk model</h2>{_model_table(an)}</div></section>
</main>
<footer>readmit-lab {__version__}. Synthetic data only. Flags are for review; not CMS-compliant,
not clinically validated.</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""
