# ATTN Owl

Trending content monitor that pulls from YouTube, Google Trends, Bluesky, and X/Twitter, normalizes engagement into a unified virality score, and displays everything in a Streamlit dashboard.

## Setup

### 1. Install dependencies

```bash
cd attn-owl
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure API keys

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

- **YouTube**: Get an API key from [Google Cloud Console](https://console.cloud.google.com/) → APIs & Services → YouTube Data API v3
- **X/Twitter**: Get a Bearer Token from [developer.x.com](https://developer.x.com/) → Projects & Apps → your app → Keys and tokens
- **Bluesky**: Use your handle and an [App Password](https://bsky.app/settings/app-passwords)
- **Google Trends**: No API key needed (pytrends scrapes the public page)

Any missing keys will cause that platform to be skipped silently.

### 3. Fetch data

Run once:
```bash
python main.py
```

Run on a 60-minute loop:
```bash
python main.py --loop
```

### 4. Launch the dashboard

```bash
streamlit run dashboard.py
```

The dashboard has a "Refresh data from APIs" button in the sidebar so you can also trigger fetches from the UI.

## Features

### Default Categories
Content is auto-categorized into: Technology, Politics, Entertainment, Sports, Business, Health, Science, Culture/Lifestyle.

### Custom Trackers
Create topic-specific trackers from the dashboard's "Custom Trackers" page. Define a name and keyword list (e.g., name: "Middle East", keywords: "Iran, Israel, Gaza, IDF, Hamas") and the app will search all platforms for matching content and score it separately.

### Virality Score
Engagement metrics are normalized across platforms using z-scores, so a YouTube video with 1M views and a tweet with 50K likes can be compared on the same scale.

### Rising Fast
Detects content that gained the most engagement momentum between consecutive fetch cycles.

## Architecture

```
attn-owl/
├── main.py                 # CLI entry point (single run or loop)
├── dashboard.py            # Streamlit dashboard
├── attn_owl/
│   ├── config.py           # Settings, category keywords, env vars
│   ├── database.py         # SQLite schema, queries, CRUD
│   ├── categorizer.py      # Keyword-based categorization
│   ├── collector.py        # Orchestrates all platform fetches
│   └── collectors/
│       ├── youtube.py      # YouTube Data API v3
│       ├── google_trends.py # pytrends
│       ├── bluesky.py      # AT Protocol (atproto)
│       └── twitter.py      # Tweepy (Twitter API v2)
├── requirements.txt
├── .env.example
└── attn_owl.db             # Created on first run (SQLite)
```

## Extending

Pinterest and Reddit collectors can be added by creating new files in `attn_owl/collectors/` with `fetch_trending()` and `search_keywords()` functions, then registering them in `attn_owl/collector.py`.
