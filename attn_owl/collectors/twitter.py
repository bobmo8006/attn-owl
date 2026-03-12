import logging
import time
import tweepy
from attn_owl.config import TWITTER_BEARER_TOKEN
from attn_owl.categorizer import categorize

log = logging.getLogger(__name__)

_api = None

# WOEIDs for trending topics
_WOEID_WORLDWIDE = 1
_WOEID_US = 23424977


def _get_api(force_new: bool = False):
    """Get a tweepy v1.1 API client using bearer token (app-only auth)."""
    global _api
    if _api is not None and not force_new:
        return _api
    if not TWITTER_BEARER_TOKEN:
        log.warning("TWITTER_BEARER_TOKEN not set, skipping Twitter")
        return None
    auth = tweepy.OAuth2BearerHandler(TWITTER_BEARER_TOKEN)
    _api = tweepy.API(auth, wait_on_rate_limit=True)
    return _api


def _fetch_trends_with_retry(woeid: int, max_retries: int = 2):
    """Fetch trends for a WOEID with retry on auth errors."""
    global _api
    for attempt in range(max_retries + 1):
        api = _get_api(force_new=(attempt > 0))
        if api is None:
            return None
        try:
            return api.get_place_trends(woeid)
        except tweepy.Unauthorized as e:
            _api = None
            if attempt < max_retries:
                wait = 2 ** attempt
                log.warning(
                    "Twitter 401 (attempt %d/%d), retrying in %ds...",
                    attempt + 1, max_retries + 1, wait,
                )
                time.sleep(wait)
            else:
                log.error("Twitter auth failed after %d attempts: %s",
                          max_retries + 1, e)
        except tweepy.Forbidden as e:
            log.error("Twitter 403 Forbidden: %s", e)
            return None
        except Exception as e:
            log.error("Twitter trends fetch failed: %s", e)
            return None
    return None


def fetch_trending(max_results: int = 50) -> list[dict]:
    """Fetch trending topics from Twitter using the free v1.1 trends/place endpoint."""
    items = []
    seen = set()

    for woeid, region in [(_WOEID_US, "US"), (_WOEID_WORLDWIDE, "Worldwide")]:
        result = _fetch_trends_with_retry(woeid)
        if not result or not result[0].get("trends"):
            continue

        trends = result[0]["trends"]
        for rank, trend in enumerate(trends, 1):
            name = trend.get("name", "")
            if not name or name in seen:
                continue
            seen.add(name)

            tweet_volume = trend.get("tweet_volume") or 0
            query = trend.get("query", "")
            url = trend.get("url", "")

            # Use tweet_volume as engagement; fall back to rank-based score
            engagement = tweet_volume if tweet_volume > 0 else max(1, 60 - rank) * 500

            items.append({
                "platform": "Twitter",
                "external_id": f"xtrend-{name.lower().replace(' ', '-')[:80]}",
                "title": name,
                "url": url or f"https://x.com/search?q={query}",
                "author": "",
                "category": categorize(name),
                "engagement_raw": engagement,
                "metadata": {
                    "tweet_volume": tweet_volume,
                    "rank": rank,
                    "region": region,
                    "promoted": trend.get("promoted_content") is not None,
                },
            })

    # Sort by engagement, cap at max_results
    items.sort(key=lambda x: x["engagement_raw"], reverse=True)
    items = items[:max_results]
    log.info("Twitter: fetched %d trending topics", len(items))
    return items


def search_keywords(keywords: list[str], max_per_keyword: int = 10) -> list[dict]:
    """Match keywords against current Twitter trending topics."""
    all_trends = fetch_trending()
    if not all_trends:
        return []

    kw_lower = [k.lower() for k in keywords]
    items = []
    for trend in all_trends:
        title_lower = trend["title"].lower()
        matched = [
            k for k, kl in zip(keywords, kw_lower) if kl in title_lower
        ]
        if matched:
            item = dict(trend)
            item["matched_keywords"] = ", ".join(matched)
            items.append(item)

    log.info(
        "Twitter keyword match: %d of %d trends matched",
        len(items), len(all_trends),
    )
    return items
