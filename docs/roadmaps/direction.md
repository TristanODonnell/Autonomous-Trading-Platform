# Direction: where we are and what is next

Started 2026-11-30 with the user, after the signal screen's last run. **This page is the
front door.** It holds the goal, the state in a few lines, and one board of work, easiest
first. It stays short: numbers, reasons and history live in the documents it points to.

| For | Read |
|---|---|
| Why a step matters: the levers, the milestones, what "working" means | `strategy-quality-roadmap.md` |
| What research ran and what it found (the results log) | `research-generation-plan.md` |
| Box A and Box B, the weekly scorecard, go-live | `pre-launch-deployment-plan.md` |
| The multi-strategy portfolio, the bench, the review | `portfolio-rotation-plan.md` |

## The goal

A platform that runs a real, tested portfolio from end to end, safely, on paper first; and
a research process that says honestly what it found.

## Where we are (2026-11-30)

- **The machine works.** The trading loop, the ledger, the safety layer, the deploys, and a
  research pipeline that finds a planted edge and rejects noise (milestone M1).
- **One box is empty: real strategies.** Box A runs the placeholder strategies of the
  deployment tests (the user, 2026-11-30). Every baseline strategy lost on unseen data.
- **What research settled.** Rules that read only the daily price (momentum, reversal,
  volatility, stretch), alone and as one score, show no edge of 5% a year or more over the
  average stock in nine years. The last run measured 2 to 3% a year, which nine years
  cannot tell from luck. That chapter is closed: the score is not run again.
- **Why that is not a dead end.** A few percent a year is what such rules are known to
  give a book that only buys. Funds make more of the same edge by selling short, borrowing
  and holding thousands of names; none of the three makes an edge where there is none.
- **The knot.** Deployment's automatic switches wait for a strategy that beats buy and
  hold on unseen data (pre-launch 7.1b), and research looked for one in price-only data.
  Go-live itself is not gated on it.

## The direction: two lanes (proposed 2026-11-30, not yet decided)

- **Lane 1, a real portfolio for Box A** that does not wait for research to find an edge.
  Funds across kinds of asset (stocks, bonds, gold), a simple trend rule, sizing that
  balances risk. It rests on decades of published evidence, not on our nine years. Its aim
  is to hold up better than buy and hold in bad markets; it lags in strong bull runs.
  **Sized by N2: medium to large, not the "small to medium" first said.** Five changes,
  two of them in live code (sizing, the universe).
- **Lane 2, the research bet.** Information beside the price, starting with earnings
  announcements: a reason written first, tested once, measured both buy-only and hedged.

## The board

Easiest first. A row moves when its state changes, and each change gets a line in the log.

### Now (read-only, hours each)

| # | Step | Why | Needs | State |
|---|---|---|---|---|
| N1 | Is the IEX feed hurting the 5-minute results? A read-only look at SIP 5-minute bars, on B | Asked by the user 2026-11-29 and never measured. It also says what the paid data plan would buy. At daily horizons the feed is not the reason (measured) | The user's go-ahead ("Yes, run it") | ✅ run 2026-12-01 UTC: **it costs bars, not prices.** IEX gives the platform 80% of the five-minute bars, SIP 99.8%. 13 of 22 names keep 91% or more; nine lose 16 to 85% (COST keeps 15%, DIA 17%, TLT 39%), and at those most "five-minute returns" run over missing bars. Where both feeds have the bar, the closes are a middle 0.6 bp apart. The free plan serves SIP history, so research could read it; trading on it live needs the paid plan. Research plan, section 5, "The five-minute SIP look" |
| N2 | List what in the code assumes 5-minute bars | Anything that decides once a day needs it (strategy roadmap, Phase A, open question) | Nothing: reading only | ✅ done 2026-11-30: the loop is not the obstacle (a strategy can act once a day inside it; no signal means hold). For a portfolio of funds five things are: a strategy sees one name at a time; a long look-back probably gets too few bars live; the names come from a monthly screener, not a list; a sleeve is split over the whole universe; the admission filters expect many trades. Strategy roadmap, section 3 |
| N3 | Commit the write-up of the last run and this page | Housekeeping | The user's word | 🟡 committed on the laptop 2026-11-30 ("Commit only, no push"); the push goes with N4, the first piece of implementation (the user, 2026-11-30) |
| N4 | **First piece built:** a live strategy can look back more than four sessions | Found by N2 and confirmed in the code: the window a strategy's history is read from counted sessions as calendar days. A look-back of 15 sessions or more never had its bars, and the strategy never signalled, without a log line. Every slower rule on this board needs it | The user's choice ("Look-back fix first") | ✅ built 2026-11-30: one function, held to the exchange calendar from 2006 on (short on no trading day from 5 to 252 sessions; before, on every day from 15 up). Look-backs of up to four sessions are untouched, which is every strategy registered today. Left: names with missing bars, and the cost of a year of 5-minute bars. Strategy roadmap, section 3, point 2 |

### Next

**Lane 1: a real portfolio for Box A**

| # | Step | Needs | State |
|---|---|---|---|
| L1.1 | Decide what "working" means for a diversified portfolio. The roadmap's definition (beats buy and hold of its own names, on unseen data) is written for stock picking | The user's decision | ⚪ |
| L1.2 | Choose the funds; find their daily history and how far back it goes | Read-only scouting, then a decision | ⚪ |
| L1.3 | Write the rule down before it is tested: the trend rule, the sizing, the reason for each | With the user | ⚪ |
| L1.4 | A kind of strategy that decides once a day inside the 5-minute loop, reading a daily view of the bars (N4: a year of 5-minute bars costs about 15 seconds a tick). Not daily-bar simulation: that stays switched off (research plan, section 4), and N2 found it is not needed | A medium build | ⚪ |
| L1.5 | N2's other obstacles, each its own change: a fixed list of funds in the live and the research universe; a sleeve sized over the strategy's own names; admission filters for a rule that trades seldom; enough history of the funds. The look-back window is done (N4) | Medium to large in all | ⚪ |
| L1.6 | Through the pipeline and the bench, then onto Box A in place of the placeholders | L1.1 to L1.5 | ⚪ |

**From N1: the direct test of the feed**

| # | Step | Needs | State |
|---|---|---|---|
| F1 | The 5-minute signal screen again, on SIP bars (on IEX bars its 720 tests found nothing). Says whether whole bars change the 5-minute picture, and so what the paid data plan would buy | The user's decision. Sized 2026-11-30 as three pieces, not one: the feed recorded on every bar dataset so two feeds cannot be mixed (also needed for the feed switch); the reading rule's words for the other feed; then the pull of 18 months and the run | ⚪ after N4 (the user, 2026-11-30) |

**Lane 2: the research bet**

| # | Step | Needs | State |
|---|---|---|---|
| L2.1 | Find where earnings dates come from for free, and how clean they are | Read-only scouting | ⚪ |
| L2.2 | An earnings dataset that records the day each number became known, versioned like the bars | L2.1; a medium build | ⚪ |
| L2.3 | Declare the test before it is read: the rule and its reason, buy-only and hedged, shared movement beyond the market's taken off, what the test could see worked out first | With the user | ⚪ |
| L2.4 | Run it once and read it by the rule | The user's go-ahead | ⚪ |

### Later (each waits for its trigger)

| Item | Trigger |
|---|---|
| Live looks further back for a name with missing bars, as research does since R17 (today it gets no context; N4 left it so). A choice, since it changes which names a strategy trades | The first real strategy with a look-back over four sessions heads for Box A |
| A log line when a strategy gets no context for a name (today the name is skipped silently, which hid N4's fault) | With the item above |
| Selling short, on paper (the position ledger refuses a short today) | L2 shows the hedged side matters |
| Strategy generation, the search | An input shows an edge. Not on price-only inputs: it would search the ground the screens covered |
| More years of history (paid; free daily bars start in 2016) | A candidate edge of 2 to 3% a year worth confirming |
| Value and quality rules (company financials) | L2.2's dataset exists |
| Tuning the mix across live strategies | Two or three real strategies on Box A |
| The data-quality report (strategy roadmap, T2) and the known data points: DOW's missing bars, the listed wrong bars, two thin sessions | Alongside L1.2 or L2.2, whichever pulls new data first |
| The run tear sheet (T1) and the live monitor (T4) | Strategy roadmap, section 8 |
| The feed switch to SIP | N1's answer; six weeks before go-live at the latest (pre-launch plan) |

### Not now

Options, futures, currencies, crypto. Borrowing to scale up.

## Decisions that are the user's

- [ ] The two lanes as the direction, side by side or one first.
- [x] N1: the go-ahead for the 5-minute feed check on B ("Yes, run it", 2026-11-30).
- [ ] F1: whether the 5-minute screen is run again on SIP bars.
- [ ] L1.1: what "working" means for a diversified portfolio; and whether Lane 1 is
      still wanted at its new size.
- [x] N3: the commit ("Commit only, no push", 2026-11-30).
- [x] The first piece of implementation: the look-back fix, N4 ("Look-back fix first",
      2026-11-30); the feed test F1 after it.
- [ ] The push and the PR, with N4.

## Closed chapters

| Chapter | Result | Where |
|---|---|---|
| Baseline strategies on 5-minute bars | Every survivor lost on unseen data | Research plan, section 5 |
| Signal screen, stage 1 (5-minute bars, IEX) | 0 of 720 tests pass | Research plan, section 5 |
| Signal screen, library v2 (daily bars, IEX then SIP, nine years) | 0 of 416; "could not tell" | Research plan, section 5 |
| Signal screen, library v3 (one score of four ideas) | No finding; 2 to 3% a year measured, not told from luck | Research plan, section 5, "Library v3's one run: the result" |

## Log

| Date | What |
|---|---|
| 2026-11-30 | Page started with the user after library v3's run: the state, the two lanes (proposed), the board. N2 started |
| 2026-11-30 | N2 done: five obstacles for a portfolio of funds, Lane 1 re-sized to medium to large. N1 run on B on the user's go-ahead: the feed costs bars, not prices. F1 added |
| 2026-11-30 | N4 built, the first piece of implementation (the user's choice): the live look-back window, N2's second obstacle, confirmed, measured and repaired. F1 sized as three pieces |
