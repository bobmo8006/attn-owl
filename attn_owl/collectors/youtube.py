import logging
from googleapiclient.discovery import build
from attn_owl.config import YOUTUBE_API_KEY
from attn_owl.categorizer import categorize

log = logging.getLogger(__name__)


def fetch_trending(max_results: int = 50) -> list[dict]:
    """Fetch YouTube trending videos."""
    if not YOUTUBE_API_KEY:
        log.warning("YOUTUBE_API_KEY not set, skipping YouTube")
        return []
    try:
        youtube = build("youtube", "v3", developerKey=YOUTUBE_API_KEY)
        resp = youtube.videos().list(
            part="snippet,statistics",
            chart="mostPopular",
            regionCode="US",
            maxResults=max_results,
        ).execute()
        items = []
        for v in resp.get("items", []):
            snippet = v["snippet"]
            stats = v.get("statistics", {})
            views = int(stats.get("viewCount", 0))
            likes = int(stats.get("likeCount", 0))
            comments = int(stats.get("commentCount", 0))
            engagement = views + likes * 10 + comments * 20
            title = snippet.get("title", "")
            items.append({
                "platform": "YouTube",
                "external_id": v["id"],
                "title": title,
                "url": f"https://www.youtube.com/watch?v={v['id']}",
                "author": snippet.get("channelTitle", ""),
                "category": categorize(
                    title + " " + snippet.get("description", "")[:200]
                ),
                "engagement_raw": engagement,
                "metadata": {
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "thumbnail": snippet.get("thumbnails", {})
                        .get("medium", {}).get("url", ""),
                },
            })
        log.info("YouTube: fetched %d items", len(items))
        return items
    except Exception:
        log.exception("YouTube fetch failed")
        return []


def search_keywords(keywords: list[str], max_per_keyword: int = 10) -> list[dict]:
    """Search YouTube for specific keywords (for custom trackers)."""
    if not YOUTUBE_API_KEY:
        return []
    try:
        youtube = build("youtube", "v3", developerKey=YOUTUBE_API_KEY)
        seen_ids = set()
        items = []
        for kw in keywords:
            resp = youtube.search().list(
                part="snippet",
                q=kw,
                type="video",
                order="viewCount",
                publishedAfter=_recent_iso(),
                maxResults=max_per_keyword,
            ).execute()
            video_ids = [
                item["id"]["videoId"]
                for item in resp.get("items", [])
                if item["id"].get("videoId") and item["id"]["videoId"] not in seen_ids
            ]
            if not video_ids:
                continue
            seen_ids.update(video_ids)
            stats_resp = youtube.videos().list(
                part="snippet,statistics",
                id=",".join(video_ids),
            ).execute()
            for v in stats_resp.get("items", []):
                snippet = v["snippet"]
                stats = v.get("statistics", {})
                views = int(stats.get("viewCount", 0))
                likes = int(stats.get("likeCount", 0))
                comments = int(stats.get("commentCount", 0))
                engagement = views + likes * 10 + comments * 20
                title = snippet.get("title", "")
                matched = [
                    k for k in keywords if k.lower() in title.lower()
                    or k.lower() in snippet.get("description", "")[:300].lower()
                ]
                items.append({
                    "platform": "YouTube",
                    "external_id": v["id"],
                    "title": title,
                    "url": f"https://www.youtube.com/watch?v={v['id']}",
                    "author": snippet.get("channelTitle", ""),
                    "engagement_raw": engagement,
                    "matched_keywords": ", ".join(matched),
                    "metadata": {
                        "views": views,
                        "likes": likes,
                        "comments": comments,
                    },
                })
        return items
    except Exception:
        log.exception("YouTube keyword search failed")
        return []


def _recent_iso():
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=3)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
