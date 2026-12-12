"""Contract tests for the compose-only scheduler (M18S1).

Composing publishes nothing, so the observable effects are exactly: each
verified, unpaused platform's handler receives the idea's ``base_content``
verbatim, and one platform failing or having no profile cannot stop the next
one from composing.
"""

import json

import pytest

from autonomedia import scheduler
from autonomedia.core.platform.base import ProfileMissing


@pytest.fixture
def compose_calls(monkeypatch):
    """Patch sleep and pause lookup; return a handler registry and its calls."""
    calls: list[tuple[str, str]] = []

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(scheduler.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(scheduler, "_is_platform_paused", lambda _platform: False)

    def register(platform: str, *, error: Exception | None = None) -> None:
        class Handler:
            def __init__(self, browser_data_dir, task_id=None):
                self.browser_data_dir = browser_data_dir
                self.task_id = task_id

            async def compose(self, content, options=None):
                calls.append((platform, content))
                if error is not None:
                    raise error
                return {"status": "composed"}

        monkeypatch.setitem(scheduler.HANDLERS, platform, Handler)

    return calls, register


def make_idea(**overrides):
    """Build an idea dict shaped like a ``get_ready_ideas`` row."""
    idea = {
        "id": "idea-1",
        "platforms": json.dumps(["mastodon"]),
        "verification_status": json.dumps({"mastodon": {"verified": True}}),
        "base_content": "Original base content.",
        "link_url": None,
        "metadata": "{}",
    }
    idea.update(overrides)
    return idea


async def test_process_idea_composes_base_content_verbatim(compose_calls):
    """The handler receives the stored draft byte-for-byte, never a rewrite."""
    calls, register = compose_calls
    content = "Original draft, verbatim.\nSecond line — unicode stays intact."
    register("mastodon")

    await scheduler.process_idea(make_idea(base_content=content))

    assert calls == [("mastodon", content)]


async def test_process_idea_composes_on_every_verified_platform(compose_calls):
    """Every verified platform gets its own handler call with the same draft."""
    calls, register = compose_calls
    content = "Shared base content for all platforms."
    register("mastodon")
    register("linkedin")

    await scheduler.process_idea(
        make_idea(
            platforms=json.dumps(["mastodon", "linkedin"]),
            verification_status=json.dumps(
                {"mastodon": {"verified": True}, "linkedin": {"verified": True}}
            ),
            base_content=content,
        )
    )

    assert dict(calls) == {"mastodon": content, "linkedin": content}


@pytest.mark.parametrize(
    "verification",
    [
        pytest.param({"mastodon": {"verified": False}}, id="explicitly-unverified"),
        pytest.param({"mastodon": {}}, id="missing-verified-flag"),
        pytest.param({}, id="missing-platform-entry"),
    ],
)
async def test_process_idea_never_composes_unverified_platform(
    compose_calls, verification
):
    """Anything other than an explicit ``verified: true`` is not composed."""
    calls, register = compose_calls
    register("mastodon")
    register("linkedin")

    await scheduler.process_idea(
        make_idea(
            platforms=json.dumps(["mastodon", "linkedin"]),
            verification_status=json.dumps(
                {**verification, "linkedin": {"verified": True}}
            ),
        )
    )

    assert calls == [("linkedin", "Original base content.")]


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(ProfileMissing("no profile"), id="profile-missing"),
        pytest.param(RuntimeError("mastodon broke"), id="handler-error"),
    ],
)
async def test_one_failing_platform_does_not_stop_the_next(compose_calls, error):
    """A missing profile or a handler crash is isolated to that platform."""
    calls, register = compose_calls
    register("mastodon", error=error)
    register("linkedin")

    await scheduler.process_idea(
        make_idea(
            platforms=json.dumps(["mastodon", "linkedin"]),
            verification_status=json.dumps(
                {"mastodon": {"verified": True}, "linkedin": {"verified": True}}
            ),
        )
    )

    assert [platform for platform, _content in calls] == ["mastodon", "linkedin"]
    assert calls[1][1] == "Original base content."
