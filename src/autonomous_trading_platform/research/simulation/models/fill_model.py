from __future__ import annotations

import enum
from dataclasses import dataclass, field


class MarketFillPolicy(enum.StrEnum):
    CURRENT_CLOSE = "current_close"
    NEXT_OPEN = "next_open"


class StochasticDrawMode(enum.StrEnum):
    """Where a random fill decision (rejection, touch, partial fill) gets its draw.

    POSITIONAL: one stream for the run, read in the order the orders are handed in.
    The behaviour since the random settings were added, and the default. An order's
    draws depend on how many orders came before it, so on which other symbols are
    in the run.

    KEYED: each decision has its own draw, from the run's seed, the order (strategy,
    symbol, side, the time it was decided, its slice), the bar it is tried on and the
    kind of decision. One symbol's fills do not depend on the other symbols in the
    run, nor on the order the orders arrive in (backlog [7.5 #1], research plan R8).

    The two give different fills for the same seed. Which one random-fill research
    should use is a decision to take before a random setting is first switched on.
    """

    POSITIONAL = "positional"
    KEYED = "keyed"


@dataclass(slots=True)
class SimulatedFillModelConfig:
    market_fill_policy: MarketFillPolicy = MarketFillPolicy.CURRENT_CLOSE
    # Number of bars to wait before filling a market order.
    # latency_bars=0 → same-bar close execution (no delay).
    # latency_bars=1 → next-bar open execution (recommended for realism; removes look-ahead bias).
    # latency_bars=N → fill at bar N+latency_bars open.
    latency_bars: int = 0
    # Maximum fraction of bar volume that may be filled in a single bar (R-04).
    # None → no cap (legacy behavior, unlimited liquidity assumption).
    # 0.10 → at most 10% of bar volume per bar; remainder carries forward to future bars.
    # Must be > 0 and <= 1.0 when set.
    max_volume_participation_rate: float | None = field(default=None)
    # Probability that executable quantity results in only a partial fill (F-01).
    # None → disabled; all executable quantity fills deterministically (R-04 behavior).
    # 0.30 → 30% chance that execution only partially completes; remainder carries forward.
    # Applied AFTER participation cap computation. Must be > 0 and <= 1.0 when set.
    partial_fill_probability: float | None = field(default=None)
    # Fill-size fraction bounds when partial_fill_probability triggers a partial fill.
    # Actual fill = floor(executable_qty * sampled_fraction),
    # where sampled_fraction ∈ [partial_fill_min_fraction, partial_fill_max_fraction].
    # Must satisfy 0 < min_fraction < max_fraction <= 1.0.
    partial_fill_min_fraction: float = field(default=0.10)
    partial_fill_max_fraction: float = field(default=0.75)
    # Queue-position uncertainty for intrabar limit-order touches (R-07).
    # None → legacy behavior; every price touch fills deterministically (no gate).
    # 0.50 → 50% chance the intrabar touch results in a fill; remainder carries forward.
    # Applied ONLY to intrabar touches (bar.low/high reaches limit_price but bar.open
    # does not gap through). Gap-open fills are always eligible and bypass this gate.
    # Must be > 0 and <= 1.0 when set.
    fill_probability_on_touch: float | None = field(default=None)
    # Probability that any order is rejected before execution (F-02).
    # None → disabled; no stochastic rejections (legacy behavior).
    # 0.05 → 5% of eligible orders are rejected (no fill, no carry-forward).
    # Applied BEFORE participation cap, partial fill probability, and limit eligibility.
    # Uses the same seeded RNG as other probabilistic features.
    # Must be > 0 and <= 1.0 when set.
    order_rejection_probability: float | None = field(default=None)
    # When True, limit orders that do not fill on the current bar expire (DAY semantics).
    # False → legacy behavior; eligible-but-unfilled limits carry forward to the next bar.
    # Applies to: touch-probability rejections and participation-capped zero-volume bars.
    # Does not affect partial fills — remainder of a partial fill still carries forward.
    # Not-price-eligible limits are always dropped regardless of this flag.
    expire_unfilled_limit_orders: bool = field(default=False)
    # How the three random settings above draw (see StochasticDrawMode). Read only
    # when one of them is set; with all three None nothing is drawn in either mode.
    stochastic_draw_mode: StochasticDrawMode = field(default=StochasticDrawMode.POSITIONAL)

    def __post_init__(self) -> None:
        try:
            self.stochastic_draw_mode = StochasticDrawMode(self.stochastic_draw_mode)
        except ValueError:
            raise ValueError(
                "stochastic_draw_mode must be one of "
                f"{[mode.value for mode in StochasticDrawMode]}, got {self.stochastic_draw_mode!r}"
            ) from None
        if self.latency_bars < 0:
            raise ValueError(f"latency_bars must be >= 0, got {self.latency_bars}")
        if self.max_volume_participation_rate is not None:
            if self.max_volume_participation_rate <= 0:
                raise ValueError(
                    f"max_volume_participation_rate must be > 0, got {self.max_volume_participation_rate}"
                )
            if self.max_volume_participation_rate > 1.0:
                raise ValueError(
                    f"max_volume_participation_rate must be <= 1.0, got {self.max_volume_participation_rate}"
                )
        if self.partial_fill_probability is not None and (
            self.partial_fill_probability <= 0 or self.partial_fill_probability > 1.0
        ):
            raise ValueError(
                f"partial_fill_probability must be > 0 and <= 1.0, got {self.partial_fill_probability}"
            )
        if self.partial_fill_min_fraction <= 0:
            raise ValueError(
                f"partial_fill_min_fraction must be > 0, got {self.partial_fill_min_fraction}"
            )
        if self.partial_fill_max_fraction > 1.0:
            raise ValueError(
                f"partial_fill_max_fraction must be <= 1.0, got {self.partial_fill_max_fraction}"
            )
        if self.partial_fill_min_fraction >= self.partial_fill_max_fraction:
            raise ValueError(
                f"partial_fill_min_fraction ({self.partial_fill_min_fraction}) must be "
                f"< partial_fill_max_fraction ({self.partial_fill_max_fraction})"
            )
        if self.fill_probability_on_touch is not None and (
            self.fill_probability_on_touch <= 0 or self.fill_probability_on_touch > 1.0
        ):
            raise ValueError(
                f"fill_probability_on_touch must be > 0 and <= 1.0, got {self.fill_probability_on_touch}"
            )
        if self.order_rejection_probability is not None and (
            self.order_rejection_probability <= 0 or self.order_rejection_probability > 1.0
        ):
            raise ValueError(
                f"order_rejection_probability must be > 0 and <= 1.0, got {self.order_rejection_probability}"
            )
