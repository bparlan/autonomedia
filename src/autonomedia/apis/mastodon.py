"""Mastodon's official API: one access token from the account's own settings.

Create it under Preferences > Development > New application with the scopes
``read:accounts read:statuses read:notifications write:statuses`` and put it
in ``.env`` as ``MASTODON_ACCESS_TOKEN``; the instance is ``MASTODON_URL``.
A post carries an ``Idempotency-Key``, so the same attempt cannot post twice.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from autonomedia.apis import ApiError, AuthError, Posted, check
from autonomedia.core.config import settings
from autonomedia.research.sources import clean


def _base() -> str:
    return settings.platform_url("mastodon").rstrip("/")


def _headers(key: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {settings.mastodon_access_token}"}
    if key:
        headers["Idempotency-Key"] = key
    return headers


def plain(html: str) -> str:
    """A status's HTML as plain text, paragraphs kept as blank lines."""
    text = html.replace("</p><p>", "\n\n").replace("<br>", "\n").replace("<br />", "\n")
    return "\n".join(clean(line, 100_000) for line in text.split("\n")).strip()


class MastodonClient:
    def missing(self) -> str | None:
        if not settings.mastodon_access_token:
            return "MASTODON_ACCESS_TOKEN is not set in .env"
        return None

    async def verify(self, client: httpx.AsyncClient) -> str:
        response = await client.get(
            f"{_base()}/api/v1/accounts/verify_credentials", headers=_headers()
        )
        account = check(response, "Mastodon sign-in check")
        acct = str(account.get("acct") or "")
        if not acct:
            raise AuthError("Mastodon sign-in check: no account in the answer")
        host = urlsplit(_base()).netloc
        return f"@{acct}" if "@" in acct else f"@{acct}@{host}"

    async def publish(self, client: httpx.AsyncClient, text: str, key: str) -> Posted:
        response = await client.post(
            f"{_base()}/api/v1/statuses",
            headers=_headers(key),
            json={"status": text, "visibility": "public"},
        )
        status: dict[str, Any] = check(response, "Mastodon post")
        post_id, url = str(status.get("id") or ""), str(status.get("url") or "")
        if not post_id or not url:
            raise ApiError("Mastodon post: the answer has no id or url", None)
        return Posted(
            post_id=post_id,
            url=url,
            text=plain(str(status.get("content") or "")),
            raw={k: status.get(k) for k in ("id", "url", "created_at", "visibility")},
        )

    async def fetch(self, client: httpx.AsyncClient, post_id: str) -> str:
        response = await client.get(
            f"{_base()}/api/v1/statuses/{post_id}", headers=_headers()
        )
        return plain(str(check(response, "Mastodon read-back").get("content") or ""))


CLIENT = MastodonClient()
