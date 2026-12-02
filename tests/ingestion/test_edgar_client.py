"""EdgarClient: the SEC's list of tickers and a company's filing list. No request leaves
the test: the answers come from a transport handed to the client."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from autonomous_trading_platform.ingestion.filings.clients.edgar_client import (
    PAUSE_SECONDS,
    SUBMISSIONS_URL,
    TICKERS_URL,
    EdgarClient,
    EdgarError,
    EdgarRefused,
)

CONTACT = "research-data-client someone@example.com"


def _block(rows: list[tuple[str, str, str, str]]) -> dict[str, list[str]]:
    """Filings as the SEC lists them, one list a field: (form, items, day, accepted)."""
    return {
        "form": [row[0] for row in rows],
        "items": [row[1] for row in rows],
        "filingDate": [row[2] for row in rows],
        "acceptanceDateTime": [row[3] for row in rows],
        "accessionNumber": [f"acc-{index}-{row[2]}" for index, row in enumerate(rows)],
    }


RECENT = _block(
    [
        ("8-K", "2.02,9.01", "2024-02-01", "2024-02-01T21:30:34.000Z"),
        ("10-Q", "", "2024-02-02", "2024-02-02T11:02:00.000Z"),
        ("8-K", "5.02", "2023-12-11", "2023-12-11T13:00:00.000Z"),
        ("8-K", "2.02", "2023-11-02", "2023-11-02T20:31:00.000Z"),
    ]
)
OLDER = _block(
    [
        ("8-K", "2.02,9.01", "2023-08-03", "2023-08-03T20:30:10.000Z"),
        ("8-K", "2.02", "2015-01-28", "2015-01-28T21:30:00.000Z"),
    ]
)
PARTS = [
    {
        "name": "CIK0000000320-submissions-001.json",
        "filingFrom": "2015-01-28",
        "filingTo": "2023-08-03",
    },
    {
        "name": "CIK0000000320-submissions-002.json",
        "filingFrom": "1994-01-26",
        "filingTo": "2014-12-30",
    },
]


class _Sec:
    """Answers as the SEC does, and keeps what it was asked and by whom."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.asked: list[str] = []
        self.agents: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        self.agents.append(request.headers["User-Agent"])
        answer = self.answers.get(str(request.url), 404)
        if isinstance(answer, int):
            return httpx.Response(answer, text="no")
        if isinstance(answer, str):
            return httpx.Response(200, text=answer)
        return httpx.Response(200, json=answer)


def _client(answers: dict[str, Any]) -> tuple[EdgarClient, _Sec, list[float]]:
    sec = _Sec(answers)
    slept: list[float] = []
    client = EdgarClient(user_agent=CONTACT, transport=httpx.MockTransport(sec), sleep=slept.append)
    return client, sec, slept


def _company(recent: dict[str, Any] = RECENT, parts: list[dict[str, Any]] | None = None) -> dict:
    return {"cik": "320", "filings": {"recent": recent, "files": PARTS if parts is None else parts}}


COMPANY_URL = f"{SUBMISSIONS_URL}/CIK0000000320.json"


def test_nothing_is_asked_without_a_contact(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    for missing in (None, "", "   "):
        with pytest.raises(EdgarError, match="SEC_USER_AGENT is not set"):
            EdgarClient(user_agent=missing, transport=httpx.MockTransport(lambda request: None))
    # Where none is handed in, it is read from the setting.
    monkeypatch.setenv("SEC_USER_AGENT", f"  {CONTACT}  ")
    sec = _Sec({TICKERS_URL: {}})
    EdgarClient(transport=httpx.MockTransport(sec), sleep=lambda _: None).companies()
    assert sec.agents == [CONTACT]


def test_the_list_of_tickers_is_read_and_every_request_names_the_client():
    client, sec, slept = _client(
        {
            TICKERS_URL: {
                "0": {"cik_str": 320, "ticker": "aaa", "title": "A Co"},
                "1": {"cik_str": "1652044", "ticker": "BRK-B", "title": "B Co"},
            }
        }
    )
    with client:
        assert client.companies() == {"AAA": 320, "BRK-B": 1652044}
    assert sec.asked == [TICKERS_URL] and sec.agents == [CONTACT]
    # Under five a second: a pause before every request.
    assert slept == [PAUSE_SECONDS] and PAUSE_SECONDS > 0.2 and client.requests == 1


def test_a_companys_filings_are_those_of_the_forms_asked_from_the_day_asked():
    client, sec, slept = _client({COMPANY_URL: _company()})
    found = client.filings(320, since=date(2023, 9, 1), forms=("8-K",))
    # The newest list reaches back before the day: no older part is asked for.
    assert sec.asked == [COMPANY_URL] and found.requests == 1
    assert found.cik == 320 and found.first_filed == date(1994, 1, 26)
    assert [(f.form, f.items, f.accession) for f in found.filings] == [
        ("8-K", ["2.02", "9.01"], "acc-0-2024-02-01"),
        ("8-K", ["5.02"], "acc-2-2023-12-11"),
        ("8-K", ["2.02"], "acc-3-2023-11-02"),
    ]
    # The stamp is UTC, as it is given.
    assert found.filings[0].accepted_at == datetime(2024, 2, 1, 21, 30, 34, tzinfo=UTC)


def test_older_parts_are_asked_for_only_where_the_newest_do_not_reach_back():
    older_url = f"{SUBMISSIONS_URL}/{PARTS[0]['name']}"
    client, sec, slept = _client({COMPANY_URL: _company(), older_url: OLDER})
    found = client.filings(320, since=date(2015, 1, 1), forms=("8-K",))
    # The part that ends before the day is not asked for.
    assert sec.asked == [COMPANY_URL, older_url] and found.requests == 2
    assert len(slept) == 2 and client.requests == 2
    assert [f.accession for f in found.filings][-2:] == ["acc-0-2023-08-03", "acc-1-2015-01-28"]
    # A filing from before the day is left out of a part that holds it.
    later = client.filings(320, since=date(2016, 1, 1), forms=("8-K",))
    assert [f.accession for f in later.filings][-1] == "acc-0-2023-08-03"


def test_a_company_with_no_filing_has_no_first_day():
    client, _, _ = _client({COMPANY_URL: _company(_block([]), parts=[])})
    found = client.filings(320, since=date(2016, 1, 1), forms=("8-K",))
    assert found.first_filed is None and found.filings == []


def test_a_refusal_stops_the_client_and_is_not_asked_again():
    for code in (403, 429):
        client, sec, _ = _client({COMPANY_URL: code})
        with pytest.raises(EdgarRefused, match=f"http {code}.: stopped, and not asked again"):
            client.filings(320, since=date(2016, 1, 1), forms=("8-K",))
        assert sec.asked == [COMPANY_URL]
    # A refusal in the middle of a company's older parts stops there too.
    older_url = f"{SUBMISSIONS_URL}/{PARTS[0]['name']}"
    client, sec, _ = _client({COMPANY_URL: _company(), older_url: 429})
    with pytest.raises(EdgarRefused):
        client.filings(320, since=date(2015, 1, 1), forms=("8-K",))
    assert sec.asked == [COMPANY_URL, older_url]


def test_an_answer_that_is_not_what_it_was_says_so_and_names_no_contact():
    wrong: dict[str, Any] = {
        "missing": 404,
        "not json": "<html>busy</html>",
        "another shape": {"filings": {"recent": {"form": ["8-K"]}}},
        "a part with another name": _company(
            parts=[
                {"name": "../../other.json", "filingFrom": "2015-01-01", "filingTo": "2023-01-01"}
            ]
        ),
    }
    for what, answer in wrong.items():
        client, _, _ = _client({COMPANY_URL: answer})
        with pytest.raises(EdgarError) as caught:
            client.filings(320, since=date(2015, 1, 1), forms=("8-K",))
        assert not isinstance(caught.value, EdgarRefused), what
        assert "example.com" not in str(caught.value) and "CIK0000000320" in str(caught.value)
    client, _, _ = _client({TICKERS_URL: {"0": {"ticker": "AAA"}}})
    with pytest.raises(EdgarError, match="not the list of tickers"):
        client.companies()


def test_a_request_that_cannot_be_made_says_its_kind_and_not_its_headers():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    client = EdgarClient(
        user_agent=CONTACT, transport=httpx.MockTransport(down), sleep=lambda _: None
    )
    with pytest.raises(EdgarError, match="ConnectError") as caught:
        client.companies()
    assert "example.com" not in str(caught.value) and caught.value.__cause__ is None
