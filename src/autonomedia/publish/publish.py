"""Publish one approved, previewed draft onto one platform.

The transaction is deliberately boring:

1. ``check_publish_ready`` validates every gate with no side effects.
2. ``claim_idea_for_publish`` atomically moves the idea to ``publishing``, so a
   second caller cannot launch a browser.
3. an ``attempting`` row is appended *before* the browser launches (an
   interrupted run is therefore visible instead of silent).
4. Playwright types the stored draft, clicks Publish exactly once, and looks
   for a permalink; a missing permalink triggers the timeline fallback.
5. ``finish_publish_attempt`` records the evidence and parks the idea in
   ``published``, ``needs_review`` or ``needs_auth``.

Only Mastodon implements ``find_composer`` today; the other editors are compose
only, and the guard test keeps this module to a single click call site.
"""

import asyncio
import logging
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from playwright.async_api import Page

from autonomedia.browser.provider import BrowserProvider
from autonomedia.browser.session import connection_status, read_session
from autonomedia.core.config import settings
from autonomedia.core.database import (
    claim_idea_for_publish,
    finish_publish_attempt,
    get_idea,
    get_post_history,
    latest_content,
    release_claim,
    start_publish_attempt,
)
from autonomedia.core.platform import get_handler
from autonomedia.core.status import (
    GREEN,
    NEEDS_AUTH,
    NEEDS_REVIEW,
    PUBLISHED,
    READY_TO_POST,
)

logger = logging.getLogger("publish")

PUBLISHABLE_PLATFORMS = frozenset({"mastodon"})
PUBLISH_BUTTON = re.compile(r"^(Publish|Post|Toot)$", re.IGNORECASE)
# Matches /@user/123, /@user@host/123 (Mastodon 4.6 UI) and /web/@user/123.
PERMALINK = re.compile(r"/(?:web/)?@[^/]+/(\d+)(?:$|[?#])")
CONFIRM_TIMEOUT_SECONDS = 20.0
SCREENSHOT_DIR = Path("storage/screenshots")


class PublishError(RuntimeError):
    """A publish request the API should refuse with a 4xx."""

    status_code = 409


class PublishDisabled(PublishError):
    status_code = 409


class PublishNotFound(PublishError):
    status_code = 404


class PublishConflict(PublishError):
    status_code = 409


class PublishRateLimited(PublishError):
    status_code = 429


def _age_seconds(stamp: Any) -> float | None:
    """Seconds since a SQLite/ISO timestamp; ``None`` when unparseable."""
    if not stamp:
        return None
    text = str(stamp).replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return (datetime.now(UTC) - moment).total_seconds()


def check_publish_ready(
    idea_id: str, platform: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate every gate with no side effects; return the idea and draft."""
    if not settings.publish_enabled:
        raise PublishDisabled("publishing is disabled (PUBLISH_ENABLED=false)")
    idea = get_idea(idea_id)
    if idea is None:
        raise PublishNotFound(f"idea {idea_id} not found")
    if platform not in PUBLISHABLE_PLATFORMS:
        raise PublishConflict(f"publishing is not implemented for {platform}")
    if platform not in (idea.get("platforms") or []):
        raise PublishConflict(f"{platform} is not targeted by this idea")
    if not idea.get("approved_at"):
        raise PublishConflict("idea is not approved; approve it on the rail first")
    if idea.get("status") != READY_TO_POST:
        raise PublishConflict(
            f"idea status is {idea.get('status')!r}; only {READY_TO_POST} can publish"
        )

    draft = latest_content(idea_id, platform)
    if draft is None or not (draft.get("body") or "").strip():
        raise PublishConflict("no stored draft; preview this platform first")

    history = [
        row for row in get_post_history(idea_id) if row["platform"] == platform
    ]
    if any(row["status"] == PUBLISHED for row in history):
        raise PublishConflict("this draft is already published on this platform")
    if history:
        elapsed = _age_seconds(history[0]["created_at"])
        interval = settings.publish_min_interval_seconds
        if elapsed is not None and elapsed < interval:
            remaining = int(interval - elapsed) + 1
            raise PublishRateLimited(
                f"rate limited; retry in {remaining}s "
                f"(PUBLISH_MIN_INTERVAL_SECONDS={interval:g})"
            )
    return idea, draft


def _screenshot_path(platform: str, kind: str) -> Path:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    return SCREENSHOT_DIR / f"{uuid.uuid4().hex}_{platform}_publish_{kind}.png"


async def _screenshot(page: Page, platform: str, kind: str = "evidence") -> str:
    path = _screenshot_path(platform, kind)
    await page.screenshot(path=str(path))
    return str(path)


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


async def _composer_present(page: Page, handler: Any) -> bool:
    """The composer is still on screen (and therefore the click did not land)."""
    for placeholder in handler.COMPOSER_PLACEHOLDERS:
        if await page.get_by_placeholder(placeholder).count():
            return True
    return await page.locator(handler.CLASSIC_COMPOSER_SELECTOR).count() > 0


async def _click_publish(page: Page, composer: Any) -> None:
    """Find the composer's own submit control and click it once."""
    button = (
        composer.locator("xpath=ancestor::form[1]")
        .get_by_role("button", name=PUBLISH_BUTTON)
        .first
    )
    if not await button.count():
        button = page.get_by_role("button", name=PUBLISH_BUTTON).first
    await button.wait_for(state="visible", timeout=10_000)
    await button.click()


async def _status_from_profile(
    page: Page, base_url: str, handle: str, body: str
) -> str | None:
    """Read the account timeline for a status whose text starts with the draft."""
    username = handle.split("@")[1] if handle.count("@") >= 2 else handle.lstrip("@")
    account_url = f"{base_url.rstrip('/')}/@{username}"
    needle = _plain(body)[:80]
    for attempt in range(6):
        if attempt:
            await page.wait_for_timeout(2_500)
        try:
            await page.goto(account_url)
        except Exception:
            continue
        await page.wait_for_timeout(1_500)
        articles = page.locator("article")
        for index in range(min(await articles.count(), 10)):
            article = articles.nth(index)
            if needle not in _plain(await article.inner_text()):
                continue
            anchors = article.locator("a[href]")
            for anchor_index in range(await anchors.count()):
                href = await anchors.nth(anchor_index).get_attribute("href")
                if href and PERMALINK.search(href):
                    if href.startswith("http"):
                        return href
                    return f"{base_url.rstrip('/')}/{href.lstrip('/')}"
    return None


async def _confirm_publish(
    page: Page, handler: Any, body: str, profile_dir: str, platform: str
) -> dict[str, Any]:
    """Read the permalink (or the profile timeline) and capture evidence."""
    deadline = time.monotonic() + CONFIRM_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if PERMALINK.search(page.url):
            await page.wait_for_timeout(800)
            article = page.locator("article").first
            observed = (
                (await article.inner_text()).strip() if await article.count() else None
            )
            return {
                "status": PUBLISHED,
                "url": page.url,
                "observed_text": observed,
                "evidence_path": await _screenshot(page, platform),
            }
        try:
            present = await _composer_present(page, handler)
        except Exception:
            # A navigation is in flight; poll again once it settles.
            present = True
        if not present:
            break
        await asyncio.sleep(0.5)

    session = read_session(profile_dir) or {}
    handle = session.get("handle")
    if handle:
        url = await _status_from_profile(
            page, settings.platform_url(platform), handle, body
        )
        if url:
            observed = None
            article = page.locator("article").first
            if await article.count():
                observed = (await article.inner_text()).strip()
            return {
                "status": PUBLISHED,
                "url": url,
                "observed_text": observed,
                "evidence_path": await _screenshot(page, platform),
            }

    return {
        "status": NEEDS_REVIEW,
        "error": (
            "Publish was clicked but neither a status permalink nor a matching "
            "timeline entry was observed"
        ),
        "evidence_path": await _screenshot(page, platform, "ambiguous"),
    }


async def _publish_mastodon(
    handler: Any, profile_dir: str, idea_id: str, body: str
) -> dict[str, Any]:
    platform = "mastodon"
    if connection_status(profile_dir) != GREEN:
        return {
            "status": NEEDS_AUTH,
            "error": "profile session is not green; reconnect the platform",
        }
    async with BrowserProvider(
        profile_dir, task_id=f"publish-{idea_id[:8]}", headless=True
    ) as context:
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(settings.platform_url(platform))
        await page.wait_for_timeout(1_500)
        try:
            composer = await handler.find_composer(page)
        except ValueError:
            return {
                "status": NEEDS_AUTH,
                "error": "composer not found; the profile is probably signed out",
                "evidence_path": await _screenshot(page, platform, "no_composer"),
            }

        await handler.type_like_human(composer, body)
        typed = (await handler.read_composer_text(composer)).strip()
        if typed != body.strip():
            return {
                "status": NEEDS_REVIEW,
                "error": "composer read-back does not match the stored draft",
                "observed_text": typed,
                "evidence_path": await _screenshot(page, platform, "readback"),
            }

        await _click_publish(page, composer)
        return await _confirm_publish(page, handler, body, profile_dir, platform)


async def run_publish(
    idea_id: str, platform: str, trigger: str = "manual"
) -> dict[str, Any]:
    """Run one publish attempt and return its structured outcome."""
    try:
        _, draft = check_publish_ready(idea_id, platform)
    except PublishError as exc:
        logger.warning(f"Publish rejected for {idea_id}/{platform}: {exc}")
        return {
            "outcome": "rejected",
            "idea_id": idea_id,
            "platform": platform,
            "error": str(exc),
        }

    if not claim_idea_for_publish(idea_id):
        logger.warning(f"Publish skipped for {idea_id}: claim lost")
        return {
            "outcome": "skipped",
            "idea_id": idea_id,
            "platform": platform,
            "error": "idea is not ready_to_post or another publish is in flight",
        }

    profile_dir = str(settings.profile_dir(platform))
    try:
        attempt_id = start_publish_attempt(idea_id, platform, draft["id"])
    except Exception:
        release_claim(idea_id)
        raise

    logger.info(
        f"Publishing idea {idea_id} on {platform} (attempt {attempt_id}, "
        f"trigger={trigger}, content={draft['id']})"
    )
    started = time.monotonic()
    try:
        handler = get_handler(
            platform, profile_dir, task_id=f"publish-{idea_id[:8]}"
        )
        result = await _publish_mastodon(handler, profile_dir, idea_id, draft["body"])
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        logger.exception(f"Publish attempt {attempt_id} crashed")
        result = {
            "status": NEEDS_REVIEW,
            "error": f"{type(exc).__name__}: {exc}",
        }

    duration = time.monotonic() - started
    finish_publish_attempt(
        attempt_id,
        idea_id,
        result["status"],
        url=result.get("url"),
        observed_text=result.get("observed_text"),
        evidence_path=result.get("evidence_path"),
        error=result.get("error"),
    )
    logger.info(
        f"Idea {idea_id} on {platform}: {result['status']} "
        f"in {duration:.1f}s (evidence={result.get('evidence_path')})"
    )
    return {
        "outcome": result["status"],
        "idea_id": idea_id,
        "platform": platform,
        "attempt_id": attempt_id,
        "duration_seconds": round(duration, 1),
        "url": result.get("url"),
        "observed_text": result.get("observed_text"),
        "evidence_path": result.get("evidence_path"),
        "error": result.get("error"),
    }
