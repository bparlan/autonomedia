#!/usr/bin/env python3
"""CLI entry point for Autonomedia operations.

Provides commands for:
  - Running the scheduler
  - Initializing the database
  - Manual posting triggers
"""

import argparse
import asyncio
import sys

from src.autonomedia.core.database import init_db
from src.autonomedia.core.logging import configure_logging
from src.autonomedia.scheduler import process_ready_ideas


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


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="Autonomedia CLI")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # init-db command
    init_parser = subparsers.add_parser(
        "init-db", help="Initialize the database schema"
    )
    init_parser.set_defaults(func=cmd_init_db)

    # scheduler command
    sched_parser = subparsers.add_parser("scheduler", help="Run the posting scheduler")
    sched_parser.set_defaults(func=cmd_scheduler)

    # post-idea command
    post_parser = subparsers.add_parser("post-idea", help="Manually post an idea")
    post_parser.add_argument("idea_id", type=str, help="The ID of the idea to post")
    post_parser.set_defaults(func=cmd_post_idea)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    args.func(args)


if __name__ == "__main__":
    main()
