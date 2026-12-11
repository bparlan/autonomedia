#!/usr/bin/env python3
"""CLI entry point for Autonomedia operations.

Provides commands for:
  - Running the scheduler
  - Initializing the database
  - One-time platform logins into the persistent browser profile
  - Manual posting triggers
"""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from autonomedia.browser.provider import BrowserProvider
from autonomedia.core.config import PLATFORMS, load_settings, settings
from autonomedia.core.database import init_db
from autonomedia.core.logging import configure_logging
from autonomedia.scheduler import process_ready_ideas

ProviderFactory = Callable[..., Any]


def cmd_init_db(args: argparse.Namespace) -> None:
    """Initialize the database schema."""
    print("Initializing database...")
    conn = init_db()
    print(f"Database initialized. Connection: {conn}")
    conn.close()


def cmd_scheduler(args: argparse.Namespace) -> None:
    """Run the posting scheduler."""
    print("Starting Autonomedia scheduler...")
    asyncio.run(process_ready_ideas())


def cmd_post_idea(args: argparse.Namespace) -> None:
    """Manually post an idea."""
    print(f"Posting idea ID: {args.idea_id}")
    # Placeholder for posting logic


async def login_platform(
    platform: str,
    *,
    provider_factory: ProviderFactory | None = None,
    wait: Callable[[str], str] | None = None,
) -> Path:
    """Open the persistent profile headed so the operator can log in once."""
    profile_dir = settings.profile_dir(platform)
    profile_dir.mkdir(parents=True, exist_ok=True)
    factory = provider_factory or BrowserProvider
    waiter = wait or input
    async with factory(str(profile_dir), task_id=f"login-{platform}") as context:
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(settings.platform_url(platform))
        await asyncio.to_thread(
            waiter,
            f"Log in to {platform}, then press Enter to close the browser...",
        )
    print(f"{platform} profile saved at {profile_dir}")
    return profile_dir


def cmd_login(args: argparse.Namespace) -> None:
    asyncio.run(login_platform(args.platform))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autonomedia", description="Autonomedia CLI"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    init_parser = subparsers.add_parser(
        "init-db", help="Initialize the database schema"
    )
    init_parser.set_defaults(func=cmd_init_db)

    sched_parser = subparsers.add_parser("scheduler", help="Run the posting scheduler")
    sched_parser.set_defaults(func=cmd_scheduler)

    login_parser = subparsers.add_parser(
        "login", help="Log in to a platform once using its persistent profile"
    )
    login_parser.add_argument("platform", choices=PLATFORMS)
    login_parser.set_defaults(func=cmd_login)

    post_parser = subparsers.add_parser("post-idea", help="Manually post an idea")
    post_parser.add_argument("idea_id", type=str, help="The ID of the idea to post")
    post_parser.set_defaults(func=cmd_post_idea)

    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    load_settings()
    configure_logging()
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        sys.exit(1)

    args.func(args)


if __name__ == "__main__":
    main()
