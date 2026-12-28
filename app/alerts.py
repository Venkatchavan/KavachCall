"""Maintainer CLI for manual advisory discovery, source checks and publication to Git."""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypeVar, get_args

from pydantic import TypeAdapter

from app.config import Settings
from app.core.usage import LimitReached, today
from app.i18n import translate
from app.modules.advisories import (
    REFERENCES,
    REVIEWED,
    REVIEWED_LIST,
    Notice,
    ReviewedNotice,
)
from app.prompts.scenarios import ScenarioId, advice_key
from app.services.advisory_search import SearchError, discover

PENDING = Path("data/pending-advisories.json")
_DRAFTS = TypeAdapter(list[Notice])
_Item = TypeVar("_Item", bound=Notice)


def _read(path: Path, adapter: TypeAdapter[list[_Item]]) -> list[_Item]:
    # An invalid file must not be silently overwritten.
    return adapter.validate_json(path.read_bytes()) if path.exists() else []


def _write(path: Path, items: Sequence[Notice]) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    body = json.dumps([item.model_dump(mode="json") for item in items], indent=2)
    with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as temp:
        temp.write(body + "\n")
    Path(temp.name).replace(path)


def _unpublished(items: Sequence[Notice], reviewed: Sequence[ReviewedNotice]) -> list[Notice]:
    day = today()
    seen = {source.key for source in (*REFERENCES, *reviewed)}
    result = []
    for item in items:
        if item.recent(day) and item.key not in seen:
            result.append(item)
            seen.add(item.key)
    return result


def review() -> None:
    """Require an explicit, per-source human decision. Never open a URL automatically."""
    reviewed = _read(REVIEWED, REVIEWED_LIST)
    queue = _unpublished(_read(PENDING, _DRAFTS), reviewed)
    keep: list[Notice] = []
    for item in queue:
        print(f"\n{item.publisher} · {item.published} · {translate('English', item.scenario)}")
        print(item.url)
        print("Kavach tip —", translate("English", advice_key(item.scenario)))
        action = input(
            "Open the original and check its date, topic and relevance. "
            "Type APPROVE to include it, REJECT to discard, or Enter to defer. "
        )
        if action == "APPROVE":
            reviewed.append(ReviewedNotice(**item.model_dump(), approved_on=today()))
        elif action != "REJECT":
            keep.append(item)
    if queue:
        _write(REVIEWED, [item for item in reviewed if item.recent(today())])
        _write(PENDING, keep)
    print(f"{len(keep)} pending. Check the Git diff before publishing.")


def main(argv: Sequence[str] | None = None) -> int:
    """Require explicit opt-in to spend credits. Reviewing needs no credentials."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("discover", help="Find draft notices with Sarvam Managed Agents")
    search.add_argument("--live", action="store_true", required=True, help="Allow a paid search")
    search.add_argument("--topic", choices=get_args(ScenarioId), default="digital_arrest")
    commands.add_parser("review", help="Review local drafts one at a time")
    args = parser.parse_args(argv)
    try:
        if args.command == "review":
            review()
        else:
            reviewed = _read(REVIEWED, REVIEWED_LIST)
            drafts = _read(PENDING, _DRAFTS)
            found = asyncio.run(discover(Settings(), topic=args.topic))
            queue = _unpublished([*drafts, *found], reviewed)
            _write(PENDING, queue)
            print(f"{len(found)} eligible results. {len(queue)} pending. Nothing published.")
    except (SearchError, LimitReached) as exc:
        print(f"Advisory discovery stopped. {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, EOFError):
        print("Check local settings and advisory files. Review was interrupted.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
