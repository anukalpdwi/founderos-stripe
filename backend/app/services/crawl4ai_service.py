"""
Web Fetch Service — Lightweight HTTP-based content extraction.

Replaces Crawl4AI/Playwright to avoid Windows SelectorEventLoop conflicts.
Uses httpx + BeautifulSoup for reliable, fast page fetching.

Usage:
    from app.services.crawl4ai_service import fetch_markdown
    markdown = await fetch_markdown("https://techcrunch.com/...", max_length=4000)
"""

import asyncio
import logging
from typing import Optional

logger = logging.getLogger("crawl4ai_service")

# Reusable headers to avoid bot detection
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


async def fetch_markdown(url: str, max_length: int = 4000, timeout_sec: int = 15) -> Optional[str]:
    """
    Fetches a URL and returns clean text content.
    Uses httpx (async HTTP) + BeautifulSoup (HTML parsing).
    No Playwright, no subprocess — works reliably on Windows.
    """
    try:
        import httpx

        logger.info(f"Fetching: {url}")
        async with httpx.AsyncClient(
            timeout=timeout_sec,
            follow_redirects=True,
            headers=_HEADERS,
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()

        html = resp.text
        if not html:
            logger.warning(f"Empty response from {url}")
            return None

        # Parse with BeautifulSoup
        try:
            from bs4 import BeautifulSoup
        except ImportError:
            # If bs4 is not installed, return raw text with basic tag stripping
            import re
            text = re.sub(r'<[^>]+>', ' ', html)
            text = re.sub(r'\s+', ' ', text).strip()
            if max_length and len(text) > max_length:
                text = text[:max_length] + "\n...[truncated]"
            return text

        soup = BeautifulSoup(html, "html.parser")

        # Remove non-content elements
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "iframe"]):
            tag.decompose()

        # Try to extract article content first (better for news sites)
        article = soup.find("article")
        if article:
            text = article.get_text(separator="\n", strip=True)
        else:
            # Fallback: extract from main or body
            main = soup.find("main") or soup.find("body")
            text = main.get_text(separator="\n", strip=True) if main else soup.get_text(separator="\n", strip=True)

        if not text:
            logger.warning(f"No text extracted from {url}")
            return None

        # Clean up excessive blank lines
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        cleaned = "\n".join(lines)

        if max_length and len(cleaned) > max_length:
            cleaned = cleaned[:max_length] + "\n...[truncated]"

        logger.info(f"Fetch success for {url} ({len(cleaned)} chars)")
        return cleaned

    except Exception as e:
        logger.error(f"Fetch failed for {url}: {e}")
        return None
