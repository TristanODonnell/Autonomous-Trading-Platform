"""The SEC's public filing lists (EDGAR), read for the dates of results announcements.

Two public files, no key:

- the list of current tickers and the company number (CIK) of each;
- one company's filings: the newest thousand in one answer, and the older ones in
  parts that are asked for only where the newest do not reach back far enough.

**Who is asking.** The SEC wants every client to name itself with a contact in the
User-Agent of each request. It is read from ``SEC_USER_AGENT`` and nothing is asked
without it. It is sent to the SEC and to nobody else, and is never logged or put in an
error.

**How fast.** The SEC allows ten requests a second; this client makes under five, one
after another.

**A refusal stops the client.** A 403 or a 429 is the SEC saying no: the request is not
made again and nothing is worked around.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any

import httpx

from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.contracts.runtime.earnings_dates import (
    CompanyFiling,
    CompanyFilings,
)

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions"
# Seconds between two requests: under five a second, where the SEC allows ten.
PAUSE_SECONDS = 0.21
# An older part of a company's list, as the SEC names it. The name comes from the SEC's
# own answer and goes into an address, so it is checked first.
_OLDER_PART = re.compile(r"^CIK\d{10}-submissions-\d{3}\.json$")
_REFUSED = (403, 429)


class EdgarError(RuntimeError):
    """The SEC's files could not be read; nothing is returned."""


class EdgarRefused(EdgarError):
    """The SEC refused a request. Not asked again."""


def _accepted_at(stamp: str) -> datetime:
    # "2024-02-01T21:30:34.000Z": the time the filing became public, in UTC.
    return datetime.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)


class EdgarClient:
    def __init__(
        self,
        *,
        user_agent: str | None = None,
        transport: httpx.BaseTransport | None = None,
        pause: float = PAUSE_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        agent = user_agent if user_agent is not None else Settings().sec_user_agent
        if not agent or not agent.strip():
            raise EdgarError(
                "SEC_USER_AGENT is not set: the SEC asks every client to name itself with "
                "a contact, and nothing is asked without one"
            )
        self._client = httpx.Client(
            headers={"User-Agent": agent.strip(), "Accept": "application/json"},
            timeout=40.0,
            transport=transport,
        )
        self._pause = pause
        self._sleep = sleep
        self.requests = 0

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> EdgarClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _get(self, url: str) -> Any:
        self._sleep(self._pause)
        self.requests += 1
        try:
            response = self._client.get(url)
        except httpx.HTTPError as exc:
            # The kind of failure and the address; a request's headers are not in it.
            raise EdgarError(f"{url}: {type(exc).__name__}") from None
        if response.status_code in _REFUSED:
            raise EdgarRefused(
                f"the SEC refused {url} (http {response.status_code}): stopped, and not asked again"
            )
        if response.status_code != 200:
            raise EdgarError(f"{url}: http {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise EdgarError(f"{url}: the answer is not JSON") from None

    def companies(self) -> dict[str, int]:
        """The SEC's list of current tickers: ticker, in capitals, to company number."""
        body = self._get(TICKERS_URL)
        try:
            return {str(row["ticker"]).upper(): int(row["cik_str"]) for row in body.values()}
        except (AttributeError, KeyError, TypeError, ValueError):
            raise EdgarError(f"{TICKERS_URL}: not the list of tickers it was") from None

    def filings(self, cik: int, *, since: date, forms: Sequence[str]) -> CompanyFilings:
        """A company's filings of ``forms`` filed on ``since`` or later, and the day of
        its first filing of any form."""
        asked = self.requests
        first_day = since.isoformat()
        url = f"{SUBMISSIONS_URL}/CIK{int(cik):010d}.json"
        body = self._get(url)
        try:
            recent = body["filings"]["recent"]
            parts = list(body["filings"].get("files") or [])
            blocks = [recent]
            firsts = [str(day) for day in recent["filingDate"]]
            firsts += [str(part["filingFrom"]) for part in parts]
            # The newest thousand reach back to the first day asked for, or older parts
            # are read: those that hold a filing of that day or later.
            if not recent["filingDate"] or min(recent["filingDate"]) > first_day:
                for part in parts:
                    if str(part["filingTo"]) < first_day:
                        continue
                    name = str(part["name"])
                    if not _OLDER_PART.match(name):
                        raise EdgarError(f"{url}: an older part is named {name!r}")
                    blocks.append(self._get(f"{SUBMISSIONS_URL}/{name}"))
            wanted = set(forms)
            found = [
                CompanyFiling(
                    form=str(block["form"][at]),
                    items=[item for item in str(block["items"][at]).split(",") if item],
                    accepted_at=_accepted_at(str(block["acceptanceDateTime"][at])),
                    accession=str(block["accessionNumber"][at]),
                )
                for block in blocks
                for at in range(len(block["form"]))
                if block["form"][at] in wanted and str(block["filingDate"][at]) >= first_day
            ]
        except (KeyError, TypeError, IndexError, ValueError):
            raise EdgarError(f"{url}: not a company's filing list as it was") from None
        return CompanyFilings(
            cik=int(cik),
            first_filed=date.fromisoformat(min(firsts)) if firsts else None,
            filings=found,
            requests=self.requests - asked,
        )
