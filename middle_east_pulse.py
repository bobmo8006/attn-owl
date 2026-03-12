#!/usr/bin/env python3
"""
Middle East Pulse — Viral Middle East news tracker.

Primary sources: RSS feeds from 16 major news outlets.
Secondary: YouTube (verified news channels only, 0.3x weight).
Social signals: Bluesky, Reddit (boost ranking of stories with social traction).
Stories are clustered across outlets and ranked by cross-source coverage + recency.

Launch:  streamlit run middle_east_pulse.py
"""

import json
import logging
import os
import re
import smtplib
import sqlite3
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from html import unescape
from urllib.request import urlopen, Request
from urllib.parse import quote_plus

import streamlit as st
import pandas as pd
from dotenv import load_dotenv
from fpdf import FPDF

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("middleeast_pulse")

# ═══════════════════════════════════════════════════════════════════════════
# CONFIGURATION
# ═══════════════════════════════════════════════════════════════════════════

YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE", "")
BLUESKY_APP_PASSWORD = os.getenv("BLUESKY_APP_PASSWORD", "")
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID", "")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET", "")
REDDIT_USER_AGENT = os.getenv("REDDIT_USER_AGENT", "MiddleEastPulse/1.0")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_RECIPIENT = os.getenv("SMTP_RECIPIENT", "")

DB_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "middleeast_pulse.db"
)

KEYWORDS = [
    "Israel", "Palestine", "Gaza", "West Bank", "Hamas", "IDF",
    "Netanyahu", "Iran", "IRGC", "Hezbollah", "Lebanon", "Syria",
    "Assad", "Saudi Arabia", "MBS", "Yemen", "Houthi", "Middle East",
    "Jews", "antisemitism", "Tel Aviv", "Tehran", "Beirut",
    "Jerusalem", "intifada", "ceasefire", "hostages",
]

REGIONS = {
    "Israel/Palestine": [
        "Israel", "Palestine", "Gaza", "West Bank", "Hamas", "IDF",
        "Netanyahu", "Tel Aviv", "Jerusalem", "intifada", "ceasefire",
        "hostages",
    ],
    "Iran": ["Iran", "IRGC", "Tehran"],
    "Lebanon/Hezbollah": ["Hezbollah", "Lebanon", "Beirut"],
    "Syria": ["Syria", "Assad"],
    "Saudi Arabia/Gulf": ["Saudi Arabia", "MBS"],
    "Yemen/Houthi": ["Yemen", "Houthi"],
    "Jewish Diaspora": ["Jews", "antisemitism"],
    "Broader Middle East": ["Middle East"],
}

CLAUDE_MODEL = "claude-sonnet-4-20250514"

# Source weights for virality scoring
SOURCE_WEIGHT_NEWS_RSS = 1.0
SOURCE_WEIGHT_GOOGLE_TRENDS = 1.0
SOURCE_WEIGHT_YOUTUBE = 0.3
SOURCE_WEIGHT_SOCIAL = 0.5  # Bluesky, Reddit

# ── News RSS Feeds ───────────────────────────────────────────────────────

NEWS_RSS_FEEDS = [
    # (outlet_name, feed_url)
    ("Reuters", "https://news.google.com/rss/search?q=site:reuters.com+middle+east&hl=en-US&gl=US&ceid=US:en"),
    ("AP News", "https://news.google.com/rss/search?q=site:apnews.com+middle+east&hl=en-US&gl=US&ceid=US:en"),
    ("BBC", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml"),
    ("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("Haaretz", "https://news.google.com/rss/search?q=site:haaretz.com&hl=en-US&gl=US&ceid=US:en"),
    ("Times of Israel", "https://www.timesofisrael.com/feed/"),
    ("Middle East Eye", "https://news.google.com/rss/search?q=site:middleeasteye.net&hl=en-US&gl=US&ceid=US:en"),
    ("The Guardian", "https://www.theguardian.com/world/middleeast/rss"),
    ("The Guardian", "https://www.theguardian.com/world/rss"),
    ("NYT", "https://rss.nytimes.com/services/xml/rss/nyt/MiddleEast.xml"),
    ("NYT", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    ("Washington Post", "https://feeds.washingtonpost.com/rss/world"),
    ("WSJ", "https://news.google.com/rss/search?q=site:wsj.com+middle+east&hl=en-US&gl=US&ceid=US:en"),
    ("Financial Times", "https://www.ft.com/rss/home"),
    ("The Free Press", "https://www.thefp.com/feed"),
    ("CBS News", "https://www.cbsnews.com/latest/rss/world"),
    ("New York Post", "https://nypost.com/news/feed/"),
    ("The Economist", "https://www.economist.com/middle-east-and-africa/rss.xml"),
    ("The Economist", "https://www.economist.com/international/rss.xml"),
]

# ── YouTube Verified News Channel Whitelist ──────────────────────────────

YOUTUBE_NEWS_CHANNELS = {
    # channel_id: outlet_name
    "UCknLrEdhRCp1aegoMqRaCZg": "Al Jazeera English",
    "UCBi2mrWuNuyYy4gbM6fU18Q": "ABC News",
    "UCupvZG-5ko_eiXAupbDfxWw": "CNN",
    "UCeY0bbntWzzVIaj2z3QigXg": "NBC News",
    "UC8SUbMmHQVzFMZ4z8G6UGkA": "CBS News",
    "UCIRYBXDze5krPDzAEOxFGVA": "BBC News",
    "UCaXkIU1QidjPwiAYu6GcHjg": "Reuters",
    "UC52X5wxOL_s5yw0dQk7NtgA": "AP Archive",
    "UCef1-8eOpJgud7szVPlZQAQ": "AP",
    "UCHd62-u_v4DvJ8TCFtpi4GA": "Times of Israel",
    "UCV9rRTCJwTLOvNby8fhJYFQ": "Haaretz",
    "UC6RJ7-PaXg6TIH2BzZfTV7w": "Sky News",
    "UCNye-wNBqNL5ZzHSJj3l8Bg": "Al Jazeera Arabic",
    "UC16niRr50-MSBwiO3YDb3RA": "BBC Arabic",
    "UCW6FBSMUp_JLqwSqnmYEi-Q": "i24NEWS English",
}

# ── Google Trends Geo Feeds ──────────────────────────────────────────────

GOOGLE_TRENDS_FEEDS = [
    ("https://trends.google.com/trending/rss?geo=US", "US"),
    ("https://trends.google.com/trending/rss?geo=IL", "Israel"),
    ("https://trends.google.com/trending/rss?geo=PS", "Palestine"),
    ("https://trends.google.com/trending/rss?geo=IR", "Iran"),
    ("https://trends.google.com/trending/rss?geo=LB", "Lebanon"),
    ("https://trends.google.com/trending/rss?geo=SA", "Saudi Arabia"),
    ("https://trends.google.com/trending/rss?geo=SY", "Syria"),
    ("https://trends.google.com/trending/rss?geo=YE", "Yemen"),
    ("https://trends.google.com/trending/rss?geo=JO", "Jordan"),
    ("https://trends.google.com/trending/rss?geo=EG", "Egypt"),
]


# ═══════════════════════════════════════════════════════════════════════════
# DATABASE
# ═══════════════════════════════════════════════════════════════════════════

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS stories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT NOT NULL,
            external_id TEXT,
            title TEXT NOT NULL,
            url TEXT,
            author TEXT,
            region TEXT,
            matched_keywords TEXT,
            engagement_raw INTEGER DEFAULT 0,
            virality_score REAL DEFAULT 0.0,
            source_weight REAL DEFAULT 1.0,
            cluster_id INTEGER DEFAULT 0,
            cluster_size INTEGER DEFAULT 1,
            metadata_json TEXT,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(platform, external_id, fetched_at)
        );
        CREATE INDEX IF NOT EXISTS idx_stories_fetched ON stories(fetched_at);
        CREATE INDEX IF NOT EXISTS idx_stories_virality ON stories(virality_score);
        CREATE INDEX IF NOT EXISTS idx_stories_cluster ON stories(cluster_id);

        CREATE TABLE IF NOT EXISTS summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            story_id INTEGER,
            summary_text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (story_id) REFERENCES stories(id)
        );
    """)
    conn.close()


def insert_stories(items: list[dict]):
    if not items:
        return
    conn = get_conn()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for item in items:
        rows.append((
            item["platform"],
            item.get("external_id", ""),
            item["title"],
            item.get("url", ""),
            item.get("author", ""),
            item.get("region", "Broader Middle East"),
            item.get("matched_keywords", ""),
            item.get("engagement_raw", 0),
            0.0,
            item.get("source_weight", 1.0),
            0,
            1,
            json.dumps(item.get("metadata", {})),
            now,
        ))
    conn.executemany(
        """INSERT OR IGNORE INTO stories
           (platform, external_id, title, url, author, region,
            matched_keywords, engagement_raw, virality_score,
            source_weight, cluster_id, cluster_size,
            metadata_json, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    conn.close()


def update_virality_and_clusters():
    """Cluster stories, then compute virality using weighted engagement + cluster bonus."""
    conn = get_conn()
    latest = conn.execute(
        "SELECT MAX(fetched_at) as latest FROM stories"
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return

    rows = conn.execute(
        "SELECT id, title, platform, engagement_raw, source_weight FROM stories WHERE fetched_at = ?",
        (latest,),
    ).fetchall()
    items = [dict(r) for r in rows]

    if not items:
        conn.close()
        return

    # --- Cluster stories by title similarity ---
    clusters = cluster_stories(items)

    # --- Assign cluster IDs and sizes ---
    for cluster_id, cluster in enumerate(clusters):
        size = len(cluster)
        ids = [item["id"] for item in cluster]
        placeholders = ",".join("?" * len(ids))
        conn.execute(
            f"UPDATE stories SET cluster_id = ?, cluster_size = ? "
            f"WHERE id IN ({placeholders})",
            [cluster_id, size] + ids,
        )

    # --- Compute weighted engagement ---
    # weighted_eng = engagement_raw * source_weight * (1 + log2(cluster_size))
    # Then z-score normalize
    conn.execute(
        f"""UPDATE stories SET engagement_raw = CAST(
                engagement_raw * source_weight *
                (1.0 + (CASE
                    WHEN cluster_size >= 8 THEN 3.0
                    WHEN cluster_size >= 4 THEN 2.0
                    WHEN cluster_size >= 2 THEN 1.0
                    ELSE 0.0
                END))
            AS INTEGER)
            WHERE fetched_at = ?""",
        (latest,),
    )

    # --- Z-score ---
    stats = conn.execute(
        """SELECT AVG(engagement_raw) as mean,
           CASE WHEN COUNT(*) > 1 THEN
               SQRT(SUM((engagement_raw - sub.mean) * (engagement_raw - sub.mean))
                    / (COUNT(*) - 1))
           ELSE 1 END as stddev
           FROM stories,
                (SELECT AVG(engagement_raw) as mean FROM stories
                 WHERE fetched_at = ?) sub
           WHERE fetched_at = ?""",
        (latest, latest),
    ).fetchone()
    mean = stats["mean"] or 0
    stddev = stats["stddev"] if stats["stddev"] and stats["stddev"] > 0 else 1
    conn.execute(
        """UPDATE stories
           SET virality_score = ROUND((engagement_raw - ?) / ?, 3)
           WHERE fetched_at = ?""",
        (mean, stddev, latest),
    )
    conn.commit()
    conn.close()


def get_latest_stories(limit=200):
    conn = get_conn()
    latest = conn.execute(
        "SELECT MAX(fetched_at) as latest FROM stories"
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return [], None
    rows = conn.execute(
        """SELECT * FROM stories
           WHERE fetched_at = ?
           ORDER BY virality_score DESC LIMIT ?""",
        (latest, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], latest


def get_clustered_stories(limit=50):
    """Get top stories grouped by cluster — one representative per cluster."""
    conn = get_conn()
    latest = conn.execute(
        "SELECT MAX(fetched_at) as latest FROM stories"
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return [], None

    # Pick the highest-virality item from each cluster as representative
    rows = conn.execute(
        """SELECT s.*, GROUP_CONCAT(s2.platform || ': ' || s2.author, ' | ') as all_sources
           FROM stories s
           LEFT JOIN stories s2
             ON s.cluster_id = s2.cluster_id AND s2.fetched_at = s.fetched_at
           WHERE s.fetched_at = ?
             AND s.id = (
                 SELECT id FROM stories s3
                 WHERE s3.cluster_id = s.cluster_id AND s3.fetched_at = s.fetched_at
                 ORDER BY s3.virality_score DESC LIMIT 1
             )
           GROUP BY s.cluster_id
           ORDER BY s.virality_score DESC
           LIMIT ?""",
        (latest, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], latest


def get_cluster_members(cluster_id, fetched_at):
    conn = get_conn()
    rows = conn.execute(
        """SELECT platform, author, title, url, virality_score
           FROM stories
           WHERE cluster_id = ? AND fetched_at = ?
           ORDER BY virality_score DESC""",
        (cluster_id, fetched_at),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_news_clustered_stories(limit=50):
    """Get top NEWS stories (RSS + Google Trends + YouTube verified) grouped by cluster."""
    conn = get_conn()
    latest = conn.execute(
        "SELECT MAX(fetched_at) as latest FROM stories"
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return [], None

    rows = conn.execute(
        """SELECT s.*, GROUP_CONCAT(DISTINCT s2.author) as all_sources
           FROM stories s
           LEFT JOIN stories s2
             ON s.cluster_id = s2.cluster_id AND s2.fetched_at = s.fetched_at
             AND s2.platform NOT IN ('Bluesky', 'Reddit')
           WHERE s.fetched_at = ?
             AND s.platform NOT IN ('Bluesky', 'Reddit')
             AND s.id = (
                 SELECT id FROM stories s3
                 WHERE s3.cluster_id = s.cluster_id AND s3.fetched_at = s.fetched_at
                   AND s3.platform NOT IN ('Bluesky', 'Reddit')
                 ORDER BY s3.virality_score DESC LIMIT 1
             )
           GROUP BY s.cluster_id
           ORDER BY s.cluster_size DESC, s.virality_score DESC
           LIMIT ?""",
        (latest, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], latest


def get_social_stories(limit=50):
    """Get social media stories (Bluesky, Reddit) ranked by engagement."""
    conn = get_conn()
    latest = conn.execute(
        "SELECT MAX(fetched_at) as latest FROM stories"
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return [], None
    rows = conn.execute(
        """SELECT * FROM stories
           WHERE fetched_at = ? AND platform IN ('Bluesky', 'Reddit')
           ORDER BY virality_score DESC
           LIMIT ?""",
        (latest, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows], latest


def save_summary(story_id, text):
    conn = get_conn()
    conn.execute(
        "INSERT INTO summaries (story_id, summary_text) VALUES (?, ?)",
        (story_id, text),
    )
    conn.commit()
    conn.close()


def get_cached_summaries(story_ids):
    if not story_ids:
        return {}
    conn = get_conn()
    placeholders = ",".join("?" * len(story_ids))
    rows = conn.execute(
        f"""SELECT story_id, summary_text FROM summaries
            WHERE story_id IN ({placeholders})
            ORDER BY created_at DESC""",
        story_ids,
    ).fetchall()
    conn.close()
    result = {}
    for r in rows:
        if r["story_id"] not in result:
            result[r["story_id"]] = r["summary_text"]
    return result


# ═══════════════════════════════════════════════════════════════════════════
# CLUSTERING
# ═══════════════════════════════════════════════════════════════════════════

_STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were", "in", "on", "at", "to",
    "for", "of", "and", "or", "but", "not", "with", "by", "from", "as",
    "it", "its", "this", "that", "has", "have", "had", "be", "been",
    "will", "would", "could", "should", "may", "might", "can", "do",
    "does", "did", "no", "up", "out", "if", "about", "who", "what",
    "when", "where", "how", "all", "each", "every", "both", "few",
    "more", "most", "other", "some", "such", "than", "too", "very",
    "just", "over", "after", "before", "between", "under", "again",
    "new", "says", "said", "say", "also", "into",
}


def _normalize_title(title: str) -> str:
    """Lowercase, strip punctuation, remove stop words."""
    text = re.sub(r"[^\w\s]", " ", title.lower())
    words = [w for w in text.split() if w not in _STOP_WORDS and len(w) > 2]
    return " ".join(words)


def _title_similarity(a: str, b: str) -> float:
    """Compute similarity between two normalized titles."""
    if not a or not b:
        return 0.0
    # Token overlap (Jaccard)
    words_a = set(a.split())
    words_b = set(b.split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    jaccard = len(intersection) / len(union)
    # Sequence similarity
    seq = SequenceMatcher(None, a, b).ratio()
    # Weighted blend — Jaccard is better for headlines
    return jaccard * 0.6 + seq * 0.4


def cluster_stories(items: list[dict], threshold: float = 0.35) -> list[list[dict]]:
    """Group items about the same story using title similarity."""
    if not items:
        return []
    normalized = [_normalize_title(item["title"]) for item in items]
    clusters = []
    assigned = [False] * len(items)

    for i in range(len(items)):
        if assigned[i]:
            continue
        cluster = [items[i]]
        assigned[i] = True
        for j in range(i + 1, len(items)):
            if assigned[j]:
                continue
            sim = _title_similarity(normalized[i], normalized[j])
            if sim >= threshold:
                cluster.append(items[j])
                assigned[j] = True
        clusters.append(cluster)

    return clusters


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════════

def detect_region(text: str) -> str:
    text_lower = text.lower()
    scores = {}
    for region, kws in REGIONS.items():
        score = sum(1 for kw in kws if kw.lower() in text_lower)
        if score > 0:
            scores[region] = score
    if not scores:
        return "Broader Middle East"
    return max(scores, key=scores.get)


def match_keywords(text: str) -> list[str]:
    text_lower = text.lower()
    return [kw for kw in KEYWORDS if kw.lower() in text_lower]


def _parse_traffic(text: str) -> int:
    if not text:
        return 0
    cleaned = text.replace(",", "").replace("+", "").strip()
    try:
        return int(cleaned)
    except ValueError:
        return 0


def _fetch_rss(url: str, timeout: int = 12) -> ET.Element:
    """Fetch and parse an RSS/Atom feed."""
    req = Request(url, headers={
        "User-Agent": "MiddleEastPulse/1.0 (news aggregator)",
        "Accept": "application/rss+xml, application/xml, text/xml",
    })
    with urlopen(req, timeout=timeout) as resp:
        return ET.fromstring(resp.read())


def _extract_rss_items(root: ET.Element) -> list[dict]:
    """Extract title, link, description, pubDate from RSS or Atom feed."""
    items = []
    # Standard RSS
    for item in root.iter("item"):
        title = unescape(item.findtext("title", "").strip())
        link = item.findtext("link", "").strip()
        desc = unescape(item.findtext("description", "").strip())
        pub_date = item.findtext("pubDate", "").strip()
        if title:
            items.append({
                "title": title, "link": link,
                "description": desc[:500], "pub_date": pub_date,
            })
    # Atom format
    if not items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.iter("{http://www.w3.org/2005/Atom}entry"):
            title = unescape(
                entry.findtext("{http://www.w3.org/2005/Atom}title", "").strip()
            )
            link_el = entry.find("{http://www.w3.org/2005/Atom}link")
            link = link_el.get("href", "") if link_el is not None else ""
            desc = unescape(
                entry.findtext("{http://www.w3.org/2005/Atom}summary", "").strip()
            )
            pub_date = entry.findtext(
                "{http://www.w3.org/2005/Atom}updated", ""
            ).strip()
            if title:
                items.append({
                    "title": title, "link": link,
                    "description": desc[:500], "pub_date": pub_date,
                })
    return items


# ═══════════════════════════════════════════════════════════════════════════
# COLLECTORS
# ═══════════════════════════════════════════════════════════════════════════

def collect_news_rss() -> list[dict]:
    """PRIMARY SOURCE: Fetch RSS from 16 major news outlets, filter for ME keywords."""
    all_items = []
    seen_urls = set()

    for outlet, feed_url in NEWS_RSS_FEEDS:
        try:
            root = _fetch_rss(feed_url)
            rss_items = _extract_rss_items(root)
        except Exception as e:
            log.info("  News RSS [%s]: failed (%s)", outlet, e)
            continue

        matched_count = 0
        for entry in rss_items:
            title = entry["title"]
            link = entry["link"]
            desc = entry["description"]
            full_text = title + " " + desc

            matched = match_keywords(full_text)
            if not matched:
                continue

            if link in seen_urls:
                continue
            seen_urls.add(link)

            # News RSS engagement is based on outlet prestige + keyword density
            keyword_density = len(matched)
            engagement = 5000 + keyword_density * 2000

            all_items.append({
                "platform": f"News ({outlet})",
                "external_id": link or f"rss-{outlet}-{hash(title)}",
                "title": title,
                "url": link,
                "author": outlet,
                "region": detect_region(full_text),
                "matched_keywords": ", ".join(matched),
                "engagement_raw": engagement,
                "source_weight": SOURCE_WEIGHT_NEWS_RSS,
                "metadata": {
                    "outlet": outlet,
                    "pub_date": entry.get("pub_date", ""),
                    "description": desc[:200],
                },
            })
            matched_count += 1

        log.info(
            "  News RSS [%s]: %d items, %d matched ME keywords",
            outlet, len(rss_items), matched_count,
        )

    log.info("News RSS: collected %d ME items total", len(all_items))
    return all_items


def collect_google_trends_rss() -> list[dict]:
    """Fetch Google Trends RSS from multiple geo feeds."""
    ns = {"ht": "https://trends.google.com/trending/rss"}
    seen_titles = set()
    items = []

    for feed_url, geo_label in GOOGLE_TRENDS_FEEDS:
        try:
            root = _fetch_rss(feed_url)
        except Exception as e:
            log.debug("  Google Trends [%s]: failed (%s)", geo_label, e)
            continue

        feed_matched = 0
        for rank, item in enumerate(root.iter("item"), 1):
            title = unescape(item.findtext("title", "").strip())
            if not title:
                continue
            title_key = title.lower().strip()
            if title_key in seen_titles:
                continue

            link = item.findtext("link", "")
            traffic_text = item.findtext("ht:approx_traffic", "", ns)
            traffic = _parse_traffic(traffic_text)

            news_titles = []
            for ni in item.iter("{%s}news_item" % ns.get("ht", "")):
                nt = ni.findtext("{%s}news_item_title" % ns.get("ht", ""), "")
                if nt:
                    news_titles.append(unescape(nt))

            full_text = title + " " + " ".join(news_titles)
            is_me_feed = geo_label != "US"
            matched = match_keywords(full_text)

            if not matched and not is_me_feed:
                continue

            seen_titles.add(title_key)
            if not matched:
                matched = [geo_label]

            engagement = traffic if traffic > 0 else max(1, 50 - rank) * 1000
            if is_me_feed:
                engagement = int(engagement * 1.2)

            items.append({
                "platform": "Google Trends",
                "external_id": f"gtrends-me-{title_key.replace(' ', '-')[:80]}",
                "title": title,
                "url": link or f"https://trends.google.com/trends/explore?q={quote_plus(title)}",
                "author": geo_label,
                "region": detect_region(full_text) if match_keywords(full_text) else geo_label,
                "matched_keywords": ", ".join(matched),
                "engagement_raw": engagement,
                "source_weight": SOURCE_WEIGHT_GOOGLE_TRENDS,
                "metadata": {
                    "rank": rank, "traffic": traffic_text,
                    "geo": geo_label, "related_news": news_titles[:3],
                },
            })
            feed_matched += 1

        log.info("  Google Trends [%s]: %d matched", geo_label, feed_matched)

    log.info("Google Trends RSS: collected %d ME items total", len(items))
    return items


def collect_youtube() -> list[dict]:
    """DEPRIORITIZED: YouTube from verified news channels only, 0.3x weight."""
    if not YOUTUBE_API_KEY:
        log.info("YouTube: no API key, skipping")
        return []
    try:
        from googleapiclient.discovery import build
        youtube = build("youtube", "v3", developerKey=YOUTUBE_API_KEY)
        seen_ids = set()
        items = []
        since = (datetime.now(timezone.utc) - timedelta(days=3)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        # Search only within whitelisted news channels
        channel_ids = list(YOUTUBE_NEWS_CHANNELS.keys())
        search_keywords = [
            "Israel Gaza", "Iran", "Hezbollah Lebanon", "Middle East",
            "Hamas", "Netanyahu", "ceasefire", "Houthi Yemen",
            "Saudi Arabia", "Syria",
        ]

        for kw in search_keywords:
            for channel_id in channel_ids:
                try:
                    resp = youtube.search().list(
                        part="snippet",
                        q=kw,
                        channelId=channel_id,
                        type="video",
                        order="date",
                        publishedAfter=since,
                        maxResults=3,
                    ).execute()
                except Exception:
                    continue

                video_ids = [
                    item["id"]["videoId"]
                    for item in resp.get("items", [])
                    if item["id"].get("videoId")
                    and item["id"]["videoId"] not in seen_ids
                ]
                if not video_ids:
                    continue
                seen_ids.update(video_ids)

                try:
                    stats_resp = youtube.videos().list(
                        part="snippet,statistics",
                        id=",".join(video_ids),
                    ).execute()
                except Exception:
                    continue

                for v in stats_resp.get("items", []):
                    snippet = v["snippet"]
                    stats = v.get("statistics", {})
                    views = int(stats.get("viewCount", 0))
                    likes = int(stats.get("likeCount", 0))
                    comments = int(stats.get("commentCount", 0))
                    engagement = views + likes * 10 + comments * 20
                    title = snippet.get("title", "")
                    desc = snippet.get("description", "")[:300]
                    full_text = title + " " + desc
                    matched = match_keywords(full_text)
                    if not matched:
                        continue
                    channel_name = YOUTUBE_NEWS_CHANNELS.get(
                        channel_id, snippet.get("channelTitle", "")
                    )
                    items.append({
                        "platform": f"YouTube ({channel_name})",
                        "external_id": v["id"],
                        "title": title,
                        "url": f"https://www.youtube.com/watch?v={v['id']}",
                        "author": channel_name,
                        "region": detect_region(full_text),
                        "matched_keywords": ", ".join(matched),
                        "engagement_raw": engagement,
                        "source_weight": SOURCE_WEIGHT_YOUTUBE,
                        "metadata": {
                            "views": views, "likes": likes,
                            "comments": comments, "channel": channel_name,
                        },
                    })

        # Deduplicate
        unique = {}
        for item in items:
            eid = item["external_id"]
            if eid not in unique or item["engagement_raw"] > unique[eid]["engagement_raw"]:
                unique[eid] = item
        items = list(unique.values())
        log.info("YouTube (verified channels): collected %d items", len(items))
        return items
    except Exception:
        log.exception("YouTube collection failed")
        return []


def collect_bluesky() -> list[dict]:
    """SOCIAL SIGNAL: Bluesky posts for social boost."""
    if not BLUESKY_HANDLE or not BLUESKY_APP_PASSWORD:
        log.info("Bluesky: no credentials, skipping")
        return []
    try:
        from atproto import Client
        client = Client()
        client.login(BLUESKY_HANDLE, BLUESKY_APP_PASSWORD)
        seen_uris = set()
        items = []

        search_terms = [
            "Israel Gaza", "Iran Israel", "Hezbollah Lebanon",
            "Middle East war", "Netanyahu", "Hamas hostages",
            "ceasefire Gaza", "IDF", "Houthi Yemen",
            "Saudi Arabia MBS", "Syria Assad", "Tehran Iran",
            "antisemitism", "West Bank", "Jerusalem",
            "Gaza", "Israel", "Iran", "Hezbollah", "Hamas",
            "Middle East", "Lebanon", "ceasefire",
        ]

        for kw in search_terms:
            try:
                resp = client.app.bsky.feed.search_posts(
                    {"q": kw, "limit": 25, "sort": "top"}
                )
                posts = resp.posts if hasattr(resp, "posts") else []
            except Exception:
                continue

            for post in posts:
                if post.uri in seen_uris:
                    continue
                seen_uris.add(post.uri)
                record = post.record
                text = record.text if hasattr(record, "text") else str(record)
                matched = match_keywords(text)
                if not matched:
                    continue
                author_handle = (
                    post.author.handle if hasattr(post.author, "handle") else ""
                )
                likes = getattr(post, "like_count", 0) or 0
                reposts = getattr(post, "repost_count", 0) or 0
                replies = getattr(post, "reply_count", 0) or 0
                engagement = likes * 5 + reposts * 15 + replies * 10
                if engagement == 0:
                    continue

                title = text[:200]
                web_url = ""
                if post.uri and author_handle:
                    parts = post.uri.split("/")
                    if len(parts) >= 5:
                        rkey = parts[-1]
                        web_url = f"https://bsky.app/profile/{author_handle}/post/{rkey}"
                items.append({
                    "platform": "Bluesky",
                    "external_id": post.uri,
                    "title": title,
                    "url": web_url,
                    "author": author_handle,
                    "region": detect_region(title),
                    "matched_keywords": ", ".join(matched),
                    "engagement_raw": engagement,
                    "source_weight": SOURCE_WEIGHT_SOCIAL,
                    "metadata": {
                        "likes": likes, "reposts": reposts, "replies": replies,
                    },
                })

        items.sort(key=lambda x: x["engagement_raw"], reverse=True)
        log.info("Bluesky: collected %d ME items", len(items))
        return items
    except Exception:
        log.exception("Bluesky collection failed")
        return []


def collect_reddit() -> list[dict]:
    """SOCIAL SIGNAL: Reddit posts for social boost."""
    if not REDDIT_CLIENT_ID or REDDIT_CLIENT_ID.startswith("fill_in"):
        log.info("Reddit: credentials not configured, skipping")
        return []
    try:
        import praw
    except ImportError:
        log.info("Reddit: praw not installed, skipping")
        return []
    try:
        reddit = praw.Reddit(
            client_id=REDDIT_CLIENT_ID,
            client_secret=REDDIT_CLIENT_SECRET,
            user_agent=REDDIT_USER_AGENT,
        )
        reddit.user.me()
    except Exception as e:
        log.info("Reddit: auth failed (%s), skipping", e)
        return []

    subreddits = [
        "worldnews", "news", "geopolitics", "IsraelPalestine",
        "MiddleEastNews", "israelpalestineconflict", "iran",
        "lebanon", "syriancivilwar", "saudiarabia",
    ]
    seen_ids = set()
    items = []
    for sub_name in subreddits:
        try:
            subreddit = reddit.subreddit(sub_name)
            for post in subreddit.hot(limit=25):
                if post.id in seen_ids:
                    continue
                seen_ids.add(post.id)
                full_text = (post.title or "") + " " + (post.selftext or "")[:200]
                matched = match_keywords(full_text)
                if not matched:
                    continue
                engagement = post.score * 5 + post.num_comments * 10
                items.append({
                    "platform": "Reddit",
                    "external_id": post.id,
                    "title": post.title[:280],
                    "url": f"https://reddit.com{post.permalink}",
                    "author": f"u/{post.author}" if post.author else "",
                    "region": detect_region(full_text),
                    "matched_keywords": ", ".join(matched),
                    "engagement_raw": engagement,
                    "source_weight": SOURCE_WEIGHT_SOCIAL,
                    "metadata": {
                        "score": post.score, "comments": post.num_comments,
                        "subreddit": sub_name,
                    },
                })
        except Exception as e:
            log.debug("  Reddit r/%s: failed (%s)", sub_name, e)
    log.info("Reddit: collected %d ME items", len(items))
    return items


# ═══════════════════════════════════════════════════════════════════════════
# ORCHESTRATOR
# ═══════════════════════════════════════════════════════════════════════════

def run_collection() -> int:
    log.info("=" * 60)
    log.info("Starting Middle East Pulse collection...")
    log.info("=" * 60)
    all_items = []
    report = []
    for name, collector in [
        ("News RSS", collect_news_rss),
        ("Google Trends", collect_google_trends_rss),
        ("YouTube", collect_youtube),
        ("Bluesky", collect_bluesky),
        ("Reddit", collect_reddit),
    ]:
        log.info("-" * 40)
        log.info("COLLECTING: %s", name)
        log.info("-" * 40)
        try:
            items = collector()
            all_items.extend(items)
            report.append((name, len(items), None))
        except Exception as e:
            log.exception("Collection failed for %s", name)
            report.append((name, 0, str(e)))

    if all_items:
        insert_stories(all_items)
        update_virality_and_clusters()

    log.info("=" * 60)
    log.info("COLLECTION REPORT")
    log.info("=" * 60)
    total = 0
    for name, count, error in report:
        if error:
            log.info("  %-15s  ERROR: %s", name, error)
        else:
            log.info("  %-15s  %d items", name, count)
            total += count
    log.info("-" * 40)
    log.info("  %-15s  %d items", "TOTAL", total)
    log.info("=" * 60)
    return total


# ═══════════════════════════════════════════════════════════════════════════
# AI SUMMARIES (Claude API)
# ═══════════════════════════════════════════════════════════════════════════

def generate_summaries(stories: list[dict]) -> dict[int, str]:
    """Generate 2-3 sentence neutral summaries for stories using Claude."""
    if not ANTHROPIC_API_KEY:
        return {s["id"]: "(Set ANTHROPIC_API_KEY to enable AI summaries)" for s in stories}

    story_ids = [s["id"] for s in stories]
    cached = get_cached_summaries(story_ids)
    to_summarize = [s for s in stories if s["id"] not in cached]

    if not to_summarize:
        return cached

    try:
        import anthropic
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

        story_block = "\n\n".join(
            f"STORY {i+1} (ID={s['id']}):\n"
            f"Headline: {s['title']}\n"
            f"Source: {s['platform']}\n"
            f"Sources covering this: {s.get('cluster_size', 1)} outlets\n"
            f"Keywords: {s.get('matched_keywords', '')}\n"
            f"Region: {s.get('region', '')}"
            for i, s in enumerate(to_summarize)
        )

        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=2000,
            system=(
                "You are a neutral news analyst. For each story below, write "
                "a 2-3 sentence summary explaining what the story is about and "
                "why it is trending. Be factual and balanced. Do not take sides. "
                "Format each summary as:\n"
                "STORY <number>: <summary>\n\n"
                "Use the exact STORY numbers provided."
            ),
            messages=[{"role": "user", "content": story_block}],
        )

        response_text = ""
        for block in response.content:
            if block.type == "text":
                response_text += block.text

        results = dict(cached)
        current_idx = None
        current_lines = []

        for line in response_text.split("\n"):
            stripped = line.strip()
            if stripped.upper().startswith("STORY "):
                if current_idx is not None and current_lines:
                    summary = " ".join(current_lines).strip()
                    if current_idx < len(to_summarize):
                        sid = to_summarize[current_idx]["id"]
                        results[sid] = summary
                        save_summary(sid, summary)
                try:
                    num_part = stripped.split(":")[0]
                    num = int("".join(c for c in num_part if c.isdigit())) - 1
                    current_idx = num
                    rest = ":".join(stripped.split(":")[1:]).strip()
                    current_lines = [rest] if rest else []
                except (ValueError, IndexError):
                    current_idx = None
                    current_lines = []
            elif current_idx is not None and stripped:
                current_lines.append(stripped)

        if current_idx is not None and current_lines:
            summary = " ".join(current_lines).strip()
            if current_idx < len(to_summarize):
                sid = to_summarize[current_idx]["id"]
                results[sid] = summary
                save_summary(sid, summary)

        return results

    except Exception as e:
        log.exception("Claude summary generation failed")
        return {
            **cached,
            **{s["id"]: f"(Summary unavailable: {e})" for s in to_summarize},
        }


# ═══════════════════════════════════════════════════════════════════════════
# PDF EXPORT
# ═══════════════════════════════════════════════════════════════════════════

class DigestPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 16)
        self.cell(0, 10, "ATTN: Owl - Middle East News Digest", ln=True, align="C")
        self.set_font("Helvetica", "", 10)
        self.cell(
            0, 6,
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}",
            ln=True, align="C",
        )
        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def generate_pdf(stories: list[dict], summaries: dict) -> bytes:
    pdf = DigestPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 10, "Top 10 Most Viral Stories", ln=True)
    pdf.ln(3)

    for i, story in enumerate(stories[:10], 1):
        pdf.set_font("Helvetica", "B", 10)
        safe_title = story["title"].encode("latin-1", "replace").decode("latin-1")
        pdf.multi_cell(0, 5, f"{i}. {safe_title}")
        pdf.set_font("Helvetica", "", 9)
        sources = story.get("cluster_size", 1)
        pdf.cell(
            0, 5,
            f"   Source: {story['platform']}  |  "
            f"Covered by: {sources} outlet(s)  |  "
            f"Virality: {story.get('virality_score', 0):.2f}  |  "
            f"Region: {story.get('region', '')}",
            ln=True,
        )
        if story.get("url"):
            pdf.set_text_color(0, 0, 200)
            safe_url = story["url"].encode("latin-1", "replace").decode("latin-1")
            pdf.cell(0, 5, f"   {safe_url}", ln=True)
            pdf.set_text_color(0, 0, 0)
        pdf.ln(2)

    if summaries:
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 13)
        pdf.cell(0, 10, "AI-Powered Story Summaries (Top 5)", ln=True)
        pdf.ln(3)

        for i, story in enumerate(stories[:5], 1):
            sid = story["id"]
            summary = summaries.get(sid, "No summary available.")
            pdf.set_font("Helvetica", "B", 10)
            safe_title = story["title"][:100].encode("latin-1", "replace").decode("latin-1")
            pdf.multi_cell(0, 5, f"{i}. {safe_title}")
            pdf.set_font("Helvetica", "", 9)
            safe_summary = summary.encode("latin-1", "replace").decode("latin-1")
            pdf.multi_cell(0, 5, f"   {safe_summary}")
            pdf.ln(3)

    return pdf.output()


# ═══════════════════════════════════════════════════════════════════════════
# EMAIL DIGEST
# ═══════════════════════════════════════════════════════════════════════════

def send_digest_email(recipient: str, stories: list[dict], summaries: dict) -> str:
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        return "SMTP credentials not configured in .env"
    try:
        msg = MIMEMultipart()
        msg["From"] = SMTP_EMAIL
        msg["To"] = recipient
        msg["Subject"] = (
            f"ATTN: Owl - Middle East Digest - "
            f"{datetime.now().strftime('%Y-%m-%d %H:%M')}"
        )

        html_parts = [
            "<html><body>",
            "<h1>Middle East Pulse - Daily Digest</h1>",
            f"<p><em>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}</em></p>",
            "<h2>Top 10 Most Viral Stories</h2>",
            "<ol>",
        ]
        for story in stories[:10]:
            url = story.get("url", "")
            title = story["title"]
            link = f'<a href="{url}">{title}</a>' if url else title
            sources = story.get("cluster_size", 1)
            html_parts.append(
                f"<li><strong>{link}</strong><br/>"
                f"Source: {story['platform']} | "
                f"Covered by {sources} outlet(s) | "
                f"Virality: {story.get('virality_score', 0):.2f} | "
                f"Region: {story.get('region', '')}</li>"
            )
        html_parts.append("</ol>")

        if summaries:
            html_parts.append("<h2>AI Summaries (Top 5)</h2>")
            for i, story in enumerate(stories[:5], 1):
                sid = story["id"]
                summary = summaries.get(sid, "No summary available.")
                html_parts.append(
                    f"<h3>{i}. {story['title'][:100]}</h3>"
                    f"<p>{summary}</p>"
                )

        html_parts.append("</body></html>")
        msg.attach(MIMEText("\n".join(html_parts), "html"))

        pdf_bytes = generate_pdf(stories, summaries)
        pdf_attachment = MIMEApplication(pdf_bytes, _subtype="pdf")
        pdf_attachment.add_header(
            "Content-Disposition", "attachment",
            filename=f"middle_east_pulse_{datetime.now().strftime('%Y%m%d')}.pdf",
        )
        msg.attach(pdf_attachment)

        smtp_host = "smtp.gmail.com"
        try:
            server = smtplib.SMTP(smtp_host, 587)
            server.starttls()
        except Exception:
            server = smtplib.SMTP_SSL(smtp_host, 465)
        server.login(SMTP_EMAIL, SMTP_PASSWORD)
        server.send_message(msg)
        server.quit()
        return f"Digest sent to {recipient}"
    except Exception as e:
        log.exception("Email send failed")
        return f"Failed to send email: {e}"


# ═══════════════════════════════════════════════════════════════════════════
# STREAMLIT DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════

st.set_page_config(
    page_title="ATTN: Owl",
    layout="wide",
    initial_sidebar_state="collapsed",
)
init_db()

# ── Dark theme CSS ────────────────────────────────────────────────────────

st.markdown("""
<style>
    /* Dark theme overrides */
    .stApp {
        background-color: #0d1117;
        color: #e6edf3;
    }

    /* Header area */
    .attn-header {
        padding: 1.5rem 0 0.5rem 0;
        border-bottom: 2px solid #d4a04a;
        margin-bottom: 1.5rem;
    }
    .attn-title {
        font-size: 2.8rem;
        font-weight: 800;
        color: #ffffff;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .attn-subtitle {
        font-size: 1.0rem;
        color: #8b949e;
        margin: 0.3rem 0 0 0;
    }
    .attn-credit {
        font-size: 0.72rem;
        color: #484f58;
        margin-top: 0.3rem;
    }

    /* Refresh button styling */
    .stButton > button[kind="primary"] {
        background-color: #d4a04a !important;
        color: #0d1117 !important;
        font-weight: 700 !important;
        font-size: 1.1rem !important;
        border: none !important;
        padding: 0.7rem 2rem !important;
        border-radius: 8px !important;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #e8b85c !important;
    }

    /* Section headers */
    .section-header {
        font-size: 1.5rem;
        font-weight: 700;
        color: #e6edf3;
        padding: 0.8rem 0 0.3rem 0;
        margin: 0;
    }
    .section-subtext {
        font-size: 0.85rem;
        color: #8b949e;
        margin-bottom: 1rem;
    }

    /* Story cards */
    .news-card {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.7rem;
    }
    .social-card {
        background-color: #1a1f2b;
        border: 1px solid #2a3040;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.7rem;
    }
    .story-rank {
        font-size: 1.3rem;
        font-weight: 800;
        color: #d4a04a;
        min-width: 2rem;
        text-align: center;
    }
    .story-title a {
        color: #e6edf3 !important;
        text-decoration: none !important;
        font-weight: 600;
        font-size: 1.02rem;
    }
    .story-title a:hover {
        color: #d4a04a !important;
        text-decoration: underline !important;
    }
    .story-meta {
        font-size: 0.82rem;
        color: #8b949e;
        margin-top: 0.25rem;
    }

    /* Source badges */
    .source-badge {
        display: inline-block;
        background-color: #21262d;
        border: 1px solid #30363d;
        color: #c9d1d9;
        padding: 0.15rem 0.55rem;
        border-radius: 12px;
        font-size: 0.75rem;
        margin: 0.15rem 0.15rem 0.15rem 0;
        font-weight: 500;
    }

    /* Virality score */
    .virality-score {
        font-size: 1.1rem;
        font-weight: 700;
        color: #d4a04a;
        text-align: center;
    }
    .virality-label {
        font-size: 0.7rem;
        color: #8b949e;
        text-align: center;
    }
    .source-count {
        font-size: 1.1rem;
        font-weight: 700;
        color: #58a6ff;
        text-align: center;
    }
    .source-count-label {
        font-size: 0.7rem;
        color: #8b949e;
        text-align: center;
    }

    /* Social section different bg */
    .social-section {
        background-color: #0f1318;
        border-radius: 12px;
        padding: 1.5rem;
        margin-top: 1rem;
    }

    /* Summary box */
    .ai-summary {
        background-color: #1c2333;
        border-left: 3px solid #d4a04a;
        padding: 0.7rem 1rem;
        margin: 0.5rem 0 0.3rem 0;
        border-radius: 0 6px 6px 0;
        font-size: 0.9rem;
        color: #c9d1d9;
    }

    /* Export section */
    .export-section {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 10px;
        padding: 1.2rem;
        margin-top: 1rem;
    }

    /* Engagement badges for social */
    .engagement-badge {
        display: inline-block;
        padding: 0.15rem 0.5rem;
        border-radius: 10px;
        font-size: 0.75rem;
        margin-right: 0.4rem;
        font-weight: 500;
    }
    .engagement-likes {
        background-color: #1a2636;
        color: #58a6ff;
        border: 1px solid #264166;
    }
    .engagement-reposts {
        background-color: #1a2b1f;
        color: #3fb950;
        border: 1px solid #264032;
    }
    .engagement-replies {
        background-color: #2b1a2b;
        color: #bc8cff;
        border: 1px solid #3b2650;
    }

    /* Hide Streamlit default elements for cleaner look */
    #MainMenu {visibility: hidden;}
    header {visibility: hidden;}
    footer {visibility: hidden;}

    /* Plotly chart backgrounds */
    .js-plotly-plot .plotly .bg {
        fill: #161b22 !important;
    }

    /* Divider color */
    hr {
        border-color: #21262d !important;
    }

    /* Metric styling */
    [data-testid="stMetric"] {
        background-color: transparent;
    }
    [data-testid="stMetricValue"] {
        color: #d4a04a;
    }
    [data-testid="stMetricLabel"] {
        color: #8b949e;
    }
</style>
""", unsafe_allow_html=True)

# ── Header ────────────────────────────────────────────────────────────────

st.markdown(
    '<div class="attn-header">'
    '<p class="attn-title">ATTN: Owl</p>'
    '<p class="attn-subtitle">Middle East news tracker &mdash; ranked by cross-source coverage and social traction</p>'
    '<p class="attn-credit">Created by Bobby</p>'
    '</div>',
    unsafe_allow_html=True,
)

# ── Refresh button ────────────────────────────────────────────────────────

col_refresh, col_spacer, col_status = st.columns([1.5, 4, 3])
with col_refresh:
    if st.button("Refresh Now", type="primary", use_container_width=True):
        with st.spinner("Fetching from all sources..."):
            count = run_collection()
        st.success(f"Collected and clustered {count} stories")
        st.rerun()

# Load data
news_stories, last_fetch = get_news_clustered_stories(limit=50)
social_stories, _ = get_social_stories(limit=50)
all_stories, _ = get_latest_stories(limit=500)

with col_status:
    if last_fetch:
        st.markdown(
            f'<p style="color:#8b949e; font-size:0.9rem; text-align:right; '
            f'padding-top:0.5rem;">Last refresh: {last_fetch}</p>',
            unsafe_allow_html=True,
        )
    else:
        st.warning("No data yet. Click 'Refresh Now' to fetch stories.")

if not news_stories and not social_stories:
    st.stop()


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 1 — TOP NEWS STORIES
# ═══════════════════════════════════════════════════════════════════════════

st.markdown(
    '<p class="section-header">Top News Stories</p>'
    '<p class="section-subtext">'
    'Ranked by cross-source coverage &mdash; stories reported by more outlets rank higher. '
    'Sources: Reuters, AP, BBC, Al Jazeera, Haaretz, Times of Israel, Middle East Eye, '
    'The Guardian, NYT, Washington Post, WSJ, FT, The Free Press, CBS, NY Post, The Economist, YouTube (verified news channels).'
    '</p>',
    unsafe_allow_html=True,
)

# AI summaries for top 5 news stories
summaries = {}
if news_stories:
    top_5_news = news_stories[:5]
    with st.spinner("Generating AI summaries for top 5 news stories..."):
        summaries = generate_summaries(top_5_news)

for i, story in enumerate(news_stories[:20], 1):
    cluster_size = story.get("cluster_size", 1)
    score = story.get("virality_score", 0)

    # Build source badges
    all_sources_str = story.get("all_sources", "")
    if all_sources_str and cluster_size > 1:
        source_list = list(dict.fromkeys(
            s.strip() for s in all_sources_str.split(",") if s.strip()
        ))
    else:
        source_list = [story.get("author", "") or story.get("platform", "")]

    source_badges_html = "".join(
        f'<span class="source-badge">{s}</span>' for s in source_list[:10] if s
    )

    title = story["title"]
    url = story.get("url", "")
    title_html = f'<a href="{url}" target="_blank">{title}</a>' if url else title

    # Summary for top 5
    summary_html = ""
    if i <= 5 and story.get("id") in summaries:
        summary_html = f'<div class="ai-summary">{summaries[story["id"]]}</div>'

    region = story.get("region", "")
    coverage_text = f"{cluster_size} outlet{'s' if cluster_size != 1 else ''}"

    card_html = (
        f'<div class="news-card">'
        f'<div style="display:flex;align-items:flex-start;gap:1rem;">'
        f'<div class="story-rank">{i}</div>'
        f'<div style="flex:1;">'
        f'<div class="story-title">{title_html}</div>'
        f'<div class="story-meta">{region}</div>'
        f'<div style="margin-top:0.4rem;">{source_badges_html}</div>'
        f'{summary_html}'
        f'</div>'
        f'<div style="min-width:80px;text-align:center;">'
        f'<div class="source-count">{cluster_size}</div>'
        f'<div class="source-count-label">sources</div>'
        f'<div class="virality-score" style="margin-top:0.5rem;">{score:.1f}</div>'
        f'<div class="virality-label">virality</div>'
        f'</div>'
        f'</div>'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 2 — SOCIAL PULSE
# ═══════════════════════════════════════════════════════════════════════════

st.markdown('<div class="social-section">', unsafe_allow_html=True)

st.markdown(
    '<p class="section-header">Social Pulse</p>'
    '<p class="section-subtext">'
    'Social media posts from Bluesky and Reddit &mdash; ranked by engagement and virality score.'
    '</p>',
    unsafe_allow_html=True,
)

if social_stories:
    for i, story in enumerate(social_stories[:20], 1):
        score = story.get("virality_score", 0)
        title = story["title"]
        url = story.get("url", "")
        title_html = f'<a href="{url}" target="_blank">{title}</a>' if url else title
        platform = story.get("platform", "")
        author = story.get("author", "")

        # Parse engagement from metadata
        meta_json = story.get("metadata_json", "{}")
        try:
            meta = json.loads(meta_json) if isinstance(meta_json, str) else meta_json
        except (json.JSONDecodeError, TypeError):
            meta = {}

        engagement_html = ""
        if platform == "Bluesky":
            likes = meta.get("likes", 0)
            reposts = meta.get("reposts", 0)
            replies = meta.get("replies", 0)
            engagement_html = (
                f'<span class="engagement-badge engagement-likes">{likes} likes</span>'
                f'<span class="engagement-badge engagement-reposts">{reposts} reposts</span>'
                f'<span class="engagement-badge engagement-replies">{replies} replies</span>'
            )
        elif platform == "Reddit":
            reddit_score = meta.get("score", 0)
            comments = meta.get("comments", 0)
            sub = meta.get("subreddit", "")
            engagement_html = (
                f'<span class="engagement-badge engagement-likes">{reddit_score} upvotes</span>'
                f'<span class="engagement-badge engagement-replies">{comments} comments</span>'
                f'<span class="source-badge">r/{sub}</span>'
            )

        platform_badge = f'<span class="source-badge">{platform}</span>'
        author_text = f'<span style="color:#8b949e; font-size:0.82rem;">@{author}</span>' if author else ""

        card_html = (
            f'<div class="social-card">'
            f'<div style="display:flex;align-items:flex-start;gap:1rem;">'
            f'<div class="story-rank">{i}</div>'
            f'<div style="flex:1;">'
            f'<div class="story-title">{title_html}</div>'
            f'<div style="margin-top:0.3rem;">{platform_badge} {author_text}</div>'
            f'<div style="margin-top:0.4rem;">{engagement_html}</div>'
            f'</div>'
            f'<div style="min-width:70px;text-align:center;">'
            f'<div class="virality-score">{score:.1f}</div>'
            f'<div class="virality-label">virality</div>'
            f'</div>'
            f'</div>'
            f'</div>'
        )
        st.markdown(card_html, unsafe_allow_html=True)
else:
    st.markdown(
        '<p style="color:#8b949e; font-style:italic;">No social media posts yet. '
        'Click Refresh Now to fetch from Bluesky and Reddit.</p>',
        unsafe_allow_html=True,
    )

st.markdown('</div>', unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# CHARTS
# ═══════════════════════════════════════════════════════════════════════════

st.divider()

import plotly.express as px

if all_stories:
    df = pd.DataFrame(all_stories)
    col_plat, col_reg = st.columns(2)

    with col_plat:
        df["source_type"] = df["platform"].apply(
            lambda p: "News RSS" if p.startswith("News") else
            "YouTube" if p.startswith("YouTube") else p
        )
        plat_counts = df["source_type"].value_counts().reset_index()
        plat_counts.columns = ["Source", "Count"]
        fig = px.pie(plat_counts, values="Count", names="Source",
                     title="Stories by Source Type")
        fig.update_layout(
            paper_bgcolor="#161b22", plot_bgcolor="#161b22",
            font_color="#c9d1d9", title_font_color="#e6edf3",
        )
        st.plotly_chart(fig, use_container_width=True)

    with col_reg:
        reg_counts = df["region"].value_counts().reset_index()
        reg_counts.columns = ["Region", "Count"]
        fig2 = px.bar(reg_counts, x="Region", y="Count",
                      title="Stories by Region", color="Count",
                      color_continuous_scale=["#1a2636", "#d4a04a"])
        fig2.update_layout(
            xaxis_tickangle=-45,
            paper_bgcolor="#161b22", plot_bgcolor="#161b22",
            font_color="#c9d1d9", title_font_color="#e6edf3",
        )
        st.plotly_chart(fig2, use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════
# DAILY DIGEST / EXPORT
# ═══════════════════════════════════════════════════════════════════════════

st.divider()

st.markdown('<p class="section-header">Daily Digest & Export</p>', unsafe_allow_html=True)

col_pdf, col_email = st.columns(2)

with col_pdf:
    if st.button("Export as PDF"):
        all_top = (news_stories or [])[:10]
        pdf_bytes = generate_pdf(all_top, summaries)
        st.download_button(
            label="Download PDF",
            data=pdf_bytes,
            file_name=f"attn_owl_digest_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf",
            mime="application/pdf",
        )

with col_email:
    with st.form("email_form"):
        recipient = st.text_input(
            "Recipient email",
            value=SMTP_RECIPIENT,
            placeholder="recipient@example.com",
        )
        send_btn = st.form_submit_button("Email Digest")
        if send_btn and recipient:
            all_top = (news_stories or [])[:10]
            with st.spinner("Sending email..."):
                result = send_digest_email(recipient, all_top, summaries)
            if "sent" in result.lower():
                st.success(result)
            else:
                st.error(result)
