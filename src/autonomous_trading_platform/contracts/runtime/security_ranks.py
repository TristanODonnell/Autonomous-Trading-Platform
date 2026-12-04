"""Contracts of the security ranks: each security's rank by a day's trading, on the
first session of each calendar month (the wider bench, step 2c).

A version is made of one securities version and nothing else: it is arithmetic on
bars already stored. What a rank is, is said where it is worked out
(``universe/services/security_ranks.py``).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``dataset_versions.metadata_json["dataset_lifecycle"]`` of a ranks version.
SECURITY_RANKS_LIFECYCLE = "security_ranks"
# ``dataset_versions.source`` of a ranks version.
SECURITY_RANKS_SOURCE = "security_ranks_build"

# created: written and registered. up_to_date: the newest registered version already
# holds these ranks. planned: worked out and counted, nothing written. refused: not made.
SecurityRanksStatus = Literal["created", "up_to_date", "planned", "refused"]


class SecurityRanksReport(BaseModel):
    """What a build worked out, in counts."""

    securities: int = 0
    bars_read: int = 0
    sessions: int = 0
    first_session: date | None = None
    last_session: date | None = None
    rank_days: int = 0
    first_rank_day: date | None = None
    last_rank_day: date | None = None
    # Sessions a rank reads: the fewest and the most over the rank days.
    window_sessions_fewest: int = 0
    window_sessions_most: int = 0
    # One row per rank day and security that has a rank on it.
    rows: int = 0
    # Securities with a rank on a rank day: the fewest and the most over the rank days.
    ranked_fewest: int = 0
    ranked_most: int = 0
    # Securities with a rank on some rank day, and with none on any.
    securities_ever_ranked: int = 0
    securities_never_ranked: int = 0


class SecurityRanksBuildResult(BaseModel):
    status: SecurityRanksStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    # The securities version the ranks are of.
    securities: str | None = None
    # Calendar months of sessions a rank reads.
    months_before: int | None = None
    content_hash: str | None = None
    report: SecurityRanksReport | None = None
