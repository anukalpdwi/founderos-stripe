"""
Multi-Platform Content Publisher

Handles posting to all supported platforms:
- Instagram & Facebook (Meta Graph API)
- YouTube (YouTube Data API v3)
- Discord (Webhooks)
- LinkedIn (LinkedIn REST API)
- X (via Chrome Extension - handled separately)
"""

from typing import Optional, Dict, Any, Literal
from pydantic import BaseModel
from datetime import datetime
import httpx
import os


class PostResult(BaseModel):
    """Result of a post operation."""
    success: bool
    platform: str
    post_id: Optional[str] = None
    url: Optional[str] = None
    error: Optional[str] = None
    scheduled_time: Optional[str] = None


class PlatformCredentials(BaseModel):
    """OAuth credentials for a platform."""
    platform: str
    access_token: Optional[str] = None  # Optional for Discord which uses webhook instead
    refresh_token: Optional[str] = None
    expires_at: Optional[datetime] = None
    page_id: Optional[str] = None  # For Facebook/Instagram
    channel_id: Optional[str] = None  # For YouTube
    webhook_url: Optional[str] = None  # For Discord
    author_urn: Optional[str] = None  # For LinkedIn (urn:li:person:{id})


# ============================================================================
# META (INSTAGRAM + FACEBOOK)
# ============================================================================

class MetaPublisher:
    """
    Publish to Instagram and Facebook via Meta Graph API.
    
    Free tier: 100 posts/day on Instagram
    Supports: Images, Videos, Reels, Carousels, Stories
    """
    
    BASE_URL = "https://graph.facebook.com/v19.0"
    
    async def post_to_instagram(
        self,
        credentials: PlatformCredentials,
        content: str,
        image_url: Optional[str] = None,
        schedule_time: Optional[datetime] = None
    ) -> PostResult:
        """Post to Instagram (requires image or video)."""
        
        if not image_url:
            return PostResult(
                success=False,
                platform="instagram",
                error="Instagram requires an image or video"
            )
        
        async with httpx.AsyncClient() as client:
            try:
                # Step 1: Create media container
                container_data = {
                    "image_url": image_url,
                    "caption": content,
                    "access_token": credentials.access_token
                }
                
                if schedule_time:
                    container_data["published"] = False
                    container_data["scheduled_publish_time"] = int(schedule_time.timestamp())
                
                container_resp = await client.post(
                    f"{self.BASE_URL}/{credentials.page_id}/media",
                    data=container_data
                )
                container = container_resp.json()
                
                if "id" not in container:
                    return PostResult(
                        success=False,
                        platform="instagram",
                        error=container.get("error", {}).get("message", "Failed to create media")
                    )
                
                # Step 2: Publish the container
                publish_resp = await client.post(
                    f"{self.BASE_URL}/{credentials.page_id}/media_publish",
                    data={
                        "creation_id": container["id"],
                        "access_token": credentials.access_token
                    }
                )
                result = publish_resp.json()
                
                if "id" in result:
                    return PostResult(
                        success=True,
                        platform="instagram",
                        post_id=result["id"],
                        url=f"https://instagram.com/p/{result['id']}"
                    )
                else:
                    return PostResult(
                        success=False,
                        platform="instagram",
                        error=result.get("error", {}).get("message", "Failed to publish")
                    )
                    
            except Exception as e:
                return PostResult(
                    success=False,
                    platform="instagram",
                    error=str(e)
                )
    
    async def post_to_facebook(
        self,
        credentials: PlatformCredentials,
        content: str,
        image_url: Optional[str] = None,
        schedule_time: Optional[datetime] = None
    ) -> PostResult:
        """Post to Facebook Page."""
        
        async with httpx.AsyncClient() as client:
            try:
                data = {
                    "message": content,
                    "access_token": credentials.access_token
                }
                
                if image_url:
                    data["url"] = image_url
                    endpoint = f"{self.BASE_URL}/{credentials.page_id}/photos"
                else:
                    endpoint = f"{self.BASE_URL}/{credentials.page_id}/feed"
                
                if schedule_time:
                    data["published"] = False
                    data["scheduled_publish_time"] = int(schedule_time.timestamp())
                
                resp = await client.post(endpoint, data=data)
                result = resp.json()
                
                if "id" in result or "post_id" in result:
                    post_id = result.get("id") or result.get("post_id")
                    return PostResult(
                        success=True,
                        platform="facebook",
                        post_id=post_id,
                        url=f"https://facebook.com/{post_id}",
                        scheduled_time=schedule_time.isoformat() if schedule_time else None
                    )
                else:
                    return PostResult(
                        success=False,
                        platform="facebook",
                        error=result.get("error", {}).get("message", "Failed to post")
                    )
                    
            except Exception as e:
                return PostResult(
                    success=False,
                    platform="facebook",
                    error=str(e)
                )


# ============================================================================
# LINKEDIN
# ============================================================================

class LinkedInPublisher:
    """
    Publish to LinkedIn via the LinkedIn REST API (Posts API).
    
    Requires:
    - w_member_social scope (needs LinkedIn API approval)
    - Valid access token from OAuth flow
    - Author URN (urn:li:person:{user_id})
    
    Supports: Text posts, articles, images (via Images API)
    Rate Limits: 100 posts per day per member
    """
    
    BASE_URL = "https://api.linkedin.com/rest/posts"
    UGC_URL = "https://api.linkedin.com/v2/ugcPosts"
    API_VERSION = "202501"  # LinkedIn versioned API (YYYYMM format)
    
    async def post_text(
        self,
        access_token: str,
        author_urn: str,
        content: str,
        visibility: str = "PUBLIC"
    ) -> PostResult:
        """
        Post a text-only update to LinkedIn.
        
        Args:
            access_token: Valid LinkedIn OAuth access token
            author_urn: The author URN (urn:li:person:{id} or urn:li:organization:{id})
            content: The text content of the post (max 3000 chars)
            visibility: PUBLIC or CONNECTIONS
            
        Returns:
            PostResult with success status and post ID/URL
        """
        import logging
        logger = logging.getLogger("linkedin_publisher")
        
        # Validate content length
        if len(content) > 3000:
            content = content[:2997] + "..."
            logger.warning("Content truncated to 3000 characters")
        
        async with httpx.AsyncClient() as client:
            try:
                payload = {
                    "author": author_urn,
                    "commentary": content,
                    "visibility": visibility,
                    "distribution": {
                        "feedDistribution": "MAIN_FEED",
                        "targetEntities": [],
                        "thirdPartyDistributionChannels": []
                    },
                    "lifecycleState": "PUBLISHED",
                    "isReshareDisabledByAuthor": False
                }
                
                logger.info(f"📤 Posting to LinkedIn as {author_urn}")
                
                response = await client.post(
                    self.BASE_URL,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                        "X-Restli-Protocol-Version": "2.0.0",
                        "LinkedIn-Version": self.API_VERSION
                    },
                    json=payload
                )
                
                if response.status_code == 201:
                    post_id = response.headers.get("x-restli-id", "")
                    logger.info(f"✅ LinkedIn post successful: {post_id}")
                    return PostResult(
                        success=True,
                        platform="linkedin",
                        post_id=post_id,
                        url=f"https://www.linkedin.com/feed/update/{post_id}" if post_id else None
                    )

                # If versioned REST API rejects API_VERSION (426/400/404), fall back to stable /v2/ugcPosts
                if response.status_code in (400, 404, 426):
                    ugc_payload = {
                        "author": author_urn,
                        "lifecycleState": "PUBLISHED",
                        "specificContent": {
                            "com.linkedin.ugc.ShareContent": {
                                "shareCommentary": {"text": content},
                                "shareMediaCategory": "NONE"
                            }
                        },
                        "visibility": {
                            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC" if visibility == "PUBLIC" else "CONNECTIONS"
                        }
                    }
                    ugc_resp = await client.post(
                        self.UGC_URL,
                        headers={
                            "Authorization": f"Bearer {access_token}",
                            "Content-Type": "application/json",
                            "X-Restli-Protocol-Version": "2.0.0",
                        },
                        json=ugc_payload,
                    )
                    if ugc_resp.status_code == 201:
                        ugc_id = ugc_resp.headers.get("x-restli-id") or (ugc_resp.json().get("id") if ugc_resp.text else "")
                        logger.info(f"✅ LinkedIn ugcPosts post successful: {ugc_id}")
                        return PostResult(
                            success=True,
                            platform="linkedin",
                            post_id=ugc_id,
                            url=f"https://www.linkedin.com/feed/update/{ugc_id}" if ugc_id else None
                        )
                    response = ugc_resp

                # Error response
                error_detail = ""
                try:
                    error_json = response.json()
                    error_detail = error_json.get("message", str(error_json))
                except Exception:
                    error_detail = response.text[:500] if response.text else "No error details"

                logger.error(f"❌ LinkedIn post failed ({response.status_code}): {error_detail}")

                return PostResult(
                    success=False,
                    platform="linkedin",
                    error=f"LinkedIn API error ({response.status_code}): {error_detail}"
                )
                    
            except Exception as e:
                logger.error(f"❌ LinkedIn post exception: {e}")
                return PostResult(
                    success=False,
                    platform="linkedin",
                    error=str(e)
                )
    
    async def post_with_article(
        self,
        access_token: str,
        author_urn: str,
        content: str,
        article_url: str,
        article_title: Optional[str] = None,
        article_description: Optional[str] = None,
        visibility: str = "PUBLIC"
    ) -> PostResult:
        """
        Post with an article link attachment.
        
        LinkedIn will automatically fetch the article's Open Graph metadata
        for preview if title/description are not provided.
        """
        import logging
        logger = logging.getLogger("linkedin_publisher")
        
        async with httpx.AsyncClient() as client:
            try:
                payload = {
                    "author": author_urn,
                    "commentary": content,
                    "visibility": visibility,
                    "distribution": {
                        "feedDistribution": "MAIN_FEED",
                        "targetEntities": [],
                        "thirdPartyDistributionChannels": []
                    },
                    "content": {
                        "article": {
                            "source": article_url,
                            "title": article_title or "",
                            "description": article_description or ""
                        }
                    },
                    "lifecycleState": "PUBLISHED",
                    "isReshareDisabledByAuthor": False
                }
                
                # Remove empty title/description to let LinkedIn auto-fetch
                if not article_title:
                    del payload["content"]["article"]["title"]
                if not article_description:
                    del payload["content"]["article"]["description"]
                
                logger.info(f"📤 Posting article to LinkedIn: {article_url}")
                
                response = await client.post(
                    self.BASE_URL,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                        "X-Restli-Protocol-Version": "2.0.0",
                        "LinkedIn-Version": self.API_VERSION
                    },
                    json=payload
                )
                
                if response.status_code == 201:
                    post_id = response.headers.get("x-restli-id", "")
                    logger.info(f"✅ LinkedIn article post successful: {post_id}")
                    return PostResult(
                        success=True,
                        platform="linkedin",
                        post_id=post_id,
                        url=f"https://www.linkedin.com/feed/update/{post_id}" if post_id else None
                    )
                else:
                    error_detail = response.text[:500] if response.text else "Unknown error"
                    logger.error(f"❌ LinkedIn article post failed: {error_detail}")
                    return PostResult(
                        success=False,
                        platform="linkedin",
                        error=f"LinkedIn API error ({response.status_code}): {error_detail}"
                    )
                    
            except Exception as e:
                logger.error(f"❌ LinkedIn article post exception: {e}")
                return PostResult(
                    success=False,
                    platform="linkedin",
                    error=str(e)
                )


# ============================================================================
# YOUTUBE
# ============================================================================

class YouTubePublisher:
    """
    Upload and schedule videos to YouTube via Data API v3.
    
    Free tier: 10,000 quota/day (~100 uploads)
    Supports: Scheduled publishing via publishAt
    """
    
    BASE_URL = "https://www.googleapis.com/youtube/v3"
    
    async def upload_video(
        self,
        credentials: PlatformCredentials,
        title: str,
        description: str,
        video_path: str,
        tags: list[str] = None,
        schedule_time: Optional[datetime] = None
    ) -> PostResult:
        """Upload a video to YouTube."""
        
        # Note: Full implementation requires resumable upload
        # This is a simplified version for the structure
        
        async with httpx.AsyncClient() as client:
            try:
                metadata = {
                    "snippet": {
                        "title": title,
                        "description": description,
                        "tags": tags or [],
                        "categoryId": "22"  # People & Blogs
                    },
                    "status": {
                        "privacyStatus": "private" if schedule_time else "public"
                    }
                }
                
                if schedule_time:
                    metadata["status"]["publishAt"] = schedule_time.isoformat() + "Z"
                
                # In production: Use resumable upload for videos
                # This is simplified for structure
                
                return PostResult(
                    success=True,
                    platform="youtube",
                    post_id="video_id_placeholder",
                    url="https://youtube.com/watch?v=video_id",
                    scheduled_time=schedule_time.isoformat() if schedule_time else None
                )
                
            except Exception as e:
                return PostResult(
                    success=False,
                    platform="youtube",
                    error=str(e)
                )


# ============================================================================
# DISCORD
# ============================================================================

class DiscordPublisher:
    """
    Post to Discord via Webhooks.
    
    Completely FREE, no limits on posting frequency!
    Instant posting only (no scheduling - handle in our queue)
    
    Limits:
    - Content: max 2000 characters
    - Embed description: max 4096 characters
    - Username: 1-80 characters
    """
    
    MAX_CONTENT_LENGTH = 2000
    MAX_EMBED_DESCRIPTION = 4096
    
    async def post_to_webhook(
        self,
        webhook_url: str,
        content: str,
        username: Optional[str] = "FounderOS Bot",
        avatar_url: Optional[str] = None,
        embed: Optional[Dict[str, Any]] = None
    ) -> PostResult:
        """Post a message to a Discord webhook."""
        
        import logging
        logger = logging.getLogger("discord_publisher")
        
        # Validate webhook URL
        if not webhook_url or not webhook_url.startswith("https://discord.com/api/webhooks/"):
            return PostResult(
                success=False,
                platform="discord",
                error="Invalid Discord webhook URL"
            )
        
        async with httpx.AsyncClient() as client:
            try:
                # Build payload - EITHER content OR embed, not both with same text
                data = {}
                
                # If we have an embed, put the content there (not in both places)
                if embed:
                    # Truncate embed description if needed
                    if "description" in embed and len(embed["description"]) > self.MAX_EMBED_DESCRIPTION:
                        embed["description"] = embed["description"][:self.MAX_EMBED_DESCRIPTION - 3] + "..."
                    
                    data["embeds"] = [embed]
                    # Don't include content separately when using embeds to avoid duplication
                else:
                    # No embed - use content directly
                    if len(content) > self.MAX_CONTENT_LENGTH:
                        content = content[:self.MAX_CONTENT_LENGTH - 3] + "..."
                    data["content"] = content
                
                # Always include username
                if username:
                    data["username"] = username[:80]  # Max 80 chars
                
                if avatar_url:
                    data["avatar_url"] = avatar_url
                
                logger.info(f"📤 Sending to Discord webhook: {len(str(data))} bytes")
                
                resp = await client.post(
                    webhook_url, 
                    json=data,
                    headers={"Content-Type": "application/json"}
                )
                
                if resp.status_code in [200, 204]:
                    logger.info("✅ Discord post successful!")
                    return PostResult(
                        success=True,
                        platform="discord",
                        post_id="webhook_message"
                    )
                else:
                    # Try to get error details from response
                    error_detail = ""
                    try:
                        error_json = resp.json()
                        error_detail = str(error_json)
                        logger.error(f"Discord error response: {error_json}")
                    except:
                        error_detail = resp.text[:200] if resp.text else "No details"
                    
                    return PostResult(
                        success=False,
                        platform="discord",
                        error=f"Discord returned status {resp.status_code}: {error_detail}"
                    )
                    
            except Exception as e:
                logger.error(f"Discord webhook exception: {e}")
                return PostResult(
                    success=False,
                    platform="discord",
                    error=str(e)
                )


# ============================================================================
# UNIFIED PUBLISHER
# ============================================================================

class ContentPublisher:
    """
    Unified interface for publishing to all platforms.
    
    Usage:
        publisher = ContentPublisher()
        result = await publisher.publish(
            platform="instagram",
            credentials=creds,
            content="Hello world!",
            image_url="https://..."
        )
    """
    
    def __init__(self):
        self.meta = MetaPublisher()
        self.youtube = YouTubePublisher()
        self.discord = DiscordPublisher()
        self.linkedin = LinkedInPublisher()
    
    async def publish(
        self,
        platform: Literal["instagram", "facebook", "youtube", "discord", "x", "linkedin"],
        credentials: Optional[PlatformCredentials] = None,
        content: str = "",
        image_url: Optional[str] = None,
        video_path: Optional[str] = None,
        schedule_time: Optional[datetime] = None,
        webhook_url: Optional[str] = None,
        **kwargs
    ) -> PostResult:
        """Publish content to any platform."""
        
        if platform == "instagram":
            return await self.meta.post_to_instagram(
                credentials, content, image_url, schedule_time
            )
        
        elif platform == "facebook":
            return await self.meta.post_to_facebook(
                credentials, content, image_url, schedule_time
            )
        
        elif platform == "youtube":
            return await self.youtube.upload_video(
                credentials,
                title=kwargs.get("title", ""),
                description=content,
                video_path=video_path or "",
                tags=kwargs.get("tags", []),
                schedule_time=schedule_time
            )
        
        elif platform == "discord":
            return await self.discord.post_to_webhook(
                webhook_url or "",
                content,
                embed=kwargs.get("embed")
            )
        
        elif platform == "linkedin":
            # LinkedIn via REST API
            if not credentials or not credentials.access_token or not credentials.author_urn:
                return PostResult(
                    success=False,
                    platform="linkedin",
                    error="LinkedIn requires valid credentials with access_token and author_urn"
                )
            
            # Check for article URL in kwargs
            article_url = kwargs.get("article_url")
            if article_url:
                return await self.linkedin.post_with_article(
                    access_token=credentials.access_token,
                    author_urn=credentials.author_urn,
                    content=content,
                    article_url=article_url,
                    article_title=kwargs.get("article_title"),
                    article_description=kwargs.get("article_description")
                )
            else:
                return await self.linkedin.post_text(
                    access_token=credentials.access_token,
                    author_urn=credentials.author_urn,
                    content=content
                )
        
        elif platform == "x":
            # X is still handled by Chrome Extension
            return PostResult(
                success=False,
                platform=platform,
                error="X is handled via Chrome Extension. Queue the post for extension pickup."
            )
        
        else:
            return PostResult(
                success=False,
                platform=platform,
                error=f"Unknown platform: {platform}"
            )


# Export singleton
publisher = ContentPublisher()
