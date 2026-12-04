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
- **The first idea from published research is read (2026-12-02).** The dividend month,
  run once on the event test: no edge above 0.156% a month; 0.082% measured, not told
  from luck, and under a third of the size the paper published. Nothing is built on
  it. The event test that read it works on real data from end to end and serves the
  next ideas.
- **The second idea is read too (2026-12-02).** The earnings month: a stock earns more
  in a month its results are expected in (2007). Its dates come free from the SEC. Run
  once on the event test: no edge above 0.366% a month (4.4% a year); 0.147% measured,
  not told from luck, about a quarter of the size the paper published. Nothing is built
  on it. Two published ideas are read so far, with no finding in either.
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
  The ideas come from published research, one at a time (the idea list below), and each
  goes through the same stages (the idea pipeline on the board).

## The board

Easiest first. A row moves when its state changes, and each change gets a line in the log.

### Now (read-only, hours each)

| # | Step | Why | Needs | State |
|---|---|---|---|---|
| N1 | Is the IEX feed hurting the 5-minute results? A read-only look at SIP 5-minute bars, on B | Asked by the user 2026-11-29 and never measured. It also says what the paid data plan would buy. At daily horizons the feed is not the reason (measured) | The user's go-ahead ("Yes, run it") | ✅ run 2026-12-01 UTC: **it costs bars, not prices.** IEX gives the platform 80% of the five-minute bars, SIP 99.8%. 13 of 22 names keep 91% or more; nine lose 16 to 85% (COST keeps 15%, DIA 17%, TLT 39%), and at those most "five-minute returns" run over missing bars. Where both feeds have the bar, the closes are a middle 0.6 bp apart. The free plan serves SIP history, so research could read it; trading on it live needs the paid plan. Research plan, section 5, "The five-minute SIP look" |
| N2 | List what in the code assumes 5-minute bars | Anything that decides once a day needs it (strategy roadmap, Phase A, open question) | Nothing: reading only | ✅ done 2026-11-30: the loop is not the obstacle (a strategy can act once a day inside it; no signal means hold). For a portfolio of funds five things are: a strategy sees one name at a time; a long look-back probably gets too few bars live; the names come from a monthly screener, not a list; a sleeve is split over the whole universe; the admission filters expect many trades. Strategy roadmap, section 3 |
| N3 | Commit the write-up of the last run and this page | Housekeeping | The user's word | ✅ merged with N4 as PR #220 (`b9a207785`) |
| N4 | **First piece built:** a live strategy can look back more than four sessions | Found by N2 and confirmed in the code: the window a strategy's history is read from counted sessions as calendar days. A look-back of 15 sessions or more never had its bars, and the strategy never signalled, without a log line. Every slower rule on this board needs it | The user's choice ("Look-back fix first") | ✅ built 2026-11-30, merged as PR #220, on A and B (verified 2026-12-01 03:05 UTC): one function, held to the exchange calendar from 2006 on (short on no trading day from 5 to 252 sessions; before, on every day from 15 up). Look-backs of up to four sessions are untouched, which is every strategy registered today. Left: names with missing bars, and the cost of a year of 5-minute bars. Strategy roadmap, section 3, point 2 |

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

**The idea pipeline: an idea in, a verdict out (new work, added 2026-11-30 with the user)**

It exists today for one shape of idea, "rank the names by a price reading": a declared
row with a fingerprint, what the run could see worked out first, a planted edge that
must be found, one run read by a rule fixed before it (`research/signal_screen`). These
rows make it general. The reason, the rule and the go-ahead for a run stay with a
person; the stages between them run by themselves.

| # | Step | Needs | State |
|---|---|---|---|
| P1 | The event test: "something happened to a company on a date; what follows?" Built on the screen's statistics, its reach and its planted-edge check. First use: dividend dates (idea 2). Three pieces, each with its finish line: **1** the dividend dates table (the table on B for all 734 names); **2** the test itself (it finds a planted edge and says what size of edge it could see); **3** idea 2 declared and run once (a bet: a verdict in % a year) | A medium build: nothing in the code tests events today | 🟢 all three pieces done 2026-12-02 UTC; the idea's verdict, no finding, closes this cell. Piece 1 ✅ done 2026-12-01 UTC: merged as PR #221, on A and B, and the table built on B (`dividend_dates_20261201T070040Z_a9b6ea54`): **16,677 dividend dates on member days, 578 tickers, about 1,600 a year, 98% confirmed by both sources**; rounding made no false date. **Piece 2 ✅ done 2026-12-01 UTC: merged as PR #222, on B (A's deploy of it was skipped by the market-hours freeze; A takes it with the next merge outside the freeze)**: the user chose "The published rule" (a stock is "on" for the month a dividend is predicted in, against the other payers); on made-up prices at real size a planted edge is found as often as the arithmetic says (15 of 20 whole made-up markets, 16 expected; 2 of 20 with nothing planted, 2 expected). **Its finish line, the reach on B's real bars, run on the user's go-ahead ("Run it now"): a run would find the dividend month four times in five at 1.9% a year (0.16% a month)**, two to three times sharper than library v3's score, before costs; a planted drift is found as often as the arithmetic says; no result of the idea was read. Found, and counted on B with only counts of dates read out ("Count hits, then the paper"): **four predicted months in five hold a dividend (78.8%)**, and the misses are ex-dates wandering across a month border, so the test is thinned by about a fifth. **Piece 3, 2026-12-01**: the paper read in full (our declared rule is the paper's rule for a dividend of unknown frequency; the size against the other payers is 0.28% a month weighted by size, 0.37% with every stock the same weight); **the card confirmed and the rule its result is read by adopted by the user**, before any result was read; what trading the baskets costs counted on B (2.97 bp a month at 1 bp a trade); the code for the one run (`atp research event-test --run`) merged as PR #224, on A and B. **Piece 3 ✅ done 2026-12-02 UTC: run once on B on the user's go-ahead, after a rehearsal on a placebo that read luck. No finding: "no edge above 1.88% a year (0.156% a month); a smaller one could not be told". Measured 0.99% a year (0.082% a month), p = 0.13, under a third of the paper's size.** Nothing is built on the idea as declared, and it is not run again. The event test stays, for ideas 5 and 6. Research plan, section 5, "The dividend month's one run: the result" |
| P2 | An idea as a card, not code: the idea, its reason, the rule and the data, locked with a fingerprint before the run | With P1 | 🟡 started inside P1's piece 2: the dividend month is a card with a fingerprint over every field, declared "measured only" (what a run could see: yes; a run: refused). Done for this one idea with piece 3 (2026-12-02): the card was confirmed by the user, its fingerprint is held in the code, and the run refused any other card or setting. 2026-12-02: a second card, the earnings month, reads another kind of dates through the same card; a field added later leaves an old card's fingerprint as it was. That card was measured first, confirmed by the user and run once. Still to do: a card as data and not a Python file, and a second kind of rule (the days after an event) |
| P3 | Attempts counted by the system: every idea run is recorded, and the bar rises with the count. Without it, easy testing turns into trying everything | With P2 | ⚪ not built. Counted by hand so far: two ideas run on the event test (the dividend month and the earnings month, both 2026-12-02), no finding in either. Two looks at 10% each make it 19% that one passes by luck alone; neither passed |
| P4 | One command that runs the stages in order and stops at the first that fails: the card, the data check, what the run could see, the planted edge, the one run, the count, the hand-off to the research pipeline | P1 to P3 | ⚪ |
| P5 | A wider bench for every idea: more names than the S&P 500's 500, in the same years (new work, the user's go 2026-12-02). The names of companies by date, dead ones included, from the SEC's quarterly files; their bars from the data plan; the wider set is the N most traded on each date. Four pieces: **1** the company list; **2** the wider daily history and who is in on which date; **3** the dividend and earnings dates on it; **4** what a run of each idea already read could see on the names never read, then a card each | A medium to large build, in pieces | 🟡 the look done 2026-12-02: a free route is found. One of the SEC's quarterly files names 471 of 504 S&P 500 members by ticker, and 30 of 32 dead tickers the data plan's own list leaves out; bars for dead companies come back when the ticker is known. **Piece 1 done 2026-12-03:** the company list is on B (`listed_companies_20261203T015730Z_4bb4a6bf`: 14,360 tickers, 12,277 companies). It names 98% of the S&P 500's members in every year, and 105 of the 111 dead tickers of our history (63 of the 65 the data plan's own list leaves out). Piece 2 (the wider daily history) designed 2026-12-03 from three read-only looks on B: asking is cheap (about 37 million bars, under an hour), but the provider's answer has to be checked (it joins unrelated companies under one ticker and fills the days between with bars of no volume, and a file's letters are often not the company's ticker), so the history gets a build of its own in steps (three at first; four since 2026-12-04). **Step 2a, the pull, done 2026-12-03** (PR #229): `bar_lookups_20261203T215643Z_5a0c5208` on B, 36,465 lookups, 43.3 million bars, 38 minutes, no request failed. **Step 2b, the securities, done 2026-12-04 UTC** (PR #230): `securities_20261204T022552Z_5cc69d52` on B, 9,198 securities of 14.1 million bars; 725 of the present history's 734 tickers found in the stored table with every traded bar. Three rules were changed before the merge by what a first try on the real answers showed. **Step 2c, the ranks and the adjusted bars: design look done 2026-12-04 UTC**, read-only. The ranks agree with the S&P 500 (490 or more of its members in the top 1,000 on every day shown) and the adjusted closes with the present history (100 of 100 sampled securities). It is built in three parts (two at first; the making was split on 2026-12-04): **the first, the pull of adjusted bars, done on B 2026-12-04** (PR #231): `bar_lookups_20261204T035219Z_7961e7ed`, 9,029 lookups, 14.5 million bars, 13 minutes, no request failed, read back with no fault; **the second, the ranks, done on B 2026-12-04** (PR #232): `security_ranks_20261204T051200Z_26b51208`, 122 rank days, 653,096 ranks, read back with no fault in what it holds (the file's rows lie out of rank order; the ranks' reader now puts them in order, PR #233, and the look run again on B with the deployed code shows no fault: the ranks are closed); the third (the adjusted pair beside the bars as traded) is to build: asked under a ticker, the provider's adjusted prices carry the dividends of every company that used those letters (seen in 28 pairs of securities), which the member days kept out of the tests on the 500 and a bench cut by rank would read. **Its design look is done 2026-12-04**, read-only: a false step is the paying company's own ratio, and taking it out fits a second opinion on all 70 steps checked; but the 28 pairs are a floor (our data cannot see every other holder of the letters), so the making needs the dividend records, which are piece 3's pull. The user chose the records first (2026-12-04): that part of piece 3 moves before the adjusted pair. **The records' design look is done 2026-12-04**, read-only: asked by date with no ticker named the provider returns every record, and a dividend's cash over a security's own close tells whose it is in every known case of shared letters; the provider matches a window by the day it processed a record (days to weeks after the ex-date), so the end of a window is short of records unless more days are asked for. **Their pull is built 2026-12-04** on `research/wider-bench-dividend-records` (`atp datasets build-corporate-action-records`: every kind of record, stored as it came; 51 tests). To do: the pull on B, asking 90 days past the window's last day (the user's choice, 2026-12-04), then the sorting of records to securities, which gives the adjusted pair and the dividend dates. Who counts on a bench is chosen with the user when one is cut for the tests (step 2d, split off 2c). Research plan, top board, "The wider bench" |

**Lane 2: the research bet**

| # | Step | Needs | State |
|---|---|---|---|
| L2.1 | Find where earnings dates come from for free, and how clean they are | Read-only scouting | ✅ 2026-12-02: the SEC's filing lists, free, each announcement with the time it became public. 578 of 734 tickers matched; a ticker's year shows exactly four announcements 81% of the time. Research plan, section 5, "The earnings dates: what the SEC holds for our tickers" |
| L2.2 | An earnings dataset that records the day each number became known, versioned like the bars | L2.1; a medium build | ✅ 2026-12-02 UTC (`atp datasets build-earnings-dates`): merged as PR #226, on A and B, and the table built on B (`earnings_dates_20261202T220635Z_84479d70`): 24,314 announcements for 578 tickers, the look's counts to the number. The dates of the announcements, not the numbers in them |
| L2.3 | Declare the test before it is read, as an idea card (P2): the rule and its reason, buy-only and hedged, shared movement beyond the market's taken off, what the test could see worked out first | With the user | ✅ 2026-12-02 UTC: the earnings month (idea 6) is a card, measured first and then **confirmed by the user ("Confirm, go")**. What a run could see on B: found four times in five at 4.42% a year (1.75 bp a session), 59% of the published size; a pass alone needs 2.64% a year. Kept as they were: the floor of 20 names a basket (an eighth of the held sessions are not counted) and the level of 10%. Shared movement beyond the market's is not taken off. Research plan, section 5, "The earnings month: what a run could see on B" |
| L2.4 | Run it once on the event test (P1) and read it by the rule | The user's go-ahead | ✅ 2026-12-02 UTC, inside the user's word given with the card ("Confirm, go"): merged as PR #227, on A and B; on B a rehearsal on a placebo (it read luck, p = 0.32), then the one run. **No finding: "no edge above 4.42% a year (0.366% a month); a smaller one could not be told".** Measured 1.78% a year (0.147% a month), p = 0.19 against a level of 0.10, about a quarter of the paper's size. Nothing is built on the idea as declared, and it is not run again. Research plan, section 5, "The earnings month's one run: the result" |

### Later (each waits for its trigger)

| Item | Trigger |
|---|---|
| Live looks further back for a name with missing bars, as research does since R17 (today it gets no context; N4 left it so). A choice, since it changes which names a strategy trades | The first real strategy with a look-back over four sessions heads for Box A |
| A log line when a strategy gets no context for a name (today the name is skipped silently, which hid N4's fault) | With the item above |
| Selling short, on paper (the position ledger refuses a short today) | L2 shows the hedged side matters |
| Strategy generation, the search | An input shows an edge. Not on price-only inputs: it would search the ground the screens covered |
| More years of history (paid; free daily bars start on 2016-01-04, probed). Noted with the user 2026-12-02: wanted as a wider bench for every idea, after more names. What it is worth: 2005 to 2015 is about 2.2 times our data; with recent years weighted more (a half-life of ten years) unlimited history is worth about three times ours. Retail data with dead companies is priced at about $35 to $55 a month (vendors' pages, searched once). A university licence is for research only and is not what the platform is built on | After the wider-universe look: more names alone leave what a run can see above about 1.5% a year. Or: a candidate edge of 2 to 3% a year worth confirming |
| Value and quality rules (company financials) | L2.2's dataset exists |
| Tuning the mix across live strategies | Two or three real strategies on Box A |
| The data-quality report (strategy roadmap, T2) and the known data points: DOW's missing bars, the listed wrong bars, two thin sessions | Alongside L1.2 or L2.2, whichever pulls new data first |
| The run tear sheet (T1) and the live monitor (T4) | Strategy roadmap, section 8 |
| The feed switch to SIP | N1's answer; six weeks before go-live at the latest (pre-launch plan) |
| The telemetry's logging handler taken from `opentelemetry-instrumentation-logging`, and the cap on OpenTelemetry in `pyproject.toml` lifted. Capped below 1.46 on 2026-12-04: that release removed the handler `observability/telemetry.py` imports, and CI, which installs the newest of everything, could no longer import 49 test files. The boxes run the 1.41.0 that `requirements.txt` pins and were not touched. With it, a choice: whether CI installs the pinned `requirements.txt` the boxes run | The boxes' pins are next raised, or CI next breaks on a new release |

### Not now

Options, futures, currencies, crypto. Borrowing to scale up.

## The idea list

Brainstormed with the user 2026-11-30 from published research: each idea has a reason
(who is on the other side, and why they keep paying). Easiest first by the data it
needs. **Tested on our data so far: ideas 2 and 6 (2026-12-02, no finding in either).** Published effects are known to shrink by about
half once they are public, so half the textbook size is the fair expectation. The last
column is a judgement, not a measurement.

| # | Idea (first shown) | The reason | Needs | Judgement |
|---|---|---|---|---|
| 1 | Trend across kinds of asset (2007): hold a fund only while it is above its long-run average | Investors react slowly; large trends last | Daily history of about six funds | Aims at smaller losses, not higher returns; lags in strong bull runs. Lane 1 |
| 2 | The dividend month (2013): a stock does a little better in a month it pays a dividend | Buyers who want the income push the price before the payment | Dividend dates for every name from 2016. The store holds 280 for 24 names, none with its announcement date (the month is predicted from a name's own past payments). Checked on B 2026-12-01, twice: the price history we hold shows each dividend as a step on its date, and the free plan serves dividend records from 2016 (no announcement date in them). Together they give clean dates: in a sample of 60 names, 1,524 of 1,613 records are confirmed by the prices, about 7% of dividends show in prices only (the company changed ticker), and three reused tickers bring in another company's records. Research plan, "The provider's dividend records against the price steps" | Small, and partly given back afterwards. A cheap first use of P1. **Run once 2026-12-02: no finding. 0.08% a month measured, not told from luck, under a third of the published 0.28%. Closed** |
| 3 | Intraday momentum on SPY (2018): the first half hour's direction carries into the last | Hedging and rebalancing late in the day | 5-minute SPY bars (99.8% whole on IEX) | One bet a day; the cost of trading may take it |
| 4 | The turn of the month (1987): the market's return bunches around the month's end | Pay and pension money arriving | Daily prices | Twelve bets a year: our history can hardly judge it |
| 5 | Earnings drift (1968): after good news the price keeps rising for weeks | Investors react too little to news | Earnings dates; the day's jump in price can stand in for the surprise | The best documented. Weaker in large stocks than it was |
| 6 | The earnings month (2007): a stock does better in a month its results are expected in | An announcement draws attention, and small investors buy what catches their eye | The dates only; the month is known a year ahead | The paper reads it by the month, not the week: 0.61% a month published, weighted by size. Dates from the SEC; a run finds it four times in five if 59% of the published size is left. **Run once 2026-12-02: no finding. 0.15% a month measured, not told from luck, about a quarter of the published 0.62%. Closed.** The same dataset as 5 |
| 7 | Quality (2013): profitable, steady companies beat weak ones | Investors overpay for exciting companies that earn nothing | Company financials, dated by the day they became public | Works for a book that only buys. Slow |
| 8 | Value (1992): cheap stocks beat dear ones | Risk, or too much gloom | As 7 | Real over decades, with a drought of ten years |

- **Already covered by the screens, not to be repeated:** momentum, short-term reversal,
  low volatility and distance from an average on daily prices; the usual indicators at 5
  minutes.
- **Not open to us:** pairs (needs selling short), anything that needs speed, ideas that
  need paid analyst data.
- **Proposed, not decided:** three bets, then a stock-take. Earnings (5 and 6: one
  dataset, two tests, about 2,000 separate events a year, the breadth the price screens
  lacked; 6 read 2026-12-02, no finding; 5 not tested); trend across kinds of asset (1:
  also Box A's portfolio); the dividend month (2: it proves P1 before the earnings data
  is there; read 2026-12-02, no finding). So one bet is spent and the earnings bet is
  half spent. Ideas 2, 5 and 6 share P1.

## Decisions that are the user's

- [ ] The two lanes as the direction, side by side or one first.
- [x] N1: the go-ahead for the 5-minute feed check on B ("Yes, run it", 2026-11-30).
- [ ] F1: whether the 5-minute screen is run again on SIP bars.
- [ ] L1.1: what "working" means for a diversified portfolio; and whether Lane 1 is
      still wanted at its new size.
- [x] N3: the commit ("Commit only, no push", 2026-11-30).
- [x] The first piece of implementation: the look-back fix, N4 ("Look-back fix first",
      2026-11-30); the feed test F1 after it.
- [x] The push and the PR, with N4 (PR #220, merged 2026-11-30).
- [x] The idea list and the idea pipeline go on the board ("so we add this to the todo
      list", 2026-11-30).
- [ ] The three bets from the idea list, and a stock-take after three (proposed).
- [x] The order: the idea pipeline's event test (P1) next, before the feed test F1
      ("Event test", 2026-11-30: it serves three bets, and F1 is expected to answer
      "nothing").
- [x] The two read-only checks on B for the dividend dates ("Yes, run the check", "Ask
      the provider", 2026-12-01).
- [x] Where the dividend dates come from: both sources, and the prices lead ("Both,
      prices lead", 2026-12-01).
- [x] P1 piece 1: the commit and the push ("Commit and push", 2026-12-01).
- [x] P1 piece 1: the merge and the deploy ("merged and deployed"), and the one build
      on B ("Plan, then build", 2026-12-01).
- [x] FI's seven days on the leave-out list: withdrawn by the one who proposed it
      (2026-12-01). They are six years before FI is a member; nothing reads them.
- [ ] The dividend records of the window's last weeks (77 dates carry no amount): ask
      the provider past the window's end, keeping records by ex-date (proposed). Not
      needed for the dividend month: nothing there reads those weeks (found while
      building piece 2), so it can wait for an idea that reads amounts. Its cause is
      found (2026-12-04): the provider matches a window by the day it processed a
      record, days to weeks after the ex-date. The table of the 500 stays as it is;
      the same choice now comes up for the wider bench's pull (below).
- [x] P1 piece 2, what counts as the event: the published rule ("The published rule",
      2026-12-01). A stock is "on" for the calendar month a dividend is predicted in
      from its own past payments (one 3, 6, 9 or 12 months earlier), and is compared
      with the other dividend payers that month. Not chosen: the days before the
      predicted date (our own variant, more knobs); both together.
- [x] P1 piece 2: the commit and the push ("Commit and push", 2026-12-01).
- [x] P1 piece 2: the merge (PR #222), the deploy to B, and the reach on B's real bars
      ("Run it now", 2026-12-01; it read out no result of the idea).
- [x] Box A's deploy of PR #222: skipped by the market-hours freeze (merged 13:48 New
      York); A took it with PR #223's merge the same evening, outside the freeze
      (checked on the box, 2026-12-01 22:49 UTC).
- [x] P1 piece 3, how to start: the count of how often a predicted month holds a
      dividend, on B, then the paper ("Count hits, then the paper", 2026-12-01).
- [x] P1 piece 3: the paper as a file. It could not be fetched from here; the user
      downloaded the journal's version ("I'll download it", 2026-12-01) and it was read
      in full. The rule's lags, the size and the sample are now from the source.
- [x] P1 piece 3, the card's lags: 3, 6, 9 and 12 months for every payer, the paper's
      rule for a dividend of unknown frequency ("Keep 3, 6, 9, 12 for all", 2026-12-01).
- [x] P1 piece 3, the count of how much the baskets change each month, for the cost in
      the reading rule: run on B, read-only ("Run it now", 2026-12-01).
- [x] P1 piece 3, the level a result has to pass: 10%, as on the card ("Keep 10%",
      2026-12-01).
- [x] P1 piece 3, the rule the one result is read by: a finding passes at 10% and is
      above zero in each half of the sessions; no pass reads "no edge above" what the
      run could see ("Pass + both halves", 2026-12-01, before any result was read).
- [x] P1 piece 3, before any run: the idea's card (the rule in full, read from the
      paper) and the rule a result is read by, both confirmed by the user on
      2026-12-01 (the three answers above). At least 20 names a basket and a payer's
      twelve months stay as they were, said to the user with the reason.
- [x] P1 piece 3: the commit and the push of the code for the one run ("Commit and
      push now", 2026-12-01).
- [x] P1 piece 3: the merge and the deploy (PR #224, `27b07360b`; "we merged and
      deployed", 2026-12-02 UTC). On A and B, outside the freeze, checked on the boxes.
- [x] P1 piece 3: the rehearsal on B on a placebo ("you have my approval", 2026-12-02
      UTC; no result of the idea was read). It held to the letter the months, the
      sessions and the names held (111, 2,316 and 559) and read luck (p = 0.41). A
      placebo has baskets of its own, so its reach and its cost were near the measured
      ones and not equal.
- [x] P1 piece 3: the one run on B, read by the adopted rule ("Run it now", 2026-12-02
      UTC). Before any result was worked out the reach was worked out again and said
      what it said on 2026-12-01 (found four times in five at 1.88% a year); the run
      said that again, and 2.97 bp a month to trade the two baskets. **No finding.**
- [x] What comes after the dividend month: the earnings month (idea 6), its dates from
      the SEC, on the user's go for the look and the build ("usual email, go",
      2026-12-02 UTC).
- [x] The earnings month's table on B, and what a run could see (2026-12-02 UTC,
      inside "usual email, go"): found four times in five at 4.42% a year, 59% of the
      published size. Found on the way: the report's figure "a month" reads low when
      months are not counted (0.324% printed, 0.366% in a counted month).
- [x] The earnings month's card confirmed by the user with what a run could see in
      hand ("Confirm, go", 2026-12-02 UTC): the floor of 20 names a basket and the
      level of 10% kept, read by the dividend month's rule. The same word covers the
      rehearsal on a placebo and the one run. The figure "a month" repaired with it.
- [x] The earnings month: the rehearsal on a placebo on B, then the one run, read by
      the adopted rule (inside "Confirm, go"; PR #227 on A and B, 2026-12-02 UTC). The
      reach was worked out again before each and said what it said (found four times in
      five at 4.42% a year). The rehearsal read luck (p = 0.32). **No finding.**
- [x] What comes after the earnings month: **a wider bench before another idea** (the
      user, 2026-12-02, after their questions on the result: "lets move forward with
      the plan for searching and implementing this wider names list"). The same wall
      was hit three times (the price score, the dividend month, the earnings month):
      edges of 1 to 2% a year are plausible in large companies, and one idea of that
      size cannot be told from luck on nine years of 500 names. More names first (up to
      four times the data, in the same years, on names never read), more years after
      (Later list). Prices for more names are on the free plan, dead companies' too
      when the ticker is known. Missing: a list by date of companies outside the S&P
      500 that includes the dead ones (the plan's own list leaves them out). The look
      found a free one the same evening: the SEC's quarterly files (board, P5). Not
      decided, and waiting: earnings drift (idea 5) and the trend bet (idea 1).
- [x] The wider bench, what is built after the ranks: **the dividend records first**
      ("Dividend records first", 2026-12-04). The bars cannot say whose a step in the
      adjusted prices is; a record can. So the pull of records moves up from piece 3,
      before the adjusted pair.
- [x] The wider bench's pull of records: **90 days** past the window's last day
      (2026-05-15) are also asked for ("90 days further", 2026-12-04). None: about half the dividends of the last four
      weeks come back without a record. 60 or 90 days: nearly all come back (380 and
      384 of 384 in a test on an earlier date); the request then covers what the
      provider processed in the holdout's weeks, and a record of a day in the holdout
      is dropped before anything is stored.

## Closed chapters

| Chapter | Result | Where |
|---|---|---|
| Baseline strategies on 5-minute bars | Every survivor lost on unseen data | Research plan, section 5 |
| Signal screen, stage 1 (5-minute bars, IEX) | 0 of 720 tests pass | Research plan, section 5 |
| Signal screen, library v2 (daily bars, IEX then SIP, nine years) | 0 of 416; "could not tell" | Research plan, section 5 |
| Signal screen, library v3 (one score of four ideas) | No finding; 2 to 3% a year measured, not told from luck | Research plan, section 5, "Library v3's one run: the result" |
| The dividend month (idea 2), run once on the event test | No finding: no edge above 0.156% a month; 0.082% measured, not told from luck, under a third of the published size | Research plan, section 5, "The dividend month's one run: the result" |
| The earnings month (idea 6), run once on the event test | No finding: no edge above 0.366% a month; 0.147% measured, not told from luck, about a quarter of the published size | Research plan, section 5, "The earnings month's one run: the result" |

## Log

| Date | What |
|---|---|
| 2026-11-30 | Page started with the user after library v3's run: the state, the two lanes (proposed), the board. N2 started |
| 2026-11-30 | N2 done: five obstacles for a portfolio of funds, Lane 1 re-sized to medium to large. N1 run on B on the user's go-ahead: the feed costs bars, not prices. F1 added |
| 2026-11-30 | N4 built, the first piece of implementation (the user's choice): the live look-back window, N2's second obstacle, confirmed, measured and repaired. F1 sized as three pieces |
| 2026-11-30 | N3 and N4 merged as PR #220, on A and B. With the user: what successful quants did (small edges, many separate bets, a reason first, hedged, years), so ideas now come one at a time from published research. The idea list (eight ideas) and the idea pipeline (P1 to P4) added. Proposed, not decided: three bets, and P1 before F1 |
| 2026-12-01 | P1 chosen as the next piece ("Event test"). Scouted: the screen's core statistic takes plain tables, so the event test reuses it; the store holds 280 dividends for 24 names. Read-only check on B on the user's go-ahead: the dividend dates are in the price history we hold, on the day, with rounding to deal with |
| 2026-12-01 | Second read-only check on B ("Ask the provider"): the free plan serves dividend records from 2016; records and price steps agree where a ticker had one owner; rounding explains all the noise once the allowance is set date by date. Found on the way: FI's restated closes carry another company's dividends (seven days, 2016 and 2017) |
| 2026-12-01 | Decided: both sources, and the prices lead. P1 piece 1 built on the laptop: the dividend dates of a daily history as a versioned table, each date read as confirmed, price only, too small or disagreeing. Committed and pushed on `research/event-test-dividend-dates` on the user's word; the merge and the build on B are theirs |
| 2026-12-01 | P1 piece 1 done: merged as PR #221, on A and B; the table built on B on the user's go-ahead. 16,677 dividend dates on member days, 98% confirmed by both sources; rounding made no false date. Found: the window's last weeks come back without records (77 dates without an amount); FI's seven days are not read by anything (proposal withdrawn) |
| 2026-12-01 | P1 piece 2 built on the laptop: the user chose "The published rule"; the two baskets a month, the gap between them, its luck, the placebo, the idea's card and the command `atp research event-test --reach`, which reads out no result of the idea. 74 tests; 47 rules weakened one at a time, each caught. On made-up prices at real size a planted edge is found as often as the arithmetic says. Found: what a run could see is blind to which way the gap points, not quite to its size. Committed and pushed on `research/event-test-dividend-month` on the user's word; the merge, the deploy and the reach on B, its finish line, are theirs |
| 2026-12-01 | P1 piece 2 done: merged as PR #222, on B (A's deploy skipped by the market-hours freeze). The reach run on B on the user's go-ahead, 26 seconds: a run would find the dividend month four times in five at 1.9% a year (0.16% a month), a pass alone needs 1.1%; planted on 40 placebos, a drift is found as often as the arithmetic says. Summaries of the paper put the published size near 0.4% a month, so the test sees the idea if two fifths of it is left. Found: names are predicted in two fifths of their months, not a third. Before costs. No result of the idea was read |
| 2026-12-01 | P1 piece 3 started ("Count hits, then the paper"). Read-only count on B, 15 seconds, on the reach's own baskets, only counts of dates read out: of the predicted name-months 78.8% had a dividend, of the others 1.1%, and 98.0% of dividend months were predicted. 87% of the misses had the dividend a month before or after: ex-dates wander across month borders. Names paying once or twice a year are 4% of the holdings. So the gap a run measures is about 78% of an effect that sits in the true dividend months. Three other ways to predict counted beside it; the decision ("The published rule") stands until the paper is read. The paper itself could not be fetched (a paywall; the free copies refuse automated readers, and neither was worked around): the abstract and the authors' later paper were read, which confirm the comparison and a rise before the ex-day with a fall after it. The rule's lags and the size stay unconfirmed until a person downloads the paper |
| 2026-12-01 | Results merged as PR #223, on A and B (A took PR #222 with it). The user downloaded the paper (the journal's version) and it was read in full. The rule: lags by how often a company pays, and 3, 6, 9, 12 for a dividend of unknown frequency, which is our case, so the declared rule is the paper's. The size against the other payers: 0.37% a month with every stock the same weight, 0.28% weighted by size (0.47% and 0.27% in 1986 to 2011). Our run finds 0.156% a month four times in five: 56 to 58% of the size-weighted figure. The edge is in the timing: +0.54% from the announcement to the ex-day, -0.72% in the 40 days after. Costs are not in the paper. Next: the card, one point at a time |
| 2026-12-01 | The card's lags decided: 3, 6, 9 and 12 months for every payer ("Keep 3, 6, 9, 12 for all"). Read-only count on B on the user's go-ahead, 14 seconds, who is held and no return: four fifths of the predicted basket changes each month. At the pipeline's 1 bp a trade that costs 2.97 bp a month (0.36% a year) for the two baskets together and 1.71 bp a month (0.21% a year) for the predicted basket alone: a fifth of what a run can find. At about 5 bp a trade the cost is the size of what a run can find. Next: the level a result has to pass, then the rule it is read by |
| 2026-12-01 | The card confirmed and the reading rule adopted by the user, before any result was read: the level stays 10% ("Keep 10%"), and a finding passes and is above zero in each half of the sessions ("Pass + both halves"); no pass reads "no edge above" what the run could see, with the paper's size beside it. The code for the one run built and tested on the laptop (`atp research event-test --run`, 152 tests on a made-up market): it runs the confirmed card at the card's own settings and refuses anything else, and a rehearsal is a placebo that reads no result of the idea. Next: the commit, the merge, a rehearsal on B on a placebo, then the one run, each on the user's word |
| 2026-12-02 | P1 piece 3 done, and with it P1. The code merged as PR #224, on A and B. On B, each on the user's word: a rehearsal on a placebo (it read luck, p = 0.41), then the dividend month's one run, on the baskets that were measured (the reach worked out again first: 1.88% a year). **No finding: 0.99% a year (0.082% a month), p = 0.13 against a level of 0.10. By the adopted rule, "no edge above 1.88% a year (0.156% a month); a smaller one could not be told".** Beside it, my arithmetic: the measured gap is 29% of the paper's size-weighted 0.28% a month, and a gap this small would be very unlikely if that size were still there. Nothing is built on the idea; it is not run again. Proposed next: the earnings ideas (5 and 6) |
| 2026-12-02 | The earnings month (idea 6) started on the user's go. The data plan serves no earnings dates; the SEC does, free, and the user's contact is given to it on their word. Read-only look: 578 of 734 tickers matched, 24,314 announcements, 45% accepted after the close. The paper read from the file: the rule is by month, 0.61% a month published, weighted by size. Built and tested on the laptop, on `research/event-test-earnings-month`: the dates table, the rule, the card declared "measure only" (60 tests). No return of the idea is read. Open for the card: June, September and December have about 20 expected names, at the floor. Next: the merge, the table on B, what a run could see |
| 2026-12-02 | The earnings month merged as PR #226, on A and B. On B, inside the user's go: the SEC contact set by pipe, the dates table built (1,125 requests, none refused; 578 tickers and 24,314 announcements, the look's counts to the number), then what a run could see, 23 seconds: **found four times in five at 4.42% a year (1.75 bp a session), 59% of the published 0.62% a month**; a pass alone needs 2.64% a year. Luck is 2.4 times as wide as for the dividend month. 268 of 2,316 held sessions are not counted (a basket under 20 names). A planted drift is found as often as the arithmetic says. Found: the report's figure "a month" reads low when months are not counted; to repair before the run. No result of the idea was read. Next: the card to the user, for one approval |
| 2026-12-02 | The earnings month's card confirmed by the user with the reach in hand ("Confirm, go"): the floor of 20 names and the level of 10% kept, read by the dividend month's rule; it is the second look on the event test, and a pass is read with that. Built with it: the card's fingerprint held in the code as the one confirmed, so `--run` runs that card and refuses any other; and the repair of the figure "a month" (a size a month is of the 20.86 sessions a held month has: 0.366% where the report printed 0.324%). The two tests of the repair fail on the arithmetic as it was. Next, inside the same word: a rehearsal on a placebo on B, then the one run |
| 2026-12-02 | The earnings month's one run. The code merged as PR #227, on A and B. On B, inside "Confirm, go": a rehearsal on a placebo (it read luck, p = 0.32), then the one run, each behind the reach worked out again (4.42% a year, to the letter). **No finding: 1.78% a year (0.147% a month), p = 0.19 against a level of 0.10. By the adopted rule, "no edge above 4.42% a year (0.366% a month); a smaller one could not be told".** Beside it, my arithmetic: the measured gap is 24% of the paper's 0.62% a month, and a gap this small would be very unlikely if that size were still there; half of it is not ruled out. All of the gap is in the second half (from 2022) and the first is a little under zero, so a pass would not have met the rule's second condition either. Nothing is built on the idea; it is not run again. Two ideas read on the event test, no finding in either. Open, the user's: what comes next |
| 2026-12-02 | After the result, the user asked whether the bar is set too high and how ideas are tested without long histories. Recorded: the level (10%, one-sided) is loose; the size a pass needs is 1.28 times luck's spread and comes from the data; at a level of 20% both ideas would have passed, and one idea in five with nothing in it too. The wall is the bench: to find 1.5% a year four times in five takes about 8 times the data. Breadth before length: about four times the names and 2005 to 2015 together are about that much. Checked: our S&P 500 list by date is an open-source file (MIT licence), not ours; the plan's own list of tickers leaves dead companies out (noted in `index_constituents_service.py`) though their bars are served; a first search found no free list by date for mid-size and small companies. Proposed, not decided: a read-only look at the free routes to such a list; more years noted on the Later list with its trigger |
| 2026-12-02 | The wider bench opened on the user's go (P5). The look, read-only: bars come back whole for 16 dead companies outside the S&P 500 when the ticker is known; the data plan's own list names 31 of 111 known dead tickers and leaves 65 out; an index fund's holdings by date are not served and its terms forbid copying (closed, not worked around); **one of the SEC's quarterly files names 471 of 504 S&P 500 members by ticker (93.5%) and 30 of the 32 dead tickers the plan's list leaves out**, with each company's number, size class and industry. So: names from the SEC, bars from the data plan, a name kept when bars come back. Mine, said in a line: the wider set is the N most traded on each date, N chosen with a card. Next: piece 1, the company list |
| 2026-12-03 | The wider bench, piece 1: the company list built and tested on the laptop, on `research/wider-bench-company-list`. `atp datasets build-listed-companies` reads the SEC's quarterly lists of filings (one request a quarter) into one versioned table: a row is a ticker (the letters a report's data file is named by) and a company, with the days it filed under the ticker and the days it filed at all. Nothing from the holdout: a quarter that starts in it is refused, a report filed in it is left out and counted. The report grades the list against the S&P 500's members year by year. 93 new tests, no request in any. Two checks on real files: 2018's first quarter names 472 of 504 members; 2026's second, through the new client (60 MB in 2.3 seconds), 423 of 501 on six weeks of filings. **Found: the custom of naming a data file by the ticker is weakening (96% of reports in 2018, 65% in 2026)**, so each row also holds the company's own first and last day; and a ticker two companies use is mostly a parent and a subsidiary that files too (a question for piece 3). Next: the merge, then the build on B and its grade |
| 2026-12-03 | The wider bench, piece 1 done. Merged as PR #228 (`de471e38c`), on A and B. On B: the company list built from 46 of the SEC's quarterly lists (2015 to May 2026) in 67 seconds, 46 requests, none refused: 15,996 rows, 14,360 tickers, 12,277 companies; 461 reports filed in the holdout left out. **It names 98% of the S&P 500's members in every year (488 of 497 to 497 of 504), and 105 of the 111 dead tickers of our history while they traded; of the 65 the data plan's own list does not name, it names 63.** The two lists together miss 3 (two banks that do not file with the SEC, and one company whose files never carried its ticker). Also measured, for piece 2: a dead company's last report is at most 105 days before its last bar; about 9,000 tickers have a company filing in a year, about 4,000 of them in the larger size classes. Noise counted: 991 tickers have two companies or more, and four are a filing agent's letters. No return of any idea was read. Next: piece 2, the wider daily history |
| 2026-12-03 | The wider bench, piece 2: the design look. Three read-only looks on B at one seeded sample of 300 of the list's rows. Asking is cheap: a request takes 0.13 seconds, none failed; the whole pull is about 33,000 lookups and 37 million bars, half an hour to an hour. Two thirds of the rows have bars (96% of the largest companies, 17% of the smallest); about 3,000 rows a year trade $5M a day or more. **The provider's answer cannot be taken as it comes:** where it does not know a dead ticker's history it returns every bar recorded under those letters and fills the days between two unrelated companies with bars of no volume (PAY: 696 of them between a company taken private in 2018 and another listed in 2021); and a file's letters are often not the company's ticker. Three checks, tried on the sample, kept 195 of 200 rows with bars and dropped 5 wrong matches: a security ends at a month of no volume; a stretch is a company's when the company was filing then; the same close and volume on the days both have is one security. So the present daily history build is not reused (it also holds every bar in memory, too many for B at this size): piece 2 is a build of its own in three steps, the pull, the securities, the ranks and the history. No return of any idea was read. Next: step 2a, the pull |
| 2026-12-03 | The wider bench, step 2a: the pull built and rehearsed on the laptop, on `research/wider-bench-daily-history`. `atp datasets build-bar-lookups` asks the bars as traded of every lookup (a ticker and the day it is looked up on: the list's rows on two days, the SEC's tickers of today, the S&P 500 file) and keeps each answer as it came, a file a request; it judges nothing (that is step 2b). A plan is written before the first request and the version is registered only when every file is there, so a build that stops goes on where it stopped; five failed requests in a row stop the asking; nothing from the holdout is asked. 101 new tests. **Rehearsed at the real size with a stand-in provider: 35,877 lookups, 3,042 requests, 41.7 million bars; the build's own work about three minutes, under 300 MiB; a request made to fail left one file missing and nothing registered, and the same command finished it with one request.** Run on B the same day, after the merge: the next row. Research plan, section 5, "The wider bench, step 2a" |
| 2026-12-03 | The wider bench, step 2a done: the pull on B. Merged as PR #229 (`f588b4a2a`), on A and B. The plan, then the pull, under the job lock: 36,465 lookups in 3,441 requests over 38 minutes; no request failed. 25,374 lookups returned bars (10,138 of 15,943 tickers): 43.3 million bars, 1.1 million of them with no volume. `bar_lookups_20261203T215643Z_5a0c5208`, 658 MiB; the job's memory peaked at 382 MiB. It says nothing of whose the bars are: that is step 2b. Research plan, section 5, "The wider bench, step 2a: the pull on B" |
| 2026-12-03 | The wider bench, step 2b: the securities built on the laptop, on `research/wider-bench-securities`, and the rules tried on the whole pull. `atp datasets build-securities` turns the pull's answers into securities (one unbroken stretch of one share's trading each, with the companies filing reports while it traded): each answer is cut where trading stops, a piece is kept when a company filed under that ticker while it traded, pieces with the same bars are made one. 53 new tests. **Tried on B four times with nothing written** (the branch's code laid read-only over the image's; under a minute a run). The first try showed three rules wrong on real answers: the provider joins two companies with no bar between them as well as with filler; a company kept whoever took a ticker it had left; and a stale answer (a ticker looked up on a day it was no one's) took years out of living securities on a tie. All three changed and tried again: **9,198 securities, 14.1 million bars; 725 of the present history's 734 tickers found with every traded bar** (6 more differ by one day's volume at the provider, 1 is the old history's fault, 2 have 19 bars). Not settled: whose a security is, where the SEC's list of today does not name it (4,231 of 9,198; 537 of them marked doubtful). Step 2c chooses who counts. Built on B after the merge: the next row. Research plan, section 5, "The wider bench, step 2b" |
| 2026-12-04 | The wider bench, step 2b done: the securities on B. Merged as PR #230 (`9aa3fd09e`), on A and B. The plan (47 seconds), then the build (81 seconds), under the job lock: `securities_20261204T022552Z_5cc69d52`, 9,198 securities, 14.1 million bars, 36 files, 161 MiB; every count equals the last read-only try's. **The stored version was then read again by a look of its own:** the files hold what the manifest says, the content hash worked out again from them is the registered one, and 725 of the present history's 734 tickers are found with every traded bar (6 more differ by one day's volume at the provider, 1 is the old history's fault, 2 have 19 bars). Still not settled: whose a security is where the SEC's list of today does not name it (4,231 of 9,198). Step 2c is next: the next row. Research plan, section 5, "The wider bench, step 2b: the securities on B" |
| 2026-12-04 | The wider bench, step 2c: the design look, read-only. Two looks on B at the stored securities. **The ranks hold up:** on each month's first session 4,900 to 6,200 securities have a rank by their middle day's trading over the three months before; rank 3,000 trades $1M to $5M a day; 490 or more of the S&P 500's members are in the top 1,000 on every day shown. **Asking adjusted prices works:** on a seeded sample of 360 securities every stored bar has an adjusted bar, the adjusted close equals the present history's for 100 of 100 (7 of them but for one factor), and none of the 60 known from a tape only shows another company's split. **The SEC's list of today cannot say who is in:** it is seven months younger than the pull's last day, and 308 securities that trade at the end are no longer on it; as a rule it would keep survivors only. Decided (mine): every rank is stored with whether a company was filing then; adjusted bars for every security, restated to its own last day; step 2c split in two (2c the ranks and the adjusted bars, 2d a bench the tests read, where who counts is chosen with the user). Research plan, section 5, "The wider bench, step 2c: the design look" |
| 2026-12-04 | The wider bench, step 2c: the pull of adjusted bars built on the laptop, on `research/wider-bench-ranks`. A second mode of step 2a's command (`atp datasets build-bar-lookups --adjusted-for <securities>`): it asks the adjusted bars of the lookups that give the securities their bars, over their own window, and is written, gone on from and registered as the first pull is. It keeps each answer as it came; the ranks and the laying beside the bars as traded are the second build of the step. Three guards: neither pull goes on from the other's unfinished parts; the feed must be the one the bars as traded came from; securities cannot be made of adjusted bars. 17 new tests. Its plan counted on B on the real securities, read-only: 9,029 lookups on 1,325 lookup days, 1,533 requests, about a quarter of an hour (my estimate). Run on B after the merge: the next row. Research plan, section 5, "The wider bench, step 2c: the pull of adjusted bars, built" |
| 2026-12-04 | The wider bench, step 2c: the pull of adjusted bars done on B, and what the answers hold. Merged as PR #231 (`eb010e1d1`), on A and B. The plan (9 seconds), then the pull (13 minutes), under the job lock: 9,029 lookups in 1,533 requests, none failed; 14.5 million bars; `bar_lookups_20261204T035219Z_7961e7ed`. Read back: the files hold what was registered, and every bar of the securities has its adjusted bar. **Against the present history the adjusted close is the same for 716 of 732 tickers and not for 16**, all tickers of companies that changed ticker. Why, from four more read-only looks: asked under a ticker, the provider restates prices for the dividends filed under those letters, whichever company held them (the fault the dividend dates met on 2026-12-01). With both companies in hand it shows exactly: asked as `VAL` a security has 19 steps, asked as `ESV` the same shares have 14; the other 5 are those of the company that was `VAL` until 2017. On the whole pull 28 pairs of securities show it. A bench cut by rank reads every day a security trades, so the adjusted pair is more than a laying beside: its design is a look of its own. Also: 92,489 traded bars have an adjusted volume of zero, a column the screens read. Nothing about any idea; the two ideas already run are not reopened. Research plan, section 5, "The wider bench, step 2c: the adjusted bars on B, and what they hold" |
| 2026-12-04 | The wider bench, step 2c: the ranks built on the laptop, on `research/wider-bench-security-ranks`. `atp datasets build-security-ranks` reads the securities' bars as traded and writes every security's rank on every month's first session (by its middle day's trading in dollars over the three calendar months before), with the middle and the bars its window held; nothing is asked of anyone. 31 new tests. Worked out on B's securities by a read-only try: 122 rank days (2016-04-01 to 2026-05-01), 653,096 ranks, 4,859 to 6,209 on a day; three days worked out again by another road gave the same securities in the same order. Changed from the design (mine): no mark of an owner is stored beside a rank; it can be worked out when a bench is cut, and what it should mean is part of who counts (step 2d, the user's). Not run on B then: that followed the merge (the next row). Research plan, section 5, "The wider bench, step 2c: the ranks, built and worked out on the real securities" |
| 2026-12-04 | The wider bench, step 2c: the ranks on B (PR #232). `security_ranks_20261204T051200Z_26b51208`: 122 rank days, 653,096 ranks, built in 12 seconds, the content hash the read-only try's. Read back by the deployed code: the registry, the checksum, the count, the content hash, the ranks worked out again and two days by another road all agree. One fault, in the file and not in what it holds: its rows lie out of rank order (the shared writer writes a large table's batches on several threads and does not keep their order; 98,304 rows of 2016 to 2018 lie at the end). The ranks' reader now returns them in order (on `research/wider-bench-ranks-on-b`, 2 new tests, checked on B read-only); the shared writer is not touched (live ingestion writes through it) and the version on B needs no rebuild. Research plan, section 5, "The wider bench, step 2c: the ranks on B, and the order a file holds" |
| 2026-12-04 | The wider bench, step 2c: the design look of the adjusted pair, read-only. A false step in the provider's adjusted prices is the paying company's own ratio; taking it out fits a second opinion on all 70 steps that could be checked (four securities). But only 28 pairs of securities are seen in our data (349 days), and that is a floor: a holder of the letters looked up under a later ticker is not seen (two found by eye), and the bars alone cannot count them. Whose a step is needs the dividend records, which are piece 3's pull. Proposed, and chosen by the user the same day ("Dividend records first"): the records first, then the adjusted pair and the dates from one sorting. Research plan, section 5, "The wider bench, step 2c: the design look of the adjusted pair" |
| 2026-12-04 | CI failed on PR #233 through no change of ours. OpenTelemetry 1.46.0, published 17:20 UTC, removed `LoggingHandler` from `opentelemetry.sdk._logs`; CI installs from the open ranges of `pyproject.toml`, so its fresh install at 17:50 UTC took it and 49 test files could not be imported (CI on `main` was green at 05:03 UTC, before the release). Shown by hiding the one name on the laptop (the same error on the same files) and by the 14 import lines in a throwaway environment (1.46.0: one fails; 1.45.3: none). Mended by a cap below 1.46 on the three packages in `pyproject.toml`; a fresh resolve then differs in the ten OpenTelemetry packages only. The boxes install the pinned `requirements.txt` (1.41.0): not at risk, not changed. The real cure is on the Later list |
| 2026-12-04 | PR #233 merged (`fd2069a79`, 18:43 UTC): the ranks' reader, the design look of the adjusted pair, the cap on OpenTelemetry. CI green after the cap. The merge fell inside the deploy freeze: Box B took it (18:48 UTC); Box A stays on `33fcaecf0` until the next deploy outside the freeze, and nothing of the PR is needed there. On B the scratch copy of the code was removed and the look of the ranks run again with the deployed code alone: every check true. **The ranks are closed** |
| 2026-12-04 | The wider bench, the dividend records (the first part of piece 3, moved up by the user): the design look, read-only. Four looks on B, about 80 requests of the provider. Asked by date with no ticker named, the provider returns every record (3,054 in March 2019, one second), the same records as when a ticker is named; the window is 125 months. A dividend's cash over a security's own close of the day before is that security's step when the dividend is its own: held against 13 sets of letters and 14 securities, it sorts every known case (all 21 steps #7037 RBC has on those days are another company's; 16 of #1048 BBT's), with three limits (a record can fit two securities, or one that never had the letters, and a cent a share tells nothing), so the sorting goes by stretches of the letters. The provider's changes of name are thin before 2020 (2017: 2, 2019: 53, 2024: 700) and cannot be the rule. The cause of the loose end of 2026-12-01 is found: a window is matched by the day the provider processed a record, which since about 2020 trails a dividend's ex-date (for the bench's tickers 78% within 20 days, 93% within 30, 99% within 45), so a pull that stops on a last day lacks about half the dividends of the last four weeks (384 of 1,316 of the last sixty days in a test on an earlier date; 380 back by asking 60 days on, 384 by 90). The dividend dates of the 500 show it (May 2026: 13 confirmed, 82 price only) and are right all the same: the price caught those dates. Nothing of the dividend month is reopened |
| 2026-12-04 | The wider bench, the dividend records: the pull built on the laptop, on `research/wider-bench-dividend-records`. `atp datasets build-corporate-action-records` asks the window of a securities version a month at a time with no ticker named, keeps every kind of record once and by its own day (ex-date; a merger's effective date; a change of name's process date), and stores it as it came beside the few values read out of it. `--days-after N` also asks for what was processed up to N days past the window's last day and drops what has a day after it before anything is stored; the default is none. A request not answered is made again after 5, 20 and 60 seconds; still not answered, nothing is written. 51 new tests; twelve deliberate breaks each turn a test red. On B, read-only, with the branch's code: the plan is 125 months, and three real months (10,291 records) read with none unreadable and every one with a ticker. It decides nothing about whose a record is: that is the sorting, next. For the pull on B the user chose 90 days after ("90 days further"); committed and pushed on the user's word |
