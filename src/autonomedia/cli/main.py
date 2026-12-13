#!/usr/bin/env python3
"""CLI entry point for Autonomedia operations.

Provides commands for:
  - Running the scheduler
  - Initializing the database
  - Connecting and revoking platform sessions
  - Checking whether a recorded session is still accepted
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence

from autonomedia.browser.connect import connect, revoke
from autonomedia.browser.health import check_all
from autonomedia.core.config import CONNECTABLE_PLATFORMS, load_settings
from autonomedia.core.database import init_db
from autonomedia.core.logging import configure_logging
from autonomedia.scheduler import process_ready_ideas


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


def cmd_connect(args: argparse.Namespace) -> None:
    """Log in once, record the session and mark the platform connected."""
    window = {} if args.wait_seconds is None else {"wait_seconds": args.wait_seconds}
    record = asyncio.run(connect(args.platform, handle=args.handle, **window))
    print(
        f"{record['platform']}: {record['status']} as {record['handle']} "
        f"(verified {record['verified_at']})"
    )


def cmd_revoke(args: argparse.Namespace) -> None:
    """Wipe a platform profile and return it to uninitialized."""
    if not args.yes:
        answer = input(f"Revoke {args.platform} and wipe its local profile? [y/N] ")
        if answer.strip().lower() not in {"y", "yes"}:
            print("cancelled")
            return
    record = revoke(args.platform)
    print(f"{record['platform']}: {record['status']} (profile deleted)")


def cmd_health(args: argparse.Namespace) -> None:
    """Probe each connected profile against its platform, changing nothing."""
    results = asyncio.run(check_all(platforms=args.platforms or None))
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for result in results:
            verdict = {True: "live", False: "needs refresh"}.get(
                result["live"], "unknown"
            )
            print(f"{result['platform']:<14} {verdict:<14} {result['reason']}")
    if any(result["live"] is False for result in results):
        sys.exit(1)


def cmd_import_csv(args: argparse.Namespace) -> None:
    """Load the exported idea CSV once, leaving published state untouched."""
    from autonomedia.ingestion.csv_import import import_csv

    report = import_csv(
        args.csv, batch_id=args.batch, dry_run=args.dry_run
    )
    print(json.dumps(report, indent=2))


def cmd_generate_drafts(args: argparse.Namespace) -> None:
    """Write every missing idea/platform draft; stored drafts are never replaced."""
    from autonomedia.content.generate import generate_drafts

    report = asyncio.run(generate_drafts(dry_run=args.dry_run))
    print(json.dumps(report, indent=2))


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

    connect_parser = subparsers.add_parser(
        "connect", help="Log in to a platform once and record its session"
    )
    connect_parser.add_argument("platform", choices=CONNECTABLE_PLATFORMS)
    connect_parser.add_argument(
        "--handle", default=None, help="Account handle; prompted when omitted"
    )
    connect_parser.add_argument(
        "--wait-seconds",
        type=float,
        default=None,
        help="How long to wait for the operator's sign-in (default 900)",
    )
    connect_parser.set_defaults(func=cmd_connect)

    revoke_parser = subparsers.add_parser(
        "revoke", help="Wipe a platform profile and forget its session"
    )
    revoke_parser.add_argument("platform", choices=CONNECTABLE_PLATFORMS)
    revoke_parser.add_argument(
        "--yes", action="store_true", help="Skip the confirmation prompt"
    )
    revoke_parser.set_defaults(func=cmd_revoke)

    health_parser = subparsers.add_parser(
        "health", help="Probe the connected profiles against their platforms"
    )
    health_parser.add_argument(
        "platforms",
        nargs="*",
        choices=CONNECTABLE_PLATFORMS,
        help="Platforms to check (default: all connectable)",
    )
    health_parser.add_argument(
        "--json", action="store_true", help="Print the verdicts as JSON"
    )
    health_parser.set_defaults(func=cmd_health)

    import_parser = subparsers.add_parser(
        "import", help="Import an exported idea CSV as local draft ideas"
    )
    import_parser.add_argument("csv", help="Path to the exported CSV")
    import_parser.add_argument(
        "--batch",
        default=None,
        help="Batch id recorded on new rows (default: import-<today>)",
    )
    import_parser.add_argument(
        "--dry-run", action="store_true", help="Report counts without writing"
    )
    import_parser.set_defaults(func=cmd_import_csv)

    generate_parser = subparsers.add_parser(
        "generate", help="Generate missing drafts for every idea/platform"
    )
    generate_parser.add_argument(
        "--dry-run", action="store_true", help="Report counts without writing"
    )
    generate_parser.set_defaults(func=cmd_generate_drafts)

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
