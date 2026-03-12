import sqlite3
import json
import os
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "attn_owl.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS trending_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT NOT NULL,
            external_id TEXT,
            title TEXT NOT NULL,
            url TEXT,
            author TEXT,
            category TEXT,
            engagement_raw INTEGER DEFAULT 0,
            virality_score REAL DEFAULT 0.0,
            metadata_json TEXT,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(platform, external_id, fetched_at)
        );

        CREATE INDEX IF NOT EXISTS idx_fetched_at ON trending_items(fetched_at);
        CREATE INDEX IF NOT EXISTS idx_platform ON trending_items(platform);
        CREATE INDEX IF NOT EXISTS idx_category ON trending_items(category);
        CREATE INDEX IF NOT EXISTS idx_virality ON trending_items(virality_score);

        CREATE TABLE IF NOT EXISTS custom_trackers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            keywords TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS tracker_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tracker_id INTEGER NOT NULL,
            platform TEXT NOT NULL,
            external_id TEXT,
            title TEXT NOT NULL,
            url TEXT,
            author TEXT,
            engagement_raw INTEGER DEFAULT 0,
            virality_score REAL DEFAULT 0.0,
            matched_keywords TEXT,
            metadata_json TEXT,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (tracker_id) REFERENCES custom_trackers(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_tracker_results_tracker
            ON tracker_results(tracker_id);
        CREATE INDEX IF NOT EXISTS idx_tracker_results_fetched
            ON tracker_results(fetched_at);
    """)
    conn.close()


def insert_trending_items(items: list[dict]):
    """Insert a batch of trending items. Each dict must have:
    platform, external_id, title, url, author, category,
    engagement_raw, metadata (dict).
    """
    conn = get_connection()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for item in items:
        rows.append((
            item["platform"],
            item.get("external_id", ""),
            item["title"],
            item.get("url", ""),
            item.get("author", ""),
            item.get("category", "Uncategorized"),
            item.get("engagement_raw", 0),
            0.0,
            json.dumps(item.get("metadata", {})),
            now,
        ))
    conn.executemany(
        """INSERT OR IGNORE INTO trending_items
           (platform, external_id, title, url, author, category,
            engagement_raw, virality_score, metadata_json, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    conn.close()


def insert_tracker_results(tracker_id: int, items: list[dict]):
    conn = get_connection()
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for item in items:
        rows.append((
            tracker_id,
            item["platform"],
            item.get("external_id", ""),
            item["title"],
            item.get("url", ""),
            item.get("author", ""),
            item.get("engagement_raw", 0),
            0.0,
            item.get("matched_keywords", ""),
            json.dumps(item.get("metadata", {})),
            now,
        ))
    conn.executemany(
        """INSERT INTO tracker_results
           (tracker_id, platform, external_id, title, url, author,
            engagement_raw, virality_score, matched_keywords,
            metadata_json, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    conn.close()


def get_latest_fetch_time():
    conn = get_connection()
    row = conn.execute(
        "SELECT MAX(fetched_at) as latest FROM trending_items"
    ).fetchone()
    conn.close()
    return row["latest"] if row else None


def get_latest_items(limit=100):
    conn = get_connection()
    latest = get_latest_fetch_time()
    if not latest:
        conn.close()
        return []
    rows = conn.execute(
        """SELECT * FROM trending_items
           WHERE fetched_at = ?
           ORDER BY virality_score DESC
           LIMIT ?""",
        (latest, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_items_since(hours=24):
    conn = get_connection()
    cutoff = (datetime.utcnow() - timedelta(hours=hours)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    rows = conn.execute(
        """SELECT * FROM trending_items
           WHERE fetched_at >= ?
           ORDER BY fetched_at, virality_score DESC""",
        (cutoff,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_rising_items(limit=10):
    """Items whose engagement increased most between the two latest fetches."""
    conn = get_connection()
    times = conn.execute(
        """SELECT DISTINCT fetched_at FROM trending_items
           ORDER BY fetched_at DESC LIMIT 2"""
    ).fetchall()
    if len(times) < 2:
        conn.close()
        return []
    latest, prev = times[0]["fetched_at"], times[1]["fetched_at"]
    rows = conn.execute(
        """SELECT
             c.title, c.platform, c.url, c.category, c.virality_score,
             c.engagement_raw,
             c.engagement_raw - COALESCE(p.engagement_raw, 0) AS momentum,
             CASE WHEN p.engagement_raw > 0
                  THEN ROUND(
                      (c.engagement_raw - p.engagement_raw) * 100.0
                      / p.engagement_raw, 1)
                  ELSE 100.0
             END AS pct_change
           FROM trending_items c
           LEFT JOIN trending_items p
             ON c.external_id = p.external_id
             AND c.platform = p.platform
             AND p.fetched_at = ?
           WHERE c.fetched_at = ?
           ORDER BY momentum DESC
           LIMIT ?""",
        (prev, latest, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_virality_scores():
    """Recompute z-score-based virality for the latest batch."""
    conn = get_connection()
    latest = conn.execute(
        "SELECT MAX(fetched_at) as latest FROM trending_items"
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return
    stats = conn.execute(
        """SELECT AVG(engagement_raw) as mean,
           CASE WHEN COUNT(*) > 1 THEN
               SQRT(SUM((engagement_raw - sub.mean) * (engagement_raw - sub.mean))
                    / (COUNT(*) - 1))
           ELSE 1 END as stddev
           FROM trending_items,
                (SELECT AVG(engagement_raw) as mean FROM trending_items
                 WHERE fetched_at = ?) sub
           WHERE fetched_at = ?""",
        (latest, latest),
    ).fetchone()
    mean = stats["mean"] or 0
    stddev = stats["stddev"] if stats["stddev"] and stats["stddev"] > 0 else 1
    conn.execute(
        """UPDATE trending_items
           SET virality_score = ROUND((engagement_raw - ?) / ?, 3)
           WHERE fetched_at = ?""",
        (mean, stddev, latest),
    )
    conn.commit()
    conn.close()


def update_tracker_virality(tracker_id: int):
    conn = get_connection()
    latest = conn.execute(
        """SELECT MAX(fetched_at) as latest FROM tracker_results
           WHERE tracker_id = ?""",
        (tracker_id,),
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return
    stats = conn.execute(
        """SELECT AVG(engagement_raw) as mean,
           CASE WHEN COUNT(*) > 1 THEN
               SQRT(SUM((engagement_raw - sub.mean) * (engagement_raw - sub.mean))
                    / (COUNT(*) - 1))
           ELSE 1 END as stddev
           FROM tracker_results,
                (SELECT AVG(engagement_raw) as mean FROM tracker_results
                 WHERE tracker_id = ? AND fetched_at = ?) sub
           WHERE tracker_id = ? AND fetched_at = ?""",
        (tracker_id, latest, tracker_id, latest),
    ).fetchone()
    mean = stats["mean"] or 0
    stddev = stats["stddev"] if stats["stddev"] and stats["stddev"] > 0 else 1
    conn.execute(
        """UPDATE tracker_results
           SET virality_score = ROUND((engagement_raw - ?) / ?, 3)
           WHERE tracker_id = ? AND fetched_at = ?""",
        (mean, stddev, tracker_id, latest),
    )
    conn.commit()
    conn.close()


# --- Custom tracker CRUD ---

def create_tracker(name: str, keywords: list[str]) -> int:
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO custom_trackers (name, keywords) VALUES (?, ?)",
        (name, ",".join(keywords)),
    )
    conn.commit()
    tracker_id = cur.lastrowid
    conn.close()
    return tracker_id


def get_trackers():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM custom_trackers WHERE active = 1 ORDER BY name"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_tracker(tracker_id: int, name: str, keywords: list[str]):
    conn = get_connection()
    conn.execute(
        "UPDATE custom_trackers SET name = ?, keywords = ? WHERE id = ?",
        (name, ",".join(keywords), tracker_id),
    )
    conn.commit()
    conn.close()


def delete_tracker(tracker_id: int):
    conn = get_connection()
    conn.execute("DELETE FROM tracker_results WHERE tracker_id = ?", (tracker_id,))
    conn.execute("DELETE FROM custom_trackers WHERE id = ?", (tracker_id,))
    conn.commit()
    conn.close()


def get_tracker_results(tracker_id: int, limit=50):
    conn = get_connection()
    latest = conn.execute(
        """SELECT MAX(fetched_at) as latest FROM tracker_results
           WHERE tracker_id = ?""",
        (tracker_id,),
    ).fetchone()["latest"]
    if not latest:
        conn.close()
        return []
    rows = conn.execute(
        """SELECT * FROM tracker_results
           WHERE tracker_id = ? AND fetched_at = ?
           ORDER BY virality_score DESC LIMIT ?""",
        (tracker_id, latest, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_tracker_history(tracker_id: int, hours=24):
    conn = get_connection()
    cutoff = (datetime.utcnow() - timedelta(hours=hours)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    rows = conn.execute(
        """SELECT fetched_at,
                  COUNT(*) as item_count,
                  AVG(virality_score) as avg_score,
                  MAX(virality_score) as max_score
           FROM tracker_results
           WHERE tracker_id = ? AND fetched_at >= ?
           GROUP BY fetched_at
           ORDER BY fetched_at""",
        (tracker_id, cutoff),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
