"""Buffer's API: post to X, LinkedIn or a Facebook Page through Buffer.

Buffer is an approved partner of those networks and posts through their
official APIs, so the account sees ordinary Buffer use, not automation. Buffer's
personal API key works on every plan, the free one included (3 channels):
create it under Settings > API (publish.buffer.com/settings/api) and put it in
``.env`` as ``BUFFER_API_KEY``. Each Darkwire platform maps to the Buffer
channel of its network; when the account has more than one such channel, name
the one to use in ``BUFFER_CHANNELS`` (``x=<channel id>,linkedin=<channel id>``).

A post is sent with ``mode: shareNow``, so Buffer's queue (10 scheduled posts
per channel on the free plan) never fills: Darkwire's scheduler keeps deciding
when. Buffer sends it in the background; :meth:`BufferClient.publish` waits for
the post to become ``sent`` and reads the network's own post link. A post still
``sending`` after the wait is unclear, never retried blindly.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from autonomedia.apis import ApiError, AuthError, Posted, check
from autonomedia.core.config import settings

ENDPOINT = "https://api.buffer.com"
# Darkwire platform -> Buffer ``Service`` enum value.
SERVICES = {
    "x": "twitter",
    "linkedin": "linkedin",
    "facebook_pages": "facebook",
}
LABELS = {
    "x": "X via Buffer",
    "linkedin": "LinkedIn via Buffer",
    "facebook_pages": "Facebook Page via Buffer",
}
# Buffer sends a shareNow post within seconds; wait up to ~45 s for ``sent``.
POLL_INTERVAL = 3.0
POLL_TRIES = 15
AUTH_CODES = {"UNAUTHORIZED", "FORBIDDEN"}

ORGANIZATIONS = "query { account { organizations { id } } }"
CHANNELS = """
query Channels($org: OrganizationId!) {
  channels(input: { organizationId: $org }) {
    id name displayName service isDisconnected isLocked externalLink
  }
}"""
CREATE_POST = """
mutation Post($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id status text externalLink } }
    ... on MutationError { message }
  }
}"""
READ_POST = """
query Post($id: PostId!) {
  post(input: { id: $id }) { id status text externalLink sentAt error { message } }
}"""


def channel_overrides() -> dict[str, str]:
    """``BUFFER_CHANNELS`` as ``{platform: channel id}``."""
    pairs = (
        item.split("=", 1)
        for item in settings.buffer_channels.split(",")
        if "=" in item
    )
    return {k.strip(): v.strip() for k, v in pairs if k.strip() and v.strip()}


async def call(
    client: httpx.AsyncClient, query: str, variables: dict[str, Any], what: str
) -> dict[str, Any]:
    """One GraphQL request; the ``data`` object, or the matching error."""
    response = await client.post(
        ENDPOINT,
        headers={"Authorization": f"Bearer {settings.buffer_api_key}"},
        json={"query": query, "variables": variables},
    )
    if response.status_code == 429:
        wait = response.headers.get("Retry-After", "?")
        raise ApiError(f"{what}: Buffer rate limit reached (retry after {wait} s)", 429)
    body = check(response, what)
    errors = body.get("errors") or []
    if errors:
        first = errors[0] if isinstance(errors[0], dict) else {}
        code = str((first.get("extensions") or {}).get("code") or "")
        message = str(first.get("message") or "error")[:200]
        if code in AUTH_CODES:
            raise AuthError(f"{what}: Buffer refused the API key ({message})", 401)
        if code == "RATE_LIMIT_EXCEEDED":
            raise ApiError(f"{what}: Buffer rate limit reached", 429)
        if code == "NOT_FOUND":
            raise ApiError(f"{what}: {message}", 404)
        # UNEXPECTED or unknown: Buffer may or may not have acted.
        raise ApiError(f"{what}: {code or 'error'}: {message}", None)
    data = body.get("data")
    if not isinstance(data, dict):
        raise ApiError(f"{what}: the answer has no data", None)
    return data


class BufferClient:
    def __init__(self, platform: str) -> None:
        self.platform = platform
        self.service = SERVICES[platform]
        self.label = LABELS[platform]

    def missing(self) -> str | None:
        if not settings.buffer_api_key:
            return "BUFFER_API_KEY is not set in .env"
        return None

    async def channel(self, client: httpx.AsyncClient) -> dict[str, Any]:
        """This platform's Buffer channel; usable or :class:`AuthError`."""
        data = await call(client, ORGANIZATIONS, {}, "Buffer account")
        orgs = (data.get("account") or {}).get("organizations") or []
        found: list[dict[str, Any]] = []
        for org in orgs:
            listed = await call(client, CHANNELS, {"org": org["id"]}, "Buffer channels")
            found.extend(
                ch
                for ch in listed.get("channels") or []
                if ch.get("service") == self.service
            )
        wanted = channel_overrides().get(self.platform)
        if wanted:
            found = [ch for ch in found if ch.get("id") == wanted]
            if not found:
                raise AuthError(
                    f"Buffer has no {self.service} channel with id {wanted} "
                    "(BUFFER_CHANNELS)"
                )
        if not found:
            raise AuthError(
                f"no {self.service} channel in Buffer: connect it at publish.buffer.com"
            )
        if len(found) > 1:
            ids = ", ".join(f"{ch.get('name')}={ch.get('id')}" for ch in found)
            raise AuthError(
                f"Buffer has {len(found)} {self.service} channels ({ids}); "
                f"choose one in BUFFER_CHANNELS as {self.platform}=<id>"
            )
        chosen = found[0]
        if chosen.get("isDisconnected"):
            raise AuthError(
                f"Buffer's {self.service} channel is disconnected: "
                "reconnect it in Buffer"
            )
        if chosen.get("isLocked"):
            raise AuthError(
                f"Buffer's {self.service} channel is locked "
                "(over the plan's channel limit)"
            )
        return chosen

    def handle(self, channel: dict[str, Any]) -> str:
        name = str(channel.get("name") or "")
        if self.service == "twitter" and name:
            return f"@{name.lstrip('@')}"
        return str(channel.get("displayName") or name)

    async def verify(self, client: httpx.AsyncClient) -> str:
        return self.handle(await self.channel(client))

    async def publish(self, client: httpx.AsyncClient, text: str, key: str) -> Posted:
        # Buffer has no idempotency key; ``key`` stays in Darkwire's own record.
        channel = await self.channel(client)
        data = await call(
            client,
            CREATE_POST,
            {
                "input": {
                    "channelId": channel["id"],
                    "text": text,
                    "schedulingType": "automatic",
                    "mode": "shareNow",
                    "source": "darkwire",
                }
            },
            "Buffer post",
        )
        result = data.get("createPost") or {}
        kind = str(result.get("__typename") or "")
        message = str(result.get("message") or "")[:200]
        if kind == "UnauthorizedError":
            raise AuthError(f"Buffer post: {message or 'unauthorized'}", 401)
        if kind in ("InvalidInputError", "LimitReachedError", "NotFoundError"):
            # Refused before anything was created: nothing was posted.
            raise ApiError(f"Buffer post refused ({kind}): {message}", 422)
        if kind != "PostActionSuccess":
            raise ApiError(f"Buffer post: {kind or 'unknown answer'}: {message}", None)
        post = result.get("post") or {}
        post_id = str(post.get("id") or "")
        if not post_id:
            raise ApiError("Buffer post: the answer has no post id", None)
        post = await self._wait_sent(client, post_id, post)
        url = str(post.get("externalLink") or "")
        link_reported = bool(url)
        if not url:
            # Sent, but Buffer gave no link to the post: point at the profile.
            url = str(channel.get("externalLink") or "https://publish.buffer.com")
        return Posted(
            post_id=post_id,
            url=url,
            text=str(post.get("text") or text),
            raw={
                "via": "buffer",
                "buffer_post_id": post_id,
                "channel_id": channel["id"],
                "status": post.get("status"),
                "sent_at": post.get("sentAt"),
                "post_link_reported": link_reported,
            },
        )

    async def _wait_sent(
        self, client: httpx.AsyncClient, post_id: str, post: dict[str, Any]
    ) -> dict[str, Any]:
        for attempt in range(POLL_TRIES + 1):
            status = post.get("status")
            if status == "sent":
                return post
            if status == "error":
                reason = str(
                    (post.get("error") or {}).get("message") or "no reason given"
                )
                # Buffer reports the network refused it: nothing was posted.
                raise ApiError(
                    f"{self.service} refused the post via Buffer: {reason}", 422
                )
            if attempt == POLL_TRIES:
                break
            await asyncio.sleep(POLL_INTERVAL)
            data = await call(client, READ_POST, {"id": post_id}, "Buffer post status")
            post = data.get("post") or post
        raise ApiError(
            f"Buffer accepted post {post_id} but it is still {post.get('status')!r}; "
            "check Buffer's Sent tab",
            None,
        )

    async def fetch(self, client: httpx.AsyncClient, post_id: str) -> str:
        data = await call(client, READ_POST, {"id": post_id}, "Buffer read-back")
        return str((data.get("post") or {}).get("text") or "")


CLIENTS = {platform: BufferClient(platform) for platform in SERVICES}
