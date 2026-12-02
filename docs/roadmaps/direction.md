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
- **The second idea is being prepared (2026-12-02).** The earnings month: a stock earns
  more in a month its results are expected in (2007). Its dates come free from the SEC.
  The dates table is built on B, and what a run could see is measured: it would find
  the idea four times in five at 4.4% a year, 59% of the published size. The user
  confirmed the card with that in hand. No return of the idea is read. Next: a
  rehearsal on a placebo, then the one run.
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
| P2 | An idea as a card, not code: the idea, its reason, the rule and the data, locked with a fingerprint before the run | With P1 | 🟡 started inside P1's piece 2: the dividend month is a card with a fingerprint over every field, declared "measured only" (what a run could see: yes; a run: refused). Done for this one idea with piece 3 (2026-12-02): the card was confirmed by the user, its fingerprint is held in the code, and the run refused any other card or setting. 2026-12-02: a second card, the earnings month, reads another kind of dates through the same card; a field added later leaves an old card's fingerprint as it was. Still to do: a card as data and not a Python file, and a second kind of rule (the days after an event) |
| P3 | Attempts counted by the system: every idea run is recorded, and the bar rises with the count. Without it, easy testing turns into trying everything | With P2 | ⚪ not built. Counted by hand so far: one idea run on the event test (the dividend month, 2026-12-02), no finding. The earnings month would be the second: two looks at 10% each make it 19% that one passes by luck alone |
| P4 | One command that runs the stages in order and stops at the first that fails: the card, the data check, what the run could see, the planted edge, the one run, the count, the hand-off to the research pipeline | P1 to P3 | ⚪ |

**Lane 2: the research bet**

| # | Step | Needs | State |
|---|---|---|---|
| L2.1 | Find where earnings dates come from for free, and how clean they are | Read-only scouting | ✅ 2026-12-02: the SEC's filing lists, free, each announcement with the time it became public. 578 of 734 tickers matched; a ticker's year shows exactly four announcements 81% of the time. Research plan, section 5, "The earnings dates: what the SEC holds for our tickers" |
| L2.2 | An earnings dataset that records the day each number became known, versioned like the bars | L2.1; a medium build | ✅ 2026-12-02 UTC (`atp datasets build-earnings-dates`): merged as PR #226, on A and B, and the table built on B (`earnings_dates_20261202T220635Z_84479d70`): 24,314 announcements for 578 tickers, the look's counts to the number. The dates of the announcements, not the numbers in them |
| L2.3 | Declare the test before it is read, as an idea card (P2): the rule and its reason, buy-only and hedged, shared movement beyond the market's taken off, what the test could see worked out first | With the user | ✅ 2026-12-02 UTC: the earnings month (idea 6) is a card, measured first and then **confirmed by the user ("Confirm, go")**. What a run could see on B: found four times in five at 4.42% a year (1.75 bp a session), 59% of the published size; a pass alone needs 2.64% a year. Kept as they were: the floor of 20 names a basket (an eighth of the held sessions are not counted) and the level of 10%. Shared movement beyond the market's is not taken off. Research plan, section 5, "The earnings month: what a run could see on B" |
| L2.4 | Run it once on the event test (P1) and read it by the rule | The user's go-ahead | 🟡 the user's word given with the card ("Confirm, go", 2026-12-02): a rehearsal on a placebo on B first, then the one run |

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

## The idea list

Brainstormed with the user 2026-11-30 from published research: each idea has a reason
(who is on the other side, and why they keep paying). Easiest first by the data it
needs. **Tested on our data so far: idea 2 only (2026-12-02, no finding).** Published effects are known to shrink by about
half once they are public, so half the textbook size is the fair expectation. The last
column is a judgement, not a measurement.

| # | Idea (first shown) | The reason | Needs | Judgement |
|---|---|---|---|---|
| 1 | Trend across kinds of asset (2007): hold a fund only while it is above its long-run average | Investors react slowly; large trends last | Daily history of about six funds | Aims at smaller losses, not higher returns; lags in strong bull runs. Lane 1 |
| 2 | The dividend month (2013): a stock does a little better in a month it pays a dividend | Buyers who want the income push the price before the payment | Dividend dates for every name from 2016. The store holds 280 for 24 names, none with its announcement date (the month is predicted from a name's own past payments). Checked on B 2026-12-01, twice: the price history we hold shows each dividend as a step on its date, and the free plan serves dividend records from 2016 (no announcement date in them). Together they give clean dates: in a sample of 60 names, 1,524 of 1,613 records are confirmed by the prices, about 7% of dividends show in prices only (the company changed ticker), and three reused tickers bring in another company's records. Research plan, "The provider's dividend records against the price steps" | Small, and partly given back afterwards. A cheap first use of P1. **Run once 2026-12-02: no finding. 0.08% a month measured, not told from luck, under a third of the published 0.28%. Closed** |
| 3 | Intraday momentum on SPY (2018): the first half hour's direction carries into the last | Hedging and rebalancing late in the day | 5-minute SPY bars (99.8% whole on IEX) | One bet a day; the cost of trading may take it |
| 4 | The turn of the month (1987): the market's return bunches around the month's end | Pay and pension money arriving | Daily prices | Twelve bets a year: our history can hardly judge it |
| 5 | Earnings drift (1968): after good news the price keeps rising for weeks | Investors react too little to news | Earnings dates; the day's jump in price can stand in for the surprise | The best documented. Weaker in large stocks than it was |
| 6 | The earnings month (2007): a stock does better in a month its results are expected in | An announcement draws attention, and small investors buy what catches their eye | The dates only; the month is known a year ahead | The paper reads it by the month, not the week: 0.61% a month published, weighted by size. **In work 2026-12-02**: dates from the SEC; a run would find it four times in five if 59% of the published size is left; the card confirmed by the user. The same dataset as 5 |
| 7 | Quality (2013): profitable, steady companies beat weak ones | Investors overpay for exciting companies that earn nothing | Company financials, dated by the day they became public | Works for a book that only buys. Slow |
| 8 | Value (1992): cheap stocks beat dear ones | Risk, or too much gloom | As 7 | Real over decades, with a drought of ten years |

- **Already covered by the screens, not to be repeated:** momentum, short-term reversal,
  low volatility and distance from an average on daily prices; the usual indicators at 5
  minutes.
- **Not open to us:** pairs (needs selling short), anything that needs speed, ideas that
  need paid analyst data.
- **Proposed, not decided:** three bets, then a stock-take. Earnings (5 and 6: one
  dataset, two tests, about 2,000 separate events a year, the breadth the price screens
  lacked); trend across kinds of asset (1: also Box A's portfolio); the dividend month
  (2: it proves P1 before the earnings data is there; read 2026-12-02, no finding, so
  one of the three is spent). Ideas 2, 5 and 6 share P1.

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
      building piece 2), so it can wait for an idea that reads amounts.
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
- [ ] The earnings month: the rehearsal on a placebo on B, then the one run, read by
      the adopted rule.

## Closed chapters

| Chapter | Result | Where |
|---|---|---|
| Baseline strategies on 5-minute bars | Every survivor lost on unseen data | Research plan, section 5 |
| Signal screen, stage 1 (5-minute bars, IEX) | 0 of 720 tests pass | Research plan, section 5 |
| Signal screen, library v2 (daily bars, IEX then SIP, nine years) | 0 of 416; "could not tell" | Research plan, section 5 |
| Signal screen, library v3 (one score of four ideas) | No finding; 2 to 3% a year measured, not told from luck | Research plan, section 5, "Library v3's one run: the result" |
| The dividend month (idea 2), run once on the event test | No finding: no edge above 0.156% a month; 0.082% measured, not told from luck, under a third of the published size | Research plan, section 5, "The dividend month's one run: the result" |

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
