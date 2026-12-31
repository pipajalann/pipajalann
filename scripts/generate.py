#!/usr/bin/env python3
"""
Minimal Architectural Brutalist GitHub Profile SVG Generator.
Zero external dependencies (Python 3 stdlib only).
Generates clean, low-noise pure-0px Dark & Light SVGs:
  - Hero
  - Featured Repository (typographic)
  - Telemetry & Tech Stack
  - Clickable Contact Strip buttons (Instagram / Email / LinkedIn)
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import sys
import urllib.request
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "profile.json"
ASSETS_DIR = ROOT / "assets"

FONT_SANS = "'Helvetica Neue', 'Segoe UI', 'Liberation Sans', Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', 'Cascadia Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', monospace"

THEMES = {
    "dark": {
        "bg": "#080808",
        "surface": "#0E0E0E",
        "border": "#262626",
        "border_outer": "#383838",
        "text": "#F5F5F5",
        "muted": "#8C8C8C",
        "subtle": "#525252",
        "inv_bg": "#F5F5F5",
        "inv_fg": "#080808",
        "lang_ramp": ["#F0F0F0", "#A6A6A6", "#666666", "#3D3D3D"],
    },
    "light": {
        "bg": "#F4F3EF",
        "surface": "#ECEAE3",
        "border": "#D1CFC7",
        "border_outer": "#141414",
        "text": "#0B0B0B",
        "muted": "#5E5D57",
        "subtle": "#9E9C94",
        "inv_bg": "#0B0B0B",
        "inv_fg": "#F4F3EF",
        "lang_ramp": ["#141414", "#575652", "#94928B", "#C8C6BE"],
    },
}


def esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def fmt_num(n: int) -> str:
    if n >= 10000:
        return f"{n / 1000:.1f}K"
    return f"{n:,}"


def truncate_line(text: str, max_chars: int) -> str:
    clean = " ".join(text.strip().split())
    if len(clean) <= max_chars:
        return clean
    cut = clean[: max_chars - 3].rsplit(" ", 1)[0].rstrip(",.-— ")
    return (cut or clean[: max_chars - 3].rstrip()) + "..."


def compute_streaks(days: list[dict[str, Any]]) -> tuple[int, int]:
    """Return (current_streak, max_streak) from chronological contribution days."""
    if not days:
        return (0, 0)
    max_s = 0
    run = 0
    for d in days:
        if int(d.get("contributionCount", 0)) > 0:
            run += 1
            if run > max_s:
                max_s = run
        else:
            run = 0

    cur_s = 0
    idx = len(days) - 1
    if idx >= 0 and int(days[idx].get("contributionCount", 0)) == 0:
        idx -= 1
    while idx >= 0 and int(days[idx].get("contributionCount", 0)) > 0:
        cur_s += 1
        idx -= 1
    return (cur_s, max_s)


def fetch_graphql(username: str, featured_name: str, exclude_repos: set[str], token: str) -> dict[str, Any] | None:
    query = """
    query($login: String!, $repo: String!) {
      user(login: $login) {
        contributionsCollection {
          totalCommitContributions
          restrictedContributionsCount
          contributionCalendar {
            weeks {
              contributionDays {
                contributionCount
              }
            }
          }
        }
        repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
          totalCount
          nodes {
            name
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

        cc = user["contributionsCollection"]
        weeks = (cc.get("contributionCalendar") or {}).get("weeks") or []
        flat_days = [d for w in weeks for d in (w.get("contributionDays") or [])]
        cur_streak, max_streak = compute_streaks(flat_days)

        repos_data = user["repositories"]
        nodes = repos_data.get("nodes") or []
        lang_bytes: dict[str, int] = {}
        for r in nodes:
            rname = (r.get("name") or "").lower()
            if rname in exclude_repos:
                continue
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

        commits = int(cc.get("totalCommitContributions", 0)) + int(cc.get("restrictedContributionsCount", 0))
        return {
            "commits": commits,
            "publicRepos": int(repos_data.get("totalCount", len(nodes))),
            "currentStreak": cur_streak,
            "maxStreak": max_streak,
            "languages": languages,
            "featured": {
                "name": feat.get("name") or featured_name,
                "description": feat.get("description") or "",
                "stars": int(feat.get("stargazerCount", 0)),
                "release": rel,
            },
        }
    except Exception as exc:
        print(f"[warn] GraphQL fetch failed: {exc}", file=sys.stderr)
        return None


def fallback_telemetry(cfg: dict[str, Any]) -> dict[str, Any]:
    fcfg = cfg["featuredRepo"]
    return {
        "commits": 118,
        "publicRepos": 5,
        "currentStreak": 11,
        "maxStreak": 11,
        "languages": [
            {"name": "QML", "pct": 52.0},
            {"name": "Rust", "pct": 21.4},
            {"name": "JavaScript", "pct": 11.8},
            {"name": "Lua", "pct": 8.2},
            {"name": "Shell", "pct": 6.6},
        ],
        "featured": {
            "name": fcfg["name"],
            "description": fcfg["fallbackDescription"],
            "stars": 1,
            "release": fcfg["fallbackRelease"],
        },
    }


def render_hero(cfg: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    about_lines = cfg.get("about", [])[:2]
    has_about = len(about_lines) > 0
    w = 900
    h = 252 if has_about else 178
    name = esc(cfg["displayName"])
    tagline = esc(cfg["tagline"])
    meta_str = "   ·   ".join(esc(m) for m in cfg.get("meta", []))

    about_svg = ""
    meta_line_y = 136
    if has_about:
        about_text = "".join(
            f'<text x="150" y="{169 + i * 22}" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="13.5" opacity="0.88">{esc(line)}</text>'
            for i, line in enumerate(about_lines)
        )
        about_svg = (
            f'<line x1="0" y1="136" x2="{w}" y2="136" stroke="{t["border"]}" stroke-width="1"/>'
            f'<text x="64" y="164" text-anchor="middle" fill="{t["muted"]}" font-family="{FONT_SANS}" font-size="17" font-weight="800" letter-spacing="1.6">ABOUT</text>'
            f'<text x="63" y="198" text-anchor="middle" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="42" font-weight="900" letter-spacing="-0.5">ME</text>'
            f'<line x1="126" y1="136" x2="126" y2="212" stroke="{t["border"]}" stroke-width="1"/>'
            f'{about_text}'
        )
        meta_line_y = 212
        h = 256

    # Position blinking solid red terminal block cursor neatly after meta_str
    cursor_x = 36 + len(meta_str) * 6.75 + 6
    scan_col = "#FFFFFF" if theme_name == "dark" else "#0B0B0B"
    scan_clip = f"hero-scan-{theme_name}"

    # Exact box framing displayName with a continuous one-way clockwise SMIL trace
    box_x, box_y, box_h = 36, 24, 66
    box_w = max(280, int(len(cfg["displayName"]) * 32.5 + 56))
    perim = 2 * (box_w + box_h)
    dash = 170
    gap_dash = perim - dash
    name_cx = box_x + box_w / 2.0

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{name}">
  <defs>
    <clipPath id="{scan_clip}">
      <rect x="1.5" y="{meta_line_y - 2}" width="{w - 3}" height="4"/>
    </clipPath>
  </defs>
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>

  <!-- Brutalist one-way animated perimeter box around display name -->
  <rect x="{box_x}" y="{box_y}" width="{box_w}" height="{box_h}" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1.5"/>
  <rect x="{box_x}" y="{box_y}" width="{box_w}" height="{box_h}" fill="none" stroke="{accent}" stroke-width="2.5" stroke-dasharray="{dash} {gap_dash}">
    <animate attributeName="stroke-dashoffset" from="0" to="-{perim}" dur="3.2s" repeatCount="indefinite"/>
  </rect>
  <text x="{name_cx:.1f}" y="{box_y + 49}" text-anchor="middle" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="44" font-weight="900" letter-spacing="3">{name}</text>
  <text x="36" y="117" fill="{t["muted"]}" font-family="{FONT_SANS}" font-size="14.5" letter-spacing="0.2">{tagline}</text>

  {about_svg}

  <line x1="0" y1="{meta_line_y}" x2="{w}" y2="{meta_line_y}" stroke="{t["border"]}" stroke-width="1"/>
  <!-- Gliding subtle architectural scan hairline -->
  <g clip-path="url(#{scan_clip})">
    <rect x="-120" y="{meta_line_y - 0.5}" width="120" height="1.5" fill="{scan_col}" opacity="0.55">
      <animate attributeName="x" from="-120" to="{w + 40}" dur="4.2s" repeatCount="indefinite"/>
    </rect>
  </g>
  <text x="36" y="{meta_line_y + 27}" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="11" letter-spacing="1.4">{meta_str}</text>
  <rect x="{cursor_x:.1f}" y="{meta_line_y + 16}" width="7" height="13" fill="{accent}">
    <animate attributeName="opacity" values="1;1;0;0" keyTimes="0;0.49;0.5;1" dur="1.05s" repeatCount="indefinite"/>
  </rect>
</svg>
'''


def render_featured(cfg: dict[str, Any], data: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 138
    fcfg = cfg["featuredRepo"]
    fdata = data.get("featured") or {}

    repo_name = esc(fdata.get("name") or fcfg["name"])
    raw_desc = fdata.get("description") or fcfg["fallbackDescription"]
    desc = esc(truncate_line(raw_desc, 88))
    rel = esc(fdata.get("release") or fcfg["fallbackRelease"])
    stars = fmt_num(int(fdata.get("stars", 0)))
    stack = esc(fcfg.get("stack", "RUST · QML · LUA"))

    # Crisp 14x14 geometric vector star icon (never depends on system Unicode glyph size)
    star_icon = (
        f'<g transform="translate(692, 26) scale(0.58)" fill="{t["text"]}">'
        '<path d="M12 1.5l3.09 6.26 6.91 1-5 4.87 1.18 6.88L12 17.27l-6.18 3.24 1.18-6.88-5-4.87 6.91-1L12 1.5z"/>'
        "</g>"
    )
    stars_w = len(stars) * 8

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Featured Repository {repo_name}">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>

  <!-- Left: Clean Typographic Repo Dossier -->
  <text x="36" y="34" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.5">FEATURED WM</text>
  <g>
    <rect x="132" y="21" width="54" height="17" fill="{accent}">
      <animate attributeName="opacity" values="1;0.45;1" dur="2.6s" repeatCount="indefinite"/>
    </rect>
    <text x="159" y="33" text-anchor="middle" fill="#FFFFFF" font-family="{FONT_MONO}" font-size="10" font-weight="700" letter-spacing="0.6">{rel}</text>
  </g>

  <text x="36" y="74" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="28" font-weight="900" letter-spacing="0.4">{repo_name}</text>
  <text x="36" y="106" fill="{t["muted"]}" font-family="{FONT_SANS}" font-size="13.5">{desc}</text>

  <!-- Right: Crisp Vector Star + Stack & Open CTA -->
  <line x1="664" y1="0" x2="664" y2="{h}" stroke="{t["border"]}" stroke-width="1"/>
  {star_icon}
  <text x="712" y="38.5" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="12.5" font-weight="800">{stars}</text>
  <text x="{726 + stars_w}" y="38" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.1">·  {stack}</text>
  <rect x="692" y="74" width="172" height="34" fill="{t["inv_bg"]}"/>
  <text x="770" y="95.5" text-anchor="middle" fill="{t["inv_fg"]}" font-family="{FONT_MONO}" font-size="11" font-weight="800" letter-spacing="1.3">OPEN</text>
  <g>
    <animateTransform attributeName="transform" type="translate" values="0 0;0 0;4 -3;0 0" keyTimes="0;0.65;0.82;1" dur="2.4s" repeatCount="indefinite"/>
    <text x="804" y="95.5" text-anchor="middle" fill="{t["inv_fg"]}" font-family="{FONT_MONO}" font-size="12" font-weight="800">↗</text>
  </g>
</svg>
'''


def render_telemetry(cfg: dict[str, Any], data: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 166

    streak_val = max(int(data.get("currentStreak", 0)), int(data.get("maxStreak", 0)))
    metrics = [
        ("COMMITS", fmt_num(int(data.get("commits", 0)))),
        ("STREAK", f"{streak_val}D"),
        ("REPOS", fmt_num(int(data.get("publicRepos", 0)))),
    ]

    col_w = w / 3.0
    stat_svg = []
    for i, (lbl, val) in enumerate(metrics):
        x = i * col_w
        if i > 0:
            stat_svg.append(f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="96" stroke="{t["border"]}" stroke-width="1"/>')
        stat_svg.append(
            f'<text x="{x + 36:.1f}" y="32" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10.5" letter-spacing="1.4">{lbl}</text>'
            f'<text x="{x + 36:.1f}" y="76" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="36" font-weight="800" letter-spacing="-0.5">{esc(val)}</text>'
        )

    langs = (data.get("languages") or [{"name": "Rust", "pct": 100.0}])[:5]
    total_pct = sum(l["pct"] for l in langs) or 100.0
    bar_x, bar_y, bar_w, bar_h = 36, 114, w - 72, 8
    ramp = [accent] + t["lang_ramp"]

    segs = []
    legends = []
    cur_x = float(bar_x)
    leg_step = bar_w / max(1, len(langs))

    for i, lang in enumerate(langs):
        col = ramp[i % len(ramp)]
        seg_w = (lang["pct"] / total_pct) * bar_w
        if i == len(langs) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        if seg_w > 1.0:
            segs.append(f'<rect x="{cur_x:.1f}" y="{bar_y}" width="{max(1.0, seg_w - 2):.1f}" height="{bar_h}" fill="{col}"/>')
        cur_x += seg_w

        lx = bar_x + i * leg_step
        lname = lang["name"].upper()
        legends.append(
            f'<rect x="{lx:.1f}" y="138" width="8" height="8" fill="{col}"/>'
            f'<text x="{lx + 14:.1f}" y="146" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">{esc(lname)}</text>'
            f'<text x="{lx + 14 + len(lname) * 6.8 + 7:.1f}" y="146" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10">{lang["pct"]:.1f}%</text>'
        )

    clip_id = f"bar-clip-{theme_name}"
    glint_col = "#FFFFFF" if theme_name == "dark" else "#FFFFFF"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub Telemetry">
  <defs>
    <clipPath id="{clip_id}">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}"/>
    </clipPath>
  </defs>
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>

  {"".join(stat_svg)}

  <line x1="0" y1="96" x2="{w}" y2="96" stroke="{t["border"]}" stroke-width="1"/>
  <g clip-path="url(#{clip_id})">
    {"".join(segs)}
    <!-- Crisp continuous architectural sweep across language bar -->
    <rect x="{bar_x - 80}" y="{bar_y}" width="64" height="{bar_h}" fill="{glint_col}" opacity="0.32">
      <animate attributeName="x" from="{bar_x - 80}" to="{bar_x + bar_w + 40}" dur="3.4s" repeatCount="indefinite"/>
    </rect>
  </g>
  {"".join(legends)}
</svg>
'''


def render_stack(cfg: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    chip_bg = "#171717" if theme_name == "dark" else "#DFDDD5"
    w, h = 900, 146
    mid = w // 2  # 450

    groups = cfg.get("stackGroups", [])[:2]
    blocks = [f'<line x1="{mid}" y1="0" x2="{mid}" y2="{h}" stroke="{t["border"]}" stroke-width="1"/>']

    for gi, grp in enumerate(groups):
        gx = 0 if gi == 0 else mid
        pad = 36
        inner_w = mid - pad * 2  # 378px
        blocks.append(
            f'<text x="{gx + pad}" y="31" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" font-weight="700" letter-spacing="1.5">{esc(grp["title"])}</text>'
        )
        items = grp.get("items", [])[:4]
        gap = 8.0
        cw = (inner_w - gap) / 2.0  # 185px
        ch = 36.0
        perim = int(round(2 * (cw + ch)))
        dash = 88
        gap_dash = perim - dash
        for idx, it in enumerate(items):
            col = idx % 2
            row = idx // 2
            cx = gx + pad + col * (cw + gap)
            cy = 44.0 + row * (ch + gap)
            is_pri = bool(it.get("primary", False))
            blocks.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cw:.1f}" height="{ch:.1f}" fill="{chip_bg}" stroke="{t["border"]}" stroke-width="1"/>'
            )
            if is_pri:
                begin = f"{(gi * 2 + idx) * 0.65:.2f}s"
                blocks.append(
                    f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cw:.1f}" height="{ch:.1f}" fill="none" stroke="{accent}" stroke-width="1.8" stroke-dasharray="{dash} {gap_dash}">'
                    f'<animate attributeName="stroke-dashoffset" from="0" to="-{perim}" begin="{begin}" dur="3.0s" repeatCount="indefinite"/>'
                    f'</rect>'
                )
            blocks.append(
                f'<text x="{cx + cw / 2:.1f}" y="{cy + 22.5:.1f}" text-anchor="middle" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11" font-weight="800" letter-spacing="0.8">{esc(it["name"])}</text>'
            )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Tech Stack">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>
  {"".join(blocks)}
</svg>
'''


CONTACT_ICONS = {
    "instagram": (
        '<path d="M12 2.163c3.204 0 3.584.012 4.85.07 3.252.148 4.771 1.691 4.919 4.919.058 1.265.069 1.645.069 4.849 0 3.205-.012 3.584-.069 4.849-.149 3.225-1.664 4.771-4.919 4.919-1.266.058-1.644.07-4.85.07-3.204 0-3.584-.012-4.849-.07-3.26-.149-4.771-1.699-4.919-4.92-.058-1.265-.07-1.644-.07-4.849 0-3.204.013-3.583.07-4.849.149-3.227 1.664-4.771 4.919-4.919 1.266-.057 1.645-.069 4.849-.069zm0-2.163c-3.259 0-3.667.014-4.947.072-4.358.2-6.78 2.618-6.98 6.98-.059 1.281-.073 1.689-.073 4.948 0 3.259.014 3.668.072 4.948.2 4.358 2.618 6.78 6.98 6.98 1.281.058 1.689.072 4.948.072 3.259 0 3.668-.014 4.948-.072 4.354-.2 6.782-2.618 6.979-6.98.059-1.28.073-1.689.073-4.948 0-3.259-.014-3.667-.072-4.947-.196-4.354-2.617-6.78-6.979-6.98-1.281-.059-1.69-.073-4.949-.073zm0 5.838c-3.403 0-6.162 2.759-6.162 6.162s2.759 6.163 6.162 6.163 6.162-2.759 6.162-6.163c0-3.403-2.759-6.162-6.162-6.162zm0 10.162c-2.209 0-4-1.79-4-4 0-2.209 1.791-4 4-4s4 1.791 4 4c0 2.21-1.791 4-4 4zm6.406-11.845c-.796 0-1.441.645-1.441 1.44s.645 1.44 1.441 1.44c.795 0 1.439-.645 1.439-1.44s-.644-1.44-1.439-1.44z"/>'
    ),
    "email": (
        '<path d="M2 4h20v16H2V4zm2 2v.51l8 5.33 8-5.33V6H4zm16 12V8.91l-8 5.33-8-5.33V18h16z"/>'
    ),
    "linkedin": (
        '<path d="M19 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2zM8.34 18.34H5.67V9.75h2.67v8.59zM7 8.58a1.55 1.55 0 1 1 0-3.1 1.55 1.55 0 0 1 0 3.1zm11.34 9.76h-2.67v-4.18c0-1-.02-2.28-1.39-2.28-1.39 0-1.6 1.09-1.6 2.21v4.25h-2.66V9.75h2.56v1.17h.04c.36-.68 1.23-1.39 2.53-1.39 2.7 0 3.19 1.78 3.19 4.09v4.72z"/>'
    ),
}


def render_contact_btn(cid: str, label: str, theme_name: str) -> str:
    t = THEMES[theme_name]
    w, h = 292, 48
    lbl = esc(label)
    icon_path = CONTACT_ICONS.get(cid, "")
    icon_svg = f'<g transform="translate(18, 16) scale(0.68)" fill="{t["text"]}">{icon_path}</g>' if icon_path else ""
    tx = 44 if icon_path else 20
    delay_map = {"instagram": "0s", "email": "0.7s", "linkedin": "1.4s"}
    begin = delay_map.get(cid, "0s")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{lbl}">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>
  {icon_svg}
  <text x="{tx}" y="28.5" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" letter-spacing="1.6">{lbl}</text>
  <g>
    <animateTransform attributeName="transform" type="translate" values="0 0;0 0;3 -2.5;0 0" keyTimes="0;0.72;0.86;1" begin="{begin}" dur="3.4s" repeatCount="indefinite"/>
    <text x="{w - 18}" y="29" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="13" font-weight="700">↗</text>
  </g>
</svg>
'''


def main() -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    exclude = {r.strip().lower() for r in cfg.get("excludeLanguageRepos", []) if r.strip()}
    offline = "--offline" in sys.argv
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    data = None
    if not offline and token:
        data = fetch_graphql(cfg["username"], cfg["featuredRepo"]["name"], exclude, token)
    if data is None:
        data = fallback_telemetry(cfg)
        print("[info] Generated using offline/fallback telemetry.")
    else:
        print(f"[info] Live telemetry synced for @{cfg['username']}: {data['commits']} commits, {data['publicRepos']} repos.")

    contacts = cfg.get("contacts", [])
    for mode in ("dark", "light"):
        (ASSETS_DIR / f"hero-{mode}.svg").write_text(render_hero(cfg, mode), encoding="utf-8")
        (ASSETS_DIR / f"featured-{mode}.svg").write_text(render_featured(cfg, data, mode), encoding="utf-8")
        (ASSETS_DIR / f"stats-{mode}.svg").write_text(render_telemetry(cfg, data, mode), encoding="utf-8")
        (ASSETS_DIR / f"stack-anim-{mode}.svg").write_text(render_stack(cfg, mode), encoding="utf-8")
        for c in contacts:
            (ASSETS_DIR / f'contact-{c["id"]}-{mode}.svg').write_text(render_contact_btn(c["id"], c["label"], mode), encoding="utf-8")
    print(f"[info] Wrote {8 + len(contacts) * 2} SVGs to {ASSETS_DIR}")


if __name__ == "__main__":
    main()
