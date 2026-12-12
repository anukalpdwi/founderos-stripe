"""
Search & Scrape Cache — $0 Cost Optimization Layer.

Every Tavily search costs money. Every scrape takes time.
This cache ensures we NEVER pay twice for the same data.

Strategy:
  - Cache key = normalized query or URL
  - TTL = 24 hours (leads data stays fresh)
  - Storage = SQLite (no Redis dependency, $0 infra cost)
  - Hit rate target: 40%+ (which cuts API costs nearly in half)
"""

import os
import json
import hashlib
import logging
from datetime import datetime, timedelta
from typing import Optional, Any, Dict

logger = logging.getLogger("search_cache")

# Cache DB path — co-located with the main DB
_CACHE_DB_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "db", "search_cache.db"
)


def _get_cache_conn():
    """Get a connection to the cache database."""
    import sqlite3
    conn = sqlite3.connect(_CACHE_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS search_cache (
            cache_key TEXT PRIMARY KEY,
            query TEXT,
            result_json TEXT NOT NULL,
            source TEXT DEFAULT 'tavily',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP,
            hit_count INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    return conn


def _make_key(query: str, source: str = "tavily") -> str:
    """Create a deterministic cache key from a query string."""
    normalized = query.strip().lower()
    raw = f"{source}:{normalized}"
    return hashlib.sha256(raw.encode()).hexdigest()


# =============================================================================
# PUBLIC API
# =============================================================================

def cache_get(query: str, source: str = "tavily", ttl_hours: int = 24) -> Optional[Any]:
    """
    Retrieve a cached result for a query.

    Returns None on cache miss. Returns parsed JSON data on hit.
    Automatically ignores expired entries.
    """
    key = _make_key(query, source)
    try:
        conn = _get_cache_conn()
        row = conn.execute(
            "SELECT * FROM search_cache WHERE cache_key = ?", (key,)
        ).fetchone()

        if not row:
            conn.close()
            logger.debug(f"CACHE MISS [{source}]: {query[:50]}...")
            return None

        r = dict(row)

        # Check expiry
        expires_at = r.get("expires_at")
        if expires_at:
            try:
                exp_dt = datetime.fromisoformat(expires_at)
                if datetime.utcnow() > exp_dt:
                    # Expired — delete and return miss
                    conn.execute("DELETE FROM search_cache WHERE cache_key = ?", (key,))
                    conn.commit()
                    conn.close()
                    logger.debug(f"CACHE EXPIRED [{source}]: {query[:50]}...")
                    return None
            except:
                pass

        # Update hit count
        conn.execute(
            "UPDATE search_cache SET hit_count = hit_count + 1 WHERE cache_key = ?",
            (key,)
        )
        conn.commit()
        conn.close()

        data = json.loads(r["result_json"])
        logger.info(f"✅ CACHE HIT [{source}]: {query[:50]}... (hits: {r.get('hit_count', 0) + 1})")
        return data

    except Exception as e:
        logger.warning(f"Cache get error: {e}")
        return None


def cache_set(query: str, result: Any, source: str = "tavily", ttl_hours: int = 24):
    """
    Store a result in the cache.

    Args:
        query: The original search query or URL
        result: Any JSON-serializable data to cache
        source: 'tavily', 'scrape', 'prospeo', etc.
        ttl_hours: How long to keep this cached (default 24h)
    """
    key = _make_key(query, source)
    expires_at = (datetime.utcnow() + timedelta(hours=ttl_hours)).isoformat()

    try:
        conn = _get_cache_conn()
        conn.execute(
            """INSERT OR REPLACE INTO search_cache
               (cache_key, query, result_json, source, created_at, expires_at, hit_count)
               VALUES (?, ?, ?, ?, ?, ?, 0)""",
            (key, query[:500], json.dumps(result), source, datetime.utcnow().isoformat(), expires_at)
        )
        conn.commit()
        conn.close()
        logger.debug(f"CACHE SET [{source}]: {query[:50]}... (TTL: {ttl_hours}h)")
    except Exception as e:
        logger.warning(f"Cache set error: {e}")


def cache_stats() -> Dict[str, Any]:
    """Get cache statistics for the dashboard."""
    try:
        conn = _get_cache_conn()
        total = conn.execute("SELECT COUNT(*) as c FROM search_cache").fetchone()["c"]
        total_hits = conn.execute("SELECT SUM(hit_count) as h FROM search_cache").fetchone()["h"] or 0

        by_source = {}
        rows = conn.execute(
            "SELECT source, COUNT(*) as cnt, SUM(hit_count) as hits FROM search_cache GROUP BY source"
        ).fetchall()
        for r in rows:
            by_source[r["source"]] = {"entries": r["cnt"], "hits": r["hits"] or 0}

        # Expired entries
        now = datetime.utcnow().isoformat()
        expired = conn.execute(
            "SELECT COUNT(*) as c FROM search_cache WHERE expires_at < ?", (now,)
        ).fetchone()["c"]

        conn.close()

        return {
            "total_entries": total,
            "total_hits": total_hits,
            "expired_entries": expired,
            "by_source": by_source,
            "estimated_savings": f"~${total_hits * 0.002:.2f}"  # ~$0.002 per Tavily search
        }
    except Exception as e:
        logger.warning(f"Cache stats error: {e}")
        return {"total_entries": 0, "total_hits": 0}


def cache_cleanup():
    """Remove all expired entries. Run periodically."""
    try:
        conn = _get_cache_conn()
        now = datetime.utcnow().isoformat()
        cursor = conn.execute("DELETE FROM search_cache WHERE expires_at < ?", (now,))
        deleted = cursor.rowcount
        conn.commit()
        conn.close()
        if deleted > 0:
            logger.info(f"🧹 Cache cleanup: removed {deleted} expired entries")
        return deleted
    except Exception as e:
        logger.warning(f"Cache cleanup error: {e}")
        return 0
