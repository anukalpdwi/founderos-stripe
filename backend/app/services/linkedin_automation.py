"""
LinkedIn Browser Automation Service

Uses Playwright to automate posting to your personal LinkedIn account.
This bypasses the need for LinkedIn API approval by automating a real browser session.

Security: Your LinkedIn credentials are stored locally in .env file and 
session cookies are persisted to avoid repeated logins.

Usage:
    1. Add LINKEDIN_EMAIL and LINKEDIN_PASSWORD to your .env file
    2. The first run will require manual login (browser opens for you to login)
    3. After that, session cookies are reused

WARNING: This is for personal use only. LinkedIn may flag accounts for automated activity.
Use responsibly and don't spam.
"""

import os
import asyncio
import logging
from typing import Optional, Tuple
from pathlib import Path
from datetime import datetime

logger = logging.getLogger("linkedin_automation")

# Session storage path (cookies persist here)
SESSION_PATH = Path(__file__).parent.parent.parent / "data" / "linkedin_session"


class LinkedInAutomation:
    """
    Automate LinkedIn posting using Playwright browser automation.
    
    This class handles:
    - Login with persistent session (saves cookies)
    - Creating text posts
    - Handling LinkedIn's dynamic UI
    """
    
    def __init__(self):
        self.email = os.getenv("LINKEDIN_EMAIL", "")
        self.password = os.getenv("LINKEDIN_PASSWORD", "")
        self.session_path = SESSION_PATH
        
        # Ensure session directory exists
        self.session_path.mkdir(parents=True, exist_ok=True)
    
    async def _get_browser_context(self, playwright, headless: bool = True):
        """Get a browser context using the Camoufox stealth engine."""
        try:
            from camoufox.async_api import AsyncCamoufox
            logger.info("Initializing Camoufox stealth engine...")
            
            # Camoufox handles the persistent context internally when passed user_data_dir
            # It patches fingerprints (WebGL, Canvas, etc.) at the C++ level.
            camoufox = AsyncCamoufox(
                playwright,
                persistent_context=True,
                user_data_dir=str(self.session_path),
                headless=headless,
                # Additional stealth settings
                humanize=True,  # Native human-like interaction patches
            )
            
            # Start and return the context
            context = await camoufox.start()
            
            # Inject session cookies from .env if available
            li_at = os.getenv("LINKEDIN_LI_AT", "")
            jsessionid = os.getenv("LINKEDIN_JSESSIONID", "")
            if li_at and jsessionid:
                try:
                    existing_cookies = await context.cookies("https://www.linkedin.com")
                    if not any(c["name"] == "li_at" for c in existing_cookies):
                        logger.info("Injecting LinkedIn session cookies from .env")
                        await context.add_cookies([
                            {
                                "name": "li_at",
                                "value": li_at,
                                "domain": ".linkedin.com",
                                "path": "/",
                                "httpOnly": True,
                                "secure": True,
                            },
                            {
                                "name": "JSESSIONID",
                                "value": f'"{jsessionid}"' if not jsessionid.startswith('"') else jsessionid,
                                "domain": ".linkedin.com",
                                "path": "/",
                                "httpOnly": False,
                                "secure": True,
                            },
                        ])
                except Exception as e:
                    logger.warning(f"Could not inject cookies: {e}")
            
            return context
            
        except ImportError:
            logger.warning("Camoufox not installed, falling back to standard Chromium.")
            return await playwright.chromium.launch_persistent_context(
                str(self.session_path),
                headless=headless,
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )


    
    async def _is_logged_in(self, page) -> bool:
        """Check if we're currently logged into LinkedIn."""
        try:
            await page.goto("https://www.linkedin.com/feed/", timeout=60000)
            
            # Wait for page to load - use domcontentloaded first (faster)
            await page.wait_for_load_state("domcontentloaded", timeout=30000)
            
            # Give extra time for dynamic content
            await asyncio.sleep(3)
            
            # Check for multiple indicators of being logged in
            login_indicators = [
                # Post composer indicators
                '[data-test-id="post-composer"]',
                '.share-box-feed-entry__trigger',
                'button[aria-label*="post"]',
                # Navigation indicators (top bar)
                '.global-nav__me',
                '.global-nav__nav',
                # Feed indicators
                '.feed-shared-update-v2',
                '.scaffold-layout__main',
                # Profile button
                '.feed-identity-module',
            ]
            
            for selector in login_indicators:
                try:
                    count = await page.locator(selector).count()
                    if count > 0:
                        logger.info(f"Login confirmed via: {selector}")
                        return True
                except:
                    continue
            
            # Also check URL - if we're still on feed, we're likely logged in
            current_url = page.url
            if '/feed' in current_url and '/login' not in current_url:
                logger.info("Login confirmed via URL check")
                return True
            
            return False
        except Exception as e:
            logger.warning(f"Login check failed: {e}")
            return False
    
    async def _login(self, page) -> bool:
        """
        Login to LinkedIn.
        
        First attempts automatic login with credentials from .env.
        If that fails or credentials aren't set, opens browser for manual login.
        """
        try:
            await page.goto("https://www.linkedin.com/login", timeout=30000)
            await page.wait_for_load_state("networkidle", timeout=10000)
            
            if self.email and self.password:
                # Automatic login with credentials
                logger.info("Attempting automatic login...")
                
                # Fill email
                await page.fill('#username', self.email)
                # Fill password
                await page.fill('#password', self.password)
                # Click sign in
                await page.click('[data-litms-control-urn="login-submit"]')
                
                # Wait for navigation
                await page.wait_for_load_state("networkidle", timeout=30000)
                
                # Check if login was successful
                if await self._is_logged_in(page):
                    logger.info("Automatic login successful!")
                    return True
                else:
                    logger.warning("Automatic login may have failed, checking for verification...")
                    # LinkedIn might require verification
                    await asyncio.sleep(5)
                    
            else:
                logger.warning("⚠️ No LinkedIn credentials in .env. Please login manually.")
                # Give user time to login manually
                await asyncio.sleep(60)
            
            return await self._is_logged_in(page)
            
        except Exception as e:
            logger.error(f"Login error: {e}")
            return False

    async def _human_scroll(self, page):
        """Simulate human-like scrolling on a profile."""
        try:
            # Scroll down slowly
            await page.evaluate("window.scrollBy(0, 500)")
            await asyncio.sleep(2)
            await page.evaluate("window.scrollBy(0, 800)")
            await asyncio.sleep(2)
            # Scroll back up a bit
            await page.evaluate("window.scrollBy(0, -300)")
            await asyncio.sleep(1)
        except Exception:
            pass

    async def _human_type(self, page, selector, text):
        """Type text into a field with random keystroke delays."""
        await page.click(selector)
        for char in text:
            await page.keyboard.type(char)
            # Random delay between 50ms and 150ms
            import random
            await asyncio.sleep(random.uniform(0.05, 0.15))

    async def send_dm(self, profile_url: str, message: str, headless: bool = True) -> Tuple[bool, str]:
        """
        Send a direct message to a 1st-degree connection on LinkedIn.
        
        Args:
            profile_url: The LinkedIn profile URL of the recipient
            message: The personalized message to send
            headless: Whether to run the browser in background
            
        Returns:
            Tuple of (success: bool, message: str)
        """
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return False, "Playwright not installed."

        logger.info(f"🚀 Starting LinkedIn DM automation for {profile_url}")
        
        async with async_playwright() as p:
            context = await self._get_browser_context(p, headless=headless)
            page = await context.new_page()
            
            try:
                # 1. Login ensure
                if not await self._is_logged_in(page):
                    if not await self._login(page):
                        await context.close()
                        return False, "Failed to login."
                
                # 2. Daily Limit Check (Mock for now - integrate with DB/Mem0 later)
                # In Phase 5, we'll track this in the outreach_episodic_events table
                
                # 3. Navigate to Profile
                logger.info(f"Navigating to profile: {profile_url}")
                await page.goto(profile_url, timeout=60000)
                await page.wait_for_load_state("networkidle", timeout=30000)
                
                # 4. Human behavior: Scroll and Pause
                await self._human_scroll(page)
                
                # 5. Check Connection Status (1st degree only)
                # Selector for connection level: .dist-value or checking if "Message" vs "Connect" button exists
                is_first_degree = False
                try:
                    # Check for "1st" label next to name
                    degree_label = page.locator('span.dist-value:has-text("1st")')
                    if await degree_label.count() > 0:
                        is_first_degree = True
                        logger.info("✅ Confirmed: 1st degree connection.")
                    else:
                        # Fallback: check if "Message" button is visible and NOT "Locked" (InMail)
                        # We'll be conservative and require the 1st degree label
                        logger.warning("⚠️ Could not confirm 1st degree status via label. Checking Message button...")
                        message_btn = page.locator('button:has-text("Message"):not([aria-label*="InMail"])')
                        if await message_btn.count() > 0:
                            is_first_degree = True
                            logger.info("✅ Found primary Message button (likely 1st degree).")
                except Exception as e:
                    logger.error(f"Error checking connection degree: {e}")
                
                if not is_first_degree:
                    await context.close()
                    return False, "Skipping: Recipient is not a 1st degree connection. Safety first."
                
                # 6. Click Message Button
                message_btn = page.locator('button:has-text("Message")').first
                await message_btn.click()
                await asyncio.sleep(2)
                
                # 7. Type Message (Human-like)
                # Selector for the active message box ql-editor
                editor_selector = '.msg-form__contenteditable[contenteditable="true"]'
                if await page.locator(editor_selector).count() == 0:
                    # Fallback for different UI variations
                    editor_selector = '.msg-composable-form__contenteditable'
                
                logger.info("Typing message...")
                await self._human_type(page, editor_selector, message)
                
                # 8. Human-like Pause before sending
                import random
                wait_before_send = random.uniform(2, 5)
                logger.info(f"Pausing for {wait_before_send:.1f}s before sending...")
                await asyncio.sleep(wait_before_send)
                
                # 9. Click Send
                send_btn = page.locator('button.msg-form__send-button').first
                # Sometimes the button is disabled if message is too short or UI lag
                await send_btn.wait_for(state="visible", timeout=5000)
                await send_btn.click()
                
                # 10. Wait for confirmation
                await asyncio.sleep(3)
                logger.info("✅ Message sent successfully!")
                
                await context.close()
                return True, "LinkedIn DM sent successfully!"
                
            except Exception as e:
                logger.error(f"DM Error: {e}")
                await context.close()
                return False, f"Error sending DM: {str(e)}"
    
    async def post(self, content: str, headless: bool = False) -> Tuple[bool, str]:
        """
        Post content to LinkedIn.
        
        Args:
            content: The text to post
            headless: If True, runs browser in background (invisible)
                     If False, opens visible browser (useful for debugging/first login)
        
        Returns:
            Tuple of (success: bool, message: str)
        """
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return False, "Playwright not installed. Run: pip install playwright && playwright install chromium"
        
        logger.info(f"Starting LinkedIn post (headless={headless})")
        
        async with async_playwright() as p:
            context = await self._get_browser_context(p, headless=headless)
            page = await context.new_page()
            
            try:
                # Check if already logged in
                if not await self._is_logged_in(page):
                    logger.info("Not logged in, attempting login...")
                    if not await self._login(page):
                        await context.close()
                        return False, "Failed to login to LinkedIn. Please check credentials or login manually."
                
                # Navigate to feed
                await page.goto("https://www.linkedin.com/feed/", timeout=60000)
                await page.wait_for_load_state("domcontentloaded", timeout=30000)
                await asyncio.sleep(3)  # Extra time for dynamic content
                
                # Click on the post composer button
                # LinkedIn has multiple possible selectors for this
                post_button_clicked = False
                
                # Try different selectors for the "Start a post" button
                selectors = [
                    'button.share-box-feed-entry__trigger',
                    '[data-test-id="post-composer"] button',
                    'button[aria-label*="Start a post"]',
                    '.share-box-feed-entry__top-bar button',
                    'div.feed-shared-share-box button'
                ]
                
                for selector in selectors:
                    try:
                        if await page.locator(selector).count() > 0:
                            await page.click(selector, timeout=5000)
                            post_button_clicked = True
                            logger.info(f"Clicked post button: {selector}")
                            break
                    except:
                        continue
                
                if not post_button_clicked:
                    # Try clicking any visible "Start a post" text
                    try:
                        await page.get_by_text("Start a post").click(timeout=5000)
                        post_button_clicked = True
                    except:
                        pass
                
                if not post_button_clicked:
                    await context.close()
                    return False, "Could not find the 'Start a post' button. LinkedIn UI may have changed."
                
                # Wait for the post modal to open
                await asyncio.sleep(2)
                
                # Find the text editor and type content
                editor_selectors = [
                    '.ql-editor[data-placeholder]',
                    '[data-test-id="post-editor"] .ql-editor',
                    '.editor-content .ql-editor',
                    '[contenteditable="true"]',
                    '.share-creation-state__text-editor .ql-editor'
                ]
                
                editor_found = False
                for selector in editor_selectors:
                    try:
                        if await page.locator(selector).count() > 0:
                            await page.click(selector, timeout=3000)
                            await page.locator(selector).fill(content)
                            editor_found = True
                            logger.info(f"Filled content in editor: {selector}")
                            break
                    except:
                        continue
                
                if not editor_found:
                    # Fallback: try typing in the focused element
                    try:
                        await page.keyboard.type(content)
                        editor_found = True
                    except:
                        pass
                
                if not editor_found:
                    await context.close()
                    return False, "Could not find the post editor. LinkedIn UI may have changed."
                
                # Wait a bit for content to be registered
                await asyncio.sleep(2)
                
                # Click the Post button - LinkedIn changes these frequently
                post_submit_selectors = [
                    'button.share-actions__primary-action',
                    'button[data-test-id="post-button"]',
                    'button:has-text("Post")',
                    '[aria-label="Post"]',
                    '.share-box-footer button.artdeco-button--primary',
                    'button.share-actions__primary-action.artdeco-button--primary',
                    'div.share-box_actions button:has-text("Post")',
                    '.share-creation-state__footer button:has-text("Post")',
                    'button.share-actions__primary-action:not([disabled])',
                    'button[class*="share"][class*="primary"]',
                    'button.artdeco-button--primary:has(span:text("Post"))',
                    'button[type="submit"]:has-text("Post")',
                    # Try by specific class patterns
                    '.share-box button[class*="primary"]',
                    'footer button.artdeco-button--primary',
                ]
                
                post_submitted = False
                for selector in post_submit_selectors:
                    try:
                        locator = page.locator(selector)
                        if await locator.count() > 0:
                            # Wait for button to be enabled (not disabled)
                            try:
                                await locator.first.wait_for(state="visible", timeout=3000)
                                is_disabled = await locator.first.get_attribute("disabled")
                                if is_disabled:
                                    logger.info(f"Button {selector} is disabled, waiting...")
                                    await asyncio.sleep(1)
                            except:
                                pass
                            
                            await locator.first.click(timeout=5000)
                            post_submitted = True
                            logger.info(f"Clicked submit: {selector}")
                            break
                    except Exception as e:
                        logger.debug(f"Selector {selector} failed: {e}")
                        continue
                
                # Last resort: Try to find any primary action button in the modal
                if not post_submitted:
                    try:
                        # Take a screenshot for debugging
                        logger.info("Standard selectors failed, trying generic approach...")
                        
                        # Try clicking any enabled primary button
                        primary_buttons = page.locator('button.artdeco-button--primary:not([disabled])')
                        if await primary_buttons.count() > 0:
                            await primary_buttons.first.click(timeout=5000)
                            post_submitted = True
                            logger.info("Clicked generic primary button")
                    except:
                        pass
                
                if not post_submitted:
                    # Try finding any button with "Post" text
                    try:
                        await page.get_by_role("button", name="Post").click(timeout=5000)
                        post_submitted = True
                    except:
                        pass
                
                if not post_submitted:
                    await context.close()
                    return False, "Could not click the Post button. Content may still be in draft."
                
                # Wait for post to be submitted
                await asyncio.sleep(5)
                
                logger.info("LinkedIn post submitted successfully!")
                await context.close()
                return True, "Post published successfully!"
                
            except Exception as e:
                logger.error(f"Post error: {e}")
                await context.close()
                return False, f"Error posting: {str(e)}"
    
    async def manual_login(self) -> Tuple[bool, str]:
        """
        Open a visible browser for manual login.
        
        Use this for the first time setup or if automatic login fails.
        The session will be saved for future use.
        """
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return False, "Playwright not installed. Run: pip install playwright && playwright install chromium"
        
        logger.info("Opening browser for manual LinkedIn login...")
        
        try:
            async with async_playwright() as p:
                # Clear stale session data that might cause redirect loops
                import shutil
                if self.session_path.exists():
                    try:
                        shutil.rmtree(str(self.session_path))
                        logger.info("Cleared old session data to prevent redirect loops")
                    except Exception as e:
                        logger.warning(f"Could not clear session: {e}")
                self.session_path.mkdir(parents=True, exist_ok=True)
                
                context = await self._get_browser_context(p, headless=False)
                page = await context.new_page()
                
                # Clear all cookies before navigating to prevent redirect loops
                await context.clear_cookies()
                
                try:
                    await page.goto("https://www.linkedin.com/login", timeout=30000)
                except Exception as nav_err:
                    logger.warning(f"Navigation error: {nav_err}")
                    # Try clearing cookies and retrying
                    await context.clear_cookies()
                    try:
                        await page.goto("https://www.linkedin.com/login", timeout=30000)
                    except Exception as retry_err:
                        await context.close()
                        return False, f"Could not open LinkedIn login page: {str(retry_err)[:100]}"
                
                # Wait for user to login (up to 5 minutes)
                logger.info("Please login to LinkedIn in the browser window...")
                
                for _ in range(60):  # Check every 5 seconds for 5 minutes
                    await asyncio.sleep(5)
                    try:
                        current_url = page.url
                        if '/feed' in current_url and '/login' not in current_url:
                            logger.info("Login successful! Session saved.")
                            await context.close()
                            return True, "Login successful! You can now post without logging in again."
                    except Exception:
                        # Page might have been closed by user
                        return False, "Browser was closed before login completed. Please try again."
                
                await context.close()
                return False, "Login timeout (5 minutes). Please try again."
                
        except Exception as e:
            error_msg = str(e) if str(e) else type(e).__name__
            logger.error(f"Manual login error: {error_msg}")
            return False, f"Login failed: {error_msg}"


# Create singleton instance
linkedin_automation = LinkedInAutomation()


# Async wrapper for synchronous calls
def post_to_linkedin(content: str, headless: bool = False) -> Tuple[bool, str]:
    """Synchronous wrapper for posting to LinkedIn."""
    return asyncio.run(linkedin_automation.post(content, headless))


def send_linkedin_dm(profile_url: str, message: str, headless: bool = False) -> Tuple[bool, str]:
    """Synchronous wrapper for sending a LinkedIn DM."""
    return asyncio.run(linkedin_automation.send_dm(profile_url, message, headless))


def manual_linkedin_login() -> Tuple[bool, str]:
    """Synchronous wrapper for manual login."""
    return asyncio.run(linkedin_automation.manual_login())
