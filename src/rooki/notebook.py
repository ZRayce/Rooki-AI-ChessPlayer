"""Inspect, export, and manage Rooki's local SQLite notebook."""
from __future__ import annotations

import argparse
from pathlib import Path

from .memory import RookiMemory


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect Rooki's private local memory notebook.")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("stats", help="Show saved games and lessons.")
    listing = commands.add_parser("list", help="Search stored facts and preferences.")
    listing.add_argument("--query")
    listing.add_argument("--category")
    listing.add_argument("--limit", type=int, default=20)

    remember = commands.add_parser("remember", help="Add a local fact or preference.")
    remember.add_argument("content")
    remember.add_argument("--category", default="general")
    remember.add_argument("--importance", type=float, default=0.5)

    forget = commands.add_parser("forget", help="Delete a memory by its numeric ID.")
    forget.add_argument("memory_id", type=int)

    commands.add_parser("moments", help="Show recent game and personality moments.")
    commands.add_parser("patterns", help="Show recurring chess mistake patterns and training focus.")
    commands.add_parser("games", help="List saved PGN games.")

    export_cmd = commands.add_parser("export", help="Export local memory and games to JSON.")
    export_cmd.add_argument("--output", type=Path, default=Path("data/rooki_memory_export.json"))

    args = parser.parse_args()
    memory = RookiMemory()
    if args.command == "stats":
        print(memory.stats())
    elif args.command == "list":
        items = memory.recall(args.query, category=args.category, limit=args.limit)
        for item in items:
            print(f"#{item['id']} [{item['category']}] ({item['importance']:.2f}) {item['content']}")
        if not items:
            print("No matching memories.")
    elif args.command == "remember":
        memory_id = memory.remember(
            args.content, category=args.category, importance=args.importance
        )
        print(f"Saved memory #{memory_id}.")
    elif args.command == "forget":
        print("Memory deleted." if memory.forget(args.memory_id) else "Memory ID not found.")
    elif args.command == "moments":
        items = memory.recent_moments()
        for item in items:
            print(f"{item['created_at']} [{item['kind']}] {item['detail']}")
        if not items:
            print("No recorded moments yet.")
    elif args.command == "patterns":
        items = memory.recurring_patterns()
        for item in items:
            print(f"- {item['theme']} ({item['count']}x): {item['sample_note']}")
        print(memory.training_focus())
    elif args.command == "games":
        games = memory.list_games()
        for g in games:
            print(f"#{g['id']} {g['played_at']} | result={g['result']} | plies={g['plies']}")
        if not games:
            print("No games archived yet.")
    elif args.command == "export":
        out = memory.export_snapshot(args.output)
        print(f"Exported local Rooki memory to {out}")


if __name__ == "__main__":
    main()
