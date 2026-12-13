#!/usr/bin/env python3
"""Zero-cost daily intelligence radar for GitHub & Hacker News by PerryZ."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import html
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Callable, Sequence
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_USER_AGENT = "PerryZ-AI-Automation-Radar/1.0 (pure-stdlib; open-source)"
GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"
HN_ALGOLIA_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
HN_FIREBASE_TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_FIREBASE_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{item_id}.json"

COMPLIANCE_BLOCKLIST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\btelegram\s*(group|bot|scraper|spam|forward)\b", re.I),
    re.compile(r"\b(bypass|crack|unlocker|paywall|captcha\s*solver)\b", re.I),
    re.compile(r"\b(doxx|personal\s*data\s*dump|phone\s*leak|credential\s*stuff)\b", re.I),
    re.compile(r"\b(crypto\s*arbitrage|binance\s*bot|mev\s*bot|live\s*trading\s*bot|forex\s*ea)\b", re.I),
    re.compile(r"\breverse\s*engineer", re.I),
)

GITHUB_FIT_WEIGHTS: dict[str, float] = {
    "mcp": 18.0, "model context protocol": 18.0, "n8n": 16.0, "apify": 14.0,
    "llms.txt": 15.0, "workflow": 10.0, "automation": 9.0, "agent": 8.0,
    "scraper": 9.0, "crawler": 8.0, "markdown": 8.0, "dashboard": 9.0,
    "rag": 10.0, "cli": 7.0, "local-first": 10.0, "self-hosted": 9.0,
}

HN_FIT_WEIGHTS: dict[str, float] = {
    "show hn": 12.0, "monetiz": 14.0, "revenue": 12.0, "pricing": 12.0,
    "saas": 10.0, "indie": 10.0, "b2b": 10.0, "pain": 12.0, "workflow": 10.0,
    "automation": 10.0, "mcp": 15.0, "n8n": 14.0, "apify": 14.0,
    "llms.txt": 15.0, "scrap": 10.0, "cli": 8.0, "pdf": 8.0, "rag": 10.0,
    "local": 8.0, "self-host": 10.0,
}

JsonFetcher = Callable[[str, dict[str, str]], Any]


@dataclass(frozen=True)
class RepoSignal:
    full_name: str
    html_url: str
    description: str
    stars: int
    forks: int
    open_issues: int
    language: str
    topics: tuple[str, ...]
    created_at: str
    pushed_at: str
    track_source: str
    score: float = 0.0
    opportunity_tags: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class HnSignal:
    object_id: str
    title: str
    url: str
    hn_url: str
    author: str
    points: int
    num_comments: int
    created_at: str
    source_tag: str
    score: float = 0.0
    opportunity_tags: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class RadarReport:
    report_date: str
    generated_at_utc: str
    lookback_days: int
    repos: list[RepoSignal]
    hn_posts: list[HnSignal]
    errors: list[str]


def default_fetch_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> Any:
    req_headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    request = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def is_compliant_text(text: str) -> bool:
    if not text:
        return True
    return not any(p.search(text) for p in COMPLIANCE_BLOCKLIST_PATTERNS)


def parse_iso_datetime(value: str) -> datetime | None:
    if not value:
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def clean_text(text: str | None, max_len: int = 180) -> str:
    if not text:
        return ""
    normalized = re.sub(r"\s+", " ", html.unescape(text)).strip()
    return normalized if len(normalized) <= max_len else normalized[: max_len - 3].rstrip() + "..."


def classify_opportunity_tags(text: str) -> tuple[str, ...]:
    lower = text.lower()
    tags: list[str] = []
    if any(k in lower for k in ("mcp", "n8n", "apify", "scraper", "crawler", "extract", "markdown", "rss", "feed", "llms.txt")):
        tags.append("MCP & Data Pipelines")
    if any(k in lower for k in ("dashboard", "csv", "excel", "pdf", "pandoc", "local", "desktop", "cli", "workflow", "report", "rag")):
        tags.append("Local-First & CLI")
    if any(k in lower for k in ("b2b", "monetiz", "pricing", "saas", "indie", "agent", "skill", "codex", "claude")):
        tags.append("AI Agents & B2B")
    if not tags:
        tags.append("Ecosystem Pulse")
    return tuple(tags)


def score_github_repo(item: dict[str, Any], anchor_dt: datetime) -> float:
    stars = max(int(item.get("stargazers_count") or 0), 0)
    forks = max(int(item.get("forks_count") or 0), 0)
    topics = item.get("topics") or []
    blob = f"{item.get('full_name') or ''} {item.get('description') or ''} {' '.join(str(t) for t in topics)}".lower()
    created_dt = parse_iso_datetime(str(item.get("created_at") or ""))
    age_days = max((anchor_dt - created_dt).total_seconds() / 86400.0, 1.0) if created_dt else 365.0
    velocity = stars / age_days
    star_score = math.log10(stars + 1.0) * 18.0
    velocity_score = min(velocity * 1.5, 45.0)
    fork_score = math.log10(forks + 1.0) * 6.0
    keyword_bonus = min(sum(w for kw, w in GITHUB_FIT_WEIGHTS.items() if kw in blob), 60.0)
    return round(star_score + velocity_score + fork_score + keyword_bonus, 2)


def score_hn_post(item: dict[str, Any]) -> float:
    points = max(int(item.get("points") or item.get("score") or 0), 0)
    comments = max(int(item.get("num_comments") or item.get("descendants") or 0), 0)
    lower = str(item.get("title") or "").lower()
    traction = math.log10(points + 1.0) * 20.0 + math.log10(comments + 1.0) * 15.0
    keyword_bonus = min(sum(w for kw, w in HN_FIT_WEIGHTS.items() if kw in lower), 55.0)
    return round(traction + keyword_bonus, 2)


def build_github_queries(anchor_date: date, lookback_days: int) -> list[tuple[str, str, str]]:
    since_created = (anchor_date - timedelta(days=max(lookback_days, 1) + 1)).isoformat()
    since_pushed = (anchor_date - timedelta(days=min(max(lookback_days, 1), 14) + 1)).isoformat()
    return [
        ("Surging MCP & n8n", f"mcp OR n8n OR apify created:>{since_created} stars:>10", "stars"),
        ("Active MCP & Agent Infra", f"topic:mcp pushed:>{since_pushed} stars:>80", "updated"),
        ("Workflow & Data Automation", f"automation OR workflow OR scraper ai pushed:>{since_pushed} stars:>150", "stars"),
    ]


def fetch_github_signals(
    anchor_date: date, lookback_days: int = 14, per_query_limit: int = 10, total_limit: int = 18,
    fetcher: JsonFetcher = default_fetch_json, github_token: str | None = None, sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[list[RepoSignal], list[str]]:
    headers = {"Accept": "application/vnd.github+json"}
    token = github_token if github_token is not None else os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    anchor_dt = datetime.combine(anchor_date, datetime.max.time(), tzinfo=timezone.utc)
    seen: dict[str, RepoSignal] = {}
    errors: list[str] = []
    queries = build_github_queries(anchor_date, lookback_days)
    for idx, (track_label, q, sort_by) in enumerate(queries):
        params = urllib.parse.urlencode({"q": q, "sort": sort_by, "order": "desc", "per_page": str(max(1, min(per_query_limit, 30)))})
        try:
            payload = fetcher(f"{GITHUB_SEARCH_URL}?{params}", headers)
        except Exception as exc:
            errors.append(f"GitHub query '{track_label}' error: {exc}")
            continue
        for item in payload.get("items") or []:
            full_name = str(item.get("full_name") or "").strip()
            if not full_name:
                continue
            desc = clean_text(item.get("description"), max_len=200)
            topics = tuple(str(t) for t in (item.get("topics") or ())[:6])
            combined_text = f"{full_name} {desc} {' '.join(topics)}"
            if not is_compliant_text(combined_text):
                continue
            score = score_github_repo(item, anchor_dt)
            signal = RepoSignal(
                full_name=full_name,
                html_url=str(item.get("html_url") or f"https://github.com/{full_name}"),
                description=desc or "No repository description provided.",
                stars=int(item.get("stargazers_count") or 0),
                forks=int(item.get("forks_count") or 0),
                open_issues=int(item.get("open_issues_count") or 0),
                language=str(item.get("language") or "Unknown"),
                topics=topics,
                created_at=str(item.get("created_at") or "")[:10],
                pushed_at=str(item.get("pushed_at") or "")[:10],
                track_source=track_label,
                score=score,
                opportunity_tags=classify_opportunity_tags(combined_text),
            )
            if full_name not in seen or signal.score > seen[full_name].score:
                seen[full_name] = signal
        if idx < len(queries) - 1 and not token:
            sleep_fn(1.0)
    ranked = sorted(seen.values(), key=lambda r: (r.score, r.stars), reverse=True)
    return ranked[:total_limit], errors


def fetch_hn_signals(
    anchor_date: date, lookback_days: int = 14, hits_per_query: int = 15, total_limit: int = 18,
    fetcher: JsonFetcher = default_fetch_json,
) -> tuple[list[HnSignal], list[str]]:
    anchor_dt = datetime.combine(anchor_date, datetime.max.time(), tzinfo=timezone.utc)
    cutoff_ts = int((anchor_dt - timedelta(days=max(lookback_days, 1) + 1)).timestamp())
    queries = [
        ("Show HN Launches", f"{HN_ALGOLIA_SEARCH_URL}?" + urllib.parse.urlencode({"tags": "show_hn", "numericFilters": f"created_at_i>{cutoff_ts},points>=20", "hitsPerPage": str(hits_per_query)})),
        ("Workflow & SaaS Signals", f"{HN_ALGOLIA_SEARCH_URL}?" + urllib.parse.urlencode({"query": "workflow OR automation OR MCP OR n8n OR RAG OR scraper OR SaaS", "tags": "story", "numericFilters": f"created_at_i>{cutoff_ts},points>=25", "hitsPerPage": str(hits_per_query)})),
    ]
    seen: dict[str, HnSignal] = {}
    errors: list[str] = []
    for label, url in queries:
        try:
            payload = fetcher(url, {})
        except Exception as exc:
            errors.append(f"HN Algolia '{label}' error: {exc}")
            continue
        for hit in payload.get("hits") or []:
            oid = str(hit.get("objectID") or "").strip()
            title = clean_text(hit.get("title"), max_len=160)
            if not oid or not title or not is_compliant_text(title):
                continue
            hn_url = f"https://news.ycombinator.com/item?id={oid}"
            signal = HnSignal(
                object_id=oid, title=title, url=str(hit.get("url") or "").strip() or hn_url, hn_url=hn_url,
                author=str(hit.get("author") or "unknown"), points=int(hit.get("points") or 0),
                num_comments=int(hit.get("num_comments") or 0), created_at=str(hit.get("created_at") or "")[:10],
                source_tag=label, score=score_hn_post(hit), opportunity_tags=classify_opportunity_tags(title),
            )
            if oid not in seen or signal.score > seen[oid].score:
                seen[oid] = signal
    try:
        top_ids = fetcher(HN_FIREBASE_TOP_URL, {})
        if isinstance(top_ids, list):
            for item_id in top_ids[:10]:
                oid = str(item_id)
                if oid in seen:
                    continue
                try:
                    item = fetcher(HN_FIREBASE_ITEM_URL.format(item_id=oid), {})
                except Exception:
                    continue
                if not isinstance(item, dict):
                    continue
                title = clean_text(item.get("title"), max_len=160)
                if not title or not is_compliant_text(title):
                    continue
                created_ts = int(item.get("time") or 0)
                created_str = datetime.fromtimestamp(created_ts, tz=timezone.utc).date().isoformat() if created_ts else anchor_date.isoformat()
                hn_url = f"https://news.ycombinator.com/item?id={oid}"
                points = int(item.get("score") or 0)
                comments = int(item.get("descendants") or 0)
                tags = classify_opportunity_tags(title)
                if tags == ("Ecosystem Pulse",) and points < 150:
                    continue
                seen[oid] = HnSignal(
                    object_id=oid, title=title, url=str(item.get("url") or "").strip() or hn_url, hn_url=hn_url,
                    author=str(item.get("by") or "unknown"), points=points, num_comments=comments, created_at=created_str,
                    source_tag="HN Top Pulse", score=score_hn_post({"title": title, "points": points, "num_comments": comments}),
                    opportunity_tags=tags,
                )
    except Exception as exc:
        errors.append(f"HN Firebase Top error: {exc}")
    ranked = sorted(seen.values(), key=lambda p: (p.score, p.points), reverse=True)
    return ranked[:total_limit], errors


def render_markdown_briefing(report: RadarReport) -> str:
    lines = [
        f"# Daily AI Automation & MCP Radar ({report.report_date})", "",
        f"> Generated (UTC): `{report.generated_at_utc}` | Lookback Window: `{report.lookback_days}` days | Source: Public GitHub & Hacker News APIs", "",
        "## 1. Signal Summary", "",
        f"- High-Velocity GitHub Repositories: **{len(report.repos)}**",
        f"- Hacker News Show HN & Workflow Signals: **{len(report.hn_posts)}**",
        "", "## 2. Trending GitHub AI Automation, MCP & Developer Repositories", "",
        "| Rank | Repository | Stars | Language | Last Push | Categories | Score | Summary |",
        "|---:|---|---:|---|---|---|---:|---|",
    ]
    for idx, repo in enumerate(report.repos, start=1):
        lines.append(f"| {idx} | [{repo.full_name}]({repo.html_url}) | {repo.stars:,} | {repo.language} | {repo.pushed_at or repo.created_at} | {' / '.join(repo.opportunity_tags)} | {repo.score:.1f} | {repo.description.replace('|', '\\|')} |")
    lines.extend(["", "## 3. Hacker News Show HN & Workflow Discussions", "", "| Rank | Story & Thread | Points | Comments | Date | Feed | Categories | Score |", "|---:|---|---:|---:|---|---|---|---:|"])
    for idx, post in enumerate(report.hn_posts, start=1):
        lines.append(f"| {idx} | [{post.title.replace('|', '\\|')}]({post.url}) ([HN]({post.hn_url})) | {post.points} | {post.num_comments} | {post.created_at} | {post.source_tag} | {' / '.join(post.opportunity_tags)} | {post.score:.1f} |")
    lines.append("")
    return "\n".join(lines)


def run_radar(
    anchor_date: date, output_dir: Path, lookback_days: int = 14, github_limit: int = 18, hn_limit: int = 18,
    fetcher: JsonFetcher = default_fetch_json, github_token: str | None = None, sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[RadarReport, Path]:
    repos, gh_errors = fetch_github_signals(anchor_date=anchor_date, lookback_days=lookback_days, total_limit=github_limit, fetcher=fetcher, github_token=github_token, sleep_fn=sleep_fn)
    hn_posts, hn_errors = fetch_hn_signals(anchor_date=anchor_date, lookback_days=lookback_days, total_limit=hn_limit, fetcher=fetcher)
    report = RadarReport(report_date=anchor_date.isoformat(), generated_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), lookback_days=lookback_days, repos=repos, hn_posts=hn_posts, errors=gh_errors + hn_errors)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{report.report_date}.md"
    out_path.write_text(render_markdown_briefing(report), encoding="utf-8")
    return report, out_path


def default_output_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "data" / "briefings"


def default_site_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "docs"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Zero-cost GitHub + Hacker News AI automation & MCP intelligence radar.")
    parser.add_argument("--date", type=str, default="")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--github-limit", type=int, default=18)
    parser.add_argument("--hn-limit", type=int, default=18)
    parser.add_argument("--output-dir", type=Path, default=default_output_dir())
    parser.add_argument("--build-site", action="store_true")
    parser.add_argument("--site-dir", type=Path, default=default_site_dir())
    parser.add_argument("--site-base-url", type=str, default="https://zhangperry.github.io/ai-automation-radar")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    anchor_date = date.fromisoformat(args.date) if args.date else datetime.now(timezone.utc).date()
    this_dir = str(Path(__file__).resolve().parent)
    if this_dir not in sys.path:
        sys.path.insert(0, this_dir)
    report, out_path = run_radar(anchor_date=anchor_date, output_dir=args.output_dir, lookback_days=max(1, args.days), github_limit=max(1, args.github_limit), hn_limit=max(1, args.hn_limit))
    print(f"[OK] Briefing: {out_path} | GitHub: {len(report.repos)} | HN: {len(report.hn_posts)}")
    if args.build_site:
        import site_builder
        site_builder.build_static_site(report, args.site_dir, site_base_url=args.site_base_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
