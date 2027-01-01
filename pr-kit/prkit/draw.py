"""The catalog as web pages: one list, one page for each item, one redirect for each old address."""
import re
import shutil
from html import escape as esc
from pathlib import Path

from .catalog import GRADES, find_item, folder, grade, replace_file

# The look is that of the skill clean-figures. Its files are copied beside the pages, the licence because of the fonts.
STYLES = ("clean-figures.css", "catppuccin-fonts.css", "catppuccin.css")
LICENCE = "catppuccin-fonts-LICENSE.txt"
THEMED = ":root{--fg:var(--ink);--bg:var(--figure-bg);--soft:color-mix(in srgb,var(--ink) 85%,var(--figure-bg));--line:var(--edge);--fill:var(--panel);--link:var(--links);--bad:var(--figure-red)}"
# Without the skill: the same page in black and grey.
PLAIN = """:root{color-scheme:light dark;--fg:#1c1c1c;--bg:#fff;--soft:#666;--line:#d5d5d5;--fill:#f5f5f5;--link:#0b57b0;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--fg:#e6e6e6;--bg:#161616;--soft:#a0a0a0;--line:#3a3a3a;--fill:#222;--link:#8ab8f5;--bad:#ff8a80}}
body{font-family:system-ui,"Noto Sans KR",sans-serif;color:var(--fg);background:var(--bg)}a{color:var(--link)}
table.data{border-collapse:collapse;width:100%;font-size:15px}table.data :is(th,td){padding:4px 9px;text-align:right;vertical-align:top}
table.data :is(tbody th,thead th:first-child,.text){text-align:left}table.data thead th{border-bottom:1.6px solid}"""
# Only what these pages need beyond that: widths, lines between items, the grade buttons, and a list instead of a table on a phone.
LAYOUT = """*{box-sizing:border-box}body{margin:0 auto;max-width:1100px;padding:24px 20px 80px;font-size:16px;line-height:1.55;overflow-wrap:anywhere}
h1{font-size:1.6rem;line-height:1.35;margin:.4em 0}h2{font-size:1.15rem;margin:2em 0 .5em}
table.data.count{width:auto}.m{display:none}.soft{color:var(--soft);font-size:.875rem}.bad{color:var(--bad)}
table.data:is(.list,.info){table-layout:fixed}table.data:is(.list,.info) :is(th,td){white-space:normal;padding-block:7px}
.info tr+tr>*{border-top:1px solid var(--line)!important}@media(min-width:720.02px){.list :is(tbody+tbody tr:first-child,tr+tr)>*{border-top:1px solid var(--line)!important}}
.g{width:88px}.g span{position:sticky;top:56px;display:block}.id{width:136px}.by{width:26%}.src{width:130px}
.bar{position:sticky;top:0;z-index:2;background:var(--bg);padding:8px 0;gap:8px;flex-wrap:wrap}
button,.up{font:inherit;min-height:40px;padding:6px 14px;border:1px solid var(--line);border-radius:4px;background:var(--bg);color:var(--fg);text-decoration:none;display:inline-flex;align-items:center}
button{cursor:pointer}button[aria-pressed=true]{background:var(--fg);color:var(--bg)}:focus-visible{outline:2px solid var(--link);outline-offset:2px}
tr{scroll-margin-top:64px}.list tr:target>td{background:var(--fill)}.js .bar{display:flex}.bar{display:none}.hide{display:none!important}
.info th{width:160px}img{max-width:100%}blockquote{margin:.3em 0;padding-left:12px;border-left:3px solid var(--line)}
@media(max-width:720px){body{padding:16px 14px 60px}.list thead{display:none}table.data.list,.list tbody,.list tr{display:block}table.data.list td{display:block;width:auto;border:0!important;padding:3px 0}
.list tr{border-bottom:1px solid var(--line)!important;padding:8px 0}table.data.list th.g{display:none}.list .m{display:inline}.list td[data-l]:not([data-l=""])::before{content:attr(data-l) ": ";color:var(--soft)}.info th{width:104px}}"""

SCRIPT = """(()=>{const K='inv-grades',root=document.documentElement,bs=[...document.querySelectorAll('button[data-g]')];
let on;try{on=JSON.parse(localStorage.getItem(K))}catch(e){}if(!Array.isArray(on))on=['Critical','Major'];root.classList.add('js');
const show=()=>{for(const b of bs)b.setAttribute('aria-pressed',on.includes(b.dataset.g));
for(const t of document.querySelectorAll('tbody[data-g]'))t.classList.toggle('hide',!on.includes(t.dataset.g));
for(const s of document.querySelectorAll('section')){const r=[...s.querySelectorAll('tbody[data-g]')];s.querySelector('.none').classList.toggle('hide',r.some(t=>!t.classList.contains('hide')));s.querySelector('table').classList.toggle('hide',r.every(t=>t.classList.contains('hide')))}};
for(const b of bs)b.onclick=()=>{on=on.includes(b.dataset.g)?on.filter(g=>g!==b.dataset.g):[...on,b.dataset.g];try{localStorage.setItem(K,JSON.stringify(on))}catch(e){}show()};
const jump=()=>{const t=location.hash&&document.getElementById(decodeURIComponent(location.hash.slice(1)));const g=t&&t.closest('tbody[data-g]');
if(g&&!on.includes(g.dataset.g)){on=[...on,g.dataset.g]}show();if(t)t.scrollIntoView()};addEventListener('hashchange',jump);jump()})()"""

LABEL = {"holds": "no known violation", "violated": "violated", "pending": "only in an open PR", "candidate": "not agreed yet", "retired": "retired"}


def look():
    """The files of clean-figures, by name. Empty if the skill, or a file of it, is not there."""
    assets = Path.home() / ".claude/skills/clean-figures/assets"
    try:
        return {name: (assets / name).read_text(encoding="utf-8") for name in (*STYLES, LICENCE)}
    except FileNotFoundError:
        return {}


def page(title, body, themed):
    theme = ' data-theme="catppuccin-latte"' if themed else ""
    links = "".join(f'<link rel="stylesheet" href="{name}">' for name in STYLES) if themed else ""
    return (f'<!DOCTYPE html>\n<html lang="en"{theme}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)}</title>{links}<style>{THEMED if themed else PLAIN}\n{LAYOUT}</style></head><body>\n{body}\n</body></html>\n")


def link(url, text):
    return f'<a href="{esc(url)}">{esc(text)}</a>' if re.match(r"https://", url or "") else esc(text)


def status(item):
    """The status is about the default branch. What is broken only in a PR stands beside it."""
    prs = sorted({v.get("pr", "a PR") for v in item["violations"] if v["state"] == "in-pr"})
    text = LABEL[item["status"]]
    if prs:
        text = (f"{text} in the default branch" if item["status"] in ("holds", "violated") else text) + f", broken in {', '.join(prs)}"
    return f'<span class="{"bad" if item["status"] == "violated" or prs else ""}">{esc(text)}</span>'


def sources(item, limit=None):
    last = {}
    for s in item["sources"]:
        last[s["pr"]] = s
    rows = list(last.values())[::-1]
    text = ", ".join(link(s["url"], s["pr"]) for s in rows[:limit])
    return text + (f" and {len(rows) - limit} more" if limit and len(rows) > limit else "")


def index(items, domains, themed):
    used = [i for i in items if i["status"] != "retired"]
    at = {i["id"]: grade(i, domains) for i in used}
    out = [f"<h1>Invariants</h1><p>What must hold however the code changes. {len(used)} in use.</p>",
           '<table class="data count"><thead><tr><th>Domain</th>' + "".join(f"<th>{g}</th>" for g in GRADES) + "</tr></thead><tbody>"]
    for name, d in domains["domains"].items():
        n = [sum(i["domain"] == name and at[i["id"]] == g for i in used) for g in GRADES]
        out.append(f'<tr><th><a href="#d-{esc(name)}">{esc(d.get("title", name))}</a></th>' + "".join(f"<td>{x}</td>" for x in n) + "</tr>")
    out.append('</tbody></table><div class="bar" role="group" aria-label="Grades">' +
               "".join(f'<button data-g="{g}" aria-pressed="true">{g} {sum(x == g for x in at.values())}</button>' for g in GRADES) + "</div>")
    for name, d in domains["domains"].items():
        mine = [i for i in used if i["domain"] == name]
        also = [i for i in used if name in i["also"]]
        out.append(f'<section><h2 id="d-{esc(name)}">{esc(d.get("title", name))}</h2>')
        out.append(f'<p class="soft none{" hide" if mine else ""}">{"Nothing in the chosen grades." if mine else "Nothing yet."}</p>')
        out.append('<table class="data list"><thead><tr><th class="g">Grade</th><th class="text id">ID</th><th class="text">Invariant</th><th class="text by">When broken</th><th class="text src">Sources</th></tr></thead>'
                   if mine else "<table hidden>")
        for g in GRADES:
            rows = [i for i in mine if at[i["id"]] == g]
            for n, i in enumerate(rows):
                out.append((f'<tbody data-g="{g}">' if not n else "") + f'<tr id="{i["id"]}">' +
                           (f'<th class="g" rowspan="{len(rows)}"><span>{g}</span></th>' if not n else "") +
                           f'<td class="text id"><a href="{i["id"]}.html">{i["id"]}</a><b class="m"> · {g}</b></td><td class="text">{esc(i["statement"])}<br><span class="soft">{status(i)}'
                           + (f' · {esc(i["scope"])}' if i["scope"] else "") + f'</span></td><td class="text by" data-l="When broken">{esc(i["impact_why"])}</td>'
                           f'<td class="text src" data-l="Sources">{sources(i, 3)}</td></tr>' + ("</tbody>" if n == len(rows) - 1 else ""))
        out.append("</table>")
        if also:
            out.append('<p class="soft">Also here: ' + ", ".join(f'<a href="#{i["id"]}">{i["id"]}</a> {esc(i["statement"])}' for i in also) + "</p>")
        out.append("</section>")
    gone = [i for i in items if i["status"] == "retired"]
    if gone:
        out.append('<h2>Retired</h2><p class="soft">' + ", ".join(f'<a href="{i["id"]}.html">{i["id"]}</a>' for i in gone) + "</p>")
    return page("Invariants", "\n".join(out) + f"<script>{SCRIPT}</script>", themed)


def history(item):
    """Statement and status changes, and the reviews in which the result changed, oldest first."""
    rows, last = [(c["at"], 1, change(c)) for c in item["changes"]], None
    for s in sorted(item["sources"], key=lambda s: s["at"]):
        result = s.get("result", "found")
        if result != last:
            rows.append((s["at"], 0, {"found": "Found", "holds": "Holds", "broken": "Broken"}[result] + f" in {link(s['url'], s['pr'])}"))
        last = result
    return "".join(f"<li>{esc(at[:10])} · {text}</li>" for at, _, text in sorted(rows, key=lambda r: r[:2]))


def change(c):
    old = f'<blockquote class="soft">Before: {esc(c["old"])}</blockquote>' if c.get("old") else ""
    return f"{esc(c['what'])}{': ' + esc(c['why']) if c.get('why') else ''}{old}"


def item_page(item, items, domains, figure, themed):
    g = grade(item, domains)
    title = lambda d: esc(domains["domains"].get(d, {}).get("title", d))
    back = f"#{item['id']}" if item["status"] != "retired" else ""
    out = [f'<p><a class="up" href="index.html{back}">↑ All invariants</a></p><p class="soft">{item["id"]} · {g} · {status(item)}</p><h1>{esc(item["statement"])}</h1>']
    if figure:
        out.append(f'<img src="{item["id"]}.svg" alt="Figure for {item["id"]}">')
    out.append(f"<h2>When broken</h2><p>{esc(item['impact_why'])}</p>")
    rows = [("Scope", esc(item["scope"])), ("Domain", ", ".join(title(d) for d in [item["domain"], *item["also"]])),
            ("Impact", esc(item["impact"])), ("Recovery", esc(item["recovery"])), ("First seen in", esc(item["detection"])),
            ("Broken by", esc(item["broken_by"])), ("Name", esc(item["key"])), ("Sources", sources(item))]
    out.append('<table class="data info"><tbody>' + "".join(f"<tr><th>{a}</th><td class=\"text\">{b}</td></tr>" for a, b in rows if b) + "</tbody></table>")
    if item["proposals"]:
        out.append("<h2>Proposed</h2><ul>" + "".join(
            f"<li><b>{esc(p['change'])}</b>{': ' + esc(p['to']) if p.get('to') else ''}<br><span class=\"soft\">{esc(p['why'])}"
            f"{' · ' + link(p['url'], p['pr']) if p.get('url') else ''}{' · Advice: ' + esc(p['advice']) if p.get('advice') else ''}</span></li>"
            for p in item["proposals"]) + "</ul>")
    out.append(f"<h2>History</h2><ul>{history(item)}</ul>")
    if item["violations"]:
        out.append("<h2>Violations</h2><ul>" + "".join(
            f"<li><b>{esc(v['state'])}</b> {esc(v.get('pr', ''))}: {esc(v['what'])}{' (fixed by ' + esc(v['fixed_by']) + ')' if v.get('fixed_by') else ''}</li>"
            for v in item["violations"]) + "</ul>")
    out.append("<h2>Evidence</h2><ul>" + "".join(f"<li><code>{esc(e)}</code></li>" for e in item["evidence"]) + f"</ul><h2>How to check</h2><p>{esc(item['check'])}</p>")
    if item["depends_on"]:
        by = {i["key"]: i for i in items}
        out.append("<h2>Must hold first</h2><ul>" + "".join(
            f'<li><a href="{by[d["key"]]["id"]}.html">{by[d["key"]]["id"]}</a> {esc(by[d["key"]]["statement"])}<br><span class="soft">{esc(d["why"])}</span></li>'
            for d in item["depends_on"]) + "</ul>")
    return page(f"{item['id']} {item['statement'][:60]}", "\n".join(out), themed)


def draw(items, redirects, domains):
    """Write all pages. Call it with the catalog locked, so that an older state never replaces a newer one."""
    target, figures = folder() / "pages", folder() / "figures"
    target.mkdir(parents=True, exist_ok=True)
    styles = look()
    themed = bool(styles)
    files = {**styles, "index.html": index(items, domains, themed)}
    for i in items:
        figure = figures / f"{i['id']}.svg"
        files[f"{i['id']}.html"] = item_page(i, items, domains, figure.exists(), themed)
        if figure.exists():
            shutil.copyfile(figure, target / figure.name)
        else:
            (target / figure.name).unlink(missing_ok=True)
    for old in redirects:
        new = find_item(items, redirects, old)["id"]
        files[f"{old}.html"] = page(old, f'<meta http-equiv="refresh" content="0;url={new}.html"><p>{old} is now <a href="{new}.html">{new}</a>.</p>', themed)
    for name, text in files.items():
        if not (target / name).exists() or (target / name).read_text() != text:
            replace_file(target / name, text)
    for left in (*target.glob("INV-*.html"), *(target / name for name in (*STYLES, LICENCE))):
        if left.name not in files:
            left.unlink(missing_ok=True)
    return target / "index.html"


def broken_links():
    """Every link inside the pages that leads nowhere."""
    pages = {p.name: p.read_text() for p in (folder() / "pages").glob("*.html")}
    ids = {name: set(re.findall(r'\bid="([^"]+)"', text)) for name, text in pages.items()}
    out = []
    for name, text in pages.items():
        for ref in re.findall(r'(?:href|src)="([^"]+)"|url=([^"]+)"', text):
            ref = ref[0] or ref[1]
            if "://" in ref:
                continue
            file, _, part = ref.partition("#")
            file = file or name
            if (file not in pages and not (folder() / "pages" / file).exists()) or (part and part not in ids.get(file, ())):
                out.append(f"{name}: {ref}")
    return out
