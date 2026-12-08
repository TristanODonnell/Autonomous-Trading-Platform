"""The dividend dates of every security, read from the security dividends (the wider
bench, piece 3).

A test reads dividend dates: the days a name went ex-dividend (``predicted_month.py``).
On the 500 they are a table of their own, read a ticker at a time
(``dividend_dates.py``). On the wider bench that work is already done: the security
dividends hold a row per security and day with a verdict, each record sorted to the
security that paid it (``security_dividends.py``). This says which of those rows are a
dividend date of the security. Nothing is read or written here.

**The rule.**

- *A day read as the security's dividend is a date, as it stands*: confirmed, price
  only, too small. A special keeps its mark, and a test does not read it.
- *Another security's step that leaves a step is a date* (``leaves_a_step``). The step
  is more than the payer's own of that day, so the security went ex-dividend the same
  day. The adjusted pair keeps that rest in the price as the security's own dividend,
  and here it is the date of it. It is read as price only, since the table ties no
  record to the rest: its part is the rest of the step, its allowance the two
  allowances added, and it has no cash, no record and no mark of a special. A rest of a
  split's size (``LARGEST_DIVIDEND_STEP``) is not a dividend and is no date.
- *Nothing else is a date*: a record that disagrees, and another security's step of
  the payer's own size.

**What it leaves out**, counted on the worker's table (research plan, "the dividend
dates of the wider history: the design look"). Six days a security's own record
disagrees because another security's dividend sits in the same step: the record fits
once that step is out, and the adjusted pair leaves the step in the price there too.
And dividends too small to tell that lie outside the stretch the sorting gave their
security: they have no row to read.

A bench gives each security a name of its own. The dates a test reads on a bench are
these rows under those names.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from autonomous_trading_platform.research.event_test.dividend_dates import (
    COLUMNS,
    CONFIRMED,
    DISAGREES,
    LARGEST_DIVIDEND_STEP,
    PRICE_ONLY,
    TOO_SMALL,
)
from autonomous_trading_platform.research.event_test.security_dividends import (
    ANOTHER_SECURITY,
    DIVIDENDS,
    leaves_a_step,
    owner_steps,
    rest_of_a_step,
)

# Whether a date is the rest of another security's step (the rule's second point).
STEP_LEFT = "step_left"
# A security's dates: the dividend dates' columns with the security in the ticker's
# place, and ``STEP_LEFT``.
DATE_COLUMNS = ["security_id", *[name for name in COLUMNS if name != "symbol"], STEP_LEFT]


def security_dividend_dates(rows: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """The dividend dates of every security, and counts of what the rows were read as.

    ``rows``: the security dividends, one row a security and day in that order (a
    version's table as pandas gives it: ``SECURITY_DIVIDENDS_SCHEMA``'s columns).

    Returns the dates in the same order, with ``DATE_COLUMNS``, and the counts:
    ``rows``; ``dates`` and how many of them are ``confirmed``, ``price_only`` and
    ``too_small``; ``steps_left`` (dates that are the rest of another security's step,
    counted in ``price_only`` too); ``special`` (dates a test does not read);
    ``securities`` with a date; and what is no date, ``disagrees``,
    ``anothers_steps`` and ``steps_left_of_a_splits_size``.

    Raises ValueError when a security and day is there twice or the rows are out of
    order.
    """
    ids = rows["security_id"].to_numpy(dtype=np.int64)
    sessions = rows["session"].to_numpy(dtype=object)
    days = pd.to_datetime(rows["session"]).to_numpy().astype("datetime64[D]").astype(np.int64)
    verdicts = rows["verdict"].to_numpy(dtype=object)
    parts = rows["part"].to_numpy(dtype=np.float64)
    allowances = rows["allowance"].to_numpy(dtype=np.float64)
    owners = pd.to_numeric(rows["owner_id"], errors="coerce").fillna(-1).to_numpy(dtype=np.int64)
    carried = np.array([verdict == ANOTHER_SECURITY for verdict in verdicts], dtype=bool)
    own = np.array([verdict in DIVIDENDS for verdict in verdicts], dtype=bool)

    owner_part, owner_allowance = owner_steps(ids, days, parts, allowances, owners, carried)
    more = carried & np.asarray(
        leaves_a_step(parts, allowances, owner_part, owner_allowance), dtype=bool
    )
    with np.errstate(invalid="ignore"):
        rest = rest_of_a_step(parts, owner_part)
        of_a_dividends_size = rest < LARGEST_DIVIDEND_STEP
    left = more & of_a_dividends_size
    keep = own | left

    special = np.array(
        [None if pd.isna(value) else bool(value) for value in rows["special"]], dtype=object
    )
    special[left] = None
    cash = pd.to_numeric(rows["cash"], errors="coerce").to_numpy(dtype=np.float64)
    dates = pd.DataFrame(
        {
            "security_id": ids[keep],
            "session": sessions[keep],
            "verdict": np.where(left, PRICE_ONLY, verdicts)[keep],
            "part": np.where(left, rest, parts)[keep],
            "allowance": np.where(left, allowances + owner_allowance, allowances)[keep],
            "close_before": rows["close_before"].to_numpy(dtype=np.float64)[keep],
            "cash": np.where(left, np.nan, cash)[keep],
            "records": np.where(left, 0, rows["records"].to_numpy(dtype=np.int64))[keep],
            # True, False or None, kept as they are (``read_dividend_dates`` does so too).
            "special": pd.Series(special[keep], dtype=object),
            STEP_LEFT: left[keep],
        },
        columns=DATE_COLUMNS,
    )
    said = dates["verdict"].to_numpy(dtype=object)
    counts = {
        "rows": len(rows),
        "dates": len(dates),
        CONFIRMED: int((said == CONFIRMED).sum()),
        PRICE_ONLY: int((said == PRICE_ONLY).sum()),
        TOO_SMALL: int((said == TOO_SMALL).sum()),
        "steps_left": int(left.sum()),
        "special": int(sum(value is True for value in dates["special"])),
        "securities": int(len(np.unique(ids[keep]))),
        DISAGREES: int(sum(verdict == DISAGREES for verdict in verdicts)),
        "anothers_steps": int((carried & ~left).sum()),
        "steps_left_of_a_splits_size": int((more & ~left).sum()),
    }
    return dates, counts
