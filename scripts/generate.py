#!/usr/bin/env python3
"""
Architectural Brutalist GitHub Profile SVG Generator.
Zero external dependencies (Python 3 stdlib only).
Fetches live telemetry from GitHub GraphQL/REST API and renders
matching Dark & Light pure-0px SVGs for GitHub Profile README.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "profile.json"
ASSETS_DIR = ROOT / "assets"

FONT_SANS = "'Helvetica Neue', 'Segoe UI', 'Liberation Sans', Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', 'Cascadia Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', monospace"

THEMES = {
    "dark": {
        "bg": "#060606",
        "surface": "#0E0E0E",
        "surface2": "#161616",
        "border": "#2E2E2E",
        "border_strong": "#F2F2F2",
        "text": "#F5F5F5",
        "muted": "#8A8A8A",
        "subtle": "#4A4A4A",
        "inv_bg": "#F5F5F5",
        "inv_fg": "#060606",
        "hatch": "#1F1F1F",
        "grid_ramp": ["#141414", "#3B3B3B", "#737373", "#BDBDBD", "#F5F5F5"],
        "lang_ramp": ["#F5F5F5", "#B5B5B5", "#787878", "#4A4A4A", "#2E2E2E"],
    },
    "light": {
        "bg": "#F2F1ED",
        "surface": "#EAE8E1",
        "surface2": "#DFDDD4",
        "border": "#BFBDB4",
        "border_strong": "#0B0B0B",
        "text": "#0B0B0B",
        "muted": "#5C5B56",
        "subtle": "#9E9C94",
        "inv_bg": "#0B0B0B",
        "inv_fg": "#F2F1ED",
        "hatch": "#D5D3C9",
        "grid_ramp": ["#E2E0D8", "#B8B6AE", "#7D7C76", "#3D3D3A", "#0B0B0B"],
        "lang_ramp": ["#0B0B0B", "#4A4945", "#7E7D77", "#AEACA4", "#CECCC4"],
    },
}


def esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def fmt_num(n: int) -> str:
    if n >= 10000:
        return f"{n / 1000:.1f}K"
    return f"{n:,}"


def wrap_lines(text: str, max_chars: int, max_lines: int = 2) -> list[str]:
    words = text.strip().split()
    lines: list[str] = []
    cur = ""
    truncated = False
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= max_chars:
            cur = cand
        else:
            if len(lines) + 1 >= max_lines:
                truncated = True
                break
            if cur:
                lines.append(cur)
            cur = w
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if truncated and lines:
        tail = lines[-1]
        if len(tail) > max_chars - 3:
            tail = tail[: max_chars - 3].rstrip()
        lines[-1] = tail + "..."
    return lines or [""]


def compute_streaks(days: list[dict[str, Any]]) -> tuple[int, int, int]:
    """Return (current_streak, max_streak, active_days) from chronological contribution days."""
    if not days:
        return (0, 0, 0)
    max_s = 0
    run = 0
    active = 0
    for d in days:
        c = int(d.get("contributionCount", 0))
        if c > 0:
            active += 1
            run += 1
            if run > max_s:
                max_s = run
        else:
            run = 0

    # Current streak: walk backwards from latest day (allow today == 0 if yesterday > 0)
    cur_s = 0
    idx = len(days) - 1
    if idx >= 0 and int(days[idx].get("contributionCount", 0)) == 0:
        idx -= 1
    while idx >= 0 and int(days[idx].get("contributionCount", 0)) > 0:
        cur_s += 1
        idx -= 1
    return (cur_s, max_s, active)


def fetch_graphql(username: str, featured_name: str, token: str) -> dict[str, Any] | None:
    query = """
    query($login: String!, $repo: String!) {
      user(login: $login) {
        followers { totalCount }
        contributionsCollection {
          totalCommitContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                weekday
              }
            }
          }
        }
        repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false, orderBy: {field: UPDATED_AT, direction: DESC}) {
          totalCount
          nodes {
            name
            stargazerCount
            forkCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name }
              }
            }
          }
        }
        repository(name: $repo) {
          name
          description
          stargazerCount
          forkCount
          primaryLanguage { name }
          latestRelease { tagName }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username, "repo": featured_name}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "pipajalann-brutalist-profile",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        user = (data.get("data") or {}).get("user")
        if not user:
            return None
        cal = user["contributionsCollection"]["contributionCalendar"]
        weeks = cal.get("weeks") or []
        flat_days = [d for w in weeks for d in (w.get("contributionDays") or [])]
        cur_streak, max_streak, active_days = compute_streaks(flat_days)

        repos_data = user["repositories"]
        nodes = repos_data.get("nodes") or []
        total_stars = sum(int(r.get("stargazerCount", 0)) for r in nodes)
        lang_bytes: dict[str, int] = {}
        for r in nodes:
            for edge in (r.get("languages") or {}).get("edges") or []:
                lname = (edge.get("node") or {}).get("name") or ""
                sz = int(edge.get("size", 0))
                if lname and sz > 0:
                    lang_bytes[lname] = lang_bytes.get(lname, 0) + sz

        total_bytes = sum(lang_bytes.values()) or 1
        top_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)[:5]
        languages = [{"name": k, "pct": round(v * 100.0 / total_bytes, 1)} for k, v in top_langs]

        feat = user.get("repository") or {}
        rel = (feat.get("latestRelease") or {}).get("tagName") or ""

        commits_1y = int(user["contributionsCollection"].get("totalCommitContributions", 0))
        restricted = int(user["contributionsCollection"].get("restrictedContributionsCount", 0))

        return {
            "commits": commits_1y + restricted,
            "totalContributions": int(cal.get("totalContributions", 0)),
            "totalStars": total_stars,
            "publicRepos": int(repos_data.get("totalCount", len(nodes))),
            "followers": int((user.get("followers") or {}).get("totalCount", 0)),
            "currentStreak": cur_streak,
            "maxStreak": max_streak,
            "activeDays": active_days,
            "weeks": weeks,
            "languages": languages,
            "featured": {
                "name": feat.get("name") or featured_name,
                "description": feat.get("description") or "",
                "stars": int(feat.get("stargazerCount", 0)),
                "forks": int(feat.get("forkCount", 0)),
                "release": rel,
            },
        }
    except Exception as exc:
        print(f"[warn] GraphQL fetch failed: {exc}", file=sys.stderr)
        return None


def fallback_telemetry(cfg: dict[str, Any]) -> dict[str, Any]:
    """Deterministic clean seed telemetry for offline local previewing."""
    today = dt.datetime.now(dt.timezone.utc).date()
    start = today - dt.timedelta(days=52 * 7 + today.weekday())
    weeks = []
    cur = start
    # Realistic rhythmic architectural activity pattern for offline preview
    pattern = [0, 1, 3, 2, 0, 5, 4, 2, 0, 0, 3, 7, 4, 1, 0, 2, 6, 8, 3, 1, 0, 4, 5, 9, 6, 2, 0, 3]
    idx = 0
    while cur <= today:
        days = []
        for wd in range(7):
            if cur > today:
                break
            c = pattern[idx % len(pattern)] if idx > 220 else (pattern[idx % len(pattern)] if idx % 3 == 0 else 0)
            days.append({"date": cur.isoformat(), "contributionCount": c, "weekday": wd})
            cur += dt.timedelta(days=1)
            idx += 1
        weeks.append({"contributionDays": days})
    flat = [d for w in weeks for d in w["contributionDays"]]
    cur_s, max_s, active_d = compute_streaks(flat)
    total_c = sum(d["contributionCount"] for d in flat)
    feat_cfg = cfg["featuredRepo"]
    return {
        "commits": total_c,
        "totalContributions": total_c,
        "totalStars": 12,
        "publicRepos": 4,
        "followers": 8,
        "currentStreak": cur_s,
        "maxStreak": max_s,
        "activeDays": active_d,
        "weeks": weeks,
        "languages": [
            {"name": "Rust", "pct": 44.2},
            {"name": "QML", "pct": 33.6},
            {"name": "Lua", "pct": 11.4},
            {"name": "Shell", "pct": 7.8},
            {"name": "HTML", "pct": 3.0},
        ],
        "featured": {
            "name": feat_cfg["name"],
            "description": feat_cfg["fallbackDescription"],
            "stars": 12,
            "forks": 2,
            "release": feat_cfg["fallbackRelease"],
        },
    }


def corner_ticks(w: int, h: int, col: str) -> str:
    """Architectural blueprint registration ticks at outer corners."""
    m = 8
    l = 10
    return (
        f'<g fill="none" stroke="{col}" stroke-width="1.5" opacity="0.85">'
        f'<path d="M{m} {m+l} V{m} H{m+l}"/>'
        f'<path d="M{w-m-l} {m} H{w-m} V{m+l}"/>'
        f'<path d="M{m} {h-m-l} V{h-m} H{m+l}"/>'
        f'<path d="M{w-m-l} {h-m} H{w-m} V{h-m-l}"/>'
        f"</g>"
    )


def render_hero(cfg: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 246
    name = esc(cfg["displayName"])
    idx_lbl = esc(cfg["indexLabel"])
    status = esc(cfg["status"])
    tagline = esc(cfg["tagline"])
    meta = cfg.get("meta", [])[:4]

    # Diagonal concrete hatch pattern on right side of hero block
    hatch_id = f"hatch-hero-{theme_name}"
    meta_cells = []
    col_w = (w - 32) / max(1, len(meta))
    for i, item in enumerate(meta):
        x = 16 + i * col_w
        if i > 0:
            meta_cells.append(f'<line x1="{x:.1f}" y1="184" x2="{x:.1f}" y2="230" stroke="{t["border"]}" stroke-width="1"/>')
        meta_cells.append(
            f'<text x="{x + 14:.1f}" y="201" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.2">{esc(item["label"])}</text>'
            f'<text x="{x + 14:.1f}" y="220" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="0.6">{esc(item["value"])}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{name} Brutalist Profile">
  <defs>
    <pattern id="{hatch_id}" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <line x1="0" y1="0" x2="0" y2="10" stroke="{t["hatch"]}" stroke-width="2"/>
    </pattern>
  </defs>
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="16" y="16" width="{w-32}" height="{h-32}" fill="{t["surface"]}" stroke="{t["border_strong"]}" stroke-width="1.5"/>
  {corner_ticks(w, h, t["border_strong"])}

  <!-- Top Structural Header Strip -->
  <rect x="16" y="16" width="{w-32}" height="32" fill="{t["surface2"]}"/>
  <line x1="16" y1="48" x2="{w-16}" y2="48" stroke="{t["border"]}" stroke-width="1"/>
  <text x="30" y="36" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.4">{idx_lbl}</text>
  <rect x="{w-134}" y="23" width="104" height="18" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>
  <rect x="{w-126}" y="29" width="6" height="6" fill="{accent}"/>
  <text x="{w-114}" y="35.5" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="10" font-weight="700" letter-spacing="1">{status}</text>

  <!-- Right Architectural Hatch Column -->
  <rect x="748" y="48" width="136" height="136" fill="url(#{hatch_id})"/>
  <line x1="748" y1="48" x2="748" y2="184" stroke="{t["border"]}" stroke-width="1"/>
  <rect x="770" y="138" width="92" height="24" fill="{t["inv_bg"]}"/>
  <text x="816" y="154" text-anchor="middle" fill="{t["inv_fg"]}" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" letter-spacing="1.2">RAW // 0PX</text>

  <!-- Massive Display Title & Tagline -->
  <rect x="30" y="68" width="6" height="64" fill="{accent}"/>
  <text x="48" y="122" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="56" font-weight="900" letter-spacing="3">{name}</text>
  <text x="30" y="162" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.8">{tagline}</text>

  <!-- Bottom 4-Column Structural Metadata Strip -->
  <line x1="16" y1="184" x2="{w-16}" y2="184" stroke="{t["border"]}" stroke-width="1"/>
  {"".join(meta_cells)}
</svg>
'''


def render_stats(cfg: dict[str, Any], data: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 232

    metrics = [
        ("COMMITS // 1Y", fmt_num(data["commits"]), "LAST 365 DAYS"),
        ("TOTAL STARS", fmt_num(data["totalStars"]), "PUBLIC REPOS"),
        ("PUBLIC REPOS", fmt_num(data["publicRepos"]), "ORIGINAL WORK"),
        ("MAX STREAK", f'{data["maxStreak"]}D', f'CURRENT {data["currentStreak"]}D'),
    ]

    cells = []
    col_w = (w - 32) / 4.0
    for i, (lbl, val, sub) in enumerate(metrics):
        x = 16 + i * col_w
        if i > 0:
            cells.append(f'<line x1="{x:.1f}" y1="48" x2="{x:.1f}" y2="146" stroke="{t["border"]}" stroke-width="1"/>')
        cells.append(
            f'<text x="{x + 18:.1f}" y="70" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.2">{lbl}</text>'
            f'<text x="{x + 18:.1f}" y="114" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="36" font-weight="800" letter-spacing="-0.5">{esc(val)}</text>'
            f'<text x="{x + 18:.1f}" y="134" fill="{t["subtle"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1">{esc(sub)}</text>'
        )

    # Language segmented bar (pure 0px sharp blocks)
    langs = data.get("languages") or [{"name": "Rust", "pct": 100.0}]
    total_pct = sum(l["pct"] for l in langs) or 100.0
    bar_x, bar_y, bar_w, bar_h = 30, 166, w - 60, 14
    segs = []
    legends = []
    cur_x = float(bar_x)
    ramp = [accent] + t["lang_ramp"]

    for i, lang in enumerate(langs[:5]):
        col = ramp[i % len(ramp)]
        seg_w = (lang["pct"] / total_pct) * bar_w
        if i == len(langs[:5]) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        if seg_w > 1.5:
            segs.append(f'<rect x="{cur_x:.1f}" y="{bar_y}" width="{max(1.0, seg_w - 2):.1f}" height="{bar_h}" fill="{col}"/>')
        cur_x += seg_w

        lx = bar_x + i * 168
        legends.append(
            f'<rect x="{lx}" y="194" width="10" height="10" fill="{col}" stroke="{t["border"]}" stroke-width="0.6"/>'
            f'<text x="{lx + 16}" y="203" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">{esc(lang["name"].upper())}</text>'
            f'<text x="{lx + 16 + len(lang["name"]) * 7 + 8}" y="203" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10">{lang["pct"]:.1f}%</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub Telemetry">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="16" y="16" width="{w-32}" height="{h-32}" fill="{t["surface"]}" stroke="{t["border_strong"]}" stroke-width="1.5"/>

  <!-- Top Structural Strip -->
  <rect x="16" y="16" width="{w-32}" height="32" fill="{t["surface2"]}"/>
  <line x1="16" y1="48" x2="{w-16}" y2="48" stroke="{t["border"]}" stroke-width="1"/>
  <text x="30" y="36" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.4">02 // TELEMETRY</text>
  <text x="{w-30}" y="36" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.2">LIVE GITHUB METRICS</text>

  <!-- 4-Column Stat Blocks -->
  {"".join(cells)}

  <!-- Language Distribution Strip -->
  <line x1="16" y1="146" x2="{w-16}" y2="146" stroke="{t["border"]}" stroke-width="1"/>
  <text x="30" y="160" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.2">LANGUAGE DISTRIBUTION</text>
  {"".join(segs)}
  {"".join(legends)}
</svg>
'''


def render_activity(cfg: dict[str, Any], data: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 214
    weeks = (data.get("weeks") or [])[-53:]
    ramp = t["grid_ramp"]

    all_counts = [int(d.get("contributionCount", 0)) for wk in weeks for d in (wk.get("contributionDays") or [])]
    max_c = max(all_counts) if all_counts else 1
    if max_c < 4:
        max_c = 4

    def level(c: int) -> int:
        if c <= 0:
            return 0
        ratio = c / max_c
        if ratio <= 0.25:
            return 1
        if ratio <= 0.50:
            return 2
        if ratio <= 0.78:
            return 3
        return 4

    cell = 12
    gap = 3
    step = cell + gap
    grid_w = len(weeks) * step - gap
    start_x = 58 + max(0, (812 - grid_w) // 2)
    start_y = 64

    squares = []
    month_labels = []
    last_month = ""
    last_label_x = -999
    months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

    for wi, wk in enumerate(weeks):
        x = start_x + wi * step
        days = wk.get("contributionDays") or []
        if days:
            dstr = str(days[0].get("date", ""))
            if len(dstr) >= 7:
                ym = dstr[:7]
                if ym != last_month and wi < len(weeks) - 2 and (x - last_label_x) >= 34:
                    m_idx = int(dstr[5:7]) - 1
                    if 0 <= m_idx < 12:
                        month_labels.append(
                            f'<text x="{x}" y="{start_y - 6}" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="8.5" letter-spacing="0.8">{months[m_idx]}</text>'
                        )
                        last_label_x = x
                    last_month = ym
        for d in days:
            wd = int(d.get("weekday", 0))
            c = int(d.get("contributionCount", 0))
            lv = level(c)
            y = start_y + wd * step
            # Peak intensity gets stark highest ramp; add thin accent dot if today is active
            fill = ramp[lv]
            squares.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="{fill}"/>')

    day_lbls = (
        f'<text x="{start_x - 10}" y="{start_y + 1*step + 9}" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9">MON</text>'
        f'<text x="{start_x - 10}" y="{start_y + 3*step + 9}" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9">WED</text>'
        f'<text x="{start_x - 10}" y="{start_y + 5*step + 9}" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9">FRI</text>'
    )

    legend_boxes = []
    lx0 = w - 168
    for i, col in enumerate(ramp):
        legend_boxes.append(f'<rect x="{lx0 + i*15}" y="177" width="11" height="11" fill="{col}" stroke="{t["border"]}" stroke-width="0.6"/>')

    updated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Contribution Activity Matrix">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="16" y="16" width="{w-32}" height="{h-32}" fill="{t["surface"]}" stroke="{t["border_strong"]}" stroke-width="1.5"/>

  <!-- Top Structural Strip -->
  <rect x="16" y="16" width="{w-32}" height="32" fill="{t["surface2"]}"/>
  <line x1="16" y1="48" x2="{w-16}" y2="48" stroke="{t["border"]}" stroke-width="1"/>
  <text x="30" y="36" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.4">03 // ACTIVITY MATRIX</text>
  <rect x="{w-196}" y="23" width="166" height="18" fill="{t["inv_bg"]}"/>
  <text x="{w-113}" y="35.5" text-anchor="middle" fill="{t["inv_fg"]}" font-family="{FONT_MONO}" font-size="10" font-weight="700" letter-spacing="0.8">{fmt_num(data["totalContributions"])} CONTRIBUTIONS</text>

  <!-- 52-Week Brutalist Grid -->
  {"".join(month_labels)}
  {day_lbls}
  {"".join(squares)}

  <!-- Bottom Footer Strip -->
  <line x1="16" y1="168" x2="{w-16}" y2="168" stroke="{t["border"]}" stroke-width="1"/>
  <rect x="30" y="179" width="6" height="6" fill="{accent}"/>
  <text x="43" y="186" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="10" font-weight="700" letter-spacing="0.8">STREAK: {data["currentStreak"]}D</text>
  <text x="148" y="186" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="0.8">ACTIVE DAYS: {data["activeDays"]}</text>
  <text x="294" y="186" fill="{t["subtle"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="0.8">SYNC {updated}</text>

  <text x="{lx0 - 8}" y="186" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9">LESS</text>
  {"".join(legend_boxes)}
  <text x="{lx0 + 82}" y="186" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9">MORE</text>
</svg>
'''


def render_featured(cfg: dict[str, Any], data: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 198
    fcfg = cfg["featuredRepo"]
    fdata = data.get("featured") or {}

    repo_name = esc(fdata.get("name") or fcfg["name"])
    desc = fdata.get("description") or fcfg["fallbackDescription"]
    desc_lines = wrap_lines(desc, max_chars=74, max_lines=2)
    rel = esc(fdata.get("release") or fcfg["fallbackRelease"])
    stars = fmt_num(int(fdata.get("stars", 0)))
    forks = fmt_num(int(fdata.get("forks", 0)))
    stack = esc(fcfg.get("stack", "RUST · QML · LUA"))
    tags = fcfg.get("tags", [])[:4]

    tag_svg = []
    tx = 30
    for tg in tags:
        tw = len(tg) * 7.2 + 18
        tag_svg.append(
            f'<rect x="{tx:.1f}" y="146" width="{tw:.1f}" height="22" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>'
            f'<text x="{tx + tw/2:.1f}" y="160.5" text-anchor="middle" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700" letter-spacing="0.8">{esc(tg)}</text>'
        )
        tx += tw + 8

    desc_svg = ""
    for i, line in enumerate(desc_lines):
        desc_svg += f'<text x="30" y="{110 + i*17}" fill="{t["muted"]}" font-family="{FONT_SANS}" font-size="13">{esc(line)}</text>'

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Featured Repository {repo_name}">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="16" y="16" width="{w-32}" height="{h-32}" fill="{t["surface"]}" stroke="{t["border_strong"]}" stroke-width="1.5"/>

  <!-- Top Structural Strip -->
  <rect x="16" y="16" width="{w-32}" height="32" fill="{t["surface2"]}"/>
  <line x1="16" y1="48" x2="{w-16}" y2="48" stroke="{t["border"]}" stroke-width="1"/>
  <text x="30" y="36" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.4">04 // FEATURED BUILD</text>
  <rect x="{w-102}" y="23" width="72" height="18" fill="{accent}"/>
  <text x="{w-66}" y="35.5" text-anchor="middle" fill="#FFFFFF" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" letter-spacing="0.8">{rel}</text>

  <!-- Left Dossier -->
  <text x="30" y="86" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="26" font-weight="900" letter-spacing="0.4">{repo_name}</text>
  {desc_svg}
  {"".join(tag_svg)}

  <!-- Right Spec Column -->
  <line x1="654" y1="48" x2="654" y2="182" stroke="{t["border"]}" stroke-width="1"/>
  <text x="672" y="72" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.2">STARS</text>
  <text x="748" y="72" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="12" font-weight="700">{stars}</text>

  <text x="794" y="72" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.2">FORKS</text>
  <text x="866" y="72" text-anchor="end" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="12" font-weight="700">{forks}</text>

  <line x1="654" y1="86" x2="{w-16}" y2="86" stroke="{t["border"]}" stroke-width="1"/>
  <text x="672" y="106" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1.2">PRIMARY STACK</text>
  <text x="672" y="124" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" letter-spacing="0.6">{stack}</text>

  <!-- Inverted Brutalist CTA -->
  <rect x="672" y="142" width="196" height="28" fill="{t["inv_bg"]}"/>
  <text x="770" y="160" text-anchor="middle" fill="{t["inv_fg"]}" font-family="{FONT_MONO}" font-size="10.5" font-weight="800" letter-spacing="1.2">OPEN REPOSITORY ↗</text>
</svg>
'''


def render_stack(cfg: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 212
    groups = cfg.get("stackGroups", [])[:2]

    blocks = []
    mid_x = w // 2  # 450
    blocks.append(f'<line x1="{mid_x}" y1="48" x2="{mid_x}" y2="{h-16}" stroke="{t["border"]}" stroke-width="1"/>')

    for gi, grp in enumerate(groups):
        gx = 16 if gi == 0 else mid_x
        gw = mid_x - 16
        blocks.append(
            f'<text x="{gx + 16}" y="70" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" font-weight="700" letter-spacing="1.2">{esc(grp["title"])}</text>'
        )
        items = grp.get("items", [])[:4]
        cell_w = (gw - 40) / 2.0  # 197px each
        cell_h = 46
        for idx, it in enumerate(items):
            col = idx % 2
            row = idx // 2
            cx = gx + 16 + col * (cell_w + 8)
            cy = 82 + row * (cell_h + 8)
            is_pri = bool(it.get("primary", False))
            blocks.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell_w:.1f}" height="{cell_h}" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>'
            )
            if is_pri:
                blocks.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="4" height="{cell_h}" fill="{accent}"/>')
            tx = cx + (14 if is_pri else 12)
            blocks.append(
                f'<text x="{tx:.1f}" y="{cy + 20:.1f}" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="12" font-weight="800" letter-spacing="0.6">{esc(it["name"])}</text>'
                f'<text x="{tx:.1f}" y="{cy + 36:.1f}" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="0.8">{esc(it["sub"])}</text>'
            )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Tech Stack Matrix">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="16" y="16" width="{w-32}" height="{h-32}" fill="{t["surface"]}" stroke="{t["border_strong"]}" stroke-width="1.5"/>

  <!-- Top Structural Strip -->
  <rect x="16" y="16" width="{w-32}" height="32" fill="{t["surface2"]}"/>
  <line x1="16" y1="48" x2="{w-16}" y2="48" stroke="{t["border"]}" stroke-width="1"/>
  <text x="30" y="36" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.4">05 // STACK MATRIX</text>
  <text x="{w-30}" y="36" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.2">WEB &amp; LINUX ENGINEERING</text>

  {"".join(blocks)}
</svg>
'''


def main() -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    offline = "--offline" in sys.argv
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    data = None
    if not offline and token:
        data = fetch_graphql(cfg["username"], cfg["featuredRepo"]["name"], token)
    if data is None:
        data = fallback_telemetry(cfg)
        print("[info] Generated using offline/fallback telemetry.")
    else:
        print(f"[info] Live telemetry synced for @{cfg['username']}: {data['commits']} commits, {data['totalStars']} stars.")

    for mode in ("dark", "light"):
        (ASSETS_DIR / f"hero-{mode}.svg").write_text(render_hero(cfg, mode), encoding="utf-8")
        (ASSETS_DIR / f"stats-{mode}.svg").write_text(render_stats(cfg, data, mode), encoding="utf-8")
        (ASSETS_DIR / f"activity-{mode}.svg").write_text(render_activity(cfg, data, mode), encoding="utf-8")
        (ASSETS_DIR / f"featured-{mode}.svg").write_text(render_featured(cfg, data, mode), encoding="utf-8")
        (ASSETS_DIR / f"stack-{mode}.svg").write_text(render_stack(cfg, mode), encoding="utf-8")
    print(f"[info] Wrote 10 SVGs to {ASSETS_DIR}")


if __name__ == "__main__":
    main()
