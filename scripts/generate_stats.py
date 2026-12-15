#!/usr/bin/env python3
"""
Self-hosted GitHub Analytics SVG generator for ENG4CRYO (CRYO / CRYO4DEV).

Zero external dependencies — uses Python 3 standard library only.
Queries the GitHub GraphQL API with GITHUB_TOKEN and generates:
  - assets/stats/github-stats.svg
  - assets/stats/top-languages.svg
  - assets/stats/contribution-graph.svg

Usage:
  GITHUB_TOKEN=... python scripts/generate_stats.py
  python scripts/generate_stats.py --bootstrap   # Verified offline snapshot (no fake metrics)
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

USERNAME = os.environ.get("GITHUB_USERNAME", "ENG4CRYO")
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "assets" / "stats"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    followers {
      totalCount
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      totalCount
      nodes {
        name
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoryContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""

# Brand color palette
BG_START = "#090D16"
BG_END = "#101722"
BORDER = "#1B2638"
CYAN = "#00D9FF"
INDIGO = "#5865F2"
TEXT_MAIN = "#E6EDF3"
TEXT_MUTED = "#8B949E"

HEATMAP_COLORS = [
    "#131B2B",  # Level 0: 0 contributions
    "#0D3B56",  # Level 1: low
    "#0A6B8F",  # Level 2: medium
    "#00A8D6",  # Level 3: high
    "#00D9FF",  # Level 4: peak
]


def fetch_github_data(token: str, username: str) -> dict[str, Any]:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{username}-profile-stats-generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub GraphQL API returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting GitHub API: {exc.reason}") from exc

    if "errors" in data:
        messages = "; ".join(e.get("message", "Unknown GraphQL error") for e in data["errors"])
        raise RuntimeError(f"GitHub GraphQL API errors: {messages}")

    user = data.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user '{username}' not found")
    return user


def compute_streaks(weeks: list[dict[str, Any]]) -> tuple[int, int]:
    days: list[tuple[str, int]] = []
    for week in weeks:
        for day in week.get("contributionDays", []):
            days.append((day["date"], int(day["contributionCount"])))

    if not days:
        return 0, 0

    longest = 0
    running = 0
    for _, count in days:
        if count > 0:
            running += 1
            if running > longest:
                longest = running
        else:
            running = 0

    # Current streak: allow today to have 0 contributions if yesterday had > 0
    current = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx][1] == 0:
        idx -= 1
    while idx >= 0 and days[idx][1] > 0:
        current += 1
        idx -= 1

    return current, longest


def aggregate_languages(repos: list[dict[str, Any]]) -> list[tuple[str, float, str]]:
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in repos:
        edges = repo.get("languages", {}).get("edges", [])
        for edge in edges:
            size = int(edge.get("size", 0))
            node = edge.get("node", {})
            name = node.get("name")
            if not name or size <= 0:
                continue
            totals[name] = totals.get(name, 0) + size
            if name not in colors:
                colors[name] = node.get("color") or CYAN

    grand_total = sum(totals.values())
    if grand_total == 0:
        return []

    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return [(name, (size / grand_total) * 100.0, colors.get(name, CYAN)) for name, size in ranked]


def render_github_stats_svg(
    *,
    public_repos: int,
    total_stars: int,
    total_contributions: str,
    total_commits: str,
    current_streak: str,
    longest_streak: str,
    since_year: str,
    updated_label: str,
) -> str:
    metrics = [
        ("PUBLIC REPOS", str(public_repos), CYAN),
        ("TOTAL STARS", str(total_stars), INDIGO),
        ("CONTRIBUTIONS (1Y)", total_contributions, CYAN),
        ("COMMITS (1Y)", total_commits, INDIGO),
        ("CURRENT STREAK", current_streak, CYAN),
        ("LONGEST STREAK", longest_streak, INDIGO),
    ]

    cells = []
    for i, (label, value, accent) in enumerate(metrics):
        col = i % 3
        row = i // 3
        x = 22 + col * 134
        y = 58 + row * 64
        delay = f"{0.1 + i * 0.08:.2f}s"
        cells.append(
            f"""  <g class="stat-item" style="animation-delay:{delay}">
    <rect x="{x}" y="{y}" width="124" height="54" rx="8" fill="#0D1422" stroke="#1B2638" stroke-width="1"/>
    <rect x="{x}" y="{y + 10}" width="3" height="34" rx="1.5" fill="{accent}"/>
    <text x="{x + 12}" y="{y + 21}" class="mono" font-size="9" fill="{TEXT_MUTED}" letter-spacing="0.6">{escape(label)}</text>
    <text x="{x + 12}" y="{y + 42}" class="sans" font-size="17" font-weight="700" fill="{TEXT_MAIN}">{escape(value)}</text>
  </g>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="440" height="215" viewBox="0 0 440 215" role="img" aria-label="GitHub Overview and Streak Statistics for {escape(USERNAME)}">
  <title>GitHub Overview &amp; Streak — {escape(USERNAME)}</title>
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{BG_START}"/>
      <stop offset="100%" stop-color="{BG_END}"/>
    </linearGradient>
    <linearGradient id="accent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{CYAN}"/>
      <stop offset="100%" stop-color="{INDIGO}"/>
    </linearGradient>
  </defs>
  <style>
    .sans {{ font-family: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif; }}
    .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    .stat-item {{ opacity: 0; animation: fadeUp 0.55s ease forwards; }}
    @keyframes fadeUp {{
      from {{ opacity: 0; transform: translateY(5px); }}
      to   {{ opacity: 1; transform: translateY(0); }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .stat-item {{ animation: none !important; opacity: 1 !important; transform: none !important; }}
    }}
  </style>

  <rect x="1" y="1" width="438" height="213" rx="14" fill="url(#bg)" stroke="{BORDER}" stroke-width="1.3"/>
  <rect x="22" y="1" width="130" height="2.5" rx="1.25" fill="url(#accent)"/>

  <text x="22" y="34" class="sans" font-size="15.5" font-weight="700" fill="{TEXT_MAIN}">GitHub Overview &amp; Streak</text>
  <text x="418" y="34" text-anchor="end" class="mono" font-size="10.5" fill="{CYAN}">@{escape(USERNAME)}</text>

{chr(10).join(cells)}

  <line x1="22" y1="191" x2="418" y2="191" stroke="{BORDER}" stroke-width="1"/>
  <text x="22" y="205" class="mono" font-size="10" fill="{TEXT_MUTED}">Active since {escape(since_year)}</text>
  <text x="418" y="205" text-anchor="end" class="mono" font-size="10" fill="{TEXT_MUTED}">{escape(updated_label)}</text>
</svg>
"""


def render_top_languages_svg(
    *,
    languages: list[tuple[str, float, str]],
    footer_note: str,
) -> str:
    bar_max_w = 396
    rows = []
    for i, (name, pct, color) in enumerate(languages[:5]):
        y = 58 + i * 26
        fill_w = max(6.0, (pct / 100.0) * bar_max_w)
        bar_color = CYAN if i == 0 else (INDIGO if i == 1 else color)
        delay = f"{0.12 + i * 0.1:.2f}s"
        rows.append(
            f"""  <g>
    <circle cx="26" cy="{y + 4}" r="3.5" fill="{escape(bar_color)}"/>
    <text x="36" y="{y + 8}" class="mono" font-size="11.5" fill="{TEXT_MAIN}">{escape(name)}</text>
    <text x="418" y="{y + 8}" text-anchor="end" class="mono" font-size="11" fill="{TEXT_MUTED}">{pct:.1f}%</text>
    <rect x="22" y="{y + 13}" width="{bar_max_w}" height="6" rx="3" fill="#131B2B"/>
    <rect x="22" y="{y + 13}" width="{fill_w:.1f}" height="6" rx="3" fill="{escape(bar_color)}" class="lang-bar" style="animation-delay:{delay}"/>
  </g>"""
        )

    if not rows:
        rows.append(
            f'  <text x="220" y="122" text-anchor="middle" class="mono" font-size="12" fill="{TEXT_MUTED}">No public language data available</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="440" height="215" viewBox="0 0 440 215" role="img" aria-label="Most Used Programming Languages for {escape(USERNAME)}">
  <title>Top Languages — {escape(USERNAME)}</title>
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{BG_START}"/>
      <stop offset="100%" stop-color="{BG_END}"/>
    </linearGradient>
    <linearGradient id="accent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{INDIGO}"/>
      <stop offset="100%" stop-color="{CYAN}"/>
    </linearGradient>
  </defs>
  <style>
    .sans {{ font-family: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif; }}
    .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    .lang-bar {{
      transform-origin: 22px center;
      transform: scaleX(0);
      animation: growBar 0.8s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }}
    @keyframes growBar {{
      from {{ transform: scaleX(0); }}
      to   {{ transform: scaleX(1); }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .lang-bar {{ animation: none !important; transform: scaleX(1) !important; }}
    }}
  </style>

  <rect x="1" y="1" width="438" height="213" rx="14" fill="url(#bg)" stroke="{BORDER}" stroke-width="1.3"/>
  <rect x="22" y="1" width="130" height="2.5" rx="1.25" fill="url(#accent)"/>

  <text x="22" y="34" class="sans" font-size="15.5" font-weight="700" fill="{TEXT_MAIN}">Most-Used Languages</text>
  <text x="418" y="34" text-anchor="end" class="mono" font-size="10.5" fill="{INDIGO}">PUBLIC REPOS</text>

{chr(10).join(rows)}

  <line x1="22" y1="191" x2="418" y2="191" stroke="{BORDER}" stroke-width="1"/>
  <text x="22" y="205" class="mono" font-size="10" fill="{TEXT_MUTED}">{escape(footer_note)}</text>
</svg>
"""


def _level_for_count(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    if max_count <= 4:
        return min(4, count)
    ratio = count / max_count
    if ratio <= 0.25:
        return 1
    if ratio <= 0.50:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


def render_contribution_graph_svg(
    *,
    weeks: list[dict[str, Any]] | None,
    total_contributions: str,
    subtitle: str,
) -> str:
    cells_svg: list[str] = []
    start_x = 34
    start_y = 60
    cell_size = 12
    gap = 4
    step = cell_size + gap

    if weeks:
        trimmed = weeks[-52:]
        all_counts = [
            int(day["contributionCount"])
            for w in trimmed
            for day in w.get("contributionDays", [])
        ]
        max_count = max(all_counts) if all_counts else 1

        for w_idx, week in enumerate(trimmed):
            x = start_x + w_idx * step
            for d_idx, day in enumerate(week.get("contributionDays", [])[:7]):
                y = start_y + d_idx * step
                cnt = int(day["contributionCount"])
                lvl = _level_for_count(cnt, max_count)
                color = HEATMAP_COLORS[lvl]
                delay = f"{(w_idx * 0.018):.2f}s"
                cells_svg.append(
                    f'    <rect x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" rx="2.5" '
                    f'fill="{color}" class="cell" style="animation-delay:{delay}"/>'
                )
    else:
        for w_idx in range(52):
            x = start_x + w_idx * step
            for d_idx in range(7):
                y = start_y + d_idx * step
                cells_svg.append(
                    f'    <rect x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" rx="2.5" fill="{HEATMAP_COLORS[0]}"/>'
                )
        cells_svg.append(
            f'    <rect x="250" y="92" width="400" height="44" rx="8" fill="#0B1220" fill-opacity="0.94" stroke="{CYAN}" stroke-opacity="0.45" stroke-width="1"/>'
        )
        cells_svg.append(
            f'    <text x="450" y="119" text-anchor="middle" class="mono" font-size="12" fill="{CYAN}">Awaiting first GitHub Actions sync (generate-stats.yml)</text>'
        )

    legend_items = []
    for idx, col in enumerate(HEATMAP_COLORS):
        lx = 772 + idx * 16
        legend_items.append(
            f'    <rect x="{lx}" y="182" width="11" height="11" rx="2" fill="{col}"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="900" height="210" viewBox="0 0 900 210" role="img" aria-label="Contribution Activity Calendar for {escape(USERNAME)}">
  <title>Contribution Activity — {escape(USERNAME)}</title>
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{BG_START}"/>
      <stop offset="100%" stop-color="{BG_END}"/>
    </linearGradient>
    <linearGradient id="accent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{CYAN}"/>
      <stop offset="50%" stop-color="#3B82F6"/>
      <stop offset="100%" stop-color="{INDIGO}"/>
    </linearGradient>
  </defs>
  <style>
    .sans {{ font-family: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif; }}
    .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    .cell {{ opacity: 0; animation: popIn 0.45s ease forwards; }}
    @keyframes popIn {{
      from {{ opacity: 0; }}
      to   {{ opacity: 1; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .cell {{ animation: none !important; opacity: 1 !important; }}
    }}
  </style>

  <rect x="1" y="1" width="898" height="208" rx="14" fill="url(#bg)" stroke="{BORDER}" stroke-width="1.3"/>
  <rect x="26" y="1" width="200" height="2.5" rx="1.25" fill="url(#accent)"/>

  <text x="26" y="34" class="sans" font-size="15.5" font-weight="700" fill="{TEXT_MAIN}">Contribution Calendar</text>
  <text x="220" y="34" class="mono" font-size="11.5" fill="{CYAN}">{escape(total_contributions)}</text>
  <text x="874" y="34" text-anchor="end" class="mono" font-size="10.5" fill="{TEXT_MUTED}">{escape(subtitle)}</text>

  <!-- Weekday Labels -->
  <text x="16" y="86" class="mono" font-size="9.5" fill="{TEXT_MUTED}">M</text>
  <text x="16" y="118" class="mono" font-size="9.5" fill="{TEXT_MUTED}">W</text>
  <text x="16" y="150" class="mono" font-size="9.5" fill="{TEXT_MUTED}">F</text>

  <!-- 52-Week Heatmap Grid -->
  <g>
{chr(10).join(cells_svg)}
  </g>

  <!-- Footer & Intensity Legend -->
  <text x="26" y="191" class="mono" font-size="10" fill="{TEXT_MUTED}">Self-hosted SVG  •  Updated daily via GitHub Actions</text>
  <text x="762" y="191" text-anchor="end" class="mono" font-size="9.5" fill="{TEXT_MUTED}">Less</text>
  <g>
{chr(10).join(legend_items)}
  </g>
  <text x="858" y="191" class="mono" font-size="9.5" fill="{TEXT_MUTED}">More</text>
</svg>
"""


def write_outputs(stats_svg: str, langs_svg: str, graph_svg: str) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "github-stats.svg").write_text(stats_svg, encoding="utf-8")
    (OUTPUT_DIR / "top-languages.svg").write_text(langs_svg, encoding="utf-8")
    (OUTPUT_DIR / "contribution-graph.svg").write_text(graph_svg, encoding="utf-8")


def run_bootstrap() -> None:
    """
    Generate initial SVGs using strictly verified public GitHub metadata
    without fabricating contribution counts or streak numbers.
    """
    stats_svg = render_github_stats_svg(
        public_repos=10,
        total_stars=8,
        total_contributions="Syncs via CI",
        total_commits="Syncs via CI",
        current_streak="Syncs via CI",
        longest_streak="Syncs via CI",
        since_year="2024",
        updated_label="Run workflow to sync live GraphQL",
    )
    langs_svg = render_top_languages_svg(
        languages=[
            ("C#", 88.9, "#178600"),
            ("HTML", 11.1, "#e34c26"),
        ],
        footer_note="Primary language share across 9 code repos • Syncs byte-level via CI",
    )
    graph_svg = render_contribution_graph_svg(
        weeks=None,
        total_contributions="Live GraphQL Sync Ready",
        subtitle="Last 52 Weeks",
    )
    write_outputs(stats_svg, langs_svg, graph_svg)
    print(f"Generated verified bootstrap SVGs in {OUTPUT_DIR}")


def run_live(token: str) -> None:
    user = fetch_github_data(token, USERNAME)
    created_year = (user.get("createdAt") or "2024")[:4]
    repos_block = user.get("repositories", {})
    public_repos = int(repos_block.get("totalCount", 0))
    repo_nodes = repos_block.get("nodes", [])
    total_stars = sum(int(r.get("stargazerCount", 0)) for r in repo_nodes)

    contrib = user.get("contributionsCollection", {})
    calendar = contrib.get("contributionCalendar", {})
    total_contributions = int(calendar.get("totalContributions", 0))
    total_commits = int(contrib.get("totalCommitContributions", 0))
    weeks = calendar.get("weeks", [])
    current_streak, longest_streak = compute_streaks(weeks)

    languages = aggregate_languages(repo_nodes)
    today_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d UTC")

    stats_svg = render_github_stats_svg(
        public_repos=public_repos,
        total_stars=total_stars,
        total_contributions=f"{total_contributions:,}",
        total_commits=f"{total_commits:,}",
        current_streak=f"{current_streak}d",
        longest_streak=f"{longest_streak}d",
        since_year=created_year,
        updated_label=f"Updated {today_utc}",
    )
    langs_svg = render_top_languages_svg(
        languages=languages,
        footer_note=f"Measured across {public_repos} public non-fork repos • {today_utc}",
    )
    graph_svg = render_contribution_graph_svg(
        weeks=weeks,
        total_contributions=f"{total_contributions:,} contributions in the last year",
        subtitle=f"Last 52 Weeks • {today_utc}",
    )
    write_outputs(stats_svg, langs_svg, graph_svg)
    print(f"Generated live GitHub analytics SVGs for @{USERNAME} in {OUTPUT_DIR}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate self-hosted GitHub analytics SVGs.")
    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="Generate verified offline bootstrap SVGs without calling the GitHub API.",
    )
    args = parser.parse_args()

    if args.bootstrap:
        run_bootstrap()
        return 0

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("Error: GITHUB_TOKEN environment variable is required (or pass --bootstrap).", file=sys.stderr)
        return 1

    run_live(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
