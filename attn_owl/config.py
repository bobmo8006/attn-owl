import os
from dotenv import load_dotenv

load_dotenv()

YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
TWITTER_BEARER_TOKEN = os.getenv("TWITTER_BEARER_TOKEN", "")
BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE", "")
BLUESKY_APP_PASSWORD = os.getenv("BLUESKY_APP_PASSWORD", "")

FETCH_INTERVAL_MINUTES = 60

CATEGORIES = [
    "Technology",
    "Politics",
    "Entertainment",
    "Sports",
    "Business",
    "Health",
    "Science",
    "Culture/Lifestyle",
]

# Keyword maps for categorization heuristics
CATEGORY_KEYWORDS = {
    "Technology": [
        "ai", "artificial intelligence", "software", "hardware", "tech",
        "programming", "coding", "computer", "cybersecurity", "blockchain",
        "crypto", "app", "startup", "silicon valley", "robot", "automation",
        "machine learning", "data", "cloud", "saas", "gpu", "chip",
        "semiconductor", "apple", "google", "microsoft", "amazon", "meta",
        "nvidia", "openai", "anthropic",
    ],
    "Politics": [
        "politics", "election", "president", "congress", "senate",
        "democrat", "republican", "vote", "policy", "government",
        "legislation", "law", "supreme court", "diplomat", "sanction",
        "campaign", "governor", "mayor", "parliament", "geopolitics",
        "war", "military", "nato", "un ", "united nations",
    ],
    "Entertainment": [
        "movie", "film", "music", "celebrity", "album", "concert",
        "netflix", "disney", "hbo", "streaming", "tv show", "actor",
        "actress", "grammy", "oscar", "emmy", "box office", "trailer",
        "song", "rap", "pop", "rock", "viral video", "tiktok",
        "influencer", "youtube", "podcast",
    ],
    "Sports": [
        "nfl", "nba", "mlb", "nhl", "soccer", "football", "basketball",
        "baseball", "hockey", "tennis", "golf", "olympics", "world cup",
        "championship", "playoff", "draft", "trade", "coach", "athlete",
        "espn", "ufc", "boxing", "f1", "formula 1", "cricket",
    ],
    "Business": [
        "stock", "market", "economy", "finance", "investing", "earnings",
        "revenue", "ceo", "ipo", "merger", "acquisition", "wall street",
        "fed", "interest rate", "inflation", "gdp", "recession",
        "entrepreneur", "venture capital", "private equity", "banking",
        "cryptocurrency", "bitcoin", "ethereum",
    ],
    "Health": [
        "health", "medical", "doctor", "hospital", "vaccine", "drug",
        "fda", "mental health", "disease", "cancer", "virus", "pandemic",
        "fitness", "nutrition", "diet", "wellness", "therapy",
        "pharmaceutical", "clinical trial", "public health",
    ],
    "Science": [
        "science", "research", "study", "nasa", "space", "physics",
        "chemistry", "biology", "climate", "environment", "fossil",
        "ocean", "earthquake", "astronomy", "planet", "genome",
        "evolution", "experiment", "discovery", "quantum",
    ],
    "Culture/Lifestyle": [
        "fashion", "food", "travel", "art", "design", "culture",
        "lifestyle", "recipe", "restaurant", "architecture", "book",
        "literature", "photography", "trend", "viral", "meme",
        "social media", "relationship", "parenting", "education",
    ],
}
