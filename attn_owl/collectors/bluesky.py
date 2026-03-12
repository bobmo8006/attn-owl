import logging
import time
from atproto import Client
from atproto_client.exceptions import UnauthorizedError
from attn_owl.config import BLUESKY_HANDLE, BLUESKY_APP_PASSWORD
from attn_owl.categorizer import categorize

log = logging.getLogger(__name__)

_client = None


def _get_client(force_reauth: bool = False):
    global _client
    if _client is not None and not force_reauth:
        return _client
    if not BLUESKY_HANDLE or not BLUESKY_APP_PASSWORD:
        log.warning("Bluesky credentials not set, skipping")
        return None
    client = Client()
    client.login(BLUESKY_HANDLE, BLUESKY_APP_PASSWORD)
    _client = client
    return _client


def _with_retry(fn, max_retries: int = 2):
    """Call fn(client). On 401, re-authenticate and retry."""
    global _client
    last_err = None
    for attempt in range(max_retries + 1):
        try:
            client = _get_client(force_reauth=(attempt > 0))
            if client is None:
                return None
            return fn(client)
        except UnauthorizedError as e:
            last_err = e
            _client = None  # force fresh login on next attempt
            if attempt < max_retries:
                wait = 2 ** attempt
                log.warning(
                    "Bluesky 401 (attempt %d/%d), re-authenticating in %ds...",
                    attempt + 1, max_retries + 1, wait,
                )
                time.sleep(wait)
            else:
                log.error("Bluesky auth failed after %d attempts", max_retries + 1)
        except Exception as e:
            last_err = e
            log.exception("Bluesky unexpected error")
            break
    if last_err:
        log.error("Bluesky gave up: %s", last_err)
    return None


def _parse_post(post) -> dict:
    """Extract a normalized dict from a Bluesky post object."""
    record = post.record
    text = record.text if hasattr(record, "text") else str(record)
    author_handle = post.author.handle if hasattr(post.author, "handle") else ""
    likes = getattr(post, "like_count", 0) or 0
    reposts = getattr(post, "repost_count", 0) or 0
    replies = getattr(post, "reply_count", 0) or 0
    engagement = likes * 5 + reposts * 15 + replies * 10
    title = text[:200] if text else ""
    post_uri = getattr(post, "uri", "")
    web_url = ""
    if post_uri and author_handle:
        parts = post_uri.split("/")
        if len(parts) >= 5:
            rkey = parts[-1]
            web_url = f"https://bsky.app/profile/{author_handle}/post/{rkey}"
    return {
        "platform": "Bluesky",
        "external_id": post_uri,
        "title": title,
        "url": web_url,
        "author": author_handle,
        "category": categorize(title),
        "engagement_raw": engagement,
        "metadata": {
            "likes": likes,
            "reposts": reposts,
            "replies": replies,
        },
    }


def fetch_trending(limit: int = 50) -> list[dict]:
    """Fetch popular/trending posts from Bluesky with auth retry."""
    def _do_fetch(client):
        items = []
        # Pull from timeline
        try:
            timeline = client.get_timeline(limit=limit)
            posts = timeline.feed if hasattr(timeline, "feed") else []
            for feed_item in posts:
                items.append(_parse_post(feed_item.post))
        except UnauthorizedError:
            raise  # let retry handler deal with it
        except Exception:
            log.debug("Bluesky timeline fetch failed", exc_info=True)

        # Sort by engagement and take top items
        items.sort(key=lambda x: x["engagement_raw"], reverse=True)
        items = items[:limit]
        log.info("Bluesky: fetched %d items", len(items))
        return items

    result = _with_retry(_do_fetch)
    return result if result is not None else []


def search_keywords(keywords: list[str], max_per_keyword: int = 10) -> list[dict]:
    """Search Bluesky for posts matching keywords, with auth retry."""
    def _do_search(client):
        seen_uris = set()
        items = []
        for kw in keywords:
            try:
                resp = client.app.bsky.feed.search_posts(
                    {"q": kw, "limit": max_per_keyword}
                )
                posts = resp.posts if hasattr(resp, "posts") else []
            except UnauthorizedError:
                raise  # let retry handler deal with it
            except Exception:
                continue
            for post in posts:
                if post.uri in seen_uris:
                    continue
                seen_uris.add(post.uri)
                item = _parse_post(post)
                item.pop("category", None)  # not needed for tracker results
                matched = [
                    k for k in keywords if k.lower() in item["title"].lower()
                ]
                item["matched_keywords"] = ", ".join(matched)
                items.append(item)
        return items

    result = _with_retry(_do_search)
    return result if result is not None else []
