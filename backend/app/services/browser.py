"""
🦊 BrowserService — Camofox-browser REST API Client

Wraps the Camofox stealth browser server for FounderOS-AI agents.
- Accessibility tree snapshots (90% fewer tokens than raw HTML)
- Element refs for reliable click/type interactions
- Search macros (@google_search, @linkedin_search, etc.)
- Session isolation per user
- Cookie import for authenticated browsing

Camofox patches Firefox at the C++ level — navigator.webdriver,
WebGL, Canvas, AudioContext, screen geometry — all invisible to
anti-bot systems.
"""

import httpx
import logging
import os
import uuid
from typing import Dict, Any, Optional, List

logger = logging.getLogger("browser_service")


class BrowserService:
    """
    Async client for the Camofox-browser REST API.

    Usage:
        from app.services.browser import browser_service

        tab_id = await browser_service.create_tab("agent1", "https://example.com")
        snapshot = await browser_service.get_snapshot(tab_id, "agent1")
        print(snapshot["snapshot"])  # Accessibility tree text
        await browser_service.close_tab(tab_id, "agent1")
    """

    _is_offline = False
    _last_check = 0

    def __init__(self, base_url: str = None):
        self.base_url = base_url or os.getenv("CAMOFOX_URL", "http://localhost:9377")
        self.api_key = os.getenv("CAMOFOX_API_KEY", "")
        self.timeout = httpx.Timeout(connect=1.5, read=30.0, write=10.0, pool=5.0)

    # ── Internal ──────────────────────────────────────────────────────

    async def _request(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        """Send a request to the Camofox server."""
        # Short-circuit if Camofox was recently found offline
        import time
        if BrowserService._is_offline and (time.time() - BrowserService._last_check < 300):
            raise httpx.ConnectError("Camofox offline (cached)")

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                headers = kwargs.pop("headers", {})
                if self.api_key:
                    headers["Authorization"] = f"Bearer {self.api_key}"

                url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
                response = await client.request(method, url, headers=headers, **kwargs)

                if response.status_code >= 400:
                    logger.error(f"Camofox error ({response.status_code}): {response.text[:500]}")
                    response.raise_for_status()

                # DELETE endpoints may return empty body
                if response.status_code == 204 or not response.content:
                    return {"ok": True}
                return response.json()
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            BrowserService._is_offline = True
            BrowserService._last_check = time.time()
            logger.warning("⚡ Camofox server offline — caching status for 5m to speed up fallback scraping")
            raise

    async def health_check(self) -> Dict[str, Any]:
        """Check if the Camofox server is healthy."""
        try:
            return await self._request("GET", "/health")
        except Exception as e:
            logger.error(f"Camofox health check failed: {e}")
            return {"ok": False, "error": str(e)}

    # ── Tab Lifecycle ─────────────────────────────────────────────────

    async def create_tab(self, user_id: str, url: str, session_key: str = "default") -> str:
        """Create a new tab and navigate to a URL. Returns tab ID."""
        data = {
            "userId": user_id,
            "sessionKey": session_key,
            "url": url
        }
        result = await self._request("POST", "/tabs", json=data)
        return result.get("tabId")  # Camofox returns "tabId"

    async def list_tabs(self, user_id: str) -> List[Dict]:
        """List all open tabs for a user."""
        result = await self._request("GET", f"/tabs?userId={user_id}")
        return result if isinstance(result, list) else result.get("tabs", [])

    async def close_tab(self, tab_id: str, user_id: str) -> None:
        """Close a specific tab."""
        try:
            await self._request("DELETE", f"/tabs/{tab_id}?userId={user_id}")
        except Exception as e:
            logger.warning(f"Failed to close tab {tab_id}: {e}")

    async def close_session(self, user_id: str) -> None:
        """Close all tabs and destroy session for a user."""
        try:
            await self._request("DELETE", f"/sessions/{user_id}")
        except Exception as e:
            logger.warning(f"Failed to close session for {user_id}: {e}")

    # ── Page Interaction ──────────────────────────────────────────────

    async def get_snapshot(self, tab_id: str, user_id: str, include_screenshot: bool = False) -> Dict[str, Any]:
        """
        Get the accessibility tree snapshot of the current page.

        Returns:
            {
                "url": "https://...",
                "snapshot": "- heading \"Title\" [level=1]\n- link \"About\" [e1]\n...",
                "refsCount": 5,
                "truncated": false,
                "totalChars": 237
            }
        """
        params = {"userId": user_id}
        if include_screenshot:
            params["includeScreenshot"] = "true"
        return await self._request("GET", f"/tabs/{tab_id}/snapshot", params=params)

    async def navigate(self, tab_id: str, user_id: str, url: str) -> Dict[str, Any]:
        """Navigate an existing tab to a new URL."""
        data = {"userId": user_id, "url": url}
        return await self._request("POST", f"/tabs/{tab_id}/navigate", json=data)

    async def search(self, tab_id: str, user_id: str, macro: str, query: str) -> Dict[str, Any]:
        """
        Use a search macro to navigate.

        Macros: @google_search, @linkedin_search, @youtube_search,
                @twitter_search, @reddit_search, @amazon_search, etc.
        """
        data = {"userId": user_id, "macro": macro, "query": query}
        return await self._request("POST", f"/tabs/{tab_id}/navigate", json=data)

    async def click(self, tab_id: str, user_id: str, ref: str) -> Dict[str, Any]:
        """Click an element by its accessibility reference (e.g., 'e1')."""
        data = {"userId": user_id, "ref": ref}
        return await self._request("POST", f"/tabs/{tab_id}/click", json=data)

    async def type_text(self, tab_id: str, user_id: str, ref: str, text: str, press_enter: bool = False) -> Dict[str, Any]:
        """Type text into an element."""
        data = {"userId": user_id, "ref": ref, "text": text, "pressEnter": press_enter}
        return await self._request("POST", f"/tabs/{tab_id}/type", json=data)

    async def scroll(self, tab_id: str, user_id: str, direction: str = "down") -> Dict[str, Any]:
        """Scroll the page. Direction: 'up', 'down', 'left', 'right'."""
        data = {"userId": user_id, "direction": direction}
        return await self._request("POST", f"/tabs/{tab_id}/scroll", json=data)

    async def get_links(self, tab_id: str, user_id: str) -> Dict[str, Any]:
        """Extract all links on the current page."""
        return await self._request("GET", f"/tabs/{tab_id}/links?userId={user_id}")

    async def screenshot(self, tab_id: str, user_id: str) -> Dict[str, Any]:
        """Take a screenshot of the current page."""
        return await self._request("GET", f"/tabs/{tab_id}/screenshot?userId={user_id}")

    # ── Session Management ────────────────────────────────────────────

    async def import_cookies(self, user_id: str, cookies: List[Dict]) -> Dict[str, Any]:
        """
        Import cookies into a user's browser session.

        Each cookie: {"name": "...", "value": "...", "domain": "...", "path": "/", ...}
        """
        data = {"cookies": cookies}
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return await self._request("POST", f"/sessions/{user_id}/cookies", json=data, headers=headers)

    # ── Convenience ───────────────────────────────────────────────────

    async def scrape_url(self, url: str, user_id: str = None) -> Dict[str, Any]:
        """
        One-shot convenience: open tab → get snapshot → close tab.

        Returns the snapshot dict with the accessibility tree.
        """
        user_id = user_id or f"scrape_{uuid.uuid4().hex[:8]}"
        tab_id = await self.create_tab(user_id, url)
        try:
            snapshot = await self.get_snapshot(tab_id, user_id)
            return snapshot
        finally:
            await self.close_tab(tab_id, user_id)

    async def google_search(self, query: str, user_id: str = None) -> Dict[str, Any]:
        """
        One-shot Google search: open tab → search → get results snapshot → close.
        """
        user_id = user_id or f"search_{uuid.uuid4().hex[:8]}"
        tab_id = await self.create_tab(user_id, "about:blank")
        try:
            await self.search(tab_id, user_id, "@google_search", query)
            return await self.get_snapshot(tab_id, user_id)
        finally:
            await self.close_tab(tab_id, user_id)


# ── Singleton ─────────────────────────────────────────────────────────
browser_service = BrowserService()
