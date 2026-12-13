#!/usr/bin/env python3
"""Static GitHub Pages & RSS site builder for PerryZ AI Automation Radar.

Pure Python standard library implementation. Renders daily GitHub AI/MCP/tooling
and Hacker News Show HN / monetization briefings into a zero-dependency,
responsive light-mode static website (`index.html`, `feed.xml`, and dated
archive pages under `archive/YYYY-MM-DD.html`).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import format_datetime
import html
from pathlib import Path
import re
import sys
from typing import Sequence
import urllib.parse

import radar

DEFAULT_SITE_BASE_URL = "https://zhangperry.github.io/ai-automation-radar"
DEFAULT_REPO_URL = "https://github.com/ZhangPerry/ai-automation-radar"
APIFY_HOST = "apify.com"
FIVERR_HOST = "www.fiverr.com"
DEFAULT_APIFY_FEED_CLEANER_URL = f"https://{APIFY_HOST}/huanxi12301/ai-feed-cleaner"
DEFAULT_APIFY_GITHUB_RADAR_URL = f"https://{APIFY_HOST}/huanxi12301/github-velocity-radar"
DEFAULT_APIFY_LLMS_BUNDLER_URL = f"https://{APIFY_HOST}/huanxi12301/llms-txt-sitemap-bundler"
HIRE_PERRYZ_URL = f"https://{FIVERR_HOST}/s/YLeB4Da"

LEGACY_ARCHIVE_CN_TAGS = ("闲鱼", "国内便携", "近期高赞", "实时脉冲", "痛点热帖")


@dataclass(frozen=True)
class ShowcaseCard:
    """Featured n8n template or Apify PPE Actor card."""

    kind: str
    title: str
    subtitle: str
    summary: str
    pricing_or_cost: str
    href: str
    cta_label: str


def build_showcase_cards(
    repo_url: str = DEFAULT_REPO_URL,
    feed_cleaner_url: str = DEFAULT_APIFY_FEED_CLEANER_URL,
    github_radar_url: str = DEFAULT_APIFY_GITHUB_RADAR_URL,
    llms_bundler_url: str = DEFAULT_APIFY_LLMS_BUNDLER_URL,
) -> list[ShowcaseCard]:
    """Return the 3 free n8n templates + 3 Apify PPE Actor showcase entries."""
    safe_repo = sanitize_http_url(repo_url).rstrip("/")
    safe_cleaner = sanitize_http_url(feed_cleaner_url)
    safe_radar = sanitize_http_url(github_radar_url)
    safe_bundler = sanitize_http_url(llms_bundler_url)
    return [
        ShowcaseCard(
            kind="Free n8n Template",
            title="01 · Daily AI Intel Digest",
            subtitle="01-daily-ai-intel-digest.json",
            summary=(
                "Aggregates AI release notes and RSS/Atom feeds via Apify PPE, "
                "deduplicates by SHA-256 contentHash, and delivers compact digests to Slack/Discord/Webhooks."
            ),
            pricing_or_cost="Free Template · ~$0.040/day (20 items)",
            href=f"{safe_repo}/blob/main/templates/01-daily-ai-intel-digest.json",
            cta_label="Get n8n Template",
        ),
        ShowcaseCard(
            kind="Free n8n Template",
            title="02 · Daily GitHub Competitor Radar",
            subtitle="02-daily-github-competitor-radar.json",
            summary=(
                "Tracks competitor repositories via official GitHub REST APIs, ranks velocity, "
                "flags new releases, and surfaces top open-issue pain points."
            ),
            pricing_or_cost="Free Template · ~$0.014/day (3 repos)",
            href=f"{safe_repo}/blob/main/templates/02-daily-github-competitor-radar.json",
            cta_label="Get n8n Template",
        ),
        ShowcaseCard(
            kind="Free n8n Template",
            title="03 · Daily llms.txt & Sitemap RAG Sync",
            subtitle="03-daily-llms-txt-rag-sync.json",
            summary=(
                "Probes /llms-full.txt, /llms.txt, and sitemap.xml without headless browsers, "
                "outputting deduplicated, token-budgeted Markdown chunks for RAG/MCP pipelines."
            ),
            pricing_or_cost="Free Template · ~$0.074/run (30 docs)",
            href=f"{safe_repo}/blob/main/templates/03-daily-llms-txt-rag-sync.json",
            cta_label="Get n8n Template",
        ),
        ShowcaseCard(
            kind="Apify PPE Actor",
            title="AI Feed Cleaner (LLM-Ready)",
            subtitle="ai-feed-cleaner · fastMode + 300s timeout guard",
            summary=(
                "Built for @apify/n8n-nodes-apify and MCP: enforces robots.txt, avoids paywall bypass, "
                "caps item length (maxCharsPerItem) and run time (240s) to output clean Markdown + JSON."
            ),
            pricing_or_cost="From $1.33 / 1,000 items extracted",
            href=safe_cleaner,
            cta_label="Run on Apify Store",
        ),
        ShowcaseCard(
            kind="Apify PPE Actor",
            title="GitHub Velocity & Pain-Point Radar",
            subtitle="github-velocity-radar · Official REST API",
            summary=(
                "Computes repo momentum scores, release cadence, and issue pain-point clusters "
                "(auth, rate limits, webhooks, docs) without HTML scraping or PII."
            ),
            pricing_or_cost="From $2.73 / 1,000 repositories analyzed",
            href=safe_radar,
            cta_label="Run on Apify Store",
        ),
        ShowcaseCard(
            kind="Apify PPE Actor",
            title="llms.txt & Sitemap Bundler",
            subtitle="llms-txt-sitemap-bundler · Token-Budgeted RAG",
            summary=(
                "Discovers /llms.txt, /llms-full.txt, and sitemap.xml documentation pages, "
                "cleans HTML to Markdown, and bundles chunks for RAG & AI Agents."
            ),
            pricing_or_cost="From $1.68 / 1,000 doc pages bundled",
            href=safe_bundler,
            cta_label="Run on Apify Store",
        ),
    ]


def sanitize_http_url(url: str) -> str:
    """Allow only http/https URLs to prevent XSS (javascript:/data:)."""
    raw = (url or "").strip()
    if not raw:
        return "#"
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
        return raw
    return "#"


def esc(value: object) -> str:
    """HTML-escape text including quotes."""
    return html.escape(str(value or ""), quote=True)


def escape_xml(value: object) -> str:
    """Escape XML special characters safely."""
    text = str(value or "")
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _format_rfc822(iso_date_or_dt: str) -> str:
    """Convert YYYY-MM-DD or ISO-8601 string into RFC-822 RSS pubDate."""
    parsed = radar.parse_iso_datetime(iso_date_or_dt)
    if parsed is None:
        try:
            d = datetime.strptime(iso_date_or_dt[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            parsed = d
        except ValueError:
            parsed = datetime.now(timezone.utc)
    return format_datetime(parsed, usegmt=True)


def render_rss_feed(
    report: radar.RadarReport,
    site_base_url: str = DEFAULT_SITE_BASE_URL,
) -> str:
    """Render RSS 2.0 XML feed for the latest radar briefing."""
    base = sanitize_http_url(site_base_url).rstrip("/")
    if base == "#":
        base = DEFAULT_SITE_BASE_URL
    archive_url = f"{base}/archive/{esc(report.report_date)}.html"
    last_build = _format_rfc822(report.generated_at_utc)

    items_xml: list[str] = []
    for repo in report.repos:
        link = sanitize_http_url(repo.html_url)
        if link == "#":
            continue
        tags = ", ".join(repo.opportunity_tags)
        desc = (
            f"[{repo.language} | {repo.stars:,} stars | Score {repo.score:.1f}] "
            f"{repo.description} (Tracks: {tags})"
        )
        items_xml.append(
            "\n".join(
                [
                    "    <item>",
                    f"      <title>{escape_xml(f'[GitHub] {repo.full_name} ({repo.stars:,} stars)')}</title>",
                    f"      <link>{escape_xml(link)}</link>",
                    f"      <guid isPermaLink=\"true\">{escape_xml(link)}</guid>",
                    f"      <pubDate>{escape_xml(_format_rfc822(repo.pushed_at or repo.created_at or report.report_date))}</pubDate>",
                    f"      <category>{escape_xml('GitHub MCP & Agents')}</category>",
                    f"      <description>{escape_xml(desc)}</description>",
                    "    </item>",
                ]
            )
        )

    for post in report.hn_posts:
        link = sanitize_http_url(post.url)
        hn_link = sanitize_http_url(post.hn_url)
        primary_link = link if link != "#" else hn_link
        if primary_link == "#":
            continue
        desc = (
            f"[{post.source_tag} | {post.points} points, {post.num_comments} comments | "
            f"Score {post.score:.1f}] Discussion: {hn_link}"
        )
        items_xml.append(
            "\n".join(
                [
                    "    <item>",
                    f"      <title>{escape_xml(f'[HN] {post.title}')}</title>",
                    f"      <link>{escape_xml(primary_link)}</link>",
                    f"      <guid isPermaLink=\"true\">{escape_xml(hn_link if hn_link != '#' else primary_link)}</guid>",
                    f"      <pubDate>{escape_xml(_format_rfc822(post.created_at or report.report_date))}</pubDate>",
                    f"      <category>{escape_xml('Show HN Tools')}</category>",
                    f"      <description>{escape_xml(desc)}</description>",
                    "    </item>",
                ]
            )
        )

    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<rss version="2.0">',
            "  <channel>",
            "    <title>AI Automation, MCP &amp; n8n Radar — by PerryZ</title>",
            f"    <link>{escape_xml(base + '/')}</link>",
            "    <description>Zero-cost daily intelligence feed of trending GitHub AI/MCP repositories and Hacker News Show HN monetization signals by PerryZ.</description>",
            "    <language>en-us</language>",
            f"    <lastBuildDate>{escape_xml(last_build)}</lastBuildDate>",
            f"    <docs>{escape_xml(archive_url)}</docs>",
            *items_xml,
            "  </channel>",
            "</rss>",
            "",
        ]
    )


SITE_CSS = """
:root {
  --bg: #f8fafc;
  --surface: #ffffff;
  --surface-muted: #f1f5f9;
  --text: #0f172a;
  --text-muted: #475569;
  --border: #e2e8f0;
  --accent: #2563eb;
  --accent-soft: #eff6ff;
  --accent-border: #bfdbfe;
  --green: #16a34a;
  --green-hover: #15803d;
  --radius: 10px;
  --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.wrap {
  max-width: 1180px;
  margin: 0 auto;
  padding: 24px 20px 48px;
}
.topbar {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 20px 24px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
}
.brand-kicker {
  font-family: var(--mono);
  font-size: 12px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--accent);
  font-weight: 600;
}
h1 {
  margin: 4px 0 6px;
  font-size: 24px;
  line-height: 1.25;
  font-weight: 700;
}
.subtitle {
  margin: 0;
  color: var(--text-muted);
  font-size: 14px;
  max-width: 680px;
}
.meta-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.pill-link {
  display: inline-flex;
  align-items: center;
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface-muted);
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
}
.pill-link:hover {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  text-decoration: none;
}
.pill-link-green {
  background: var(--green);
  color: #ffffff;
  border-color: var(--green);
  font-weight: 600;
}
.pill-link-green:hover {
  background: var(--green-hover);
  border-color: var(--green-hover);
  color: #ffffff;
  text-decoration: none;
}
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 16px 0 20px;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 14px 16px;
}
.kpi-label {
  font-size: 12px;
  color: var(--text-muted);
  margin-bottom: 4px;
}
.kpi-value {
  font-family: var(--mono);
  font-size: 20px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.controls {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
.filter-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.filter-btn {
  appearance: none;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-muted);
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.filter-btn[aria-pressed="true"] {
  background: var(--text);
  color: #ffffff;
  border-color: var(--text);
}
.search-input {
  width: 260px;
  max-width: 100%;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  font-size: 14px;
}
.signal-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.signal-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
}
.signal-card[hidden] { display: none; }
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-muted);
}
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 6px;
  font-family: var(--mono);
  font-size: 11px;
  font-weight: 600;
  background: var(--accent-soft);
  color: var(--accent);
  border: 1px solid var(--accent-border);
}
.badge-hn {
  background: #fff7ed;
  color: #c2410c;
  border-color: #fed7aa;
}
.card-title {
  margin: 0;
  font-size: 16px;
  font-weight: 650;
  line-height: 1.35;
  word-break: break-word;
}
.card-desc {
  margin: 0;
  font-size: 13.5px;
  color: var(--text-muted);
}
.card-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--border);
  font-size: 12px;
  font-family: var(--mono);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.tag {
  background: var(--surface-muted);
  color: var(--text-muted);
  padding: 2px 7px;
  border-radius: 5px;
  font-size: 11px;
}
.section-title {
  margin: 32px 0 12px;
  font-size: 18px;
  font-weight: 700;
}
.showcase-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.showcase-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 18px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
}
.showcase-meta {
  font-family: var(--mono);
  font-size: 12px;
  color: var(--accent);
  font-weight: 600;
}
.showcase-cta {
  display: inline-block;
  padding: 7px 12px;
  border-radius: 7px;
  background: var(--accent);
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
}
.showcase-cta:hover {
  opacity: 0.92;
  text-decoration: none;
}
.empty-state {
  margin-top: 16px;
  padding: 24px;
  text-align: center;
  background: var(--surface);
  border: 1px dashed var(--border);
  border-radius: var(--radius);
  color: var(--text-muted);
}
.footer {
  margin-top: 36px;
  padding-top: 18px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  color: var(--text-muted);
}
@media (max-width: 768px) {
  .wrap { padding: 14px 12px 36px; }
  .topbar { padding: 16px; }
  h1 { font-size: 20px; }
  .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .signal-grid, .showcase-grid { grid-template-columns: 1fr; }
  .search-input { width: 100%; }
}
""".strip()

SITE_JS = """
(function () {
  var buttons = document.querySelectorAll('.filter-btn');
  var searchBox = document.getElementById('signal-search');
  var cards = document.querySelectorAll('.signal-card');
  var emptyEl = document.getElementById('empty-state');
  var countEl = document.getElementById('visible-count');
  var activeCategory = 'all';

  function applyFilter() {
    var q = searchBox ? searchBox.value.trim().toLowerCase() : '';
    var visible = 0;
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      var cat = card.getAttribute('data-category') || '';
      var hay = (card.getAttribute('data-search') || '').toLowerCase();
      var matchCat = activeCategory === 'all' || cat === activeCategory;
      var matchQuery = !q || hay.indexOf(q) !== -1;
      var show = matchCat && matchQuery;
      card.hidden = !show;
      if (show) { visible++; }
    }
    if (countEl) { countEl.textContent = String(visible); }
    if (emptyEl) { emptyEl.hidden = visible > 0; }
  }

  for (var i = 0; i < buttons.length; i++) {
    buttons[i].addEventListener('click', function () {
      activeCategory = this.getAttribute('data-filter') || 'all';
      for (var j = 0; j < buttons.length; j++) {
        buttons[j].setAttribute('aria-pressed', buttons[j] === this ? 'true' : 'false');
      }
      applyFilter();
    });
  }
  if (searchBox) {
    searchBox.addEventListener('input', applyFilter);
  }
  applyFilter();
})();
""".strip()


def _render_signal_cards(report: radar.RadarReport) -> str:
    cards: list[str] = []
    for repo in report.repos:
        url = sanitize_http_url(repo.html_url)
        search_blob = f"{repo.full_name} {repo.description} {repo.language} {' '.join(repo.opportunity_tags)}"
        tags_html = "".join(f'<span class="tag">{esc(t)}</span>' for t in repo.opportunity_tags)
        cards.append(
            f"""<article class="signal-card" data-category="github" data-search="{esc(search_blob)}">
  <div>
    <div class="card-head">
      <span class="badge">GitHub MCP &amp; Agents</span>
      <span>{esc(repo.language)} &middot; Score {repo.score:.1f}</span>
    </div>
    <h3 class="card-title"><a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(repo.full_name)}</a></h3>
    <p class="card-desc">{esc(repo.description)}</p>
  </div>
  <div>
    <div class="tag-list">{tags_html}</div>
    <div class="card-foot">
      <span>Stars: {repo.stars:,} &middot; Forks: {repo.forks:,}</span>
      <span>Pushed: {esc(repo.pushed_at or repo.created_at)}</span>
    </div>
  </div>
</article>"""
        )

    for post in report.hn_posts:
        url = sanitize_http_url(post.url)
        hn_url = sanitize_http_url(post.hn_url)
        search_blob = f"{post.title} {post.source_tag} {' '.join(post.opportunity_tags)}"
        tags_html = "".join(f'<span class="tag">{esc(t)}</span>' for t in post.opportunity_tags)
        cards.append(
            f"""<article class="signal-card" data-category="hn" data-search="{esc(search_blob)}">
  <div>
    <div class="card-head">
      <span class="badge badge-hn">Show HN Tools</span>
      <span>{esc(post.source_tag)} &middot; Score {post.score:.1f}</span>
    </div>
    <h3 class="card-title"><a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(post.title)}</a></h3>
    <p class="card-desc">Hacker News thread: <a href="{esc(hn_url)}" target="_blank" rel="noopener noreferrer">item?id={esc(post.object_id)}</a></p>
  </div>
  <div>
    <div class="tag-list">{tags_html}</div>
    <div class="card-foot">
      <span>{post.points} points &middot; {post.num_comments} comments</span>
      <span>{esc(post.created_at)}</span>
    </div>
  </div>
</article>"""
        )
    return "\n".join(cards)


def _render_showcase_section(cards: Sequence[ShowcaseCard]) -> str:
    items: list[str] = []
    for card in cards:
        items.append(
            f"""<article class="showcase-card">
  <div>
    <div class="showcase-meta">{esc(card.kind)} &middot; {esc(card.subtitle)}</div>
    <h3 class="card-title" style="margin-top:6px;">{esc(card.title)}</h3>
    <p class="card-desc" style="margin-top:6px;">{esc(card.summary)}</p>
  </div>
  <div class="card-foot">
    <span>{esc(card.pricing_or_cost)}</span>
    <a class="showcase-cta" href="{esc(sanitize_http_url(card.href))}" target="_blank" rel="noopener noreferrer">{esc(card.cta_label)}</a>
  </div>
</article>"""
        )
    return "\n".join(items)


def render_html_page(
    report: radar.RadarReport,
    *,
    is_archive_page: bool = False,
    archive_dates: Sequence[str] = (),
    showcase_cards: Sequence[ShowcaseCard] | None = None,
) -> str:
    """Render either the main index.html or an archive/YYYY-MM-DD.html page."""
    cards = showcase_cards if showcase_cards is not None else build_showcase_cards()
    prefix = "../" if is_archive_page else ""
    home_href = f"{prefix}index.html"
    feed_href = f"{prefix}feed.xml"
    today_archive_href = f"{prefix}archive/{esc(report.report_date)}.html"

    archive_links_html = ""
    if archive_dates:
        links = []
        for d in sorted(set(archive_dates), reverse=True)[:7]:
            href = f"{prefix}archive/{esc(d)}.html"
            links.append(f'<a class="pill-link" href="{href}">{esc(d)}</a>')
        archive_links_html = "".join(links)

    total_signals = len(report.repos) + len(report.hn_posts)
    title_suffix = f"Archive {report.report_date}" if is_archive_page else f"Daily Radar {report.report_date}"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>AI Automation, MCP &amp; n8n Radar — by PerryZ | {esc(title_suffix)}</title>
  <meta name="description" content="Zero-cost daily open-source AI automation, MCP server, and Show HN tooling intelligence by PerryZ, paired with free n8n templates and Apify PPE Actors.">
  <style>{SITE_CSS}</style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div>
        <div class="brand-kicker">PerryZ &middot; Open-Source AI Automation &amp; MCP Radar</div>
        <h1>AI Automation, MCP &amp; n8n Radar — by PerryZ ({esc(report.report_date)})</h1>
        <p class="subtitle">
          Curated zero-cost radar of high-velocity GitHub MCP/n8n repositories and Show HN developer tooling pain points.
          Generated UTC {esc(report.generated_at_utc)} (last {report.lookback_days} days).
        </p>
      </div>
      <nav class="meta-nav" aria-label="Primary navigation">
        <a class="pill-link" href="{home_href}">Latest Board</a>
        <a class="pill-link" href="{today_archive_href}">Today Archive</a>
        <a class="pill-link" href="{feed_href}">RSS Feed</a>
        <a class="pill-link pill-link-green" href="{esc(HIRE_PERRYZ_URL)}" target="_blank" rel="noopener noreferrer">Hire PerryZ (n8n / AI Agents)</a>
      </nav>
    </header>

    <section class="kpi-strip" aria-label="Briefing summary">
      <div class="kpi-card">
        <div class="kpi-label">GitHub MCP &amp; Agents</div>
        <div class="kpi-value">{len(report.repos)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Show HN &amp; Pain Points</div>
        <div class="kpi-value">{len(report.hn_posts)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Visible Signals</div>
        <div class="kpi-value" id="visible-count">{total_signals}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Automation Stack</div>
        <div class="kpi-value">3 n8n + 3 PPE</div>
      </div>
    </section>

    <section aria-label="Live signal feed">
      <div class="controls">
        <div class="filter-group" role="group" aria-label="Category filter">
          <button type="button" class="filter-btn" data-filter="all" aria-pressed="true">All ({total_signals})</button>
          <button type="button" class="filter-btn" data-filter="github" aria-pressed="false">GitHub MCP &amp; Agents ({len(report.repos)})</button>
          <button type="button" class="filter-btn" data-filter="hn" aria-pressed="false">Show HN Tools ({len(report.hn_posts)})</button>
        </div>
        <input id="signal-search" class="search-input" type="search" placeholder="Filter by repo, topic, or keyword..." aria-label="Filter signals">
      </div>

      <div class="signal-grid">
        {_render_signal_cards(report)}
      </div>
      <div id="empty-state" class="empty-state" hidden>No signals match the active category or search keyword.</div>
    </section>

    <section aria-label="Free n8n Templates and Apify PPE Actors">
      <h2 class="section-title">Free n8n Templates &amp; Apify 2026 PPE Components</h2>
      <div class="showcase-grid">
        {_render_showcase_section(cards)}
      </div>
    </section>

    <section aria-label="Daily archives">
      <h2 class="section-title">Daily Briefing Archives</h2>
      <div class="meta-nav">
        {archive_links_html or f'<a class="pill-link" href="{today_archive_href}">{esc(report.report_date)}</a>'}
      </div>
    </section>

    <footer class="footer">
      <div>
        Built by <strong>PerryZ</strong> &middot; Public GitHub &amp; Hacker News APIs &middot;
        <a href="{esc(DEFAULT_REPO_URL)}" target="_blank" rel="noopener noreferrer">Free n8n Templates</a> &middot;
        <a href="{esc(DEFAULT_APIFY_FEED_CLEANER_URL)}" target="_blank" rel="noopener noreferrer">AI Feed Cleaner (PPE)</a> &middot;
        <a href="{esc(DEFAULT_APIFY_GITHUB_RADAR_URL)}" target="_blank" rel="noopener noreferrer">GitHub Radar (PPE)</a> &middot;
        <a href="{esc(DEFAULT_APIFY_LLMS_BUNDLER_URL)}" target="_blank" rel="noopener noreferrer">llms.txt Bundler (PPE)</a>
      </div>
      <div class="meta-nav">
        <a class="pill-link pill-link-green" href="{esc(HIRE_PERRYZ_URL)}" target="_blank" rel="noopener noreferrer">Hire PerryZ (n8n / AI Agents)</a>
        <a href="{feed_href}">feed.xml</a> &middot; <a href="{today_archive_href}">archive/{esc(report.report_date)}.html</a>
      </div>
    </footer>
  </div>
  <script>{SITE_JS}</script>
</body>
</html>
"""


def _parse_markdown_briefing(md_path: Path) -> radar.RadarReport:
    """Parse an existing YYYY-MM-DD.md briefing file back into RadarReport."""
    text = md_path.read_text(encoding="utf-8")
    report_date = md_path.stem
    gen_match = re.search(r"Generated \(UTC\):\s*`([^`]+)`", text) or re.search(r"生成时间（UTC）：`([^`]+)`", text)
    days_match = re.search(r"Lookback Window:\s*`(\d+)`", text) or re.search(r"回溯窗口：近 `(\d+)` 天", text)
    generated_at = gen_match.group(1) if gen_match else f"{report_date}T00:00:00Z"
    lookback = int(days_match.group(1)) if days_match else 14

    repos: list[radar.RepoSignal] = []
    hn_posts: list[radar.HnSignal] = []
    section = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("## 2.") or line.startswith("## 二、"):
            section = "github"
            continue
        if line.startswith("## 3.") or line.startswith("## 三、"):
            section = "hn"
            continue
        if line.startswith("## 4.") or line.startswith("## 四、"):
            section = ""
            continue
        if not line.startswith("|") or line.startswith("| Rank") or line.startswith("| 排名") or line.startswith("|---"):
            continue

        cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip("|"))]
        if section == "github" and len(cells) >= 8 and cells[0].isdigit():
            m = re.match(r"\[([^\]]+)\]\(([^)]+)\)", cells[1])
            if not m:
                continue
            full_name, url = m.group(1), m.group(2)
            stars = int(cells[2].replace(",", "") or 0)
            lang = cells[3]
            pushed = cells[4]
            tags = tuple(t.strip() for t in cells[5].split("/") if t.strip())
            score = float(cells[6] or 0.0)
            desc = cells[7]
            repos.append(
                radar.RepoSignal(
                    full_name=full_name,
                    html_url=url,
                    description=desc,
                    stars=stars,
                    forks=0,
                    open_issues=0,
                    language=lang,
                    topics=(),
                    created_at=pushed,
                    pushed_at=pushed,
                    track_source="briefing",
                    score=score,
                    opportunity_tags=tags,
                )
            )
        elif section == "hn" and len(cells) >= 8 and cells[0].isdigit():
            m = re.match(r"\[(.+)\]\((.+?)\)\s+\(\[HN\]\((https?://[^)]+)\)\)", cells[1])
            if not m:
                continue
            title, url, hn_url = m.group(1), m.group(2), m.group(3)
            oid_m = re.search(r"id=(\d+)", hn_url)
            oid = oid_m.group(1) if oid_m else cells[0]
            points = int(cells[2].replace(",", "") or 0)
            comments = int(cells[3].replace(",", "") or 0)
            created = cells[4]
            source_tag = cells[5]
            tags = tuple(t.strip() for t in cells[6].split("/") if t.strip())
            score = float(cells[7] or 0.0)
            hn_posts.append(
                radar.HnSignal(
                    object_id=oid,
                    title=title,
                    url=url,
                    hn_url=hn_url,
                    author="unknown",
                    points=points,
                    num_comments=comments,
                    created_at=created,
                    source_tag=source_tag,
                    score=score,
                    opportunity_tags=tags,
                )
            )

    return radar.RadarReport(
        report_date=report_date,
        generated_at_utc=generated_at,
        lookback_days=lookback,
        repos=repos,
        hn_posts=hn_posts,
        errors=[],
    )


def build_static_site(
    report: radar.RadarReport,
    site_dir: Path,
    site_base_url: str = DEFAULT_SITE_BASE_URL,
) -> dict[str, Path]:
    """Write index.html, feed.xml, .nojekyll, and archive/YYYY-MM-DD.html."""
    archive_dir = site_dir / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    for old_html in archive_dir.glob("*.html"):
        try:
            text = old_html.read_text(encoding="utf-8", errors="ignore")
            if any(tag in text for tag in LEGACY_ARCHIVE_CN_TAGS):
                old_html.unlink()
        except OSError:
            pass

    existing_dates = [p.stem for p in archive_dir.glob("*.html") if re.match(r"^\d{4}-\d{2}-\d{2}$", p.stem)]
    all_dates = sorted(set(existing_dates + [report.report_date]), reverse=True)
    cards = build_showcase_cards()

    index_path = site_dir / "index.html"
    archive_path = archive_dir / f"{report.report_date}.html"
    feed_path = site_dir / "feed.xml"
    nojekyll_path = site_dir / ".nojekyll"

    index_path.write_text(
        render_html_page(report, is_archive_page=False, archive_dates=all_dates, showcase_cards=cards),
        encoding="utf-8",
    )
    archive_path.write_text(
        render_html_page(report, is_archive_page=True, archive_dates=all_dates, showcase_cards=cards),
        encoding="utf-8",
    )
    feed_path.write_text(render_rss_feed(report, site_base_url=site_base_url), encoding="utf-8")
    nojekyll_path.write_text("", encoding="utf-8")

    return {
        "index": index_path,
        "archive": archive_path,
        "feed": feed_path,
        "nojekyll": nojekyll_path,
    }


def default_site_dir() -> Path:
    """Resolve repository root docs/ directory."""
    return Path(__file__).resolve().parents[1] / "docs"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages portal from a radar briefing.")
    parser.add_argument(
        "--briefing",
        type=Path,
        default=None,
        help="Path to YYYY-MM-DD.md briefing (defaults to newest file in data/briefings/).",
    )
    parser.add_argument(
        "--site-dir",
        type=Path,
        default=default_site_dir(),
        help="Output static site directory.",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default=DEFAULT_SITE_BASE_URL,
        help="Canonical base URL used in RSS feed links.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    briefing_path = args.briefing
    if briefing_path is None:
        briefings = sorted(radar.default_output_dir().glob("*.md"))
        if not briefings:
            print("[ERROR] No Markdown briefings found in data/briefings/.", file=sys.stderr)
            return 2
        briefing_path = briefings[-1]

    if not briefing_path.exists():
        print(f"[ERROR] Briefing not found: {briefing_path}", file=sys.stderr)
        return 2

    report = _parse_markdown_briefing(briefing_path)
    outputs = build_static_site(report, args.site_dir, site_base_url=args.base_url)
    print(
        f"[OK] Static site built in {args.site_dir}: "
        f"index={outputs['index'].name}, archive={outputs['archive'].name}, feed={outputs['feed'].name}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
