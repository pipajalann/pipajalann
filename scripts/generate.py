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
    w, h = 900, 178
    name = esc(cfg["displayName"])
    tagline = esc(cfg["tagline"])
    meta_str = "   ·   ".join(esc(m) for m in cfg.get("meta", []))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{name}">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>

  <rect x="36" y="34" width="4" height="52" fill="{accent}"/>
  <text x="54" y="80" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="48" font-weight="900" letter-spacing="2.5">{name}</text>
  <text x="36" y="114" fill="{t["muted"]}" font-family="{FONT_SANS}" font-size="14.5" letter-spacing="0.2">{tagline}</text>

  <line x1="0" y1="136" x2="{w}" y2="136" stroke="{t["border"]}" stroke-width="1"/>
  <text x="36" y="161" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="11" letter-spacing="1.4">{meta_str}</text>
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

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Featured Repository {repo_name}">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>

  <!-- Left: Clean Typographic Repo Dossier -->
  <text x="36" y="34" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.5">FEATURED WM</text>
  <rect x="132" y="21" width="54" height="17" fill="{accent}"/>
  <text x="159" y="33" text-anchor="middle" fill="#FFFFFF" font-family="{FONT_MONO}" font-size="10" font-weight="700" letter-spacing="0.6">{rel}</text>

  <text x="36" y="74" fill="{t["text"]}" font-family="{FONT_SANS}" font-size="28" font-weight="900" letter-spacing="0.4">{repo_name}</text>
  <text x="36" y="106" fill="{t["muted"]}" font-family="{FONT_SANS}" font-size="13.5">{desc}</text>

  <!-- Right: Minimal Spec & Open CTA -->
  <line x1="664" y1="0" x2="664" y2="{h}" stroke="{t["border"]}" stroke-width="1"/>
  <text x="692" y="38" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="10" letter-spacing="1.2">★ {stars}   ·   {stack}</text>
  <rect x="692" y="74" width="172" height="34" fill="{t["inv_bg"]}"/>
  <text x="778" y="95.5" text-anchor="middle" fill="{t["inv_fg"]}" font-family="{FONT_MONO}" font-size="11" font-weight="800" letter-spacing="1.3">OPEN ↗</text>
</svg>
'''


def render_telemetry(cfg: dict[str, Any], data: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    accent = cfg.get("accentColor", "#E51400")
    w, h = 900, 224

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

    stack_str = "   ·   ".join(esc(s) for s in cfg.get("stack", []))
    updated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub Telemetry and Tech Stack">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>

  {"".join(stat_svg)}

  <line x1="0" y1="96" x2="{w}" y2="96" stroke="{t["border"]}" stroke-width="1"/>
  {"".join(segs)}
  {"".join(legends)}

  <line x1="0" y1="168" x2="{w}" y2="168" stroke="{t["border"]}" stroke-width="1"/>
  <text x="36" y="200" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" letter-spacing="1.1">{stack_str}</text>
  <text x="{w - 36}" y="200" text-anchor="end" fill="{t["subtle"]}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="0.8">{updated}</text>
</svg>
'''


def render_contact_btn(label: str, theme_name: str) -> str:
    t = THEMES[theme_name]
    w, h = 292, 48
    lbl = esc(label)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{lbl}">
  <rect width="{w}" height="{h}" fill="{t["bg"]}"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" fill="{t["surface"]}" stroke="{t["border_outer"]}" stroke-width="1.5"/>
  <text x="20" y="28.5" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" letter-spacing="1.6">{lbl}</text>
  <text x="{w - 20}" y="29" text-anchor="end" fill="{t["muted"]}" font-family="{FONT_MONO}" font-size="13" font-weight="700">↗</text>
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
        (ASSETS_DIR / f"telemetry-{mode}.svg").write_text(render_telemetry(cfg, data, mode), encoding="utf-8")
        for c in contacts:
            (ASSETS_DIR / f'contact-{c["id"]}-{mode}.svg').write_text(render_contact_btn(c["label"], mode), encoding="utf-8")
    print(f"[info] Wrote {6 + len(contacts) * 2} SVGs to {ASSETS_DIR}")


if __name__ == "__main__":
    main()
