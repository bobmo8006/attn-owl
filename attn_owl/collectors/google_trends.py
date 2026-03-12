import logging
import xml.etree.ElementTree as ET
from html import unescape
from urllib.request import urlopen, Request
from urllib.parse import quote_plus
from attn_owl.categorizer import categorize

log = logging.getLogger(__name__)

# Google Trends public RSS feeds (no auth, no scraping blocks)
_DAILY_TRENDS_RSS = (
    "https://trends.google.com/trending/rss?geo=US"
)


def _fetch_rss(url: str) -> ET.Element:
    """Fetch and parse an RSS feed, returning the root Element."""
    req = Request(url, headers={"User-Agent": "ATTN-Owl/1.0"})
    with urlopen(req, timeout=15) as resp:
        return ET.fromstring(resp.read())


def fetch_trending() -> list[dict]:
    """Fetch daily trending searches from Google Trends RSS."""
    try:
        root = _fetch_rss(_DAILY_TRENDS_RSS)

        # Namespace used by the Google Trends RSS feed
        ns = {"ht": "https://trends.google.com/trending/rss"}

        items = []
        rank = 0
        for item in root.iter("item"):
            rank += 1
            title = item.findtext("title", "").strip()
            if not title:
                continue
            title = unescape(title)

            link = item.findtext("link", "")

            # approx_traffic looks like "200,000+" or "2,000,000+"
            traffic_text = item.findtext("ht:approx_traffic", "", ns)
            traffic = _parse_traffic(traffic_text)

            # news_items inside the trend give extra context for categorization
            news_titles = []
            for news_item in item.iter("{%s}news_item" % ns.get("ht", "")):
                nt = news_item.findtext(
                    "{%s}news_item_title" % ns.get("ht", ""), ""
                )
                if nt:
                    news_titles.append(unescape(nt))

            # Use traffic as engagement; fall back to rank-based score
            engagement = traffic if traffic > 0 else max(1, 50 - rank) * 1000

            # Categorize using the trend title + associated news headlines
            cat_text = title + " " + " ".join(news_titles[:3])

            items.append({
                "platform": "Google Trends",
                "external_id": f"gtrends-{title.lower().replace(' ', '-')[:80]}",
                "title": title,
                "url": link or (
                    "https://trends.google.com/trends/explore?q="
                    + quote_plus(title)
                ),
                "author": "",
                "category": categorize(cat_text),
                "engagement_raw": engagement,
                "metadata": {
                    "rank": rank,
                    "approx_traffic": traffic_text,
                    "related_news": news_titles[:3],
                },
            })

        log.info("Google Trends (RSS): fetched %d items", len(items))
        return items
    except Exception:
        log.exception("Google Trends RSS fetch failed")
        return []


def search_keywords(keywords: list[str]) -> list[dict]:
    """Check if any keywords appear in today's Google Trends.

    The RSS feed doesn't support arbitrary keyword search, so we match
    keywords against the current trending topics and their related news.
    """
    try:
        all_trends = fetch_trending()
        if not all_trends:
            return []

        items = []
        kw_lower = [k.lower() for k in keywords]
        for trend in all_trends:
            title_lower = trend["title"].lower()
            news = trend.get("metadata", {}).get("related_news", [])
            news_text = " ".join(news).lower()
            searchable = title_lower + " " + news_text

            matched = [k for k, kl in zip(keywords, kw_lower) if kl in searchable]
            if matched:
                item = dict(trend)
                item["matched_keywords"] = ", ".join(matched)
                items.append(item)

        log.info(
            "Google Trends keyword match: %d of %d trends matched",
            len(items), len(all_trends),
        )
        return items
    except Exception:
        log.exception("Google Trends keyword search failed")
        return []


def _parse_traffic(text: str) -> int:
    """Parse '200,000+' or '2M+' style traffic strings to int."""
    if not text:
        return 0
    cleaned = text.replace(",", "").replace("+", "").strip()
    try:
        return int(cleaned)
    except ValueError:
        return 0
