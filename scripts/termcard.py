#!/usr/bin/env python3
"""termcard - terminal-style GitHub profile cards, rendered as self-contained SVG.

Usage:
    python scripts/termcard.py                       # static: config + stats.json (sample data until --live)
    GH_TOKEN=... python scripts/termcard.py --live   # fetch real stats via GitHub GraphQL

Outputs card-banner, card-profile, card-skills and card-footer SVGs into assets/.
"""
import argparse
import datetime as dt
import html
import json
import os
import random
import re
import textwrap
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT = "'JetBrains Mono','Fira Code','SF Mono',Menlo,Consolas,'DejaVu Sans Mono',monospace"
CW = 0.6  # monospace advance width, in em
GAP = 6  # px of transparent space under each stacked card

# Matrix palette
BG1, BG2 = "#000000", "#021208"
TXT, DIM, ACC, ACC2, NUM = "#c9ffd6", "#4f9a62", "#00ff41", "#7dff9b", "#eafff0"
EDGE = "#0b4d1a"
HEAD = "#d9ffe3"
GLYPHS = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ0123456789:.=*+-<>"

CSS = """
text{font-family:@FONT@}
.t{fill:@TXT@;font-size:12.5px}
.k{fill:@ACC@;font-size:12.5px}
.n{fill:@NUM@;font-size:12.5px;font-weight:600}
.dim{fill:@DIM@;font-size:11px}
.sec{fill:@ACC2@;font-size:12px;font-weight:600;letter-spacing:.5px}
.hd{fill:@ACC2@;font-size:15px;font-weight:700}
.rule{stroke:@EDGE@;stroke-width:1}
.lead{stroke:@DIM@;stroke-opacity:.7;stroke-width:1.2;stroke-dasharray:1 4;stroke-linecap:round}
.rn{font-size:12px}
@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}
@keyframes flash{0%,16%,100%{stroke-opacity:.45;fill-opacity:.08}4%{stroke-opacity:1;fill-opacity:.32}}
@keyframes march{to{stroke-dashoffset:-11}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes fade{from{opacity:0;transform:translateY(3px)}to{opacity:1;transform:none}}
@keyframes blink{50%{opacity:0}}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
@keyframes fall{from{transform:translateY(var(--s))}to{transform:translateY(var(--e))}}
@keyframes type{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
@keyframes glitch{0%,90%,100%{transform:translate(0,0);opacity:0}92%{transform:translate(-4px,1px);opacity:.8}94%{transform:translate(4px,-1px);opacity:.8}97%{transform:translate(-2px,0);opacity:.5}}
.gr{transform-box:fill-box;transform-origin:0 50%;animation:grow 1.1s cubic-bezier(.2,.7,.2,1) backwards}
.nd{animation:flash 6s infinite}
.mr{stroke-dasharray:6 5;animation:march 1.2s linear infinite}
.sw{transform-box:view-box;animation:spin 7s linear infinite}
.ln{animation:fade .55s ease backwards}
.cur{animation:blink 1.1s steps(1) infinite}
.live{animation:pulse 1.6s ease-in-out infinite}
.rc{animation:fall linear infinite}
.ty{animation:type 1.5s steps(24) backwards}
.gl{animation:glitch 6s infinite}
.rv{animation:fade .45s ease .35s backwards}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
"""
for _k, _v in {"@FONT@": FONT, "@TXT@": TXT, "@ACC@": ACC, "@NUM@": NUM, "@DIM@": DIM, "@ACC2@": ACC2, "@EDGE@": EDGE}.items():
    CSS = CSS.replace(_k, _v)


def reveal(svg):
    """Keep the whole card hidden for a moment after it loads, then fade it in. README images load
    in random order and take no height until loaded, so this hides the brief reshuffle on reload."""
    svg = svg.replace("</defs>", '</defs>\n<g class="rv">', 1)
    i = svg.rindex("</svg>")
    return svg[:i] + "</g>\n" + svg[i:]


def gap(svg, px=None):
    """Add transparent space under a card so stacked README images get a small, even gap
    (GitHub strips CSS from READMEs, so margins cannot be set there)."""
    px = GAP if px is None else px
    def fix(m):
        tag = m.group(0)
        h = float(re.search(r' height="([\d.]+)"', tag).group(1))
        tag = re.sub(r' height="[\d.]+"', f' height="{h + px:g}"', tag, count=1)
        return re.sub(r'viewBox="([\d.-]+) ([\d.-]+) ([\d.]+) ([\d.]+)"', lambda v: f'viewBox="{v[1]} {v[2]} {v[3]} {float(v[4]) + px:g}"', tag, count=1)
    return reveal(re.sub(r"<svg\b[^>]*>", fix, svg, count=1))


def esc(s):
    return html.escape(str(s), quote=True)


def tw(s, fs):
    return len(s) * fs * CW


# ----------------------------------------------------------------------------
# stats
# ----------------------------------------------------------------------------
def fetch_live_stats(login, token):
    by_repo = "(maxRepositories:100){repository{nameWithOwner}}"
    q = """query($l:String!){user(login:$l){followers{totalCount} following{totalCount}
      repositories(ownerAffiliations:OWNER,first:100){totalCount nodes{stargazerCount}}
      own:repositories(ownerAffiliations:OWNER,isFork:false,first:100){nodes{primaryLanguage{name}}}
      pullRequests(first:30,states:MERGED,orderBy:{field:CREATED_AT,direction:DESC}){totalCount nodes{number title mergedAt repository{nameWithOwner owner{login}}}}
      pinnedItems(first:6,types:REPOSITORY){nodes{... on Repository{name description primaryLanguage{name}}}}
      contributionsCollection{contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}
        totalCommitContributions totalPullRequestContributions totalPullRequestReviewContributions totalIssueContributions
        commitContributionsByRepository%s pullRequestContributionsByRepository%s
        pullRequestReviewContributionsByRepository%s issueContributionsByRepository%s}}}""" % ((by_repo,) * 4)
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": q, "variables": {"l": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "termcard"},
    )
    u = json.load(urllib.request.urlopen(req, timeout=30))["data"]["user"]
    cc = u["contributionsCollection"]
    parts = [cc["totalCommitContributions"], cc["totalPullRequestContributions"], cc["totalPullRequestReviewContributions"], cc["totalIssueContributions"]]
    total = sum(parts) or 1
    touched = {
        r["repository"]["nameWithOwner"]
        for k in ("commitContributionsByRepository", "pullRequestContributionsByRepository", "pullRequestReviewContributionsByRepository", "issueContributionsByRepository")
        for r in cc[k]
    }
    days = sorted((d["date"], d["contributionCount"]) for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"])
    best = run = 0
    for _, n in days:
        run = run + 1 if n else 0
        best = max(best, run)
    cur = 0
    for i, (_, n) in enumerate(reversed(days)):
        if n:
            cur += 1
        elif i > 0:  # today may still be empty
            break
    return {
        "merged_prs": u["pullRequests"]["totalCount"],
        "active_days": sum(1 for _, n in days if n),
        "streak": cur,
        "best_streak": best,
        "pinned": [
            {"name": n["name"], "lang": (n["primaryLanguage"] or {}).get("name", ""), "desc": n["description"] or ""}
            for n in u["pinnedItems"]["nodes"]
        ],
        "repos": u["repositories"]["totalCount"],
        "followers": u["followers"]["totalCount"],
        "following": u["following"]["totalCount"],
        "stars": sum(n["stargazerCount"] for n in u["repositories"]["nodes"]),
        "contributions": cc["contributionCalendar"]["totalContributions"],
        "contributed_to": len(touched),
        "commits_pct": f"{round(100 * parts[0] / total)}%",
        "prs_pct": f"{round(100 * parts[1] / total)}%",
        "langs": dict(sorted(_count(n["primaryLanguage"]["name"] for n in u["own"]["nodes"] if n["primaryLanguage"]).items(), key=lambda kv: -kv[1])),
        "log": [
            {"num": n["number"], "title": n["title"], "repo": n["repository"]["nameWithOwner"],
             "date": dt.datetime.fromisoformat(n["mergedAt"].replace("Z", "+00:00")).strftime("%b %d, %Y").replace(" 0", " ")}
            for n in u["pullRequests"]["nodes"] if n["repository"]["owner"]["login"].lower() != login.lower()
        ][:5],
    }


def _count(it):
    out = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return out


# ----------------------------------------------------------------------------
# svg pieces
# ----------------------------------------------------------------------------
def rain(x0, x1, H, seed=7, opacity=1.0, trail=(8, 16), density=0.85, step=15):
    """Falling glyph columns. Deterministic (seeded) so the Action does not churn the diff."""
    rng = random.Random(seed)
    lh, out, x = 15, [], x0 + 6
    while x < x1:
        if rng.random() < density:
            n = rng.randint(*trail)
            dur = rng.uniform(5.5, 13)
            col_h = n * lh
            chars = []
            for i in range(n):
                head = i == n - 1
                a = 1 if head else 0.06 + 0.8 * ((i + 1) / n) ** 2.4
                chars.append(
                    f'<text x="{x}" y="{i * lh}" fill="{HEAD if head else ACC}" fill-opacity="{a:.2f}">{esc(rng.choice(GLYPHS))}</text>'
                )
            out.append(
                f'<g class="rc" style="--s:{-col_h}px;--e:{H + 10}px;animation-duration:{dur:.1f}s;animation-delay:-{rng.uniform(0, dur):.1f}s">{"".join(chars)}</g>'
            )
        x += step
    return f'<g class="rn" opacity="{opacity}">{"".join(out)}</g>'


def lights(x, cy, r=5.5, step=17):
    """close / minimise / zoom buttons of a terminal window, starting at x (first centre)."""
    return "".join(
        f'<circle cx="{x + i * step:.1f}" cy="{cy}" r="{r}" fill="{c}"/>'
        for i, c in enumerate(("#00ff41", "#00c933", "#008f2a"))
    )


def window(W, H, title, right_label, body, defs_extra="", underlay=""):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(title)}">
<title>{esc(title)}</title>
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{BG1}"/><stop offset="1" stop-color="{BG2}"/></linearGradient>
<radialGradient id="glow" cx="0.85" cy="0.1" r="0.7"><stop offset="0" stop-color="#00ff41" stop-opacity=".10"/><stop offset="1" stop-color="#00ff41" stop-opacity="0"/></radialGradient>
<clipPath id="clip"><rect width="{W}" height="{H}" rx="14"/></clipPath>
{defs_extra}
<style>{CSS}</style>
</defs>
<g clip-path="url(#clip)">
<rect width="{W}" height="{H}" fill="url(#bg)"/><rect width="{W}" height="{H}" fill="url(#glow)"/>
{underlay}
<rect width="{W}" height="40" fill="#000" fill-opacity=".72"/><line x1="0" y1="40" x2="{W}" y2="40" class="rule"/>
{lights(26, 20)}
<rect x="76" y="9" width="{tw(title, 11) + 24:.0f}" height="22" rx="6" fill="#00ff41" fill-opacity=".10"/>
<text x="88" y="24" class="dim" fill-opacity="1">{esc(title)}</text>
<text x="{W - 24}" y="24" class="dim" text-anchor="end">{esc(right_label)}</text>
{body}
</g>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="{EDGE}"/>
</svg>
"""


def kv(k, v, y, delay, x0, x1, fs=12.5, vclass="t"):
    kw, vw = tw(k, fs), tw(str(v), fs)
    lead = ""
    if x1 - vw - 10 > x0 + kw + 14:
        lead = f'<line x1="{x0 + kw + 8:.1f}" y1="{y - 3}" x2="{x1 - vw - 8:.1f}" y2="{y - 3}" class="lead"/>'
    return (
        f'<g class="ln" style="animation-delay:{delay:.2f}s"><text x="{x0}" y="{y}" class="k">{esc(k)}</text>{lead}'
        f'<text x="{x1}" y="{y}" class="{vclass}" text-anchor="end">{esc(v)}</text></g>'
    )


def section(title, y, delay, x0, x1):
    w = tw(title, 12)
    return (
        f'<g class="ln" style="animation-delay:{delay:.2f}s"><text x="{x0}" y="{y}" class="sec">{esc(title)}</text>'
        f'<line x1="{x0 + w + 10:.1f}" y1="{y - 4}" x2="{x1}" y2="{y - 4}" class="rule"/></g>'
    )


def card_profile(cfg, stats):
    W, X0, X1 = 920, 40, 880
    body, y, d = [], 74, 0.0

    def step(inc=0.07):
        nonlocal d
        d += inc
        return d

    body.append(f'<text x="{X0}" y="{y}" class="hd ln" style="animation-delay:.05s">{esc(cfg["handle"])}</text>')
    y += 10
    body.append(f'<line x1="{X0}" y1="{y}" x2="{X1}" y2="{y}" class="rule"/>')
    y += 22
    for k, v in cfg["fields"]:
        body.append(kv(k, v, y, step(), X0, X1))
        y += 20
    y += 14
    body.append(section("About", y, step(), X0, X1))
    y += 22
    paras = cfg["about"] if isinstance(cfg["about"], list) else [cfg["about"]]
    for pi, para in enumerate(paras):
        for line in textwrap.wrap(para, 110):
            body.append(f'<text x="{X0}" y="{y}" class="t ln" style="animation-delay:{step():.2f}s">{esc(line)}</text>')
            y += 19
        if pi < len(paras) - 1:
            y += 9
    y += 14
    panel_bottom = y - 14
    y += 20
    H = int(y + 40)
    # prompt bar
    py = H - 22
    body.append(f'<line x1="0" y1="{py - 20}" x2="{W}" y2="{py - 20}" class="rule"/>')
    body.append(f'<text x="28" y="{py}" class="k">$</text><text x="44" y="{py}" class="t">./profile-scan --live</text>')
    body.append(f'<rect class="cur" x="{44 + tw("./profile-scan --live", 12.5) + 6:.1f}" y="{py - 11}" width="7" height="14" fill="{ACC}"/>')
    body.append(f'<text x="{W - 28}" y="{py}" class="dim" text-anchor="end">termcard</text>')
    # live badge
    lw = tw(cfg["path"], 11)
    body.append(f'<circle class="live" cx="{W - 24 - lw - 56:.1f}" cy="20" r="3.5" fill="#00ff41"/>')
    body.append(f'<text x="{W - 24 - lw - 46:.1f}" y="24" class="dim" style="fill:#00ff41;font-size:10px;letter-spacing:1px">LIVE</text>')
    body.insert(0, f'<rect x="{X0 - 18}" y="52" width="{X1 - X0 + 36}" height="{panel_bottom - 52}" rx="8" fill="#000" fill-opacity=".62"/>')
    return window(W, H, "README.md", cfg["path"], "\n".join(body), underlay=rain(0, W, H, seed=11, opacity=0.32))


def mono(text, x, y, size=14):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" rx="3" fill="{ACC}"/>'
            f'<text x="{x + size / 2:.1f}" y="{y + size * 0.76:.1f}" text-anchor="middle" style="font-size:{size * 0.62:.1f}px;font-weight:800;fill:#000">{esc(text)}</text>')


ICONS = json.loads((ROOT / "scripts" / "icons.json").read_text())


def logo(name, x, y, size=13, color=ACC):
    """mini brand logo (simple-icons path, 24x24 box) or a green monogram fallback."""
    if name in ICONS:
        k = size / 24
        return f'<path transform="translate({x:.1f} {y:.1f}) scale({k:.3f})" d="{ICONS[name]}" fill="{color}"/>', size
    return "", 0


def card_skills(cfg):
    W, X0, X1 = 920, 28, 892
    body, y, d = [], 72, 0.0
    body.append(f'<text x="{X0}" y="{y}" class="k">$</text><text x="{X0 + 16}" y="{y}" class="t">ls skills/</text>')
    y += 36
    for label, items in cfg["skills"].items():
        d += 0.1
        body.append(f'<text x="{X0}" y="{y + 4}" class="dim ln" style="animation-delay:{d:.2f}s">{esc(label)}/</text>')
        x = X0 + 116
        for it in items:
            lg, lw = logo(it, 0, 0)
            w = tw(it, 12) + 22 + (lw + 7 if lw else 0)
            if x + w > X1:
                x, y = X0 + 116, y + 34
            ix = x + 10
            icon = logo(it, ix, y - 7)[0]
            tx = ix + (lw + 7 if lw else 0)
            body.append(
                f'<g class="ln" style="animation-delay:{d:.2f}s"><rect x="{x:.1f}" y="{y - 14}" width="{w:.1f}" height="26" rx="7" fill="#000" fill-opacity=".7" stroke="{ACC}" stroke-opacity=".6"/>'
                f'{icon}<text x="{tx:.1f}" y="{y + 3}" class="t" style="font-size:12px;fill:{ACC2}">{esc(it)}</text></g>'
            )
            x += w + 8
            d += 0.03
        y += 40
    y += 16
    body.append(f'<text x="{X0}" y="{y}" class="k">$</text><rect class="cur" x="{X0 + 16}" y="{y - 11}" width="7" height="14" fill="{ACC}"/>')
    H = int(y + 26)
    return window(W, H, "pratyaksha@github:~ - zsh", "skills", "\n".join(body), underlay=rain(0, W, H, seed=5, opacity=0.22, density=0.7))


def card_banner(cfg):
    W, H = 920, 262
    name = "PRATYAKSHA SHASTRI"
    lines = ["Wake up, Pratyaksha...", "The Matrix has you...", "Follow the white rabbit."]
    typed, y = [], 176
    for i, ln in enumerate(lines):
        typed.append(f'<text x="48" y="{y}" class="t ty" style="animation-delay:{0.8 + i * 2.6}s;font-size:14px"><tspan fill="{ACC}">&gt; </tspan>{esc(ln)}</text>')
        y += 22
    typed.append(f'<text x="48" y="{y}" class="k" style="font-size:14px">&gt;</text><rect class="cur" x="63" y="{y - 12}" width="8" height="15" fill="{ACC}"/>')
    ghost = "".join(
        f'<text x="{48 + dx}" y="108" class="gl" style="font-size:40px;font-weight:800;letter-spacing:3px;fill:{c};animation-delay:{dl}s">{name}</text>'
        for dx, c, dl in ((-2, "#00ff41", 0), (2, "#7dff9b", 0.15))
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(cfg["motto"])}">
<title>{esc(name)}</title>
<defs>
<linearGradient id="band" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#000" stop-opacity=".92"/><stop offset=".6" stop-color="#000" stop-opacity=".7"/><stop offset="1" stop-color="#000" stop-opacity=".1"/></linearGradient>
<filter id="glow" x="-10%" y="-40%" width="120%" height="180%"><feGaussianBlur stdDeviation="3.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<clipPath id="clip"><rect width="{W}" height="{H}" rx="14"/></clipPath>
<style>{CSS}</style>
</defs>
<g clip-path="url(#clip)">
<rect width="{W}" height="{H}" fill="#000"/>
{rain(0, W, H, seed=3, opacity=0.95, trail=(9, 20), density=0.95)}
<rect y="56" width="{W}" height="{H - 76}" fill="url(#band)"/>
<text x="48" y="108" filter="url(#glow)" style="font-size:40px;font-weight:800;letter-spacing:3px;fill:{ACC}" class="ln">{name}</text>
{ghost}
<text x="48" y="136" class="ln" style="font-size:12.5px;letter-spacing:2.2px;fill:{ACC2};animation-delay:.3s">{esc(cfg.get("title", "AI/ML ENGINEER"))}</text>
<line x1="48" y1="150" x2="{W - 48}" y2="150" class="rule"/>
{"".join(typed)}
</g>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="{EDGE}"/>
</svg>
"""


def card_footer(cfg):
    W, H = 920, 150
    f = cfg["footer"]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(f["lead"])} {esc(f["line"])}">
<title>{esc(f["lead"])} {esc(f["line"])}</title>
<defs><linearGradient id="top" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000"/><stop offset=".75" stop-color="#000" stop-opacity="0"/></linearGradient>
<radialGradient id="shade" cx=".5" cy=".62" r=".5"><stop offset="0" stop-color="#000" stop-opacity=".85"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>
<filter id="glow" x="-10%" y="-60%" width="120%" height="220%"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<clipPath id="clip"><rect width="{W}" height="{H}" rx="14"/></clipPath><style>{CSS}</style></defs>
<g clip-path="url(#clip)"><rect width="{W}" height="{H}" fill="#000"/>{rain(0, W, H, seed=9, opacity=0.9, trail=(8, 14), density=0.9)}<rect width="{W}" height="{H}" fill="url(#top)"/><rect width="{W}" height="{H}" fill="url(#shade)"/>
<text x="{W / 2}" y="76" text-anchor="middle" style="font-size:13px;letter-spacing:3px;fill:{DIM}">{esc(f["lead"].upper())}</text>
<text x="{W / 2}" y="108" text-anchor="middle" filter="url(#glow)" style="font-size:22px;font-weight:700;fill:{ACC}">{esc(f["line"])}<tspan class="cur" fill="{ACC}"> _</tspan></text></g>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="{EDGE}"/>
</svg>
"""



# ----------------------------------------------------------------------------
# extra cards
# ----------------------------------------------------------------------------
def chip(x, y, text, color=ACC, fs=10.5, pad=8, h=18):
    w = tw(text, fs) + 2 * pad
    svg = (
        f'<rect x="{x:.1f}" y="{y - h + 5}" width="{w:.1f}" height="{h}" rx="5" fill="{color}" fill-opacity=".10" stroke="{color}" stroke-opacity=".6"/>'
        f'<text x="{x + w / 2:.1f}" y="{y}" text-anchor="middle" style="font-size:{fs}px;fill:{color}">{esc(text)}</text>'
    )
    return svg, w


def prompt(x, y, cmd):
    return f'<text x="{x}" y="{y}" class="k">$</text><text x="{x + 16}" y="{y}" class="t">{esc(cmd)}</text>'


def cursor_line(x, y):
    return f'<text x="{x}" y="{y}" class="k">$</text><rect class="cur" x="{x + 16}" y="{y - 11}" width="8" height="14" fill="{ACC}"/>'


def finish(W, H, title, label, body, seed, rain_op=0.14, defs_extra=""):
    return window(W, H, title, label, "\n".join(body), defs_extra=defs_extra, underlay=rain(0, W, H, seed=seed, opacity=rain_op, density=0.7))


def get_projects(cfg, stats):
    """Pinned repos from GitHub (stats.json), minus excluded, capped; text overrides come from the config."""
    out = []
    for r in stats["pinned"]:
        if r["name"] in cfg.get("project_exclude", []):
            continue
        o = cfg["projects"].get(r["name"], {})
        out.append({"name": r["name"], "lang": r["lang"].replace("Jupyter Notebook", "Jupyter") or "n/a",
                    "status": o.get("status", "PINNED"), "desc": o.get("desc") or r["desc"] or "Pinned repository."})
    return out[: cfg.get("max_projects", 5)]


def card_projects(cfg, stats):
    W, X0, X1 = 920, 28, 892
    projects = get_projects(cfg, stats)
    body, y, d = [prompt(X0, 72, "ps aux --pinned")], 112, 0.0
    for i, p in enumerate(projects, 1):
        d += 0.12
        sw_, lw_ = tw(p["status"], 10.5) + 16, tw(p["lang"], 10.5) + 16
        c1, _ = chip(X1 - sw_, y, p["status"], ACC)
        c2, _ = chip(X1 - sw_ - 8 - lw_, y, p["lang"], ACC2)
        body.append(
            f'<g class="ln" style="animation-delay:{d:.2f}s"><text x="{X0}" y="{y}" class="dim">{i:02d}</text>'
            f'<text x="{X0 + 30}" y="{y}" style="font-size:13.5px;font-weight:700;fill:{ACC2}">{esc(p["name"])}</text>{c1}{c2}'
            f'<text x="{X0 + 30}" y="{y + 21}" style="font-size:11.5px;fill:{TXT};fill-opacity:.72">{esc(p["desc"])}</text>'
            f'<line x1="{X0}" y1="{y + 36}" x2="{X1}" y2="{y + 36}" class="rule"/></g>'
        )
        y += 56
    body.append(cursor_line(X0, y + 4))
    return finish(W, y + 34, "projects.log", f"{len(projects)} pinned", body, seed=21)


def card_log(cfg, stats):
    W, X0, X1 = 920, 28, 892
    body, y, d = [prompt(X0, 72, "gh pr list --author @me --state merged")], 116, 0.0
    log = stats["log"]
    gx = X0 + 8
    body.append(f'<line x1="{gx}" y1="{y - 4}" x2="{gx}" y2="{y - 4 + 62 * (len(log) - 1) + 30}" stroke="{ACC}" stroke-opacity=".45" stroke-width="1.5" stroke-dasharray="3 4"/>')
    for e in log:
        d += 0.15
        c, cw = chip(X0 + 90, y + 24, e["repo"], ACC2)
        body.append(
            f'<g class="ln" style="animation-delay:{d:.2f}s"><circle cx="{gx}" cy="{y - 4}" r="7" fill="{ACC}" fill-opacity=".15"/><circle cx="{gx}" cy="{y - 4}" r="3.5" fill="{ACC}"/>'
            f'<text x="{X0 + 30}" y="{y}" class="dim" style="font-size:12.5px">#{e["num"]}</text>'
            f'<text x="{X0 + 90}" y="{y}" class="t" style="font-size:13.5px">{esc(e["title"])}</text>{c}'
            f'<text x="{X0 + 90 + cw + 12:.1f}" y="{y + 24}" class="dim">merged {esc(e["date"])}</text></g>'
        )
        y += 62
    body.append(cursor_line(X0, y + 6))
    return finish(W, y + 38, "gh pr list", f"{len(log)} merged", body, seed=22)


def card_pipeline(cfg):
    pl = cfg["pipeline"]
    W, H = 920, 372
    n = len(pl["nodes"])
    nw, gap, left, top, nh = 184, 48, 22, 96, 84
    gap = (W - 2 * left - n * nw) / (n - 1)
    xs = [left + i * (nw + gap) for i in range(n)]
    ymid = top + nh / 2
    x_start, x_end = xs[0], xs[-1] + nw
    cyc = 6.0
    body = [prompt(28, 72, f"trace --pipeline {pl['title']}")]
    for i, nd in enumerate(pl["nodes"]):
        delay = (xs[i] + nw / 2 - x_start) / (x_end - x_start) * cyc
        lines = "".join(f'<text x="{xs[i] + nw / 2:.1f}" y="{top + 50 + j * 16}" text-anchor="middle" style="font-size:11px;fill:{TXT};fill-opacity:.8">{esc(l)}</text>' for j, l in enumerate(nd["l"]))
        body.append(
            f'<rect class="nd" style="animation-delay:{delay:.2f}s" x="{xs[i]:.1f}" y="{top}" width="{nw}" height="{nh}" rx="9" fill="{ACC}" fill-opacity=".08" stroke="{ACC}" stroke-opacity=".5"/>'
            f'<text x="{xs[i] + nw / 2:.1f}" y="{top + 28}" text-anchor="middle" style="font-size:12px;font-weight:700;letter-spacing:1px;fill:{ACC2}">{esc(nd["t"])}</text>{lines}'
        )
        if i < n - 1:
            x1_, x2_ = xs[i] + nw + 4, xs[i + 1] - 4
            body.append(f'<line x1="{x1_:.1f}" y1="{ymid}" x2="{x2_ - 5:.1f}" y2="{ymid}" stroke="{ACC}" stroke-opacity=".55" stroke-dasharray="3 4"/><polygon points="{x2_:.1f},{ymid} {x2_ - 7:.1f},{ymid - 4} {x2_ - 7:.1f},{ymid + 4}" fill="{ACC}" fill-opacity=".7"/>')
    # packet + trail
    for k, (r, op) in enumerate(((3, .25), (4, .45), (5.5, 1))):
        body.append(f'<circle r="{r}" fill="{HEAD}" fill-opacity="{op}" filter="url(#pk)"><animateMotion dur="{cyc}s" begin="{-k * .12:.2f}s" repeatCount="indefinite" path="M{x_start:.1f} {ymid} H{x_end:.1f}"/></circle>')
    by = top + nh + 30
    for j, label in enumerate(pl["bars"]):
        y0 = by + j * 44
        body.append(
            f'<rect class="mr" x="{left}" y="{y0}" width="{W - 2 * left}" height="30" rx="7" fill="{ACC}" fill-opacity="{.07 if j == 0 else .04}" stroke="{ACC}" stroke-opacity=".6"/>'
            f'<text x="{W / 2}" y="{y0 + 19}" text-anchor="middle" style="font-size:11.5px;font-weight:700;letter-spacing:2px;fill:{ACC2}">{esc(label)}</text>'
        )
    cx, cy_ = left, by + 2 * 44 + 18
    for t in pl["chips"]:
        c, w = chip(cx, cy_, t, ACC)
        body.append(c)
        cx += w + 10
    glow = '<filter id="pk" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
    return finish(W, H, "pipeline.trace", pl["title"], body, seed=23, rain_op=0.12, defs_extra=glow)


def card_now(cfg):
    W, X0 = 920, 28
    body, y, d = [prompt(X0, 72, "cat now.txt")], 112, 0.0
    cw = 8.4  # 14px monospace advance
    kw = max(len(k) for k, _ in cfg["now"])
    for k, v in cfg["now"]:
        d += 0.18
        if isinstance(v, list):
            parts = [f'<tspan fill="{DIM}">[</tspan>']
            for i, it in enumerate(v):
                parts.append(f'<tspan fill="{TXT}">"{esc(it)}"</tspan>')
                if i < len(v) - 1:
                    parts.append(f'<tspan fill="{DIM}">, </tspan>')
            parts.append(f'<tspan fill="{DIM}">]</tspan>')
            val = "".join(parts)
        else:
            val = f'<tspan fill="{TXT}">"{esc(v)}"</tspan>'
        body.append(
            f'<g class="ln" style="animation-delay:{d:.2f}s"><text x="{X0}" y="{y}" style="font-size:14px;fill:{ACC};font-weight:600" xml:space="preserve">{esc(k)}</text>'
            f'<text x="{X0 + (kw + 1) * cw:.1f}" y="{y}" style="font-size:14px;fill:{DIM}">=</text>'
            f'<text x="{X0 + (kw + 3) * cw:.1f}" y="{y}" style="font-size:14px" xml:space="preserve">{val}</text></g>'
        )
        y += 34
    body.append(cursor_line(X0, y + 10))
    return finish(W, y + 44, "now.txt", "status: online", body, seed=24)


def card_langs(stats):
    W, X0, X1 = 920, 28, 892
    langs = list(stats["langs"].items())
    total, mx = sum(v for _, v in langs), max(v for _, v in langs)
    body, y, d = [prompt(X0, 72, "./decode --languages")], 112, 0.0
    bx0, bx1, cell, gap = X0 + 150, X1 - 110, 8, 3
    ncell = int((bx1 - bx0) // (cell + gap))
    for name, v in langs:
        d += 0.12
        fill = max(1, round(ncell * v / mx))
        cells = "".join(
            f'<rect x="{bx0 + i * (cell + gap)}" y="{y - 11}" width="{cell}" height="14" rx="1.5" fill="{HEAD if i == fill - 1 else ACC}" fill-opacity="{0.35 + 0.65 * (i + 1) / fill:.2f}"/>'
            for i in range(fill)
        )
        track = f'<line x1="{bx0}" y1="{y - 4}" x2="{bx1}" y2="{y - 4}" stroke="{EDGE}" stroke-width="1" stroke-dasharray="1 3"/>'
        body.append(
            f'<g style="animation-delay:{d:.2f}s" class="ln"><text x="{X0}" y="{y}" class="t" style="font-size:13px">{esc(name)}</text>{track}'
            f'<g class="gr" style="animation-delay:{d:.2f}s">{cells}</g>'
            f'<text x="{X1}" y="{y}" text-anchor="end" class="n">{round(100 * v / total)}%</text>'
            f'<text x="{X1 - 48}" y="{y}" text-anchor="end" class="dim">{v} repos</text></g>'
        )
        y += 30
    y += 8
    body.append(f'<text x="{X0}" y="{y}" class="dim">{total} original repos, grouped by primary language (forks excluded)</text>')
    body.append(cursor_line(X0, y + 32))
    return finish(W, y + 62, "decode.sh", "languages", body, seed=25)


def card_radar(cfg):
    import math

    W = 920
    rd = cfg["radar"]
    n = len(rd)
    cx, cy, R = 250, 236, 118
    ang = lambda i: -math.pi / 2 + 2 * math.pi * i / n
    pt = lambda i, r: (cx + r * math.cos(ang(i)), cy + r * math.sin(ang(i)))
    body = [prompt(28, 72, "./scan --skills")]
    for k in (0.25, 0.5, 0.75, 1.0):
        body.append(f'<polygon points="{" ".join("%.1f,%.1f" % pt(i, R * k) for i in range(n))}" fill="none" stroke="{EDGE}" stroke-width="1"/>')
    for i in range(n):
        x, y = pt(i, R)
        body.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" stroke="{EDGE}" stroke-width="1"/>')
    # sweep (wedge trails behind a leading line)
    a0, a1 = math.radians(-140), math.radians(-90)
    p0 = (cx + R * math.cos(a0), cy + R * math.sin(a0))
    p1 = (cx + R * math.cos(a1), cy + R * math.sin(a1))
    body.append(
        f'<g class="sw" style="transform-origin:{cx}px {cy}px"><path d="M{cx} {cy} L{p0[0]:.1f} {p0[1]:.1f} A{R} {R} 0 0 1 {p1[0]:.1f} {p1[1]:.1f} Z" fill="{ACC}" fill-opacity=".13"/>'
        f'<line x1="{cx}" y1="{cy}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" stroke="{ACC}" stroke-width="1.6"/></g>'
    )
    poly = [pt(i, R * rd[i]["v"] / 100) for i in range(n)]
    body.append(f'<polygon points="{" ".join("%.1f,%.1f" % q for q in poly)}" fill="{ACC}" fill-opacity=".2" stroke="{ACC}" stroke-width="2" class="ln" style="animation-delay:.3s"/>')
    for q in poly:
        body.append(f'<circle cx="{q[0]:.1f}" cy="{q[1]:.1f}" r="3.5" fill="{HEAD}"/>')
    for i, r_ in enumerate(rd):
        x, y = pt(i, R + 16)
        c = math.cos(ang(i))
        anchor = "start" if c > 0.3 else "end" if c < -0.3 else "middle"
        body.append(f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="{anchor}" style="font-size:10.5px;letter-spacing:1px;fill:{ACC2}">{esc(r_["axis"])}</text>')
    lx, ly = 520, 112
    for i, r_ in enumerate(rd):
        body.append(
            f'<g class="ln" style="animation-delay:{0.2 + i * 0.12:.2f}s"><text x="{lx}" y="{ly}" style="font-size:12px;font-weight:700;letter-spacing:1px;fill:{ACC}">{esc(r_["axis"])}</text>'
            + "".join(f'<text x="{lx}" y="{ly + 16 + j * 14}" style="font-size:11px;fill:{TXT};fill-opacity:.75">{esc(l)}</text>' for j, l in enumerate(textwrap.wrap(r_["ev"], 50)))
            + "</g>"
        )
        ly += 30 + 14 * len(textwrap.wrap(r_["ev"], 50))
    H = max(int(ly) + 12, int(cy + R) + 64)
    return finish(W, H, "skills.scan", "radar", body, seed=26, rain_op=0.1)



def card_boxes(cfg, stats):
    """Contact and GitHub Stats as two separate terminal boxes (their own SVG, outside the README window)."""
    W, G = 920, 16
    lw_ = 484
    rw_ = W - lw_ - G
    ct = cfg["contact"]
    stat = [("Repos", stats["repos"]), ("Contributions (1y)", stats["contributions"]), ("Active days", stats["active_days"]), ("Streak", f'{stats["streak"]} days'), ("Merged PRs", stats["merged_prs"])]
    rows = max(len(ct), len(stat))
    H = 44 + 20 + rows * 24 + 14
    body, d = [], 0.0
    defs = ""
    for n, (bx, bw, title, label) in enumerate(((0, lw_, "contact.json", "reach me"), (lw_ + G, rw_, "git stats", "auto-refresh 6h"))):
        defs += f'<clipPath id="c{n}"><rect x="{bx}" y="0" width="{bw}" height="{H}" rx="14"/></clipPath>'
        body.append(
            f'<g clip-path="url(#c{n})"><rect x="{bx}" y="0" width="{bw}" height="{H}" fill="url(#bg)"/>'
            f'{rain(bx, bx + bw, H, seed=70 + n, opacity=0.3, density=0.8)}'
            f'<rect x="{bx}" width="{bw}" height="38" fill="#000" fill-opacity=".72"/><line x1="{bx}" y1="38" x2="{bx + bw}" y2="38" class="rule"/>'
            f'{lights(bx + 24, 19)}'
            f'<rect x="{bx + 72}" y="8" width="{tw(title, 11) + 24:.0f}" height="22" rx="6" fill="#00ff41" fill-opacity=".10"/>'
            f'<text x="{bx + 84}" y="23" class="dim" fill-opacity="1">{esc(title)}</text>'
            f'<text x="{bx + bw - 20}" y="23" class="dim" text-anchor="end">{esc(label)}</text>'
            f'<rect x="{bx}" y="38" width="{bw}" height="{H - 38}" fill="#000" fill-opacity=".45"/></g>'
            f'<rect x="{bx + .5}" y=".5" width="{bw - 1}" height="{H - 1}" rx="14" fill="none" stroke="{EDGE}"/>'
        )
    yy, pad = 76, 20
    for it in ct:
        d += 0.08
        icon = logo(it["icon"], pad, yy - 11, 14)[0] if it["icon"] in ICONS else mono(it["icon"], pad, yy - 11, 14)
        body.append(f'<g class="ln" style="animation-delay:{d:.2f}s">{icon}</g>')
        body.append(kv(it["name"], it["value"], yy, d, pad + 22, lw_ - pad))
        yy += 24
    yy, rx0 = 76, lw_ + G
    for k, v in stat:
        d += 0.08
        body.append(kv(k, v, yy, d, rx0 + pad, W - pad, vclass="n"))
        yy += 24
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="contact and github stats">
<title>contact and github stats</title>
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{BG1}"/><stop offset="1" stop-color="{BG2}"/></linearGradient>{defs}<style>{CSS}</style></defs>
{"".join(body)}
</svg>
"""


def frame_pacman(src, stats):
    """Wrap a pacman-contribution-graph SVG in a terminal window like the other cards.

    Drops the month labels and the full-size black background, crops the canvas to the grid
    (removing the empty strips above and below), and nests the graph, animations intact, in a window.
    """
    s = Path(src).read_text()
    s = re.sub(r"<text\b[^>]*>[^<]*</text>", "", s)  # month labels
    s = re.sub(r'<rect width="100%" height="100%"[^>]*/>', "", s, count=1)  # black backdrop
    xs, ys = [], []
    for attrs in re.findall(r"<rect\b([^>]*)>", s):
        d = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        if "x" in d and "y" in d:
            x, y = float(d["x"]), float(d["y"])
            xs += [x, x + float(d.get("width", 0))]
            ys += [y, y + float(d.get("height", 0))]
    m = 4
    vx, vy, vw, vh = min(xs) - m, min(ys) - m, max(xs) - min(xs) + 2 * m, max(ys) - min(ys) + 2 * m
    inner = re.sub(r"^\s*<svg\b[^>]*>", "", s, count=1)
    inner = re.sub(r"</svg>\s*$", "", inner)

    W, X0 = 920, 28
    gx, gw = X0, W - 2 * X0
    gh = gw * vh / vw
    gy = 96
    body = [prompt(X0, 72, "./pacman --eat contributions.log")]
    body.append(f'<rect x="{gx - 10}" y="{gy - 10}" width="{gw + 20}" height="{gh + 20:.1f}" rx="8" fill="#000" fill-opacity=".62"/>')
    body.append(f'<svg x="{gx}" y="{gy}" width="{gw}" height="{gh:.1f}" viewBox="{vx:g} {vy:g} {vw:g} {vh:g}" preserveAspectRatio="xMidYMid meet">{inner}</svg>')
    ly = gy + gh + 36
    body.append(f'<text x="{X0}" y="{ly:.1f}" class="dim">{esc(stats["contributions"])} contributions in the last year</text>')
    body.append(f'<text x="{W - X0}" y="{ly:.1f}" class="dim" text-anchor="end">redrawn every 12h</text>')
    H = int(ly + 22)
    Path(src).write_text(gap(window(W, H, "contributions.log", "pac-man", "\n".join(body), underlay=rain(0, W, H, seed=27, opacity=0.18, density=0.7))))


# ----------------------------------------------------------------------------
# live text blocks (hybrid README): rewritten between <!--START_X--> / <!--END_X--> markers
# ----------------------------------------------------------------------------
def text_profile(cfg):
    kw = max(len(k) for k, _ in cfg["fields"]) + 2
    lines = [cfg["handle"], "-" * 60]
    lines += [f"{k:<{kw}}{v}" for k, v in cfg["fields"]]
    lines += ["", "About"]
    paras = cfg["about"] if isinstance(cfg["about"], list) else [cfg["about"]]
    for i, para in enumerate(paras):
        lines += ["  " + ln for ln in textwrap.wrap(para, 74)]
        if i < len(paras) - 1:
            lines.append("")
    return "```text\n" + "\n".join(lines) + "\n```"


def text_contact_stats(cfg, stats):
    contact = "\n".join(f"- **{it['name']}** [{it['value']}]({it['url']})" for it in cfg["contact"])
    rows = [("repos", stats["repos"]), ("contributions", f'{stats["contributions"]} (1y)'), ("active days", stats["active_days"]),
            ("streak", f'{stats["streak"]} days (best {stats["best_streak"]})'), ("merged PRs", stats["merged_prs"])]
    kw = max(len(k) for k, _ in rows) + 2
    stat = "\n".join(f"{k:<{kw}}{v}" for k, v in rows)
    return (
        "<table>\n<tr>\n<td valign=\"top\" width=\"58%\">\n\n**contact**\n\n" + contact +
        "\n\n</td>\n<td valign=\"top\">\n\n**github stats**\n\n```text\n" + stat + "\n```\n\n</td>\n</tr>\n</table>"
    )


def text_prs(stats):
    rows = ["| PR | merged | repo | title |", "|---|---|---|---|"]
    for e in stats["log"]:
        rows.append(f"| [#{e['num']}](https://github.com/{e['repo']}/pull/{e['num']}) | {e['date']} | [{e['repo']}](https://github.com/{e['repo']}) | {e['title']} |")
    return "```text\n$ gh pr list --author @me --state merged\n```\n\n" + "\n".join(rows)


def update_readme(path, blocks):
    txt = path.read_text()
    for name, body in blocks.items():
        pat = re.compile(rf"(<!--START_{name}-->)(.*?)(<!--END_{name}-->)", re.S)
        if not pat.search(txt):
            continue
        txt = pat.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", txt)
    path.write_text(txt)


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["stats"], help="regenerate only the live stats card (card-boxes.svg)")
    ap.add_argument("--all", action="store_true", help="also write the optional SVG cards (projects, log, pipeline, now, langs, radar)")
    ap.add_argument("--live", action="store_true", help="fetch real stats (needs GH_TOKEN)")
    ap.add_argument("--out", default=str(ROOT / "assets"))
    ap.add_argument("--frame-pacman", metavar="SVG", help="box a pacman-contribution-graph SVG in place, then exit")
    a = ap.parse_args()

    cfg = json.loads((ROOT / "termcard.config.json").read_text())
    stats = json.loads((ROOT / "stats.json").read_text())
    if a.frame_pacman:
        frame_pacman(a.frame_pacman, stats)
        print("framed", a.frame_pacman)
        return
    if a.live:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            raise SystemExit("--live needs GH_TOKEN")
        stats = fetch_live_stats(cfg["login"], token)
        (ROOT / "stats.json").write_text(json.dumps(stats, indent=2) + "\n")

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.only == "stats":
        (out / "card-boxes.svg").write_text(gap(card_boxes(cfg, stats)))
        print("refreshed live stats card only")
        return
    (out / "card-skills.svg").write_text(gap(card_skills(cfg)))
    (out / "card-banner.svg").write_text(gap(card_banner(cfg)))
    (out / "card-footer.svg").write_text(reveal(card_footer(cfg)))
    (out / "card-profile.svg").write_text(gap(card_profile(cfg, stats)))
    (out / "card-boxes.svg").write_text(gap(card_boxes(cfg, stats)))
    if a.all:
        (out / "card-projects.svg").write_text(gap(card_projects(cfg, stats)))
        (out / "card-log.svg").write_text(gap(card_log(cfg, stats)))
        (out / "card-pipeline.svg").write_text(gap(card_pipeline(cfg)))
        (out / "card-now.svg").write_text(gap(card_now(cfg)))
        (out / "card-langs.svg").write_text(gap(card_langs(stats)))
        (out / "card-radar.svg").write_text(gap(card_radar(cfg)))
    update_readme(ROOT / "README.md", {"PROFILE": text_profile(cfg), "CONTACT_STATS": text_contact_stats(cfg, stats), "PRS": text_prs(stats)})
    print("wrote cards to", out, "and refreshed README text blocks")


if __name__ == "__main__":
    main()
