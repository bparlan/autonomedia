"""Bluesky's official API (AT Protocol) with an app password.

Create an app password under Settings > Privacy and security > App passwords
(never use the account password) and put ``BLUESKY_HANDLE`` and
``BLUESKY_APP_PASSWORD`` in ``.env``. A session is created once and reused for
``SESSION_REUSE`` (session creation is rate-limited by the server).

Bluesky stores a post as plain text plus *facets*: byte ranges that make a
link, a mention or a hashtag clickable. :func:`facets` builds them; a mention
whose handle does not resolve stays plain text.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from autonomedia.apis import ApiError, AuthError, Posted, check
from autonomedia.core.config import settings

SESSION_REUSE = 60 * 60  # seconds; access tokens last about two hours
POST = "app.bsky.feed.post"
PUBLIC_API = "https://public.api.bsky.app"  # handle lookups, no sign-in

_URL = re.compile(r"https?://[^\s<>\"]+")
_MENTION = re.compile(
    r"(?<![\w@])@((?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+"
    r"[a-zA-Z](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)"
)
_TAG = re.compile(r"(?<![\w&#])#(\w*[^\W\d]\w*)")
_TRAILING = ".,;:!?)]}'\""


@dataclass
class _Session:
    did: str
    handle: str
    token: str
    at: float


_session: dict[str, _Session] = {}


def _span(text: str, start: int, end: int) -> dict[str, int]:
    return {
        "byteStart": len(text[:start].encode("utf-8")),
        "byteEnd": len(text[:end].encode("utf-8")),
    }


def link_and_tag_facets(text: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for match in _URL.finditer(text):
        url = match.group(0).rstrip(_TRAILING)
        end = match.start() + len(url)
        found.append(
            {
                "index": _span(text, match.start(), end),
                "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}],
            }
        )
    links = [(f["index"]["byteStart"], f["index"]["byteEnd"]) for f in found]
    for match in _TAG.finditer(text):
        index = _span(text, match.start(), match.end())
        if any(a <= index["byteStart"] < b for a, b in links):
            continue  # a #fragment inside a link
        found.append(
            {
                "index": index,
                "features": [
                    {"$type": "app.bsky.richtext.facet#tag", "tag": match.group(1)}
                ],
            }
        )
    return found


async def facets(client: httpx.AsyncClient, text: str) -> list[dict[str, Any]]:
    """Links, hashtags and resolvable mentions as facets, in text order."""
    found = link_and_tag_facets(text)
    for match in _MENTION.finditer(text):
        handle = match.group(1).rstrip(_TRAILING)
        response = await client.get(
            f"{PUBLIC_API}/xrpc/com.atproto.identity.resolveHandle",
            params={"handle": handle},
        )
        if response.status_code != 200:
            continue
        did = response.json().get("did")
        if not did:
            continue
        found.append(
            {
                "index": _span(text, match.start(), match.start() + 1 + len(handle)),
                "features": [{"$type": "app.bsky.richtext.facet#mention", "did": did}],
            }
        )
    return sorted(found, key=lambda facet: facet["index"]["byteStart"])


class BlueskyClient:
    def missing(self) -> str | None:
        if not settings.bluesky_handle or not settings.bluesky_app_password:
            return "BLUESKY_HANDLE and BLUESKY_APP_PASSWORD are not set in .env"
        return None

    async def _login(
        self, client: httpx.AsyncClient, *, fresh: bool = False
    ) -> _Session:
        key = f"{settings.bluesky_pds_url}|{settings.bluesky_handle}"
        cached = _session.get(key)
        if cached and not fresh and time.monotonic() - cached.at < SESSION_REUSE:
            return cached
        response = await client.post(
            f"{settings.bluesky_pds_url}/xrpc/com.atproto.server.createSession",
            json={
                "identifier": settings.bluesky_handle,
                "password": settings.bluesky_app_password,
            },
        )
        if response.status_code == 400:  # wrong identifier or password
            raise AuthError("Bluesky sign-in: the app password was refused", 400)
        body = check(response, "Bluesky sign-in")
        session = _Session(
            did=str(body.get("did") or ""),
            handle=str(body.get("handle") or settings.bluesky_handle),
            token=str(body.get("accessJwt") or ""),
            at=time.monotonic(),
        )
        if not session.did or not session.token:
            raise AuthError("Bluesky sign-in: no session in the answer")
        _session[key] = session
        return session

    async def verify(self, client: httpx.AsyncClient) -> str:
        session = await self._login(client, fresh=True)
        return f"@{session.handle}"

    async def publish(self, client: httpx.AsyncClient, text: str, key: str) -> Posted:
        session = await self._login(client)
        record: dict[str, Any] = {
            "$type": POST,
            "text": text,
            "createdAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        }
        rich = await facets(client, text)
        if rich:
            record["facets"] = rich
        response = await client.post(
            f"{settings.bluesky_pds_url}/xrpc/com.atproto.repo.createRecord",
            headers={"Authorization": f"Bearer {session.token}"},
            json={"repo": session.did, "collection": POST, "record": record},
        )
        body = check(response, "Bluesky post")
        uri = str(body.get("uri") or "")
        if not uri.startswith("at://"):
            raise ApiError("Bluesky post: the answer has no record uri", None)
        rkey = uri.rsplit("/", 1)[-1]
        return Posted(
            post_id=rkey,
            url=f"https://bsky.app/profile/{session.handle}/post/{rkey}",
            text=text,
            raw={"uri": uri, "cid": body.get("cid"), "facets": len(rich)},
        )

    async def fetch(self, client: httpx.AsyncClient, post_id: str) -> str:
        session = await self._login(client)
        response = await client.get(
            f"{settings.bluesky_pds_url}/xrpc/com.atproto.repo.getRecord",
            params={"repo": session.did, "collection": POST, "rkey": post_id},
        )
        value = check(response, "Bluesky read-back").get("value") or {}
        return str(value.get("text") or "") if isinstance(value, dict) else ""


CLIENT = BlueskyClient()
