#!/usr/bin/env python3
"""Generate XueMei04 profile README cards from real GitHub data.

Outputs:
  assets/card.svg           neofetch-style card with halftone hero art
  assets/contributions.svg  pink contribution graph (last year)

Data sources (all real, nothing invented):
  - REST API: user, public repos, per-repo language bytes
  - GraphQL contributionCalendar when GITHUB_TOKEN is available,
    otherwise the public github.com/users/<login>/contributions fragment
"""
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html import escape

LOGIN = "XueMei04"
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
ROOT = os.path.dirname(os.path.abspath(__file__))


def http(url, data=None, headers=None):
    h = {"User-Agent": "xuemei-profile-generator", "Accept": "application/vnd.github+json"}
    if TOKEN:
        h["Authorization"] = f"Bearer {TOKEN}"
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def rest(path):
    return json.loads(http(f"https://api.github.com{path}"))


def fetch_contributions_graphql():
    if not TOKEN:
        return None
    query = {
        "query": """
        query($login: String!) {
          user(login: $login) {
            contributionsCollection {
              contributionCalendar {
                totalContributions
                weeks { contributionDays { date contributionCount contributionLevel weekday } }
              }
            }
          }
        }""",
        "variables": {"login": LOGIN},
    }
    try:
        body = http(
            "https://api.github.com/graphql",
            data=json.dumps(query).encode(),
            headers={"Content-Type": "application/json"},
        )
        cal = json.loads(body)["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    except Exception as e:  # fall back to public fragment
        print(f"GraphQL contributions failed ({e}); falling back to public fragment", file=sys.stderr)
        return None
    levels = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
              "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
    days = []
    for week in cal["weeks"]:
        for d in week["contributionDays"]:
            days.append({
                "date": date.fromisoformat(d["date"]),
                "count": d["contributionCount"],
                "level": levels.get(d["contributionLevel"], 0),
            })
    days.sort(key=lambda d: d["date"])
    return days


def fetch_contributions_html():
    html = http(f"https://github.com/users/{LOGIN}/contributions",
                headers={"Accept": "text/html"})
    cells = {}
    for m in re.finditer(r'data-date="(\d{4}-\d{2}-\d{2})" id="(contribution-day-component-[^"]+)" data-level="(\d)"', html):
        cells[m.group(2)] = {"date": date.fromisoformat(m.group(1)),
                              "level": int(m.group(3)), "count": 0}
    for m in re.finditer(r'for="(contribution-day-component-[^"]+)"[^>]*>([^<]+)</tool-tip>', html):
        cell = cells.get(m.group(1))
        if not cell:
            continue
        text = m.group(2).strip()
        num = re.match(r"([\d,]+) contributions? on", text)
        cell["count"] = int(num.group(1).replace(",", "")) if num else 0
    days = sorted(cells.values(), key=lambda d: d["date"])
    if not days:
        raise RuntimeError("no contribution cells parsed from public fragment")
    return days


def streaks(days):
    by_date = {d["date"]: d["count"] for d in days}
    today = max(by_date) if by_date else date.today()
    # current streak: count back from today (or yesterday if today is empty)
    cur, d = 0, today
    if by_date.get(d, 0) == 0:
        d -= timedelta(days=1)
    while by_date.get(d, 0) > 0:
        cur += 1
        d -= timedelta(days=1)
    best = run = 0
    for day in sorted(by_date):
        run = run + 1 if by_date[day] > 0 else 0
        best = max(best, run)
    this_week = sum(c for dt, c in by_date.items() if today - timedelta(days=6) <= dt <= today)
    busiest = max(days, key=lambda x: x["count"]) if days else None
    return cur, best, this_week, busiest


def uptime(created):
    today = datetime.now(timezone.utc).date()
    years = today.year - created.year - ((today.month, today.day) < (created.month, created.day))
    anchor = date(created.year + years, created.month, created.day)
    months = (today.year - anchor.year) * 12 + today.month - anchor.month
    if today.day < anchor.day:
        months -= 1
    anchor2 = date(anchor.year + (anchor.month - 1 + months) // 12,
                   (anchor.month - 1 + months) % 12 + 1, anchor.day)
    days = (today - anchor2).days
    parts = []
    if years:
        parts.append(f"{years} year{'s' if years != 1 else ''}")
    if months:
        parts.append(f"{months} month{'s' if months != 1 else ''}")
    parts.append(f"{days} day{'s' if days != 1 else ''}")
    return ", ".join(parts)


def halftone_circles(img_path, x0, y0, w, h, cols=150):
    """Full character, head to shoes, nothing cropped.

    Segment the whole figure from the full original image, crop to the
    alpha bounding box (background only, never the character), then fit
    that box *inside* the panel with padding (contain, not cover).
    """
    from PIL import Image, ImageEnhance, ImageFilter
    img = Image.open(img_path).convert("RGB")
    alpha = None
    try:
        from rembg import new_session, remove
        cutout = remove(img, session=new_session("isnet-anime"))
        alpha = cutout.split()[-1]
        print("background removed with rembg isnet-anime (full figure)")
    except Exception as e:
        print(f"rembg unavailable ({e}); halftone keeps background", file=sys.stderr)
    if alpha is not None:
        bbox = alpha.point(lambda a: 255 if a >= 150 else 0).getbbox()
        if bbox:
            pad = int(0.02 * max(img.size))
            bbox = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                    min(img.size[0], bbox[2] + pad), min(img.size[1], bbox[3] + pad))
            img, alpha = img.crop(bbox), alpha.crop(bbox)
            print(f"character bbox {bbox} of full image; figure kept whole")
    rows = max(1, round(cols * img.size[1] / img.size[0]))
    small = img.resize((cols, rows), Image.LANCZOS)
    small = ImageEnhance.Color(small).enhance(1.35)
    small = ImageEnhance.Contrast(small).enhance(1.08)
    small = small.filter(ImageFilter.UnsharpMask(radius=2, percent=80))
    px = small.load()
    a_small = alpha.resize((cols, rows), Image.LANCZOS) if alpha is not None else None
    apx = a_small.load() if a_small is not None else None
    keep = [[True] * cols for _ in range(rows)]
    if apx is not None:
        # Strict threshold + erosion (a dot needs solid neighbours) kills
        # the pale city-glow fringe above her shoulder without touching
        # the solid character. Largest component only, as before.
        solid = [[apx[c, r] >= 180 for c in range(cols)] for r in range(rows)]
        eroded = [[False] * cols for _ in range(rows)]
        for r in range(rows):
            for c in range(cols):
                if not solid[r][c]:
                    continue
                n = sum(1 for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                        if 0 <= r + dr < rows and 0 <= c + dc < cols
                        and solid[r + dr][c + dc])
                eroded[r][c] = n >= 5
        seen = [[False] * cols for _ in range(rows)]
        comps = []
        for r0 in range(rows):
            for c0 in range(cols):
                if seen[r0][c0] or not eroded[r0][c0]:
                    continue
                stack, comp = [(r0, c0)], []
                seen[r0][c0] = True
                while stack:
                    r, c = stack.pop()
                    comp.append((r, c))
                    for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nr, nc = r + dr, c + dc
                        if 0 <= nr < rows and 0 <= nc < cols and not seen[nr][nc] \
                                and eroded[nr][nc]:
                            seen[nr][nc] = True
                            stack.append((nr, nc))
                comps.append(comp)
        # Keep every substantial component (shoe/sleeve can disconnect
        # from the torso under erosion); drop only tiny bg fragments.
        biggest = max((len(c) for c in comps), default=0)
        keep = [[False] * cols for _ in range(rows)]
        for comp in comps:
            if len(comp) >= max(15, biggest * 0.003):
                for r, c in comp:
                    keep[r][c] = True
    # contain-fit inside panel with breathing room
    cell = min(w / cols, h / rows)
    ox = x0 + (w - cell * cols) / 2
    oy = y0 + (h - cell * rows) / 2
    out = []
    for r in range(rows):
        for c in range(cols):
            if not keep[r][c]:
                continue
            red, green, blue = px[c, r]
            bright = (0.299 * red + 0.587 * green + 0.114 * blue) / 255.0
            if bright > 0.99:
                continue
            radius = cell * 0.52 * (1.0 - bright ** 1.5) + 0.30
            cx, cy = ox + (c + 0.5) * cell, oy + (r + 0.5) * cell
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.2f}" '
                       f'fill="rgb({red},{green},{blue})"/>')
    print(f"halftone: {cols}x{rows} grid, {len(out)} dots, cell {cell:.2f}px")
    return "\n".join(out)


def render_card(stats):
    W, H = 1080, 700
    lines = [
        ("OS", "Android · ColorOS"),
        ("Host", f"github.com/{LOGIN}"),
        ("Uptime", stats["uptime"]),
        ("Shell", "Rust · Kotlin"),
        ("Languages", stats["languages"]),
        ("Focus", "Shenime · Android"),
        ("", "Security research"),
        ("Contact", "pradaxca@pradaxca.cyou"),
        ("", ""),
        ("Repos", f"{stats['original']} original · {stats['public']} public"),
        ("Stars", f"★ {stats['stars']:,}"),
        ("Followers", f"{stats['followers']:,}"),
        ("Contrib", f"{stats['contrib_total']:,} in the last year"),
        ("Streak", f"{stats['streak']} days · best {stats['best']}"),
        ("This week", f"{stats['this_week']} contributions"),
        ("Mood", "(・ω・) building things"),
    ]
    text = []
    tx, label_w, y = 496, 138, 140
    text.append(f'<text x="{tx}" y="{y - 38}" class="title">{LOGIN}</text>'
                f'<text x="{tx + 132}" y="{y - 38}" class="at">@github</text>'
                f'<text x="{tx + 232}" y="{y - 38}" class="spark">✦</text>')
    text.append(f'<text x="{tx}" y="{y - 14}" class="dim">-----------</text>')
    for label, value in lines:
        if label or value:
            text.append(f'<text x="{tx}" y="{y}" class="label">{escape(label)}</text>'
                        f'<text x="{tx + label_w}" y="{y}" class="value">{escape(value)}</text>')
        y += 31
    swatches = ["#f6a8c9", "#ee8fb8", "#e56aa4", "#d94f92",
                "#c93a7e", "#a83a72", "#7c3aed", "#5b21b6"]
    sx = tx
    for color in swatches:
        text.append(f'<rect x="{sx}" y="{y + 6}" width="44" height="20" rx="6" fill="{color}"/>')
        sx += 52
    text.append(f'<text x="{tx}" y="{y + 62}" class="prompt">{LOGIN}@github:~$</text>')
    circles = halftone_circles(os.path.join(ROOT, "assets", "hero-full.jpg"),
                               36, 88, 424, 552)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<style>
  .win {{ fill: #fff8fb; stroke: #f0d7e4; }}
  .wtitle {{ font: 19px ui-monospace, Menlo, Consolas, monospace; fill: #9a7b8c; }}
  .title {{ font: bold 24px ui-monospace, Menlo, Consolas, monospace; fill: #c93a7e; }}
  .at {{ font: bold 24px ui-monospace, Menlo, Consolas, monospace; fill: #5b21b6; }}
  .spark {{ font: 20px sans-serif; fill: #e56aa4; }}
  .dim {{ font: 20px ui-monospace, Menlo, Consolas, monospace; fill: #d8b7c9; }}
  .label {{ font: bold 20px ui-monospace, Menlo, Consolas, monospace; fill: #c04a7a; }}
  .value {{ font: 20px ui-monospace, Menlo, Consolas, monospace; fill: #3d2c36; }}
  .prompt {{ font: bold 20px ui-monospace, Menlo, Consolas, monospace; fill: #a83a72; }}
</style>
<rect class="win" x="1" y="1" width="{W - 2}" height="{H - 2}" rx="18"/>
<circle cx="34" cy="34" r="9" fill="#f6a8c9"/><circle cx="62" cy="34" r="9" fill="#f9cf8e"/><circle cx="90" cy="34" r="9" fill="#9fe3b8"/>
<text class="wtitle" x="{W // 2}" y="41" text-anchor="middle">{LOGIN}@github: ~ — neofetch</text>
<g fill="#d98bb4"><circle cx="{W - 44}" cy="38" r="8"/><circle cx="{W - 58}" cy="26" r="4.5"/><circle cx="{W - 46}" cy="22" r="4.5"/><circle cx="{W - 34}" cy="26" r="4.5"/></g>
{circles}
{chr(10).join(text)}
<g fill="#f2c4da"><circle cx="{W - 70}" cy="{H - 34}" r="7"/><circle cx="{W - 82}" cy="{H - 46}" r="4"/><circle cx="{W - 71}" cy="{H - 50}" r="4"/><circle cx="{W - 60}" cy="{H - 46}" r="4"/></g>
</svg>
'''


def render_contributions(days, stats):
    total = sum(d["count"] for d in days)
    first = days[0]["date"]
    # align to Sunday-start weeks
    start = first - timedelta(days=(first.weekday() + 1) % 7)
    last = days[-1]["date"]
    weeks = ((last - start).days // 7) + 1
    cell, gap = 15, 3.5
    step = cell + gap
    gx, gy = 58, 74
    W = int(gx + weeks * step + 30)
    H = 262
    colors = ["#f6e8f0", "#f2c4da", "#e58bb8", "#cf5b97", "#a83a72"]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
             "<style>"
             ".h{font:bold 21px ui-monospace,Menlo,Consolas,monospace;fill:#3d2c36}"
             ".s{font:16px ui-monospace,Menlo,Consolas,monospace;fill:#9a7b8c}"
             ".m{font:14px ui-monospace,Menlo,Consolas,monospace;fill:#b08ba0}"
             ".pink{fill:#c93a7e}"
             "</style>",
             f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16" fill="#fff8fb" stroke="#f0d7e4"/>',
             f'<g fill="#c93a7e"><circle cx="36" cy="40" r="7"/><circle cx="25" cy="29" r="4"/>'
             f'<circle cx="36" cy="26" r="4"/><circle cx="47" cy="29" r="4"/></g>',
             f'<text class="h" x="58" y="47">{total:,} contributions in the last year</text>',
             f'<text class="s" x="{W - 30}" y="47" text-anchor="end">streak '
             f'<tspan class="pink">{stats["streak"]}d</tspan> · best '
             f'<tspan class="pink">{stats["best"]}d</tspan></text>']
    seen_months = set()
    for d in days:
        col = (d["date"] - start).days // 7
        row = (d["date"].weekday() + 1) % 7
        x, y = gx + col * step, gy + row * step
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="3.5" '
                     f'fill="{colors[min(d["level"], 4)]}">'
                     f'<title>{d["count"]} contributions on {d["date"].isoformat()}</title></rect>')
        key = (d["date"].year, d["date"].month)
        if d["date"].day <= 7 and key not in seen_months:
            seen_months.add(key)
            parts.append(f'<text class="m" x="{x:.1f}" y="{gy - 10}">{d["date"].strftime("%b")}</text>')
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        parts.append(f'<text class="m" x="{gx - 10}" y="{gy + row * step + 12}" text-anchor="end">{name}</text>')
    busiest = stats["busiest"]
    parts.append(f'<text class="s" x="30" y="{H - 24}">updated {date.today().isoformat()}</text>')
    if busiest and busiest["count"]:
        parts.append(f'<text class="s" x="{W // 2}" y="{H - 24}" text-anchor="middle">busiest day '
                     f'<tspan class="pink">{busiest["date"].strftime("%b %d")} · {busiest["count"]}</tspan> ♡</text>')
    lx = W - 30 - 5 * 20 - 92
    parts.append(f'<text class="s" x="{lx}" y="{H - 24}">less</text>')
    for i, color in enumerate(colors):
        parts.append(f'<rect x="{lx + 46 + i * 20}" y="{H - 38}" width="15" height="15" rx="3.5" fill="{color}"/>')
    parts.append(f'<text class="s" x="{lx + 46 + 5 * 20 + 6}" y="{H - 24}">more</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main():
    user = rest(f"/users/{LOGIN}")
    repos = rest(f"/users/{LOGIN}/repos?per_page=100&type=owner")
    public = [r for r in repos if not r["private"]]
    original = [r for r in public if not r["fork"]]
    lang_bytes = {}
    for repo in original:
        try:
            for lang, n in rest(f"/repos/{repo['full_name']}/languages").items():
                lang_bytes[lang] = lang_bytes.get(lang, 0) + n
        except Exception as e:
            print(f"languages for {repo['full_name']} failed: {e}", file=sys.stderr)
    total_bytes = sum(lang_bytes.values()) or 1
    top = sorted(lang_bytes.items(), key=lambda kv: -kv[1])[:3]
    languages = " · ".join(f"{name} {n * 100 // total_bytes}%" for name, n in top) or "—"

    days = fetch_contributions_graphql() or fetch_contributions_html()
    cur, best, this_week, busiest = streaks(days)
    created = datetime.fromisoformat(user["created_at"].replace("Z", "+00:00")).date()
    stats = {
        "uptime": uptime(created),
        "languages": languages,
        "original": len(original),
        "public": len(public),
        "stars": sum(r["stargazers_count"] for r in public),
        "followers": user["followers"],
        "contrib_total": sum(d["count"] for d in days),
        "streak": cur,
        "best": best,
        "this_week": this_week,
        "busiest": busiest,
    }
    print(json.dumps({k: v for k, v in stats.items() if k != "busiest"}, indent=2))
    os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
    with open(os.path.join(ROOT, "assets", "card.svg"), "w") as f:
        f.write(render_card(stats))
    with open(os.path.join(ROOT, "assets", "contributions.svg"), "w") as f:
        f.write(render_contributions(days, stats))
    print("wrote assets/card.svg and assets/contributions.svg")


if __name__ == "__main__":
    main()
