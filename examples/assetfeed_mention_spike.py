"""Feed the mention spike rule with daily mention counts from AssetFeed.

Nano never fetches anything, so this host script does: it reads the counts,
computes MENTION_RATIO and evaluates nano/library/volume/mention_spike_halt.nano.
Counts can arrive late, so it judges the latest day it receives. It only prints the proposal. See https://assetfeed.com/market-data/api?utm_source=github&utm_medium=pr&utm_campaign=integrations&utm_content=Nano
"""

import argparse
import http.client
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from nano.compiler import compile_source
from nano.runtime import MarketFrame, execute


_RULE = (
    Path(__file__).resolve().parents[1]
    / "nano" / "library" / "volume" / "mention_spike_halt.nano"
)
_URL = "https://api.assetfeed.com/api/v2/get_chart_data"
_DAYS = 7  # requested
# One less than would fit, so six points are enough when the newest is late.
_BASELINE_DAYS = 5
_MAX_AGE_DAYS = 7  # older than this is no basis for a decision today


class CheckFailed(Exception):
    """The ratio could not be computed. Not the same as "no spike"."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would carry the Authorization header over to the new location.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def fetch(identifier: str, asset_class: str, key: str) -> object:
    query = urllib.parse.urlencode(
        {"class": asset_class, "identifier": identifier, "kind": "mentions", "days": _DAYS}
    )
    request = urllib.request.Request(
        f"{_URL}?{query}", headers={"Authorization": f"Bearer {key}"}
    )
    try:
        with _open(request, timeout=30) as response:
            return json.load(response)
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise CheckFailed(f"request failed: {error}") from error


def mention_ratio(payload: object, today: date) -> tuple[date, float]:
    """The latest day received, and its mentions over the mean of the 5 before it.

    Days are UTC. A point dated today is ignored because the day is not over.
    """
    try:
        if payload["success"] is not True:
            raise CheckFailed("the API did not report success")
        counts = {
            date.fromisoformat(row["date"]): row["value"]
            for row in payload["data"]["series"]
        }
        arrived = [d for d, value in counts.items() if d < today and value is not None]
        if not arrived:
            raise CheckFailed("no mention counts came back")
        judged = max(arrived)
        if (today - judged).days > _MAX_AGE_DAYS:
            raise CheckFailed(f"the latest count is from {judged}, too old to use")
        # Oldest first; the last one is the judged day.
        days = [judged - timedelta(days=back) for back in range(_BASELINE_DAYS, -1, -1)]
        missing = [day.isoformat() for day in days if counts.get(day) is None]
        if missing:
            raise CheckFailed(f"no mention count for {', '.join(missing)}")
        *before, latest = (float(counts[day]) for day in days)
    except (KeyError, TypeError, ValueError) as error:
        raise CheckFailed("unexpected response shape") from error
    usual = sum(before) / len(before)
    if usual <= 0:
        raise CheckFailed("the baseline is zero mentions")
    return judged, latest / usual


def evaluate(ratio: float, judged: date) -> tuple[dict[str, object], ...]:
    """Run the checked-in rule on one bar, stamped with the day it judges."""
    graph = compile_source(_RULE.read_text(encoding="utf-8"))
    stamp = datetime.combine(judged, time(), tzinfo=timezone.utc)
    frame = MarketFrame(
        timestamps=(int(stamp.timestamp()),), signals={"MENTION_RATIO": (ratio,)}
    )
    return tuple(intent.to_dict() for intent in execute(graph, frame).intents)


def main(argv: list[str] | None = None, today: date | None = None) -> int:
    """Exit 0: no proposal. Exit 3: PAUSE proposed. Exit 2: could not check."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("identifier", help="coin slug (bitcoin) or stock ticker (AAPL)")
    parser.add_argument(
        "--class", dest="asset_class", default="crypto", choices=("crypto", "stock")
    )
    args = parser.parse_args(argv)
    today = today or datetime.now(timezone.utc).date()

    try:
        key = os.environ.get("ASSETFEED_API_KEY")
        if not key:
            raise CheckFailed("set ASSETFEED_API_KEY")
        judged, ratio = mention_ratio(
            fetch(args.identifier, args.asset_class, key), today
        )
    except CheckFailed as error:
        print(f"could not check {args.identifier}: {error}", file=sys.stderr)
        return 2

    print(f"{args.identifier}: MENTION_RATIO {ratio:.2f} for {judged} (UTC)")
    if evaluate(ratio, judged):
        print("PAUSE proposed: no new buys until a person has looked.")
        return 3
    print("No proposal from this rule.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
