#!/usr/bin/env python3
"""Zero-cost real-time intelligence radar for GitHub & Hacker News.

Pure Python standard library implementation. Fetches public GitHub repository
trends (AI automation, MCP, n8n, CLI/data tooling) and Hacker News Top / Show HN
monetization & pain-point discussions, filters out non-compliant topics, scores
commercial fit for $0-startup monetization, and writes a dated Markdown briefing.
"""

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

DEFAULT_USER_AGENT = "SelfSustaining-IntelRadar/1.0 (pure-stdlib; zero-cost)"
GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"
HN_ALGOLIA_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
HN_ALGOLIA_BY_DATE_URL = "https://hn.algolia.com/api/v1/search_by_date"
HN_FIREBASE_TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_FIREBASE_SHOW_URL = "https://hacker-news.firebaseio.com/v0/showstories.json"
HN_FIREBASE_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{item_id}.json"

# Compliance & project red-line blocklist (no grey-market TG, paywall bypass,
# personal privacy scraping, or live quant trading bots).
COMPLIANCE_BLOCKLIST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\btelegram\s*(group|bot|scraper|spam|forward)\b", re.I),
    re.compile(r"\b(bypass|crack|unlocker|paywall|captcha\s*solver)\b", re.I),
    re.compile(r"\b(doxx|personal\s*data\s*dump|phone\s*leak|credential\s*stuff)\b", re.I),
    re.compile(r"\b(crypto\s*arbitrage|binance\s*bot|mev\s*bot|live\s*trading\s*bot|forex\s*ea)\b", re.I),
    re.compile(r"\breverse\s*engineer", re.I),
    re.compile(r"(刷单|灰产|破解付费墙|代考|代写论文)"),
)

# Keyword weights for scoring commercial fit.
GITHUB_FIT_WEIGHTS: dict[str, float] = {
    "mcp": 18.0,
    "model context protocol": 18.0,
    "n8n": 16.0,
    "apify": 14.0,
    "workflow": 10.0,
    "automation": 9.0,
    "agent": 8.0,
    "scraper": 9.0,
    "crawler": 8.0,
    "markdown": 8.0,
    "dashboard": 9.0,
    "ffmpeg": 10.0,
    "subtitle": 10.0,
    "cli": 7.0,
    "local-first": 10.0,
    "bounty": 8.0,
}

HN_FIT_WEIGHTS: dict[str, float] = {
    "show hn": 12.0,
    "monetiz": 16.0,
    "revenue": 14.0,
    "pricing": 14.0,
    "saas": 10.0,
    "indie": 10.0,
    "b2b": 10.0,
    "pain": 12.0,
    "workflow": 10.0,
    "automation": 10.0,
    "mcp": 15.0,
    "n8n": 14.0,
    "apify": 14.0,
    "scrap": 10.0,
    "cli": 8.0,
    "pdf": 8.0,
    "pandoc": 8.0,
    "local": 8.0,
    "self-host": 10.0,
    "bounty": 10.0,
}

JsonFetcher = Callable[[str, dict[str, str]], Any]


@dataclass(frozen=True)
class RepoSignal:
    """Normalized GitHub repository signal."""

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
    """Normalized Hacker News story signal."""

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
    """Complete intelligence radar output bundle."""

    report_date: str
    generated_at_utc: str
    lookback_days: int
    repos: list[RepoSignal]
    hn_posts: list[HnSignal]
    errors: list[str]


def default_fetch_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> Any:
    """Fetch JSON over HTTPS using Python standard library only."""
    req_headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    request = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def is_compliant_text(text: str) -> bool:
    """Return False if text triggers compliance/red-line patterns."""
    if not text:
        return True
    for pattern in COMPLIANCE_BLOCKLIST_PATTERNS:
        if pattern.search(text):
            return False
    return True


def parse_iso_datetime(value: str) -> datetime | None:
    """Parse ISO-8601 timestamps like 2026-12-10T07:13:21Z into UTC datetime."""
    if not value:
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def clean_text(text: str | None, max_len: int = 180) -> str:
    """Normalize whitespace, unescape HTML entities, and truncate cleanly."""
    if not text:
        return ""
    un = html.unescape(text)
    normalized = re.sub(r"\s+", " ", un).strip()
    if len(normalized) <= max_len:
        return normalized
    return normalized[: max_len - 3].rstrip() + "..."


def classify_opportunity_tags(text: str) -> tuple[str, ...]:
    """Tag signal with project monetization tracks."""
    lower = text.lower()
    tags: list[str] = []
    if any(k in lower for k in ("mcp", "n8n", "apify", "scraper", "crawler", "extract", "markdown", "rss", "feed")):
        tags.append("Apify-PPE/n8n")
    if any(k in lower for k in ("ffmpeg", "subtitle", "dashboard", "csv", "excel", "pdf", "pandoc", "local", "desktop", "cli", "workflow", "report")):
        tags.append("闲鱼高客单成品")
    if any(k in lower for k in ("bounty", "monetiz", "pricing", "saas", "indie", "agent", "skill", "codex", "claude")):
        tags.append("新机会/工具链")
    if not tags:
        tags.append("行业观察")
    return tuple(tags)


def score_github_repo(item: dict[str, Any], anchor_dt: datetime) -> float:
    """Score a GitHub repository for momentum and commercial relevance."""
    stars = max(int(item.get("stargazers_count") or 0), 0)
    forks = max(int(item.get("forks_count") or 0), 0)
    topics = item.get("topics") or []
    blob = " ".join(
        [
            str(item.get("full_name") or ""),
            str(item.get("description") or ""),
            " ".join(str(t) for t in topics),
        ]
    ).lower()

    created_dt = parse_iso_datetime(str(item.get("created_at") or ""))
    age_days = max((anchor_dt - created_dt).total_seconds() / 86400.0, 1.0) if created_dt else 365.0
    velocity = stars / age_days

    star_score = math.log10(stars + 1.0) * 18.0
    velocity_score = min(velocity * 1.5, 45.0)
    fork_score = math.log10(forks + 1.0) * 6.0

    keyword_bonus = 0.0
    for kw, weight in GITHUB_FIT_WEIGHTS.items():
        if kw in blob:
            keyword_bonus += weight
    keyword_bonus = min(keyword_bonus, 60.0)

    return round(star_score + velocity_score + fork_score + keyword_bonus, 2)


def score_hn_post(item: dict[str, Any]) -> float:
    """Score a Hacker News post for community traction and monetization relevance."""
    points = max(int(item.get("points") or item.get("score") or 0), 0)
    comments = max(int(item.get("num_comments") or item.get("descendants") or 0), 0)
    title = str(item.get("title") or "")
    lower = title.lower()

    traction = math.log10(points + 1.0) * 20.0 + math.log10(comments + 1.0) * 15.0
    keyword_bonus = 0.0
    for kw, weight in HN_FIT_WEIGHTS.items():
        if kw in lower:
            keyword_bonus += weight
    keyword_bonus = min(keyword_bonus, 55.0)
    return round(traction + keyword_bonus, 2)


def build_github_queries(anchor_date: date, lookback_days: int) -> list[tuple[str, str, str]]:
    """Build (track_label, query, sort_by) tuples compatible with GitHub Search API.

    Note: GitHub Search API rejects nested parentheses and >5 boolean operators
    with HTTP 422, so each query uses flat qualifiers and at most 2-3 ORs.
    """
    # Subtract 1 extra day to absorb local-vs-UTC timezone offsets cleanly.
    since_created = (anchor_date - timedelta(days=max(lookback_days, 1) + 1)).isoformat()
    since_pushed = (anchor_date - timedelta(days=min(max(lookback_days, 1), 14) + 1)).isoformat()
    return [
        (
            "新锐飙升(MCP/n8n/Apify)",
            f"mcp OR n8n OR apify created:>{since_created} stars:>10",
            "stars",
        ),
        (
            "活跃高星(MCP与Agent自动化)",
            f"topic:mcp pushed:>{since_pushed} stars:>80",
            "updated",
        ),
        (
            "变现工具链(自动化/工作流/采集)",
            f"automation OR workflow OR scraper ai pushed:>{since_pushed} stars:>150",
            "stars",
        ),
    ]


def fetch_github_signals(
    anchor_date: date,
    lookback_days: int = 14,
    per_query_limit: int = 10,
    total_limit: int = 18,
    fetcher: JsonFetcher = default_fetch_json,
    github_token: str | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[list[RepoSignal], list[str]]:
    """Query public GitHub Search API and return deduplicated, scored RepoSignals."""
    headers = {"Accept": "application/vnd.github+json"}
    token = github_token if github_token is not None else os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    anchor_dt = datetime.combine(anchor_date, datetime.max.time(), tzinfo=timezone.utc)
    seen: dict[str, RepoSignal] = {}
    errors: list[str] = []

    queries = build_github_queries(anchor_date, lookback_days)
    for idx, (track_label, q, sort_by) in enumerate(queries):
        params = urllib.parse.urlencode(
            {
                "q": q,
                "sort": sort_by,
                "order": "desc",
                "per_page": str(max(1, min(per_query_limit, 30))),
            }
        )
        url = f"{GITHUB_SEARCH_URL}?{params}"
        try:
            payload = fetcher(url, headers)
        except urllib.error.HTTPError as exc:
            errors.append(f"GitHub query '{track_label}' HTTP {exc.code}: {exc.reason}")
            continue
        except Exception as exc:  # noqa: BLE001
            errors.append(f"GitHub query '{track_label}' error: {exc}")
            continue

        items = payload.get("items") or []
        for item in items:
            full_name = str(item.get("full_name") or "").strip()
            if not full_name:
                continue
            desc = clean_text(item.get("description"), max_len=200)
            topics = tuple(str(t) for t in (item.get("topics") or ())[:6])
            combined_text = f"{full_name} {desc} {' '.join(topics)}"
            if not is_compliant_text(combined_text):
                continue

            score = score_github_repo(item, anchor_dt)
            tags = classify_opportunity_tags(combined_text)
            signal = RepoSignal(
                full_name=full_name,
                html_url=str(item.get("html_url") or f"https://github.com/{full_name}"),
                description=desc or "（无仓库简介）",
                stars=int(item.get("stargazers_count") or 0),
                forks=int(item.get("forks_count") or 0),
                open_issues=int(item.get("open_issues_count") or 0),
                language=str(item.get("language") or "Unknown"),
                topics=topics,
                created_at=str(item.get("created_at") or "")[:10],
                pushed_at=str(item.get("pushed_at") or "")[:10],
                track_source=track_label,
                score=score,
                opportunity_tags=tags,
            )
            existing = seen.get(full_name)
            if existing is None or signal.score > existing.score:
                seen[full_name] = signal

        # Respect unauthenticated GitHub Search rate limit (10 req/min).
        if idx < len(queries) - 1 and not token:
            sleep_fn(1.0)

    ranked = sorted(seen.values(), key=lambda r: (r.score, r.stars), reverse=True)
    return ranked[:total_limit], errors


def fetch_hn_signals(
    anchor_date: date,
    lookback_days: int = 14,
    hits_per_query: int = 15,
    total_limit: int = 18,
    fetcher: JsonFetcher = default_fetch_json,
) -> tuple[list[HnSignal], list[str]]:
    """Fetch Hacker News Show HN & Top monetization/pain-point stories via public APIs."""
    anchor_dt = datetime.combine(anchor_date, datetime.max.time(), tzinfo=timezone.utc)
    cutoff_ts = int((anchor_dt - timedelta(days=max(lookback_days, 1) + 1)).timestamp())

    queries: list[tuple[str, str]] = [
        (
            "Show HN 近期高赞",
            f"{HN_ALGOLIA_SEARCH_URL}?"
            + urllib.parse.urlencode(
                {
                    "tags": "show_hn",
                    "numericFilters": f"created_at_i>{cutoff_ts},points>=20",
                    "hitsPerPage": str(hits_per_query),
                }
            ),
        ),
        (
            "变现/定价/痛点热帖",
            f"{HN_ALGOLIA_SEARCH_URL}?"
            + urllib.parse.urlencode(
                {
                    "query": "monetize OR pricing OR SaaS OR workflow OR automation OR MCP OR scraper OR indie",
                    "tags": "story",
                    "numericFilters": f"created_at_i>{cutoff_ts},points>=25",
                    "hitsPerPage": str(hits_per_query),
                }
            ),
        ),
    ]

    seen: dict[str, HnSignal] = {}
    errors: list[str] = []

    for label, url in queries:
        try:
            payload = fetcher(url, {})
        except urllib.error.HTTPError as exc:
            errors.append(f"HN Algolia '{label}' HTTP {exc.code}: {exc.reason}")
            continue
        except Exception as exc:  # noqa: BLE001
            errors.append(f"HN Algolia '{label}' error: {exc}")
            continue

        for hit in payload.get("hits") or []:
            oid = str(hit.get("objectID") or "").strip()
            title = clean_text(hit.get("title"), max_len=160)
            if not oid or not title or not is_compliant_text(title):
                continue
            hn_url = f"https://news.ycombinator.com/item?id={oid}"
            target_url = str(hit.get("url") or "").strip() or hn_url
            signal = HnSignal(
                object_id=oid,
                title=title,
                url=target_url,
                hn_url=hn_url,
                author=str(hit.get("author") or "unknown"),
                points=int(hit.get("points") or 0),
                num_comments=int(hit.get("num_comments") or 0),
                created_at=str(hit.get("created_at") or "")[:10],
                source_tag=label,
                score=score_hn_post(hit),
                opportunity_tags=classify_opportunity_tags(title),
            )
            existing = seen.get(oid)
            if existing is None or signal.score > existing.score:
                seen[oid] = signal

    # Also pull current HN Top Stories via Firebase API (top 10) for real-time pulse.
    try:
        top_ids = fetcher(HN_FIREBASE_TOP_URL, {})
        if isinstance(top_ids, list):
            for item_id in top_ids[:10]:
                oid = str(item_id)
                if oid in seen:
                    continue
                try:
                    item = fetcher(HN_FIREBASE_ITEM_URL.format(item_id=oid), {})
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(item, dict):
                    continue
                title = clean_text(item.get("title"), max_len=160)
                if not title or not is_compliant_text(title):
                    continue
                created_ts = int(item.get("time") or 0)
                created_str = (
                    datetime.fromtimestamp(created_ts, tz=timezone.utc).date().isoformat()
                    if created_ts
                    else anchor_date.isoformat()
                )
                hn_url = f"https://news.ycombinator.com/item?id={oid}"
                target_url = str(item.get("url") or "").strip() or hn_url
                points = int(item.get("score") or 0)
                comments = int(item.get("descendants") or 0)
                # Keep top stories that either have AI/tool/monetization fit or high traction.
                tags = classify_opportunity_tags(title)
                if tags == ("行业观察",) and points < 150:
                    continue
                seen[oid] = HnSignal(
                    object_id=oid,
                    title=title,
                    url=target_url,
                    hn_url=hn_url,
                    author=str(item.get("by") or "unknown"),
                    points=points,
                    num_comments=comments,
                    created_at=created_str,
                    source_tag="HN Top 实时脉冲",
                    score=score_hn_post({"title": title, "points": points, "num_comments": comments}),
                    opportunity_tags=tags,
                )
    except Exception as exc:  # noqa: BLE001
        errors.append(f"HN Firebase Top error: {exc}")

    ranked = sorted(seen.values(), key=lambda p: (p.score, p.points), reverse=True)
    return ranked[:total_limit], errors


def render_markdown_briefing(report: RadarReport) -> str:
    """Render RadarReport into a clean, actionable Markdown briefing."""
    lines: list[str] = [
        f"# 每日实时情报简报（{report.report_date}）",
        "",
        f"> 生成时间（UTC）：`{report.generated_at_utc}` | 回溯窗口：近 `{report.lookback_days}` 天 | 运行成本：`$0`（纯公开 API）",
        "",
        "## 一、核心信号速览",
        "",
        f"- GitHub 命中合规高价值仓库：**{len(report.repos)}** 个",
        f"- Hacker News 命中 Show HN / 变现痛点热帖：**{len(report.hn_posts)}** 条",
    ]

    # Summarize tag distribution
    tag_counts: dict[str, int] = {}
    for repo in report.repos:
        for tag in repo.opportunity_tags:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    for post in report.hn_posts:
        for tag in post.opportunity_tags:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    if tag_counts:
        top_tags = ", ".join(f"{k}({v})" for k, v in sorted(tag_counts.items(), key=lambda kv: kv[1], reverse=True))
        lines.append(f"- 变现赛道信号分布：{top_tags}")

    if report.errors:
        lines.append(f"- 采集告警（{len(report.errors)} 条，已降级容错）：{'; '.join(report.errors)}")

    lines.extend([
        "",
        "## 二、GitHub 近期爆火 AI 自动化 / MCP / 工具类开源仓库",
        "",
        "| 排名 | 仓库 | Stars | 语言 | 最近推送 | 命中赛道 | 综合分 | 简介 |",
        "|---:|---|---:|---|---|---|---:|---|",
    ])

    if not report.repos:
        lines.append("| - | （本次未获取到符合条件的 GitHub 仓库） | - | - | - | - | - | - |")
    else:
        for idx, repo in enumerate(report.repos, start=1):
            desc_safe = repo.description.replace("|", "\\|")
            tags_str = " / ".join(repo.opportunity_tags)
            lines.append(
                f"| {idx} | [{repo.full_name}]({repo.html_url}) | {repo.stars:,} | {repo.language} | "
                f"{repo.pushed_at or repo.created_at} | {tags_str} | {repo.score:.1f} | {desc_safe} |"
            )

    lines.extend([
        "",
        "## 三、Hacker News Top / Show HN 变现与痛点热帖",
        "",
        "| 排名 | 标题与讨论帖 | 赞数 | 评论 | 发布日期 | 来源渠道 | 变现标签 | 综合分 |",
        "|---:|---|---:|---:|---|---|---|---:|",
    ])

    if not report.hn_posts:
        lines.append("| - | （本次未获取到符合条件的 HN 帖子） | - | - | - | - | - | - |")
    else:
        for idx, post in enumerate(report.hn_posts, start=1):
            title_safe = post.title.replace("|", "\\|")
            tags_str = " / ".join(post.opportunity_tags)
            link_cell = f"[{title_safe}]({post.url}) ([HN]({post.hn_url}))"
            lines.append(
                f"| {idx} | {link_cell} | {post.points} | {post.num_comments} | "
                f"{post.created_at} | {post.source_tag} | {tags_str} | {post.score:.1f} |"
            )

    lines.extend([
        "",
        "## 四、自动提炼：可复用的产品化线索",
        "",
    ])

    apify_hits = [r for r in report.repos if "Apify-PPE/n8n" in r.opportunity_tags][:3]
    xianyu_hits = [r for r in report.repos if "闲鱼高客单成品" in r.opportunity_tags][:3]
    hn_pain_hits = [p for p in report.hn_posts if p.num_comments >= 20][:3]

    if apify_hits:
        lines.append("- **Apify PPE / n8n 底座参考**：" + "；".join(f"`{r.full_name}`（★{r.stars:,}）" for r in apify_hits))
    if xianyu_hits:
        lines.append("- **国内便携成品可借鉴轮子**：" + "；".join(f"`{r.full_name}`（★{r.stars:,}）" for r in xianyu_hits))
    if hn_pain_hits:
        lines.append("- **HN 高互动痛点信号**：" + "；".join(f"「{p.title}」（{p.points}↑ / {p.num_comments}评）" for p in hn_pain_hits))
    if not (apify_hits or xianyu_hits or hn_pain_hits):
        lines.append("- 本次窗口暂无额外高互动痛点聚类，建议扩大 `--days` 参数重扫。")

    lines.append("")
    return "\n".join(lines)


def run_radar(
    anchor_date: date,
    output_dir: Path,
    lookback_days: int = 14,
    github_limit: int = 18,
    hn_limit: int = 18,
    fetcher: JsonFetcher = default_fetch_json,
    github_token: str | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[RadarReport, Path]:
    """Execute full GitHub + HN collection and write Markdown briefing file."""
    repos, gh_errors = fetch_github_signals(
        anchor_date=anchor_date,
        lookback_days=lookback_days,
        total_limit=github_limit,
        fetcher=fetcher,
        github_token=github_token,
        sleep_fn=sleep_fn,
    )
    hn_posts, hn_errors = fetch_hn_signals(
        anchor_date=anchor_date,
        lookback_days=lookback_days,
        total_limit=hn_limit,
        fetcher=fetcher,
    )

    report = RadarReport(
        report_date=anchor_date.isoformat(),
        generated_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        lookback_days=lookback_days,
        repos=repos,
        hn_posts=hn_posts,
        errors=gh_errors + hn_errors,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{report.report_date}.md"
    out_path.write_text(render_markdown_briefing(report), encoding="utf-8")
    return report, out_path


def default_output_dir() -> Path:
    """Resolve <repo_root>/调研/每日情报 relative to projects/intel-radar/radar.py."""
    repo_root = Path(__file__).resolve().parents[2]
    return repo_root / "调研" / "每日情报"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Zero-cost GitHub + Hacker News real-time monetization intel radar."
    )
    parser.add_argument(
        "--date",
        type=str,
        default="",
        help="Target briefing date YYYY-MM-DD (default: today UTC date).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=14,
        help="Lookback window in days for GitHub/HN searches (default: 14).",
    )
    parser.add_argument(
        "--github-limit",
        type=int,
        default=18,
        help="Maximum GitHub repositories in output (default: 18).",
    )
    parser.add_argument(
        "--hn-limit",
        type=int,
        default=18,
        help="Maximum Hacker News posts in output (default: 18).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_output_dir(),
        help="Directory to write dated Markdown briefings.",
    )
    parser.add_argument(
        "--build-site",
        action="store_true",
        help="Also generate static GitHub Pages portal (index.html, feed.xml, archive).",
    )
    parser.add_argument(
        "--site-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "site",
        help="Output directory for static site when --build-site is set.",
    )
    parser.add_argument(
        "--site-base-url",
        type=str,
        default="https://ZhangPerry.github.io/ai-automation-radar",
        help="Canonical base URL used in RSS feed.xml when --build-site is set.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.date:
        try:
            anchor_date = date.fromisoformat(args.date)
        except ValueError:
            print(f"[ERROR] Invalid --date '{args.date}', expected YYYY-MM-DD.", file=sys.stderr)
            return 2
    else:
        anchor_date = datetime.now(timezone.utc).date()

    report, out_path = run_radar(
        anchor_date=anchor_date,
        output_dir=args.output_dir,
        lookback_days=max(1, args.days),
        github_limit=max(1, args.github_limit),
        hn_limit=max(1, args.hn_limit),
    )
    print(
        f"[OK] Briefing written to: {out_path} | "
        f"GitHub repos: {len(report.repos)} | HN posts: {len(report.hn_posts)} | "
        f"Warnings: {len(report.errors)}"
    )
    if args.build_site:
        import site_builder

        outputs = site_builder.build_static_site(
            report,
            args.site_dir,
            site_base_url=args.site_base_url,
        )
        print(
            f"[OK] Static site written to: {args.site_dir} "
            f"({outputs['index'].name}, {outputs['feed'].name}, archive/{report.report_date}.html)"
        )
    if report.errors:
        for err in report.errors:
            print(f"[WARN] {err}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
