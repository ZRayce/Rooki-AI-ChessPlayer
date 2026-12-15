"""Persistent local allow-list for trusted Lichess challenge accounts."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

_USERNAME = re.compile(r"^[A-Za-z0-9_-]{2,30}$")


def _normalize(users) -> set[str]:
    normalized: set[str] = set()
    for value in users:
        name = str(value).strip()
        if not name:
            continue
        if not _USERNAME.fullmatch(name):
            raise ValueError(
                f"Invalid Lichess username {name!r}. Use 2-30 letters, numbers, underscores or hyphens."
            )
        normalized.add(name.casefold())
    return normalized


def load_allowlist(path: str | Path) -> set[str]:
    """Load trusted usernames from a local JSON file; missing file means first-run setup."""
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read challenge allow-list {target}: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("users"), list):
        raise ValueError(f"Challenge allow-list {target} must contain a JSON 'users' array.")
    return _normalize(payload["users"])


def save_allowlist(path: str | Path, users) -> set[str]:
    """Validate and atomically save usernames; this file contains no credentials."""
    normalized = _normalize(users)
    if not normalized:
        raise ValueError("At least one trusted challenger username is required.")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps({"users": sorted(normalized)}, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)
    return normalized


def resolve_allowlist(
    path: str | Path,
    cli_users=(),
    *,
    interactive: bool,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> set[str]:
    """Merge CLI additions with saved users, prompting and persisting on first run."""
    saved = load_allowlist(path)
    additions = _normalize(cli_users)
    users = saved | additions
    if users:
        if additions:
            users = save_allowlist(path, users)
        return users
    if not interactive:
        raise ValueError(
            f"No trusted challengers saved in {path}. Run Rooki in a terminal once to set them up."
        )

    output_fn("Rooki first-time setup: enter the separate Lichess username that will challenge your Rooki bot account.")
    output_fn("You can add more users later with --allow-user USER. This setting is saved locally.")
    while True:
        raw = input_fn("Trusted Lichess username(s), comma-separated: ").strip()
        candidates = [part.strip() for part in raw.split(",") if part.strip()]
        try:
            users = save_allowlist(path, candidates)
        except ValueError as exc:
            output_fn(str(exc))
            continue
        output_fn(f"Saved {len(users)} trusted challenger account(s) to {path}.")
        return users
