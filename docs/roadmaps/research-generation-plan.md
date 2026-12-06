# Research & Experiments Sprint — Pipeline Integrity and Strategy Generation

**Read this first before touching `research/` (pipeline stages, validation, checkpoints,
strategy generation) or the worker's research jobs.** It records what the research engine
does today, what we are changing, how each change is measured, and the numbers as they
land. Deployment state lives in `pre-launch-deployment-plan.md` (Phase 3.3(b), 3.4, Phase
4); portfolio governance (bench admission, tiers, review) lives in
`portfolio-rotation-plan.md`. This doc is the research-side companion to both. Whether
the strategies it finds make money, and how they keep improving, is in
`strategy-quality-roadmap.md` (started 2026-11-25).

**This sprint runs beside the deployment track, not after it.** Nothing in `research/` is
imported by Box A's trading loop, so every step here can be built, tested and merged while
the paper soak and the 3.3(a) flips continue. The only coupling points are the additive
pieces on A (Step 3's endpoint) and the worker timers (Step 5), and both stay inert until
switched on. Deployment findings keep going into the pre-launch plan; research findings
(numbered R1, R2, …) go here.

Last updated: 2026-11-25. Status is in "Where we are" directly below; the detail
and the evidence for every line are in section 3.

## Where we are (2026-11-25)

> **Now.** Step 0 (R1 to R17) is done except follow-ups and parked items; Step 1's three
> baselines are in section 5. Step 1b's six repairs are built and merged: rows 1 to 4 as
> PR #203 (`fb0a8c8aa`), rows 5 and 6 as PR #204 (`1eccf3da9`), on A and B 2026-11-25
> (A's app and scheduler, B's checkout and image, all checked on the merge commit). B's
> `corporate_actions` table was loaded the same day (it was empty: see G9's box). **The
> run on B for rows 1 to 6 ran 2026-11-25 04:49 to 11:21 UTC, exit 0** (`1eccf3da9`,
> numbers in section 5): 33 in, 21 through every stage, none made money on the holdout,
> and all 21 trail buy-and-hold by 28 to 48 points on evaluation. **Next (user,
> 2026-11-25): planted controls first** (board "Planted controls, M1" below: a noisy
> oracle that must be found, noise that must be rejected, outcomes fixed before the run);
> then G10 and task 5 (what Step 2 builds) and task 4 (the grid baseline); R4's
> observe-only drawdown kill (Step 3's prerequisite) can be built beside them.
> **Candidate next build (not decided):** T1, a tear sheet for every research run
> (`strategy-quality-roadmap.md`, section 8), report-only; its first input is the
> 2026-11-25 run.
> **Update 2026-11-27.** Planted controls done, M1 met (PRs #207 to #210). G10 started,
> measure first (user): the 2026-11-25 survivors measured against buy and hold, read only
> (section 5): no edge before or after costs, a 0.3-beta slice of buy and hold. The
> horizon signal screen, stage 1, is built (board "Signal screen, stage 1" below): the
> engine, library v1 and the rule for reading the result into G10, the last two approved
> by the user before any run. Merged as PR #211 and **run on B 2026-11-27: 720 cells
> tested, 0 pass.** By the rule fixed before the run: no findings; "nothing there" at
> horizons up to an hour, "not enough data" from the close on; so stage 2 (long daily
> history, ranking rows) before any generator build (section 5, "The signal screen,
> library v1"; results merged as PR #212). **Stage 2 built** (board "Signal screen, stage 2"
> below; 2026-11-27, merged as PR #213): IEX daily
> bars from 2020-07-27, every index member on each date, library v2 (52 rows) and its
> reading rule. **Held before any pull, on purpose:** the
> rehearsal on made-up prices at the real size found four faults in the engine (three in
> the measure of luck, one in the edge itself), so it was repaired before any stage 2 bar
> was read. **Repaired locally 2026-11-27** ("The rehearsal on noise" on that board): luck
> is now the signs of whole weeks flipped, and each firing is compared with its own other
> days. Checked since: 43 of 43 planted faults caught; 60 markets of noise honest overall
> (even 5.3% and 5.0% in the tails, stormy 5.6% and 4.1%, 20 fresh even 5.0% and 5.2%).
> **Closed 2026-11-28:** the small edge on noise for rows that read only volume (+0.3 bp,
> 4 standard errors over 40 markets) was an accident of the draw: -0.015 bp on 400 fresh
> markets, and the engine equal to a plain-table oracle to 0.0 bp. **Decided by the user
> 2026-11-28:** the bar of a "no findings" reading is the cost for every session held
> (2, 10, 20 and 42 bp); a finding is a candidate that the pipeline's gates confirm; the
> 52 coded rows of v2 confirmed. Full suite 6,651 pass, the hooks clean. Stage 1's result
> stands. **Merged as PR #213, deployed, then pulled and run on B on 2026-11-30 UTC, each
> on the user's go-ahead: 416 cells tested, 0 pass.** By the rule fixed and amended
> before the pull: no findings, and "not enough data" at all four horizons (luck reaches
> 2.96, 13.47, 23.86 and 42.50 bp against bars of 2, 10, 20 and 42), so the feed question
> is reopened (SIP daily bars, a longer history): section 5, "The signal screen, library
> v2". Next, with the user: that question and G10's direction.
> **A free, read-only SIP check ran on B on 2026-11-30 UTC (the user's go-ahead):** SIP
> daily bars are served on the free plan from 2016-01-04 (2,355 observed sessions against
> 1,207), an IEX close is a middle 2.7 bp from SIP's, volume does not carry over:
> section 5, "The SIP check". **Decided by the user 2026-11-29: the screen reads the
> longer SIP daily history, for the screen only** (the simulations and Box A stay on IEX):
> top board, "Signal screen, stage 2 on a longer history". Next there: two points of the
> reading with the user, then the feed option on the pull.

### Where this plan joins the pre-launch plan (added 2026-11-25)

Most of what is left here is the work the deployment track waits on. The three late steps
are the pre-launch plan's own items, written once in each doc:

| Here | Pre-launch plan | Needs from the deployment track | Gives the deployment track |
|---|---|---|---|
| Step 3, hand-off to A's bench | 3.3(b) | A's bench and portfolio mode (on since 11/03); the weekly re-sims from B (working: Sat 11/21 exited 0, A accepted it); the weekly review in `advisory`, then `auto` (still `off`), or an admitted candidate is never weighed against the active strategies | Candidates for the bench |
| Step 4, recorded-dataset source | 3.4 | A's nightly dataset publish to S3 (running) | Scheduled replays that repeat exactly; `.env.worker` can drop the Alpaca keys |
| Step 5, monthly research job + timer | Phase 4 campaign timer | The rehearsal rule (pre-launch 7.3); a slot after the Saturday re-sim | The go-live gate's Research row |
| Every result | D1, one feed | The go-live date: the SIP switch comes six weeks before it, and research re-baselines on SIP then | |

The critical path to go-live runs through here: the gate needs four clean weeks with every
Phase 3 automation on, and the Research row goes live only when Step 5 runs on its timer.

```
Step 2 (search) ───────────┐
R4 drawdown kill ──────────┼─► Step 3 = 3.3(b) ─► Step 5 = Phase 4 timer ─► Research row live ─► gate clock
Step 4 = 3.4 recorded data ┘                                              ▲
review mode advisory → auto (3.3(a)) ─────────────────────────────────────┘
```

Not waiting on research: the calendar tests (11/26, 11/27, 11/30, 12/24, 12/31), the
`advisory` rehearsal and flip, the IEX `SLA_BREACH` baseline, retention pruning, Phase 5's
push channel. The re-dated calendar is in the pre-launch plan, 7.7.

## Where we were (2026-11-16, kept as the record)

Every unticked box was checked against the code or the recorded evidence on 2026-11-15.

> **Now.** Package A (validators and evidence) is **merged as PR #184** (`5202ddd61`)
> and **deployed to A and B on 2026-11-16 at 06:23 UTC**. Checked on the boxes: both on
> the merge commit; A's app and scheduler restarted and import the evidence policy; B's
> image rebuilt. Five commits, one per finding: R14 overfitting gate report-only
> (`59d2079a5`); R6 + R2 pipeline rules checked when a pipeline is built
> (`515db54b7`); R2 train-failed folds kept as evidence (`77fbe69b6`); R5 + R16
> deciding scores rest on walk-forward and Monte Carlo only (`d964b96a2`); the plan.
>
> **What it changed in one line each.** The overfitting gate reports and eliminates
> nobody. A pipeline that breaks a fold or window rule is rejected when it is built,
> from YAML or from Python. Walk-forward records every fold, including ones whose
> train run failed. A strategy is scored only on walk-forward and Monte Carlo, and not
> at all without both. On real bars no outcome changed: one survivor, not deployable.
>
> **Next (not chosen yet).** Either package B (longer history on IEX, which unblocks
> most of what is still open) or package C (checkpointing, R3). Open decisions for the
> user: which of B or C goes first, and R13. Nothing is running.
>
> **Update, same day.** The user chose package B (longer history). Its read-only
> investigation is done and recorded under Step 5, "Package B investigation". R7's
> tests ride along with B; R13's decision waits until B gives more survivors; R8 stays
> parked (all of it is dormant, the settlement box included).
>
> **Agreed with the user the same day** ("yes lets do it your way"): rehearse on the
> current box before choosing between a larger box and a smaller way of holding
> bars; safety nets and a bar cache first. Merged as PR #185 and deployed 2026-11-16: a memory ceiling per
> worker job, a swap installer for B (written, not run on B), bars parsed once per
> pipeline run. New finding R17 (short warmups on Monday starts). The next decision
> was the stock list (answered: the universe generator as of the window's first day,
> then a backfill of the names it picks), then where it is built (answered: on Box B,
> with a market-data key). PR #187 merged 2026-11-16: a failed pool refresh or
> scoring step stops the rotation, and a backtest reports a failed universe step.
> The universe as a monthly timeline built before any simulation (the user's design,
> Step 5, "Universe over the long window"): the builder command is written
> 2026-11-16 (`atp universe build-timeline`) and **merged as PR #188** (`69a9b1b0c`),
> on A and B the same day (both checked on the merge commit; A's app and scheduler
> restarted). Decided by the user 2026-11-16: the
> admission window is **24 months**, cut **9 / 9 / 6** (selection / evaluation /
> holdout), and the holdout date is **2026-05-18**, fixed and moved forward six
> months at a time on a schedule. The timeline is **built on B** (2026-11-16, 25
> steps, 31 names in the union, equal to the laptop build step for step), and so
> are the five-minute bars for those 31 names (26 monthly backfill versions,
> 2024-10-01 to 2026-11-16). The first merge on B was refused, correctly: the IEX
> feed has no bars on 2025-03-10 and stops at 10:22 New York on 2024-12-23. The
> user decided both sessions are left out by name (`--exclude-session`, **merged
> as PR #190**, `2e7202ea1`, on A and B). **The 24-month dataset is built on B**
> (2026-11-18, `raw_bars_20261118T234501Z_043e50ad`, 532 sessions, 31 names,
> 1,030,321 bars).
> Decided 2026-11-18: the pass rule over the three test folds is both (2 of 3
> folds, and the pooled nine-month record); the timeline is exported as a
> versioned dataset that the engine reads (survives a worker reset); R17 is
> fixed before the long run's results are read.
> R17 is fixed and measured 2026-11-18 (the loader counts each name's own bars
> before the window; over nine months no pass / fail verdict changes, over four
> weeks one does), **merged as PR #191** (`b25fedc30`), on A and B 2026-11-19 (both checked on the merge commit and inside the image; A's app and scheduler restarted).
> The timeline export, its loader and the reset that keeps research data built
> on the worker are **merged as PR #192** (`7e02d071e`), on A and B 2026-11-19
> (both checked on the merge commit; A's app and scheduler restarted and
> importing the new code; B's image rebuilt). The same PR carries backlog item
> [5.8 #2] (seven model files missing from the models package).
> **On B 2026-11-19:** the timeline is exported as
> `universe_timeline_20261119T220329Z_54a0ff84` (25 steps, 15 lists, 300 rows,
> 31 names; content hash equal to the laptop's), and a real reset was run after
> a full database backup: 307,120 rows of run state deleted, all 88 dataset
> registrations kept (28 built, 60 pulled), no Parquet file touched, and the
> timeline loads with the same hash afterwards. **The `--no-reset` warning is
> lifted:** a worker run's reset no longer costs the timeline or the 24-month
> dataset. The timeline now exists on B only as the export; the database copy
> is gone (it is in the backup, `~/rehearsals/reset_check_20261119/` on B).
> Next, in this order: (1) the research engine reading the timeline, with A's
> exit rule (its own PR, measured before and after; this is the change that
> moves results, which is why it was split from the export, 2026-11-19); (2)
> the hook's 9 / 9 / 6 layout, the holdout-date check and the two-part fold
> rule.
> Engine, 2026-11-19: all four pieces built on
> `research/package-b-engine-timeline` (not pushed, not on either box): the
> engine follows the timeline bar by bar, the research tick is told its
> timeline by one option and hands it to every stage, and a run on a timeline
> is recorded, cached and resumed under the timeline's id. Measured before /
> after on the selection piece (nine months, 6 rotations, identical bars): a
> one-list control reproduces the fixed-list run exactly; on the real
> timeline 28 of 30 candidates change, no stage 1 verdict flips, Sharpe moves
> by 0.075 at the median (largest 0.47), rank correlation 0.942. **Merged as
> PR #193 (`495434d6b`), on A and B 2026-11-20, verified.** No job sets the
> timeline option yet; (2) below is where it is first switched on.
> Hook layout, 2026-11-20: on `research/r2-hook-layout`, five pieces. **Merged
> as PR #194 (`9cf5582d6`), on A and B 2026-11-23 (UTC), verified.** Built: piece 1, the holdout date declared once and
> the 9 / 9 / 6 layout worked out from it in one function; piece 2, the
> walk-forward stage takes folds given by date and refuses a train window on
> any fold's test days; piece 3a, a research job can name the dataset it reads
> (the pipeline was only ever handed its backtest's own); piece 3b, the option
> `window_layout: admission` that switches the layout on; piece 4, the
> holdout: the validator refuses a pipeline in which a stage reads the holdout
> date or later, and the final survivors are each run once over the holdout,
> report only. **No run changes yet:** no job sets the option, and without it the hook
> builds the 90-day layout as before. A layout job names its timeline and its
> dataset or is refused. Found while testing the pass rule: Monte Carlo did not
> hold the nine-month record itself to the filter (a record with a -47%
> drawdown passed on its reshuffled paths); decided the same day, the record
> is checked too, in this layout. Found before building piece 4: demotion,
> allocation and promotion read a strategy's newest saved run, so a holdout
> run saved like any other would have been read as the strategy's record;
> decided the same day, the holdout run leaves no row and its numbers go in
> the research step's summary only. Piece 5 (rehearsal on B, the first run on
> real bars): its fixture is written (2026-11-22,
> `fixtures/platform/replays/medium/research_admission_rehearsal.yaml`);
> **run on B 2026-11-23, exit 0, 33 minutes.** The windows are the planned
> ones, 9 candidates in and 3 through all six stages (smoke profile), no row
> reads the holdout and the three holdout runs left none, peak memory
> 1,850 MiB of 3,055 (61%). All three survivors lost on the holdout (report
> only; three smoke candidates are not evidence). **The hook layout is done.**
> Full-profile memory is an estimate (80 to 85% of the ceiling), not measured.
> Open decisions: none waiting.
>
> **Update 2026-11-23 (after the first baseline).** R7 is merged as PR #197
> (`fce347f3b`) and on A and B. Step 0 was assessed with the user 2026-11-22
> and the order agreed: read what Monte Carlo and the two report-only gates
> said about the baseline's eight survivors; then the R13 decision; R3 is left
> until the composite-grid baseline is designed; package E stays its own
> track; then Step 1b. **Found on the first of those:** a worker job kept no
> stage's verdict on any strategy. The result file had the funnel's counts,
> the database nothing, and the job's log not one research line. Decided
> 2026-11-22 (the user): "Fix it, then rerun". **Built 2026-11-23 on
> `research/gate-report`, not merged:** a gate report in the research step's
> summary, and the pipeline's log lines made to reach the log (Step 1's
> boxes). Next: the PR, the deploy, then the baseline rerun on B on the
> user's go-ahead.
>
> **Update 2026-11-23, later.** Merged as PR #198 (`869b21114`), on B; A was
> still on PR #197's commit when checked at 21:29 UTC. **The rerun ran on B,
> exit 0**, and is the same run as the first baseline, number for number. Its
> gate report is read in section 5: Monte Carlo passed all eight survivors by
> a wide margin; the regime gate had labels and raised nothing, with seven of
> the eight losing on bear days; the overfitting gate raised nothing and its
> parameter-fragility input is empty. Next: the R13 decision, with the user.
>
> **Update 2026-11-23, night.** The rerun's results merged as PR #199
> (`a5d901162`), on A and B, checked 23:50 UTC. **R13 decided by the user:
> build the neighbour check now, report only, every setting moved one at a
> time.** Built on `research/r13-neighbour-check` (merged since, see the
> next update): a seventh
> stage in the admission layout, between stress and overfitting, and a
> section for it in the gate report. It eliminates nobody, so the baseline
> stands and no rerun is needed to merge it; its first real numbers come
> with the next run on B. Still to ask the user: R2's repeated-attempts
> box; then R3 with R2's train-run saving; then one run on B for the lot.
>
> **Update 2026-11-24.** R13 merged as PR #200 (`30b143274`), on A and B,
> checked 00:47 UTC. **R2's repeated-attempts box decided by the user:
> accept it, the holdout is the guard, and the count of what was tried is
> kept by the monthly job (a new box in Step 5).** No code. Next: R3 with
> R2's train-run saving; then one run on B for the lot.
>
> **Update 2026-11-24, later. R3's design decided by the user: the saved run
> is the checkpoint.** A simulation an earlier attempt completed is read
> back from its row and its saved frames and not run again; nothing else is
> stored, and every stage judges what it gets back again. Built on
> `research/r3-checkpoint-and-reuse` with R2's saving on the train run:
> `worker run --resume` switches it on for the research step. **Merged as
> PR #201 (`38a9b2c63`), on A and B, checked 02:00 UTC 2026-11-24.**
>
> **Update 2026-11-24, after the merge. Package E deferred by the user**
> ("can we move that into the deferred section"). Its items are rows in the
> Deferred table below, each with its trigger: the drawdown kill before Step
> 3, the two cost-bookkeeping items before the settings that make them
> matter, D2 after a check of what it can reach. With that, Step 0's Open
> table is R2, R3 and R13, and each of them waits only on the runs on B the
> user gave the go-ahead for the same evening (a kill-and-resume of the
> rehearsal job, then the baseline). Next after those: Step 1's task list.

Key: 🟢 done (shipped; anything left is a follow-up or waits on something else) · 🟡 in progress or partly done · 🔴 not started · ⚪ no work of its own, or deferred.

Keep this board in step with the boxes: when a box changes in section 3, change its row.
"Done / open" counts checkboxes.

**The wider bench: more names (opened 2026-12-02; `direction.md`, P5)**

Where this comes from: three chapters hit one wall (the price score, the dividend month,
the earnings month). An edge of 1 to 2% a year is plausible in large companies and
cannot be told from luck on nine years of 500 names. After the earnings month's result
the user asked what is done without longer histories, and gave the go on 2026-12-02
("lets move forward with the plan for searching and implementing this wider names
list"). **New work, opened by that word.**

A plain picture: a poll of 500 people has a wide margin of error; asking 1,500 narrows
it without waiting any longer. The 500 are the S&P 500's members. The wider bench asks
more companies, in the same years.

Reused, unchanged: the dates tables, the event test and the screens, each of which
reads a list of who is in on which date. New: a list of companies by date that includes
the dead ones; a wider daily history built on it. Untouched: Box A, every result so far,
every confirmed card, the holdout. Size: large, in four pieces.

*Corrected 2026-12-03.* This paragraph first said the daily history build would be
reused unchanged. It cannot be: that build holds every bar in memory (about ten times
too many at this size for B) and takes the provider's answer as it comes, and the looks
of 2026-12-03 found that answer has to be checked. The wider history gets a build of its
own (piece 2, four steps). The readers of a history stay as they are.

| # | Piece | Finish line | State |
|---|---|---|---|
| 1 | The company list: every company that filed a report with the SEC in a quarter, with the ticker its data file is named by, its company number, its size class and its industry | The table on B, graded against the S&P 500's members by date | 🟢 done 2026-12-03: `listed_companies_20261203T015730Z_4bb4a6bf` on B (15,996 rows, 14,360 tickers, 12,277 companies). It names 98% of the S&P 500's members in every year, and 105 of the 111 dead tickers of our history |
| 2 | The wider daily history: bars for every listed ticker, looked up as of a day it filed; a ticker is kept when its bars are the company's. Who is in on a date: the N most traded | The history on B; a known list of dead companies found in it | 🟡 designed 2026-12-03 from three read-only looks on B ("Piece 2, the design look", below); built in four steps (three at first; the last was split in two on 2026-12-04) |
| 2a | The pull: bars as traded for every candidate (the list's rows as of two days, the SEC's tickers of today, the S&P 500 file), written as it goes, able to start again where it stopped | Every lookup's bars on B, with a count of what came back | 🟢 done 2026-12-03 (PR #229): `bar_lookups_20261203T215643Z_5a0c5208` on B. 36,465 lookups in 3,441 requests, none failed; 25,374 lookups returned bars (10,138 tickers); 43.3 million bars; 38 minutes |
| 2b | The securities: each lookup cut where trading stops, kept when it is the company's, and one security under two names made one | A table of securities on B; the 734 tickers of the present history found in it with the same bars | 🟢 done 2026-12-04 UTC (PR #230): `securities_20261204T022552Z_5cc69d52` on B. 9,198 securities of 14.1 million bars; the plan 47 seconds, the build 81. The stored files read again and held against their manifest, no fault; 725 of the 734 tickers found in them with every traded bar ("Step 2b, the securities: done on B", below) |
| 2c | The ranks and the adjusted bars, for every security: its rank by a day's trading on each month's first session, and its bars with prices adjusted for splits and dividends | The ranks and the adjusted bars on B; the present history's tickers found with the same adjusted closes | 🟢 done 2026-12-06 UTC: the ranks and the adjusted pair are on B (the third part last: the end of this cell). Design look done 2026-12-04 UTC, read-only: the ranks agree with the S&P 500 (490 or more of its members in the top 1,000 on every day shown) and the adjusted closes with the present history (100 of 100 sampled securities) ("Step 2c, the design look", below). Built in three parts (two at first: the making was split on 2026-12-04, the ranks first). **The first, the pull of adjusted bars, done on B 2026-12-04** (PR #231): `bar_lookups_20261204T035219Z_7961e7ed`, 9,029 lookups in 1,533 requests, none failed, 14.5 million bars, 13 minutes; the stored files read again with no fault. **The second, the ranks, done on B 2026-12-04** (PR #232): `security_ranks_20261204T051200Z_26b51208`, 122 rank days, 653,096 ranks, 12 seconds, the content hash the read-only try's, read back with no fault in what it holds. The read-back found the file's rows out of rank order (the shared writer does not keep a large table's order); the ranks' reader now puts them in order (PR #233, merged 2026-12-04; read back on B with the deployed code alone, no fault: the ranks are closed) ("the ranks on B", below). **The third, the adjusted pair beside the bars as traded, is more than a laying beside:** asked under a ticker, the provider's adjusted prices carry the dividends of every company that used those letters (the fault the dividend dates met on 2026-12-01; seen here in 28 pairs of securities), so the making has to tell a security's own steps from another's. **Its design look is done 2026-12-04**, read-only ("the design look of the adjusted pair", below): a false step is the paying company's own ratio, and taking it out fits a second opinion on all 70 steps checked; but the 28 pairs our data sees are a floor (two more found by eye), so the making needs the dividend records to tell whose a step is. The user chose the records first (2026-12-04): the pull of the dividend records moves up from piece 3, before this third part (row 3: done on B; the sorting that tells whose a step is, built and on B since 2026-12-05 UTC). The finish line's "same adjusted closes" holds for 716 of 732 tickers; the other 16 are explained one by one ("Step 2c, what the adjusted prices hold", below). **The third part is built 2026-12-05 UTC** on `research/wider-bench-adjusted-pair` (`atp datasets build-security-adjusted-bars`: a row per security and session, the bar as traded with an adjusted close and volume beside it; 54 tests, and 13 faults put into the rule on purpose are all caught) and **tried on the whole of B's data read-only**, the branch's code laid over the deployed code, nothing written ("the adjusted pair, built", below): 14,098,892 rows planned in 20 seconds; the 410 false steps taken out of 30 securities, 33 joins of two lookups put on one footing, 36,014 bars changed in 49 securities and every other readable bar the provider's to the last digit. Against the present history 103 days part no more (the answers under letters no one else held: ABC, HCP, PEAK, DWDP, ESV) and 75 part now, all in four tickers where the history's own answer carries the fault (COR, DOC, DD, IR): 712 of 732 tickers the same or one factor apart, the other 20 accounted for. **The third part is on B 2026-12-06 UTC** (PR #236, `e524674c1`, on A and B): `security_adjusted_bars_20261206T062729Z_34e31a33`, 14,098,892 rows in 36 parts, the content hash the read-only try's, the plan 22 seconds and the build 38. Read back with no fault: every part the same in every column as the build worked out again, and the bars that are not the provider's number counted as in the try ("the adjusted pair on B", below) |
| 2d | A bench the tests read: for a rule (the top N, who counts), a daily history of the kind they read and its members by date. Split off 2c on 2026-12-04. Since 2026-12-06 it also writes the bench's dividend dates, under the bench's names (row 3: the dates need no table of their own) | A test lays out its panel on a bench with no change to the test | ⚪ who counts is chosen here, with the user. Next: its design look |
| 3 | The dividend dates and the earnings dates on the wider history. The earnings dates take the company number from piece 1, not from the SEC's list of today | Both tables on B | 🟡 **its first part, the pull of the dividend records, is moved up before step 2c's third part (the user's choice, 2026-12-04, "Dividend records first")**: a record tells whose a step in the adjusted prices is, and one sorting of records to securities gives both the adjusted pair and the dividend dates. **Its design look is done 2026-12-04**, read-only, four looks on B ("the dividend records: the design look", below): asked by date with no ticker named the provider returns every record (a month in about a second); a record's cash over a security's own close tells whose a dividend is in every known case of shared letters; the provider matches a window by the day it processed a record, days to weeks after a dividend's ex-date, so a pull that stops at the window's last day lacks about half the dividends of its last four weeks, nearly all of the last week's (the cause of the loose end of 2026-12-01). **The pull is built 2026-12-04** on `research/wider-bench-dividend-records`: `atp datasets build-corporate-action-records` stores every kind of record as it came, 51 tests ("the dividend records: the pull, built", below). **The pull is done on B 2026-12-04** (PR #234): `corporate_action_records_20261204T212355Z_f3c95dc5`, 362,163 records of 15 kinds (346,122 cash dividends) under 26,400 tickers, 128 months asked in 110 seconds with no request made twice; 90 days were asked past the window's last day (the user's choice, 2026-12-04, "90 days further"), and 13,220 records of later days were dropped unstored. Read back with no fault ("the dividend records: on B", below). **The design look of the sorting is done 2026-12-04** (read-only; "the sorting of records to securities: the design look", below): record by record cannot work (77,947 of 89,662 steps fit two or more dividends of their day), so a ticker's days are sorted into stretches owned by one security; the rule reproduces every case sorted by hand (13 tickers) and the false steps of the six known securities to the count; 3,679 stretches, 81,555 of the 83,779 ticker-days in them fit, and 413 steps in 32 securities are another company's dividend. **The sorting is built 2026-12-04** on `research/wider-bench-sorting` (`atp datasets build-security-dividends`: one table, a row per security and day with a verdict; 42 tests, and 31 faults put into the code on purpose are all caught) and **tried on the whole of B's data read-only**, the branch's code laid over the deployed code, nothing written ("the sorting of records to securities: built", below): 91,692 rows in half a minute (87,622 confirmed, 3,373 too small, 162 disagreeing, 125 price only, 410 another security's). Twelve of the 13 tickers come out as sorted by hand and the thirteenth (ESV, too small for the look's test) now goes to the company that had the letters; the six known counts are equal. Against the look's 413 steps in 32 securities it names 410 in 30: the same in 26 of them, the six that differ named one by one. **The sorting is on B 2026-12-05 UTC** (PR #235, `b1a94f2fd`, on A and B): `security_dividends_20261205T003132Z_0ca961de`, 91,692 rows, the content hash the read-only try's, the plan 34 seconds and the build 36. Read back with no fault, and 18,589 of the 500's 18,593 confirmed dividend dates have a confirmed row in it under the same letters ("the sorting of records to securities: on B", below). The adjusted pair, made from this table, is on B (2026-12-06 UTC, row 2c). **The dividend dates: the design look is done and the rule is built, 2026-12-06 UTC** ("the dividend dates of the wider history: the design look and the rule", below). They need no table of their own and no build on B: the sorting's table already holds them (90,087 dates a test reads, in 3,551 securities, 96% confirmed by a record and the price), and a small rule reads them (`research/event_test/security_dividend_dates.py`, on `research/wider-bench-dividend-dates`). One thing is added: the 24 days where the rest of a step is kept are the security's own dividends and are read as dates (for WES and AM they are every dividend before April 2019). On the 500's names a test reads from it 18,350 of the 18,355 ticker-months it held, and none it did not. A test's dates are tied to one history and its names, so they are written when a bench is cut (row 2d). Next: the bench; the earnings dates on the wider history after it |
| 4 | What a run of the dividend month and of the earnings month could see on the names never read (S&P 500 members left out), then a card each, the user's, before any result | The two reaches | ⚪ |

*The look (2026-12-02 and 03 UTC, read-only).* Section 5, "The wider bench: where the
names of dead companies come from". In short:

- **Bars are there for dead companies, when the ticker is known.** 16 companies outside
  the S&P 500 that stopped trading, asked on B: every one came back whole, to its last
  day. A ticker used again by another security needs the lookup as of a day, which the
  build already does. (Added 2026-12-03: the lookup as of a day is needed and is not
  enough. Where the provider does not know a ticker's history it returns the later
  security's bars too; see "Piece 2, the design look".)
- **The data plan's own list does not name the dead.** Of 111 tickers of our history
  whose bars stop early, it names 31 as inactive, 15 are in use by another security,
  and 65 are not named. It is fair for 2019 to 2021 and poor before and after.
- **Funds' holdings by date: closed.** The fund company's site serves today's holdings
  only, and its terms forbid copying. Not worked around.
- **The SEC names them.** One quarterly file (2018, first quarter): 5,470 companies. It
  names 471 of the 504 S&P 500 members of the day by ticker (93.5%), and 30 of the 32
  dead tickers the data plan's list leaves out. Free, and inside the rules our SEC
  client already keeps.

*Piece 1, the company list: built (2026-12-03 UTC).*
`atp datasets build-listed-companies --first-quarter 2015q1 --last-quarter 2026q2
(--plan|--enforce)`. It asks the SEC for each quarter's data set (one request a quarter,
an archive of 60 to 125 MB read to a temporary file; only its list of filings, about
2 MB, is opened) and registers one table, `listed_companies`, schema 1.0.0. The quarters
are an option of the command and not fixed in the code: 2015 is asked for so that a
company trading on the history's first day (2016-01-04) has a year of reports behind it.

- **A report** is a form 10-K, 10-Q, 20-F or 40-F, a transition report (10-KT, 10-QT) or
  an amendment of one. A registration (S-1) is not: the company may not be listed yet.
- **A ticker** is the letters the report's data file is named by: one to six, before a
  dash or an underscore (`aet-20171231.xml`). A custom and not a rule: the bars decide,
  in piece 2.
- **A row** is a ticker and a company (the SEC's number): the first and the last day the
  company filed a report under that ticker and how many; the first and the last day the
  company filed any report, whatever the file was named; its name, industry and size
  class as the last report under the ticker gave them. Those last three describe the
  company: they are not to choose names by on an earlier day.
- **Nothing from the holdout.** A last quarter that starts in it is refused before any
  request. A report filed on 2026-05-18 or later is left out of the table and counted.
- **The report** beside the table: counts by quarter (filings, reports, reports named by
  a ticker, kept), tickers that two companies use, companies by size class, and the
  grade against the S&P 500's members year by year: how many are named, how many of
  those by a report of that year under the ticker, and which are not.
- **As the other built tables:** a content hash over every value, a loader that checks
  the file against its registration, kept by a worker reset, the SEC client's rules
  (the contact from `SEC_USER_AGENT` and never in an error, under five requests a second,
  a refusal stops the build and nothing is written).
- **Tests:** 93 new (53 on the reading, 24 on the build and the loader, 11 on the
  client, 4 on the command, 1 on the registry). No request leaves a test. Every line of
  the new code is run by them.

*Two checks on real files, on the laptop, before the merge.*

| Quarter | How it was read | Filings | Reports | Named by a ticker | Rows (ticker and company) | S&P 500 members named |
|---|---|---|---|---|---|---|
| 2018, first | the file the look left on disk, no request | 5,984 | 5,800 | 5,546 (96%) | 5,193 | 472 of 504 |
| 2026, second | one request through the new client: 60 MB in 2.3 seconds | 7,714 | 6,567 | 4,268 (65%) | 3,714 | 423 of 501, on six weeks of filings |

In the 2026 quarter 461 named reports were filed in the holdout and left out; the last
day kept is 2026-05-15.

*What the checks found, and what was done about it.*

- **The custom is weakening.** 96% of reports had a data file named by a ticker in
  2018, 65% in 2026: filing agents name more of them by a job number. The reports under
  a ticker can then stop while the company goes on filing, so a row also holds the
  company's own first and last day (added before the first build, where it costs a
  column and not a new schema version). Still missed: a company no report of which was
  ever named by its ticker. The data plan's list of active names covers the living
  (piece 2 joins it), so the open gap is a company that died and never used the custom.
  The grade by year on B sizes it.
- **A ticker of two companies is mostly a parent and a subsidiary** that files its own
  reports under the parent's letters (Allstate and its life insurer, American Express
  and its credit arm): 86 tickers in the 2018 quarter, 61 in the 2026 one. The list
  keeps both rows and counts them. Which of the two is the listed company matters for
  piece 3, where the earnings dates take the company's number, and is settled there.
- **Not every first letters are a ticker.** Funds and trusts that are not traded name
  their files too (`BCTCIV`, `CCITII`). Bars do not come back for them: piece 2.
- **A row of the SEC's file with a field more than its header is refused,** and the
  build with it. The first reading (a library's own) took the extra field for a row
  label and shifted every column without a word; the file is now split on tabs by hand
  and every row must fit the header.

*Piece 1 on B: the table and its grade (2026-12-03 UTC).* Merged as PR #228
(`de471e38c`), on A and B. On B the plan, then the build under the job lock: 46 quarters
(2015q1 to 2026q2), 46 requests, none refused, 67 seconds, 481 MiB at the highest. The
full tables are in section 5, "The wider bench, piece 1: the company list on B and its
grade". In short:

- **The S&P 500's members: 98% named, every year** (488 of 497 in 2015 to 491 of 501 in
  2026). Of the few not named most are a second class of a company's shares (GOOGL,
  FOXA, NWSA) or a company alive today, which the data plan's own list names.
- **The dead: 105 of 111 named while they traded.** Of the 65 dead tickers the data
  plan's list does not name at all, this list names 63. The two lists together miss 3
  of the 111 (FRC, NLSN, SBNY).
- **How far a report is from a bar.** A dead company's last report comes at most 105
  days before its last bar (nine in ten within 77). A new ticker's first report comes
  within 86 days of its first bar nine times in ten. Piece 2 takes its margins from
  these.
- **Noise, counted.** 991 tickers have two companies or more. Four "tickers" are a
  filing agent's letters and not a ticker: TMB (246 companies), NONE (118), FIL (52),
  FORM (40, and also a real one). Bars decide in piece 2; piece 3 gives no company
  number to a ticker of many companies without a check.
- **The pool.** About 9,000 tickers have a company filing in a year; about 4,000 of
  them in the two larger size classes.

*Piece 2, the design look (2026-12-03 UTC, read-only).* Three looks on B at one seeded
sample of 300 of the list's rows. The full figures are in section 5, "The wider bench,
piece 2: what asking for the listed tickers' bars returns, and the design". In short:

- **Asking is cheap.** A request takes 0.13 seconds; none failed. The whole pull is
  about 33,000 lookups and 37 million bars: half an hour to an hour, once.
- **Two thirds of the rows have bars** (96% of the largest companies, 17% of the
  smallest, whose shares trade off the exchanges). About 4,000 rows a year trade $1M a
  day or more, 3,000 trade $5M, 1,500 to 2,500 trade $25M.
- **The provider's answer cannot be taken as it comes.** Where it does not know a dead
  ticker's history it returns every bar ever recorded under those letters, and fills the
  days between two unrelated companies with bars of no volume. And a file's letters are
  often not the company's ticker: bars come back, for someone else's shares.
- **Three checks sort it out, tried on the sample.** A security ends where a month of
  bars has no volume. A stretch of bars is a company's when the company was filing
  reports then. Two stretches with the same close and volume on the days both have are
  one security. On the sample: 195 of 200 rows with bars kept, the 5 dropped all wrong
  matches.

*The design of piece 2 (decided, mine; the settings are stored with what is built).*

| Step | What it does | Why |
|---|---|---|
| 2a, the pull | Asks bars as traded for every candidate and writes each answer to its own file as it goes. Candidates: every row of the list as of the first and of the last day a report was filed under its ticker; the SEC's tickers of today whose company is in the list; the S&P 500 file's tickers as of their last member day | Two days because the earlier one follows a company through a later change of ticker (7 rows in 197) and the later one finds shares listed again after a bankruptcy. The SEC's tickers of today because the custom of naming a file by the ticker has faded, so a company listed since 2021 may have no row. Files as it goes so memory stays flat and a stop loses nothing |
| 2b, the securities | Cuts each answer where 21 bars running have no volume, and where 30 days running hold no bar. Keeps a stretch when 20 of its traded bars lie between 120 days before the first report the company filed under that ticker and 400 days after the last. Makes one security of stretches that agree on 99% of the days both have. Where two agree only on a block, the block stays with one and the pair is listed: the one that a lookup made on a day the ticker traded gives it to; else the one whose company was filing then; else the longer one. For a ticker of the index file, its member days stand in for the reports | Each rule answers one fault found in the looks: the filler and the hole, the letters that are not a ticker, the company that left a ticker another took, the same shares under two names, the spin-off that took its parent's ticker, the answer for a day the ticker was no one's. *Changed 2026-12-03, when the rules were tried on the whole pull: the hole, "under that ticker" and the order for a block are new* |
| 2c, the ranks and the adjusted bars | Ranks every security on each month's first session by its middle day's trading in dollars over the three calendar months before, a day with no bar counted as nothing traded. Stores every rank, with the middle itself and the bars its window held. Asks the adjusted prices for every security and restates them to the security's own last day | The rank reads only days already past. Every rank, so that N, a margin to go out and who is counted can be read off the stored ranks. Every security, so that no rank decides whom to ask (9,029 lookups, about a quarter of an hour). Restated, so that nothing dated after the window is in the table and asking another day gives the same table. *Changed 2026-12-04 by the design look: every rank and not only to 3,000, every security and not only those ranked in, the restating, and the split into 2c and 2d. Changed again 2026-12-04 at the build: no mark of an owner is stored beside a rank (it can be worked out from the securities' manifest when a bench is cut; what it should mean is part of who counts, step 2d; and as designed it read 120 days ahead of a first report), and the restating is not the whole of the making (the adjusted prices hold other companies' dividends under shared letters)* |
| 2d, a bench | For a rule (the top N, a margin, who counts), writes a daily history of the kind the tests already read and its members by date, each security under a name of its own | All 14 million bars in one table would not fit a test's memory on B; the 2,293 securities ever in the top 1,000 do. A bare ticker names two securities 125 times among those ever in the top 3,000. Who counts stays a card's choice: it is made here and not in what 2c stores |

*Step 2a, the pull: built (2026-12-03 UTC).* `atp datasets build-bar-lookups` asks the
bars as traded of every **lookup** (a ticker and the day it is looked up on) and keeps
each answer as it came, in a file of its own. It judges nothing: that is step 2b. Built
and tested on the laptop (101 tests), and rehearsed there at the real size with a
stand-in for the provider: 35,877 lookups in 3,042 requests, 41.7 million bars. The
build's own work was about three minutes; the process stayed under 300 MiB; a request
made to fail left one file missing and nothing registered, and the same command then
asked for that one file and finished. What a run on B adds is the provider's own time,
some 50 minutes by the look's rate. Section 5, "The wider bench, step 2a".

*Step 2a, the pull: done on B (2026-12-03 UTC).* Merged as PR #229 (`f588b4a2a`), on A
and B. On B the plan, then the pull, under the job lock: 36,465 lookups in 3,441
requests over 38 minutes; no request failed and none was asked twice. 25,374 lookups
returned bars (10,138 of 15,943 tickers): 43.3 million bars, 1.1 million of them with
no volume. The version is `bar_lookups_20261203T215643Z_5a0c5208`, 658 MiB; the job's
memory peaked at 382 MiB. Section 5, "The wider bench, step 2a: the pull on B".

*Step 2b, the securities: built, and its rules tried on the whole pull (2026-12-03
UTC).* `atp datasets build-securities` reads the pull's answers and writes a table of
**securities**: each one unbroken stretch of one share's trading, with the companies
that were filing reports while it traded. Built and tested on the laptop (53 tests).
Then the branch's own code read every answer on B and worked the securities out in
memory, in under a minute, with nothing written and nothing registered. The first try
showed three rules wrong on real answers; they were changed (the table above is the
changed one) and tried again. With them: 9,198 securities of 14.1 million bars, and 725
of the present history's 734 tickers found with every traded bar. The build on B
followed the merge: the next paragraph. Section 5, "The wider bench, step 2b".

*Step 2b, the securities: done on B (2026-12-04 UTC).* Merged as PR #230 (`9aa3fd09e`),
on A and B. On B, under the job lock: the plan (47 seconds), then the build (81
seconds). The table is `securities_20261204T022552Z_5cc69d52`: 9,198 securities,
14,098,892 bars, 36 files, 161 MiB. Every count equals the last read-only try's, so
the merged code made what the branch's code made. Then a look read only what was
written: the files hold what the manifest says, the content hash worked out again
from them is the registered one, and the finish line reads the same (725 of 734
tickers with every traded bar). Whose a security is, where the SEC's list of today
does not name it, is still a marked guess. Section 5, "The wider bench, step 2b: the
securities on B".

*Step 2c, the design look (2026-12-04 UTC, read-only).* Two looks on B at the stored
securities. The full figures are in section 5, "The wider bench, step 2c: the design
look". In short:

- **The ranks hold up.** 4,900 to 6,200 securities have a rank on a month's first
  session. Rank 3,000 trades between $1M and $5M on its middle day in every year, rank
  1,000 between $25M and $100M. Of the S&P 500's members, 490 or more are in the top
  1,000 on every day shown, and all but two at most in the top 1,500.
- **Asking adjusted prices works.** 360 sampled securities: every stored bar has an
  adjusted bar the same day. Against the present history the adjusted close is the same
  on every day for 93 of 100 and the same but for one factor for the other 7. Of 60
  securities known from a tape only, none shows another company's split.
- **The SEC's list of today cannot say who is in.** It is seven months younger than
  the pull's last day. 310 securities trade at the end and are not on it, 308 of them
  because the list no longer has their ticker. As a rule for who is in, it would keep
  survivors only. It stays the SEC's word on which company a security is.
- **The marks are not faults.** Of the top 3,000 at the end, 301 have several
  companies (mostly a large company and a forerunner or subsidiary) and 254 a year of
  bars outside their owner's reports (mostly foreign companies whose reports begin
  late, and a few funds).
- **Decided, mine.** Every rank is stored, with whether a company was filing then
  (*the mark was dropped at the build: "the ranks: built", below*).
  Adjusted bars are asked for every security and restated to its own last day. Step
  2c is split: the ranks and the adjusted bars (2c), then a bench the tests read (2d),
  where who counts is chosen with the user.

*Step 2c, the pull of adjusted bars: built (2026-12-04 UTC).* Step 2c is built in two
parts, as 2a and 2b were: first the asking, then the making. The asking is a second
mode of step 2a's command, `atp datasets build-bar-lookups --adjusted-for <securities>`:
the adjusted bars of the lookups that give the securities their bars, over the
securities' own window, written and gone on from as the first pull is. It keeps each
answer as it came. Three guards: neither pull goes on from the other's unfinished
parts, the feed must be the one the bars as traded came from, and securities cannot be
made of adjusted bars. 17 new tests. Built and tested on the laptop, and its plan
counted on B on the real securities by a read-only try (9,029 lookups on 1,325 lookup
days, 1,533 requests; nothing asked, nothing written). It ran on B after its merge:
the next paragraph. Section 5, "The wider bench, step 2c: the pull of adjusted bars,
built".

*Step 2c, the pull of adjusted bars: done on B (2026-12-04 UTC).* Merged as PR #231
(`eb010e1d1`), on A and B. On B, under the job lock: the plan (9 seconds), then the
pull (782 seconds). 9,029 lookups in 1,533 requests; none failed and none was asked
one ticker at a time; every lookup returned bars: 14,487,907. The version is
`bar_lookups_20261204T035219Z_7961e7ed`; the job's memory peaked at 407 MiB. Then a
look read only what was written: the plan on disk is the registered one, the content
hash worked out again from the files is the registered one, no row is dated in the
holdout, and every one of the securities' 14,098,892 bars has its adjusted bar.
Section 5, "The wider bench, step 2c: the adjusted bars on B, and what they hold".

*Step 2c, what the adjusted prices hold (2026-12-04 UTC, read-only).* Laid beside the
present history, the adjusted close is the same for 716 of 732 tickers (41 of them
but for one factor) and not the same for 16, all of them tickers of companies that
changed ticker. Four more looks found why. **Asked under a ticker, the provider
restates the prices for the dividends and splits filed under those letters, whichever
company held them on the day.** It is the fault the dividend dates met on 2026-12-01
(DOC, COR, DD, FI, FB, BBT). Here both companies of a pair are in hand, and it shows
exactly: the security asked as `VAL` has 19 steps in its factor, 14 its own and 5
those of another company that traded as `VAL` until 2017; asked as `ESV`, its old
ticker, the same shares have the 14. On the whole pull 28 pairs of securities show
it, on 349 days. On the bench of 500 the member days and the leave-out list kept
these steps out of the tests; a bench cut by rank reads every day a security trades.
So the adjusted pair is more than a laying beside: the making has to tell a
security's own steps from another's, and its design is a look of its own. Also found:
92,489 traded bars have an adjusted volume of zero, and the screens read that column.
The same section 5 entry.

*Step 2c, the ranks: built (2026-12-04 UTC).* The making is built in two parts, the
ranks first: they read bars as traded only, so nothing in the paragraph above touches
them. `atp datasets build-security-ranks` writes every security's rank on every
month's first session, with the middle itself and the bars its window held. Nothing
is asked of anyone. 31 new tests. Built and tested on the laptop, on
`research/wider-bench-security-ranks`, and worked out on B's securities by a
read-only try: 122 rank days, 653,096 ranks, 4,859 to 6,209 on a day; three days
worked out again by another road gave the same securities in the same order. One
change from the design, mine: no mark of an owner is stored beside a rank. It can be
worked out when a bench is cut, and what it should mean is part of who counts (step
2d, the user's). Merged (PR #232) and run on B: the next paragraph. Section 5, "The
wider bench, step 2c: the ranks, built and worked out on the real securities".

*Step 2c, the ranks: on B (2026-12-04 UTC).* `security_ranks_20261204T051200Z_26b51208`:
122 rank days, 653,096 ranks, written in 12 seconds, with the content hash the
read-only try gave. A look read it back: the registry's row, the file's checksum, the
count, the content hash, the ranks worked out again and two days by another road all
agree. One thing did not: the file holds its rows out of rank order. The shared writer
lays a large table down in batches on several threads and does not keep their order;
every row is there. The ranks' reader now returns them in rank day then rank order (PR
#233, two new tests); the version on B needs no rebuild. Merged and on B on 2026-12-04
(`fd2069a79`); the look run again with the deployed code alone shows no fault. The
ranks are closed.
Section 5, "The wider bench, step 2c: the ranks on B, and the order a file holds".

*Step 2c, the adjusted pair: the design look (2026-12-04 UTC).* Read-only. Asked under
a ticker, the provider restates a security's prices for every dividend filed under
those letters, and it does so by the paying company's own ratio. Where our data holds
both securities (28 pairs, 356 such steps) taking that ratio out fits a second opinion
on all 70 steps that could be checked. But the pairs are a floor: a holder looked up
only under a later ticker is not seen (two found by eye, RBC and BBT), and the bars
alone cannot count them. So the making needs the dividend records: whose cash over
whose price a step is. That moves a part of piece 3 before the adjusted pair: the
user chose so on 2026-12-04 ("Dividend records first"). Section 5, "The wider bench, step 2c: the design look of the
adjusted pair".

*The dividend records, moved up from piece 3: the design look (2026-12-04 UTC).*
Read-only, four looks on B, about 80 requests of the provider. Asked by date with no
ticker named, the provider returns every record of a month in about a second (3,054 in
March 2019), the same records as when a ticker is named; so no list of tickers is
needed, and none we have would be whole. The rule holds on every known case of shared
letters: a dividend's cash over a security's own close of the day before is that
security's step when the dividend is its own (in 10 of 13 sets of letters the paying
security fits on every date, in 2 on all but one or two, and 1 pays too little to
tell; the security that carries the letters falsely has a step of another size). The provider's records of changes of name are thin before 2020 and cannot be
the rule. And the cause of a loose end of 2026-12-01 is found: the provider matches a
window by the day it processed a record, which since about 2020 is days to weeks
after a dividend's ex-date, so a pull that stops at the window's last day lacks about
half the dividends of its last four weeks, nearly all of the last week's. Section 5, "The wider bench, the dividend records:
the design look".

*The dividend records: the pull, built (2026-12-04 UTC).* New:
`atp datasets build-corporate-action-records --securities <version>`. It asks the
window of a securities version a month at a time with no ticker named, keeps every kind
of record once and by its own day, and stores it as it came beside the few values read
out of it. `--days-after N` also asks for what the provider processed up to N days
past the window's last day and drops, before anything is stored, whatever has a day
after it; the default is none, and for the pull on B the user chose 90 (2026-12-04).
A request not answered is made again after 5, 20 and 60
seconds; if it is still not answered nothing is written. 51 new tests; twelve
deliberate breaks of the code each turn a test red. Tried on B read-only with the
branch's code: the plan is 125 months, and three real months (10,291 records) read
with none unreadable. Built on `research/wider-bench-dividend-records`. It decides
nothing about whose a record is: that is the sorting, the next piece. Section 5, "The
wider bench, the dividend records: the pull, built".

*The dividend records: on B (2026-12-04 UTC).* Merged as PR #234 and pulled on B
with the deployed code: `corporate_action_records_20261204T212355Z_f3c95dc5`, 362,163
records under 26,400 tickers (346,122 cash dividends), 128 months in 110 seconds, no
request made twice, 923 MiB at the highest. A look read it back: the registry's row,
the file's checksum, the count and the content hash agree, and every row read again
from its own whole item gives the same values. The 90 days asked past the window's
last day brought 1,369 dividends that would not be here without them (291 of the last
week's 300 under a security's ticker), and the loose end of 2026-12-01 closes: 74 of
the 82 price-only days of May 2026 in the 500's dividend dates have a record here.
One thing to carry forward: mergers, spin-offs and changes of name have almost no
record before 2020. Section 5, "The wider bench, the dividend records: on B".

*The sorting of records to securities: the design look (2026-12-04 UTC).* Read-only.
Whose a dividend record is cannot be told one record at a time: most steps fit two or
more dividends of their day. So a ticker's days are sorted into stretches, each owned
by one security: a day gives a point for a fit, takes one off for a miss, and a
change of owner costs two. Two rules were added on what the first runs showed: a step
on a day the security's own looked-up letters have a dividend is not offered to other
letters, and a security has one ticker at a time. The result reproduces all 13
tickers sorted by hand and the false-step counts of the six known securities exactly
(21, 16, 24, 33, 7, 6). 3,679 stretches; 292 of them under letters the owner was not
looked up under (old or later tickers). 413 steps in 32 securities are another
company's dividend, against the floor of 349 the pairs gave. Proposed for the build,
not built. Section 5, "The wider bench, the sorting of records to securities: the
design look".

*The sorting: built (2026-12-04 UTC).* `atp datasets build-security-dividends` reads
the stored records, the adjusted bars and the securities, and writes one table: a row
per security and day, with a verdict (confirmed, too small, disagrees, price only,
another security's). The test of a dividend against a step is the 500's own code, now
shared by both. Tried on the whole of B's data read-only (the branch's code laid over
the deployed code; nothing written): 91,692 rows in half a minute at 1.8 GiB. Twelve
of the 13 tickers come out as sorted by hand, and ESV, which the look left unsorted,
goes to the company that had the letters; the six known counts are equal. 410 steps
in 30 securities are another company's dividend (the look: 413 in 32; the same in 26,
the six that differ named). Run on B to write after the merge: the next paragraph.
Section 5, "The wider bench, the sorting of records to securities: built".

*The sorting: on B (2026-12-05 UTC).* Merged as PR #235 (`b1a94f2fd`), on A and B
(deployed 23:50 UTC, outside the freeze). On B, with the deployed code and under the
job lock: the plan alone first, as a rehearsal of the runner (34 seconds, nothing
written), then the plan again and the build (36 seconds):
`security_dividends_20261205T003132Z_0ca961de`, 91,692 rows, 2.4 MiB on disk.
The plan had to give the read-only try's rows and content hash before anything was
written, and did, with every count of the report equal. A look then read the stored
version back: the file's checksum and the content hash are the registered ones, no
security and day is held twice, no day lies outside the window or in the holdout, and
the six known counts are as before. A second opinion: 18,589 of the 500's 18,593
confirmed dividend dates have a confirmed row here under the same letters on the same
day. Section 5, "The wider bench, the sorting of records to securities: on B".

*Step 2c, the adjusted pair: built, and on B (2026-12-06 UTC).*
`atp datasets build-security-adjusted-bars` writes a row per security and session: the
bar as traded, with an adjusted close and an adjusted volume beside it. The 410 false
steps the sorting names are taken out by the paying security's ratio, the two lookups
of one security are put on one footing, and the volume is restated across splits.
Tried on the whole of B's data read-only on 2026-12-05 UTC: 14,098,892 rows, 36,014
bars changed in 49 securities, every other readable bar the provider's to the last
digit; against the 500's history 712 of 732 tickers the same or one factor apart, the
other 20 accounted for. Merged as PR #236 (`e524674c1`), on A and B (deployed 06:22
UTC on 2026-12-06, a Sunday: no freeze). On B, with the deployed code and under the
job lock: the plan alone first, as a rehearsal of the runner (25 seconds, nothing
written), then the plan again and the build (38 seconds):
`security_adjusted_bars_20261206T062729Z_34e31a33`, 271 MiB on disk. The plan had to
give the read-only try's rows and content hash before anything was written, and did,
with every count of the report equal. A look then read the stored version back: the
parts' checksum and the content hash are the registered ones, no row is out of order,
outside the window or in the holdout, and all 36 parts are the same in every column
as the build worked out again. Step 2c is done. Section 5, "The wider bench, step 2c:
the adjusted pair, built" and "the adjusted pair on B".

*The dividend dates of the wider history: the design look, and the rule (2026-12-06
UTC).* A look on B, read-only, asked what is left to do before a test can read
dividend dates on the wider history. Little: the sorting's table already holds a row
per security and day with a verdict, so it *is* the dates (90,087 a test reads, in
3,551 securities, about 8,800 a year; 96% confirmed by a record and the price). One
thing was missing. On 24 days a security's step is another company's dividend and
more: the rest is its own dividend of the same day, which the adjusted pair keeps in
the price and the table had no date for. A record under the security's own or its
earlier letters fits that rest on 22 of the 24 (for WES under WGP on 13 of 13 days;
AM's six are the thin case, 4 of 6), and for WES and AM those days are every dividend
before April 2019. A small rule now reads the dates, the 24
among them, by the same test the adjusted pair uses
(`research/event_test/security_dividend_dates.py`). Held against the 500's own dates
as a test reads them (the months a dividend is predicted in): 18,350 of the 18,355
ticker-months the test held are held from this table too, and none more; the five are
one company's dividends of 2016, too small to tell and outside its stretch. Nothing is
stored: a test's dates carry a bench's names and its history's content hash, so they
are written when a bench is cut (step 2d). Rough, with nobody left out: a bench of the
top 1,000 holds about 245 payers that are not S&P 500 members on a middle day, the top
2,000 about 746, the top 3,000 about 1,173, against the 407 payers the 500 gave.
Section 5, "The wider bench, the dividend dates of the wider history: the design look
and the rule".

*Decided, mine, each said to the user in a line.* The wider set is "the N most traded
companies on each date", worked out from the bars: no index is copied, so no licence is
needed. N is not fixed here: it is a setting of a card, chosen with what a run could
see in hand. A replication is judged on the names never read. More years stay on the
direction page's Later list.

**The earnings month, the event test's second idea (opened 2026-12-02; `direction.md`, idea 6)**

Where this comes from: the dividend month closed with no finding, and the next bet
proposed was the earnings ideas. The user gave the go for this build on 2026-12-02
("usual email, go"). **New work, opened by that word.** The idea: in a calendar month a
company's results are expected in, its stock earns more than the other regular
announcers do that month (Lamont and Frazzini 2007).

A plain picture: the same two baskets a month as the dividend month, sorted by another
calendar. Last time the question was who is expected to pay a dividend this month; this
time it is who is expected to announce results.

Reused, unchanged: the whole event test (the two baskets, the gap, its luck, the reach,
the planted check, the placebo, the one run, the reading rule). New: a table of
announcement dates read from the SEC's filing lists; the rule for the expected month; a
card that names which kind of dates it reads. Untouched: Box A, every result so far, the
dividend month's card and its fingerprint, the holdout. Size: medium, in three pieces.

| # | Piece | Finish line | State |
|---|---|---|---|
| 1 | The earnings dates of the daily history, as a versioned table (`atp datasets build-earnings-dates`): each announcement on the session it could first be traded | The table on B, its counts as in the look | 🟢 done 2026-12-02 UTC: merged as PR #226, on A and B. The table built on B (`earnings_dates_20261202T220635Z_84479d70`): 1,125 requests to the SEC, none refused; **578 tickers matched and 24,314 announcements, the look's counts to the number** |
| 2 | The rule and the card: results are expected in the month a company announced twelve months before; a regular announcer has exactly four announcements in twelve months; not expected if it has already announced in the month before | The reach on B's real bars. For this piece the card was declared "measure only": what a run could see was worked out, a run refused | 🟢 done 2026-12-02 UTC, same merge. The reach on B, 23 seconds: **a run would find the earnings month four times in five at 4.42% a year (1.75 bp a session), 59% of the published size**; a pass alone needs 2.64% a year. A planted drift is found as often as the arithmetic says. No result of the idea was read |
| 3 | The card confirmed, a rehearsal on a placebo, the one run | A verdict, in % a year | 🟢 done 2026-12-02 UTC: run once, no finding (the verdict closes this cell). **The card confirmed by the user with the reach in hand ("Confirm, go")**: the floor of 20 names and the level of 10% kept, read by the dividend month's rule. The repair to the figure "a month" built with it (below). Merged as PR #227 (`e200004ad`), on A and B. On B, inside the same word: a rehearsal on a placebo, which read luck as it should, then the one run. **The verdict: no edge above 4.42% a year (0.366% a month) in the declared direction; a smaller one could not be told.** Measured: 1.78% a year (0.147% a month), p = 0.19 against a level of 0.10. Nothing is built on the idea as declared, and it is not run again. Section 5, "The earnings month's one run: the result" |

*The look (row 1), read-only, 2026-12-02 UTC.* The data plan serves no earnings dates.
The SEC does, free: a company announces its results in a filing (form 8-K, item 2.02),
stamped with the time the SEC accepted it. The SEC asks every automated reader to give a
contact. The user's is given on their word, sent to the SEC alone, and kept out of the
repo and the logs. The numbers are in section 5, "The earnings dates: what the SEC holds
for our tickers".

*Decided (row 1), mine, each said to the user in a line.* An announcement is a session
with such a filing, dated by its acceptance time: accepted at or after 16:00 New York,
or on a day with no session, it counts on the next session (45% of them are accepted
after the close). Not taken: pairing each announcement with the quarterly report that
follows it, which lets a later filing decide an earlier date. A ticker gets its company
from the SEC's list of today. Left out, and named in the table's report: a ticker the
list does not hold, and a ticker the list now gives to a company that had filed nothing
by the day the history looked the ticker up (a reused ticker).

*Built (row 1).* The client (`ingestion/filings/clients/edgar_client.py`) asks under
five times a second, stops at the first refusal and does not ask again, and never puts
the contact in an error. The pure reading is `research/event_test/earnings_dates.py`.
The build (`EarningsDatesService`) loads a daily history by version id, asks for the
list once and for each matched company once, and registers one file with its report;
the loader checks the file against its registered content hash. With `SEC_USER_AGENT`
empty the build refuses before any request, and so does a history that reaches the
holdout. A worker reset keeps the table: the SEC's list is of the day it is asked, so a
second build is not promised to give the same dates.

*Built (row 2).* `research/event_test/earnings_month.py`. Nothing nearer than two
months back is read as a whole month, as in the dividend rule: a month's holdings are
decided before the month before it is over. The month before is read as far as the
decision sees (the close two sessions before the month). The card gained three fields:
which dates it reads, the exact count, and the month-before rule. A field added later is
part of a card's fingerprint only on a card that sets it, so the dividend month's
confirmed fingerprint is unchanged (a test holds it to the letter). An idea pointed at
the other kind of dates is refused.

*Where it departs from the paper (row 2); for the card's page.*

- Every stock has the same weight. The paper weights by size and gives no same-weight
  figure, so its two figures beside a reading are all sizes (0.613% a month) and the
  largest tenth of companies (0.621%), the second being nearer index members.
- A regular announcer's twelve months end two months back (the paper: one back), and the
  month before is seen only up to the decision.
- An announcement belongs to the month of the session it can first be traded in.
- Tickers are matched with today's list, so 156 of 734 tickers have no dates (11.6% of
  member days for the 147 not on the list). A name with no dates is in neither basket.
  A wrong match puts noise in both baskets and favours neither.

*Checked.* 60 new tests: 10 of the reading, 7 of the rule, 8 of the client (against a
stand-in, no request leaves a test), 19 of the build and the loader, 16 of the card, the
commands, the registry and the event test end to end on a made-up market. The build's
own code was then run on the files the look had downloaded (no request, no price read):
578 tickers matched, 24,314 announcements, and the baskets below. Full suite, folder by
folder: 7,036 pass, none fail; the hooks clean.

*On B (rows 1 and 2), 2026-12-02 UTC,* inside the chunk the user approved. Both boxes
were on the merge (`76280fc06`) first. The contact for the SEC went into B's
`.env.worker` by pipe: only its length was read back, from the file and from a job's
container. The plan (734 tickers, nothing asked), then the build: 317 seconds, 617 MiB
at most, and a report that says what the laptop's dry run said. Then the reach, behind
three gates (the merged commit, the card's fingerprint as the laptop printed it, the
card saying "measured, not run"). The numbers are in section 5, "The earnings month:
what a run could see on B".

*Found at the finish line (row 2): the figure "a month" reads low for this idea.* The
report spreads the sessions counted over every month held. Here 268 of the 2,316 held
sessions are not counted (a basket under 20 names), so it prints 0.324% a month where a
month that is counted holds 0.366%. The figures a session and a year are not touched,
and for the dividend month the two were the same number. The reading rule holds this
figure against the paper's: as it stood it would have said 52% where the like-for-like
share is 59%.

*Repaired (row 3), with the card's confirmation.* A size a month is now of the sessions
a held month has, counted or not (`month_reach.held_and_counted`, the one place the
reach, the run and the reading take it from). Where sessions are held and not counted,
the report says so in a line of its own. With every held session counted the two are
one number, so no line the dividend month printed changes. The reach as the merged code
says it: passes alone above 0.218% a month, found four times in five at 0.366% a month.

*Decided, for the card (row 3), by the user with the reach in hand ("Confirm, go",
2026-12-02).*

- **The floor of 20 names a basket: kept.** Few companies announce in March, June,
  September and December: the expected basket's middle size is 28, 19, 18 and 24 names
  there, against 115 to 226 in the other months. With the bars, on B: the expected
  basket holds 14 to 256 names, and 268 of 2,316 held sessions (thirteen months' worth,
  an eighth) are not counted. Another floor is another card, with a reach of its own.
- **The level: kept at 10%, as a second look.** This is the second idea run on the event
  test. Two looks at 10% each make it 19% that one passes by luck alone (my arithmetic),
  and a pass is read with that. The counter (P3) is not built. Not taken: 5%, where this
  run would pass alone above 3.4% a year and find 5.1% a year four times in five, 69%
  of the published size (my arithmetic, luck as a bell curve).
- **Read by the dividend month's rule** ("Pass + both halves", adopted 2026-12-01), with
  the earnings paper's two figures beside the reading.

*Built (row 3).* The card's fingerprint (`fe43123ced6a...`) is held in the code as the
one confirmed, and the idea is off the list of the measured: `atp research event-test
--idea earnings_month --run` runs that card at its own settings and refuses any other.
Three new tests and five changed: the confirmed card and what is refused (another
floor, another level, other draws), the run end to end on the made-up market, and the
repair, on a made-up month too thin to count. The two tests of the repair fail on the
arithmetic as it was. 183 event-test tests pass; lint clean.

*Run (row 3), the rehearsal and the one run.* 2026-12-02 UTC, on B, on the merge commit
of PR #227 (`e200004ad`), inside the user's "Confirm, go". Section 5, "The earnings
month's one run: the result". In short:

- **The rehearsal on a placebo** held to the letter what a placebo can hold here, the
  months and the names held (111 and 558), and read luck: 0.57% a year, p = 0.32. A
  placebo has baskets of its own, and with them which thin months are counted, so its
  sessions, its reach and its cost are its own.
- **The one run was on the baskets that were measured.** Before any result was worked
  out, in the rehearsal and again in the run, the launcher on B worked the reach out
  again and held five of its lines to the letter: found four times in five at 4.42% a
  year (0.366% a month). The run then said them again.
- **The result: 1.78% a year (0.147% a month), p = 0.19. No pass, so no finding.** By
  the adopted rule: "no edge above 4.42% a year (0.366% a month) in the declared
  direction; a smaller one could not be told". Nothing is built on the idea as
  declared. It is not run again.

*Not built, known.* Linking the old tickers of renamed companies (26 tickers, 2.4% of
member days) and a company's earlier number after a reorganization (XOM has no dates
under its number of today).

**The event test, dividend dates first (opened 2026-12-01; `direction.md`, P1)**

Where this comes from: after library v3 the user asked for ideas from published research,
one at a time, and for a way to feed an idea in and get a verdict out (`direction.md`,
the idea list and the idea pipeline). Asked which piece to start, the user chose "Event
test" (2026-11-30). **New work, opened by that choice.** Its first use is idea 2, the
dividend month.

A plain picture: to learn whether shops sell more in the week before a holiday, line up
every holiday and look at the days around it. The signal screen asks every name on every
day; an event test lines up the dates something happened on.

Reused, unchanged: the return net of each stock's sensitivity to the market, luck as the
signs of whole weeks flipped, the control over many tests, the reach, the planted check
(`research/signal_screen`: its statistics take plain tables, not rows of a library).
New: a table of dated events; a runner for events in place of the library's rows; a
comparison that suits an event repeating every quarter. Untouched: Box A, every result
so far, the simulations, the holdout. Size: medium, in three pieces, each with its
finish line.

| # | Piece | Finish line | State |
|---|---|---|---|
| 1 | The dividend dates of the daily history, as a versioned table (`atp datasets build-dividend-dates`): both sources, and the prices lead | The table on B for all 734 names, its counts as in the sample | 🟢 done 2026-12-01 UTC: merged as PR #221 (`68e66ec93`), on A and B; built on B on the user's go-ahead ("Plan, then build"), 19 seconds, `dividend_dates_20261201T070040Z_a9b6ea54`. **16,677 dates on member days, 578 tickers, about 1,600 a year, 98% confirmed by both sources.** Section 5, "The dividend dates table, built on B" |
| 2 | The test itself: what follows a date, read against luck, with what a run could see and a planted edge first | It finds the planted edge and says what size of edge it could see | 🟢 done 2026-12-01 UTC: built and rehearsed on the laptop, merged as PR #222 (`1b0bc56ab`), on B. A's deploy of it was skipped by the market-hours freeze (merged 13:48 New York); A takes it with the next merge outside the freeze, and nothing on A reads this code. **Decided 2026-12-01, "The published rule":** a stock is "on" for the calendar month a dividend is predicted in from its own past payments (one 3, 6, 9 or 12 months earlier; Hartzmark and Solomon 2013, the rule to be read from the paper in full for the card), compared with the other dividend payers that month. Not chosen: the days before the predicted date; both together. On made-up prices at real size a planted edge is found as often as the arithmetic says (below, "Checked (row 2)"). **The finish line, the reach on B's real bars** (`atp research event-test --reach`), run on the user's go-ahead ("Run it now"): **a run would find the dividend month four times in five at 1.9% a year (0.16% a month), and a pass alone needs 1.1%**; a drift planted on 40 placebos is found as often as the arithmetic says. No result of the idea was read. Section 5, "What a run of the dividend month could see, on B's real bars" |
| 3 | Idea 2 declared and run once | A verdict, in % a year | 🟢 done 2026-12-02 UTC: run once, no finding (the verdict closes this cell). 2026-12-01 UTC: the paper read in full; **the card confirmed and the rule its result is read by adopted by the user** ("Keep 3, 6, 9, 12 for all", "Keep 10%", "Pass + both halves"), before any result was read; what trading the baskets costs counted on B (2.97 bp a month). **The code for the one run is built and tested on the laptop** (`atp research event-test --run`; 152 tests on a made-up market), on branch `research/event-test-dividend-month-run`. Merged as PR #224 (`27b07360b`), on A and B. 2026-12-02 UTC, on B, each on the user's word: a rehearsal on a placebo, which read luck as it should, then the one run. **The verdict: no edge above 1.88% a year (0.156% a month) in the declared direction; a smaller one could not be told.** Measured: 0.99% a year (0.082% a month), p = 0.13 against a level of 0.10. Nothing is built on the idea as declared, and it is not run again. Section 5, "The dividend month's one run: the result" |

*Decided (row 1).* 2026-12-01, "Both, prices lead": a date is read from the step in the
daily history's two closes, and the provider's record confirms it and names the amount.
The two read-only checks behind it are in section 5 ("The dividend dates in the daily
history", "The provider's dividend records against the price steps").

*Built (row 1).* A date is one of four things. **Confirmed**: a record, and a step of
its amount. **Price only**: a step of a dividend's size and no record of any kind that
day (a company whose records sit under another ticker); kept and labelled, so a test can
be read with and without them. **Too small**: a record whose part of the price cannot be
told from rounding. **Disagrees**: a record whose step is not its amount (another
company's record, or a price series restated with another company's dividend); kept to
be looked at, never an event. The allowance for rounding is set date by date: the
furthest two closes rounded to a cent can push the ratio, and 2% more. A step is a
record's amount within the allowance and 2% of the amount, and is seen from two
allowances up. A tenth of the price or more with no record is a split or a spin-off.
Steps the other way are counted: rounding goes both ways and a dividend one, so that
count is the control. The pure reading is `research/event_test/dividend_dates.py`; the
build (`DividendDatesService`) loads a daily history by version id, asks the provider
for every kind of record of its tickers over its window in batches of 50, keeps records
by ex-date, and registers one file with its report. A history that reaches the holdout
is refused. A worker reset keeps the table.

*Checked (row 1).* 40 tests of the reading, 16 of the build, 4 of the command, 1 of the
registry. Eleven rules weakened one at a time in a copy, each caught by its own test.
Rehearsed at size on made-up prices rounded to cents (734 names, 2,600 sessions, 24,731
planted dividends, 94% with a record): 9.5 seconds, about 300 MiB; 24,707 found, **no
date that was not planted**, none the other way. The 24 missed have no record and a
restated price so low that rounding hides them: the method's limit, and by design.
Full suite, folder by folder: 6,859 pass (6,799 before), and one test added after its
folder had run passes with its file; the hooks clean.

*Open (row 1), after the build.* The records of the window's last weeks do not come
back (77 dates on member days from 2026-04-06 on are price only for that reason): a
request that ends later, with records still kept by ex-date, would bring their amounts.
Proposed, not done; it asks for records filed in the holdout's weeks, so it is the
user's call. A record under a company's other ticker is not looked for, and on member
days it hardly matters (47 dates before April 2026). Closed: a ticker with a dot is
served (BF.B, 43 confirmed). Withdrawn: FI's seven days for the leave-out list (they
are six years before FI is a member; nothing reads them). For row 2: an event counts
on a member day only, and the leave-out list applies as in the screen.

*Decided (row 2).* 2026-12-01, "The published rule": a stock is "on" for the whole
calendar month a dividend is predicted in, and is compared with the other dividend
payers that month. The rest follows rules already in force, and was not put as
questions: the close a holding is decided on is not the close it trades at (the
screen's rule), the return is the one net of each stock's sensitivity to the market
(v3's decision 1), luck is the signs of whole weeks flipped, and one cell is read at
10%.

*Built (row 2).* A plain picture: each month the dividend payers are sorted into two
baskets, those expected to pay this month and the rest, and the test asks whether the
first basket did better than the second, day by day. Over a year every payer sits in
both baskets, so a stock that simply does well cancels; what is left is the month.

- **Predicted** (`predicted_month.py`): a dividend is predicted for a name in a month
  when it went ex-dividend 3, 6, 9 or 12 months before. A payment is a date the table
  reads as a dividend (confirmed, price only, too small); not one whose record
  disagrees, not a special. **A payer**: a payment in one of the twelve months that
  end two months back. Nothing nearer is read: a month's holdings are decided before
  the month before it is over.
- **The timing** (`gap.py`): decided at the close two sessions before the month, with
  the sensitivity known there; entered at the last close before the month; held to the
  month's last close. Held: a payer that is counted on the entry's session (an index
  member, not left out), with a bar to trade at and a known sensitivity.
- **The gap of a day**: the mean return of the first basket less that of the second,
  each name's return net of the market's move times its own sensitivity, each name
  counting the same. A day is counted when each basket holds at least 20 names. A
  named failure loses everything the session after its last.
- **The edge** is the mean gap over the days counted. **Luck** flips the signs of
  blocks of five counted sessions, as the screen does.
- **The placebo**: every payer's predicted months handed to another payer. If
  dividends do move prices in their month, both placebo baskets hold the same share of
  names truly in theirs, so a placebo shows luck alone. A drift planted on a placebo
  has to be found as often as the reach's arithmetic says.
- **The card** (`ideas.py`): the idea as data, hashed over every field, and declared
  **measured only**: `atp research event-test --idea dividend_month --reach` works out
  what a run could see and reads out no result; without `--reach` the command refuses.
  The reach path does not compute the idea's edge at all (`gap.gap_luck`).
- **What is read** (`event_test_service.py`): the daily history as the screen reads it
  (its two loading rules lifted out of the screen's service and shared), and a dividend
  dates table that says it was read from that same history, checked by content hash. A
  name on the list of wrong bars is out from the longest month before a listed bar to
  thirteen of the longest months after it: a prediction reads dates thirteen months
  back, which is longer than the year a sensitivity is fitted on.

Mine so far, on the card and to be confirmed with it (row 3): at least 20 names a
basket; one cell at 10%; a payer's twelve months; the rule's lags as summaries of the
paper give them. The paper is to be read in full before the card is confirmed: as the
summaries have it, a name paying twice a year is predicted in two months too many.

*Checked (row 2).* 74 tests: 15 of the prediction, 24 of the gap, 5 of the card, 8 of
the report, 12 of the service, 4 of the loader, 6 of the command. 47 rules weakened one
at a time in a copy, each caught by a test about that rule. Rehearsed at size on
made-up prices (734 names, 2,607 sessions, eleven sectors that move together, payers
whose dates slip a month now and then): 13 seconds with 40 placebos. The numbers are in
section 5, "The dividend month test: built, and rehearsed on made-up prices". In short:
a drift of the reach's own size is found on 30 of 40 placebos (32.0 expected) and in 15
of 20 whole made-up markets (16 expected); with nothing planted 3 of 40 and 2 of 20
pass (4.0 and 2 expected). Full suite, folder by folder: 6,934 pass (6,860 before),
every folder clean; the hooks clean.

*Found (row 2).* What a run could see is blind to which way the gap points, and not
quite to its size: luck reads how large each week's gap is, and a true edge makes every
week's gap a little larger. At an edge the run would find four times in five the reach
widens by a few per cent; at one more than twice that, by about a fifth (the made-up
market of the tests, 26 months). Smaller on a longer history. Written where the reach
is worked out (`month_reach.py`), and tested.

*The finish line (row 2).* Run on B 2026-12-01 19:04 UTC on the user's go-ahead ("Run
it now"), 26 seconds, exit 0. On the real bars a run would find the dividend month four
times in five at **1.88% a year** (0.156% a month), and a pass alone needs 1.13%. That
is two to three times sharper than the score of library v3 on the same history (4.2 to
6.4% a year). A drift planted on 40 placebos is found on 13, 31 and 38 at half, one and
one and a half times the reach (16.5, 32.0 and 38.9 expected); with nothing planted 4
pass (4.0 expected). Summaries of the paper put the published size near 0.4% a month
against the other payers, so the run can see the idea if about two fifths of that is
left in index names since 2017. The reach is before costs. Section 5, "What a run of
the dividend month could see, on B's real bars".

*Found at the finish line (row 2), and counted.* Names are predicted in more months
than they pay in: two fifths of a payer's months, where a clean quarterly schedule
gives a third. Counted on B the same day on the user's go-ahead ("Count hits, then the
paper"), and only counts of dates read out: **of the predicted name-months, 78.8% had
a dividend**; of the others, 1.1% had one anyway; of the months a dividend came, 98.0%
were predicted. Of the predicted months without one, 87% had it the month before or
the month after: ex-dates wander across month borders. Names paying once or twice a
year are 4% of the holdings and change little. If the effect sits in the true dividend
months only, the gap a run measures is about 78% of it. Section 5, "How often a
predicted dividend month holds a dividend".

*Open (row 2).* For row 3: what a month next to the dividend carries; the
costs of two baskets that change every month, which the rule a result is read by has to
carry; whether the predicted baskets lean to sectors; the paper's own rule and its own
size, read in full. Not handled, and small: DOC's
dates before it is a member disagree with their records, so they are not payments, and
DOC reads as a payer some months late (one name of about 470 held); its sensitivity
reads four slightly false moves in its first year as a member. Closed for this idea:
the window's last weeks without records (row 1) are read by nothing here. The last
month held, May 2026, reads payments up to March 2026, and a price-only date counts as
a payment.

*Row 3, started 2026-12-01 ("Count hits, then the paper").* The count is done (above).
**The paper could not be fetched from here.** The journal's copy is behind a paywall, and the summary's
site and SSRN refuse automated readers; neither was worked around. Read instead: the
paper's abstract, as two catalogues reproduce it, and the introduction of the authors'
later paper (Hartzmark and Solomon, "Predictable Price Pressure", NBER 30688, 2022).

- From the abstract: the comparison is ours ("relative to dividend-paying companies in
  months without a predicted dividend"); the size is given in words only ("as large as
  the value premium, but less volatile"); and prices rise more "in the period before
  the ex-day" with "larger reversals afterward".
- From the later paper, in the authors' words: price pressure "in the lead up to a
  dividend ex-day, and negative returns thereafter".
- **Not confirmed from the paper itself:** the rule's lags, and whether the rule reads
  how often a name pays; the size (37 bp a month against the other payers is one
  summary's figure, of an early draft); the sample and its years; anything by company
  size or on costs.

What it means for the card: the effect is described around the ex-day, a rise before it
and a fall after it, and a calendar month holds some of each. A predicted month whose
dividend came the month before (a tenth of the predicted basket, by the count) sits in
the fall. The rule and the size the result is compared with stay unconfirmed until the
paper is in hand. A person can download it (the working paper on SSRN, or the journal
through a library), and the user will ("I'll download it", 2026-12-01); read from a
file here, it settles the open points.

*Row 3, the paper read in full (2026-12-01).* The user downloaded the journal's
version and it was read from the file, all 21 pages. Section 5, "The paper, read in
full". In short:

- **The rule is the declared one for our case.** The paper sets the lags by how often
  a company pays, and for "a dividend of unknown frequency" uses 3, 6, 9 and 12 months
  (p. 644). Our records carry no such code, so every dividend of ours is of unknown
  frequency.
- **The size, against the other payers: 0.37% a month with every stock the same
  weight, 0.28% weighted by company size** (Table 3); in 1986 to 2011, 0.47% and 0.27%
  (Table 10). Index members are large companies, so the lower figures are the ones to
  hold a result against.
- **What the reach stands for:** a run finds 0.156% a month four times in five, which
  is 56 to 58% of the size-weighted figure. A run that finds nothing says "no edge
  above 0.16% a month", under what the paper reports for large companies up to 2011.
- **The edge is in the timing:** about +0.54% from the announcement to the ex-day and
  -0.72% in the 40 days after it (Table 4).
- **Costs are not worked out in the paper.**

*Decided (row 3), the lags.* 2026-12-01, "Keep 3, 6, 9, 12 for all": every payer is
predicted from a payment 3, 6, 9 or 12 months back, which is the paper's rule for a
dividend of unknown frequency. Not chosen: how often a name pays read from its year of
payments (a method of ours, a code change, and the reach measured again, for one point
of hits).

*Mine (row 3), by the plain default and said to the user.* Monthly payers stay in, and
are predicted every month (0.3% of the holdings; the paper leaves them out, and telling
them apart here needs a threshold of ours). REITs and members incorporated abroad stay
in: the test is of the index as it is, and the card says the paper left them out.

*Counted (row 3), what trading the two baskets costs.* 2026-12-01 23:34 UTC, read-only
on B on the user's go-ahead ("Run it now"), 14 seconds, on the reach's own baskets; who
is held was counted and no return of a holding was worked out. Section 5, "How much the
two baskets change from month to month". In short: a fifth of a month's predicted
basket was in it the month before, so most of it is sold and bought again each month.
At the pipeline's 1 bp a trade one way that is **2.97 bp a month (0.36% a year) for the
two baskets together, and 1.71 bp a month (0.21% a year) for the predicted basket
alone**. Against the 15.6 bp a month a run can find, a fifth. Every further 1 bp of
cost a trade takes the same again; at about 5 bp a trade the cost is the size of what
a run can find (my arithmetic).

*Decided (row 3), the level a result has to pass.* 2026-12-01, "Keep 10%": one cell,
and a tenth of passes allowed to be luck, as on the card. Not chosen: 5%, which would
move what a run finds four times in five from 0.156% to about 0.18% a month (my
arithmetic from the spread of luck, not measured) and need the reach run again.

*Mine (row 3), said to the user with the reason, no objection.* At least 20 names a
basket: it never decides anything here, the smallest basket held had 83. A payer's
twelve months end two back: the month before is not over when the baskets are decided.

*Adopted (row 3), the rule the one result is read by.* 2026-12-01, "Pass + both
halves", before any result of the idea was read. It is the rule of library v3 in what
a finding is, with the cost counted above and the paper's size beside it.

- **A finding**: the gap passes against luck at the card's level (one cell, 10%, in the
  declared direction) and is above zero on the first half and on the second half of the
  sessions counted, each on its own.
- **Passes, and one half is not above zero**: reads "passes the control, not a
  finding", and is shown as it is.
- **Does not pass**: reads "no edge above" what the run could see (0.156% a month,
  1.88% a year), "a smaller one could not be told". Not "nothing there".
- **The paper's size is printed beside every reading**: 0.28% a month weighted by size,
  0.37% with every stock the same weight.
- **Costs.** A pass alone needs 9.3 bp a month and trading the two baskets costs 2.97
  at 1 bp a trade, so a finding is above that cost by what it is. It is printed with
  the cost of a trade at which it would be gone (the edge a month over 2.97).
- **One direction.** A gap the other way does not pass, and is not read as a finding
  turned round.
- **A finding is a candidate, not a result.** The platform only buys: what a finding
  names to build is the predicted basket held for its month, and nothing is benched
  until that clears the research pipeline's own gates, the holdout included.
- **One run.** Other lags, other dates or other names are another card, declared before
  it is read and counted as another look.

What the two halves add, worked out before the choice on made-up luck shaped as a bell
curve, the halves apart from each other (my arithmetic, not a measurement on our bars):
with nothing there 10.0% of runs pass and 9.0% are findings; with an edge the size a
run can find, 79.9% and 76.7%; with that edge in the first half only, 79.9% pass and
47.9% are findings. So the halves cost three points and catch an edge that has gone
about one time in three: both halves' sizes are printed beside the reading, and read.
Not chosen: a pass alone as a finding.

The size a result is held against is the paper's own, both weightings named. Nothing
of the card is left to settle.

*Built (row 3), the code for the one run.* 2026-12-01, on the laptop. Section 5, "The
code for the one run". In short:

- **`atp research event-test --run`** runs the idea once and reads its result by the
  adopted rule: the gap, its p-value against the same draws of luck the reach was read
  from, the gap on each half, each basket's own return net of the market, what trading
  the baskets costs (counted on the run's own baskets), and the reading, with the
  paper's size beside it.
- **It runs the confirmed card at the card's own settings and nothing else.** The
  card's hash as the user confirmed it is in the code (`5570627e3939`, the card the
  reach was worked out for). A card changed since is refused, and so are other draws
  or another seed: the edge of a gap is the same at any, so a run "to rehearse" at
  others would read the idea's result.
- **A rehearsal is a placebo** (`--run --placebo`): every payer's predicted months
  handed to another payer. The whole path runs on the same bars and what it reads is
  luck, so it says nothing of the idea.
- **Tested on a made-up market** (152 tests): 5 bp a session planted in the dividend
  month reads "a finding"; nothing planted reads "no edge above" what the run could
  see; an edge gone by the second half reads "passes the control, not a finding"; a
  gap the other way does not pass.

*Run (row 3), the rehearsal and the one run.* 2026-12-02 UTC, on B, on the merge commit
of PR #224 (`27b07360b`), each on the user's go-ahead. Section 5, "The dividend month's
one run: the result". In short:

- **The rehearsal on a placebo** held to the letter what a placebo can hold, the months,
  the sessions and the names held (111, 2,316 and 559), and read luck: 0.21% a year,
  p = 0.41. A placebo has baskets of its own, so its reach and its cost came out near
  the measured ones and not equal.
- **The one run was on the baskets that were measured.** Before any result was worked
  out, the launcher on B worked the reach out again: found four times in five at 1.88%
  a year, as on 2026-12-01. The run then said the cost again: 2.97 bp a month to trade
  the two baskets.
- **The result: 0.99% a year (0.082% a month), p = 0.13. No pass, so no finding.** By
  the adopted rule: "no edge above 1.88% a year (0.156% a month) in the declared
  direction; a smaller one could not be told". Nothing is built on the idea as
  declared. It is not run again.

**Signal screen, library v3: what the screen can see, worked out first (opened 2026-11-29)**

Where this comes from: library v2 on ten years of SIP daily bars read "could not tell"
at every horizon (section 5). Worked out after that run: a row had to beat the other
names by about a tenth a year, alone, to pass. The user asked "maybe we have settings
wrong?" and, shown three changes for a library v3 fixed before it runs, said "yes lets
do this" (2026-11-29): fewer tests, each with a written reason; returns net of each
stock's sensitivity to the market; and first, a known edge planted in the real bars, to
measure the smallest one the screen finds. **New work, opened by that decision; not on
the plan before it.** It stays inside US equities and the stack as it is (the user's
steer, stage 2 board point 9).

A plain picture: before weighing anything on a scale, put a known weight on it. If the
scale cannot show a kilo, nothing it says about a kilo counts. v2 was weighed first and
the scale checked after.

Reused, unchanged: how an edge and luck are measured, the control over many tests, the
reader's rules for bars, the reading rule's three tests of a finding, library v2 and its
result. New: the reach (what a run could see, read from luck's draws alone, with no
edge and no p-value read out); a third kind of return (the market's move taken off at
each name's own sensitivity to it, from the past year only); a planted check on
placebos. Untouched: v2's numbers (the same code path, a test holds it), the 5-minute
dataset, the pipeline, the gates, the bench, Box A, the feeds, the holdout. Size: two
new modules and about 30 tests on the laptop, one PR; then one run on B of about ten
minutes; the library itself comes after, in decisions taken one at a time.

**A correction of mine.** I told the user the target was "seeing 2 to 3% a year". My
arithmetic from v2's own result says a usual cell will more likely reach 3 to 6%, and 2
to 3% only the sharpest rows: nine years put a floor under any one test. Row 5 replaces
that arithmetic with a measurement, before anything is designed to it. **Measured
2026-11-30 (row 5): 5% to 9% for a usual cell and 3% to 4% for the sharpest quarter. My
second figure was too hopeful as well**, and for the same reason as the first: I took
the residual return to take off what it takes off made-up prices.

**What is known before row 5**, from v2's own result file (each cell's largest draw plus
0.84 of luck's width: an upper bound on "found four times in five" as one of 416 cells;
% a year; sharpest quarter / middle / bluntest quarter of the 52 rows):

| Held | Less the other names | Raw |
|---|---|---|
| 1 session | 6.4 / 12.9 / 20.4 | 16.6 / 22.3 / 37.8 |
| 5 sessions | 5.9 / 10.7 / 14.0 | 16.1 / 21.6 / 29.1 |
| 10 sessions | 5.0 / 9.2 / 12.3 | 15.3 / 19.9 / 25.2 |
| 21 sessions | 4.7 / 7.4 / 9.6 | 13.3 / 16.1 / 21.0 |

So as v2 was set, a usual row needed a true edge of 7% to 13% a year over the other
names to be found four times in five. Twenty cells in place of 416 lower each number by
about a fifth (the same on made-up prices and by the arithmetic). What the residual
return takes off the real bars is not known: on made-up prices with a market in them it
is about three tenths, and the real bars are not made-up prices. Row 5 measures it.

| # | To decide with the user, one at a time | State |
|---|---|---|
| 1 | The kind of return v3 reads: less the other names (as v2), less the market at the name's own sensitivity, or both | ✅ **decided 2026-11-29 (user: "Market-adjusted"): the residual return alone**, each name's move less the market's at the name's own sensitivity. Shown before the answer: on the real bars it is about a tenth sharper at holds of five sessions or more (a usual row as one of 20 cells at 21 sessions: 4.9% a year for 5.4%); it leaves out the 0.3% of decisions where a name has under 126 days behind it; v3's numbers are then not to be set beside v2's cell for cell. Not both: reading every row twice doubles the cells and gives back most of the tenth |
| 2 | How many cells, and which rows at which horizons, each with its reason (stage 2 board point 9's candidates; the user's reading notes only when they say) | 🟡 **the shape is decided 2026-11-29 (user: "One combined score"): several rules, each with a written reason, blended into one score per name per day, and the score's top group tested once per horizon: 4 cells**, in place of some twenty single rules. Shown before the answer: a rule is found only if its edge a year is about 1.1 times its own yearly wobble as one of 20 cells, 0.9 as one of 4 and 0.7 alone, so the count of cells is the weak lever and the rule's own ratio the strong one; one simple rule on large names usually sits near 0.3 to 0.5 (my reading, not measured); weak edges that are independent add while their wobbles partly cancel (reasoning, not measured: the reach measures the score's wobble blind, and only the run can show its edge). The other answers offered: single rules the reach says can be judged (mostly v2's own, so a second look at the same history), new kinds of rule (overnight, earnings, sector, market state), the user's reading notes first. **Held to: no row enters v3 on v2's numbers** (v2's smallest p-value was 0.0045 and one of 20 cells passes alone at 0.005); a written reason and the blind reach only. New code: a row that ranks by a score of several readings (own PR), its reach on B before any result is read. **What goes in, decided 2026-11-29 (user: "All four ideas, no picking"): every ranking idea of library v2 as the library declared it before v2 ran**, grouped as it was headed there: momentum (12 months to 1 month ago, 6 months to 1 month ago), reversal (5 sessions, 21 sessions), volatility (60 sessions), stretch (the 20-session z-score); one equal vote an idea, the directions declared then, no weight fitted. Shown before the answer, and owed one question earlier: **each of these was already seen alone on this history** (section 5, "Seen in the result and not findings": momentum nothing and the sign turning between the halves; the week's losers weakly up in both halves, p about 0.11; the jumpy names doing better, against the declared direction), on returns less the other names and raw, not on the residual return, which no row has been read on. So a pick of "the good ones" would be a pick on v2's numbers; taking all of them as declared before is the one choice no result decided. My expectation, said before the answer: it will not pass; what it buys is the first reading that can say "no edge above so much a year" in place of "could not tell", and the code a later score reuses |
| 3 | What a design has to be able to see before it is run, and what "nothing there" then says | ✅ **decided 2026-11-30 (user: "All four holds"): v3 is run as it was declared, 4 cells, and each "nothing there" is stated with its own number, written before the run** (row 5b: found four times in five at 6.4 / 5.5 / 4.9 / 4.2% a year for holds of 1 / 5 / 10 / 21 sessions, the bar 5.0). At 10 and 21 sessions, where the reach is at or under the bar, a cell that does not pass reads "no edge large enough to pay its costs". At 1 and 5 sessions, where it is above, it reads "no edge above 6.4% (5.5%) a year; a smaller one could not be told". Nothing is picked and nothing dropped, and a large edge at a short hold would still be found. The other answers offered: only the two horizons that see the bar (2 cells, about 4.4 and 3.7% by my arithmetic, the short holds never looked at); sharpen first by taking off what the picked names share and run later (new work, and it reopens decision 1). To write into the reading rule with row 7: the numbers are the reach of the run's own settings and bars, so they are measured again if the bars change (row 6 changes them). **Measured again on B 2026-12-01 UTC with the listed bars left out (row 6b): 6.4 / 5.5 / 4.9 / 4.2% a year still, so the four sentences stand as written** |
| 4 | The listed bad days and stretches of the SIP history: how they are left out | ✅ **decided 2026-11-30 (user: "Bench until clear"): a name with a listed day is not counted from 21 sessions before the day until no look-back reads it any more (about a year after)**; the stretches as the rule of 2026-11-29 has them. It widens that rule, which left out the decisions whose return holds a listed day. Shown before the answer, read from the code and not measured: the false move of a listed day is read in three places, the return of a holding that spans it (up to 21 sessions before), the name's own signals (a 12-month momentum reads it for a year) and the name's sensitivity to the market, fitted on 252 sessions of moves, on which the residual return rests; and it is in the market's own move that day. A wrong signal on a true return only dilutes; a wrong sensitivity makes the name's residual return wrong for a year. One rule in place of two special cases, at a cost of at most about 0.4% of the decisions counted (my arithmetic, an upper bound; the build counts it). Not taken: returns only, as the rule said (at most about 0.13%); the prices repaired by hand (13 numbers from outside, prices the provider never gave). A bar taken out does not do it: the false move is between the day before and the day after, and stays in the gap. **Counted by the build (row 6): 3,642 of 1,184,208 decisions, 0.31%**; of them 1,107 for five days the wider rule brought into reach, added on my call while the user was away and **kept by the user 2026-11-30 ("Keep all five")** |
| 5 | How a cell passes in v3's run: together with others, as the control has it, or only alone | ✅ **decided 2026-11-30 (user: "Keep it as declared"), before any result of the score was read: the control stays as it is**, Benjamini-Hochberg at 10% over the run's 4 cells, so cells may pass together. Shown before the answer, measured on the laptop on made-up prices: of 40 markets with nothing in them the rule read tradeable findings in 2 (v2's rule: 1 of 40), both through three overlapping horizons passing together with p-values of 0.027 to 0.059, and no cell of the 160 passing alone (alone needs 0.025). That is inside what the control promises (at most about one in ten). A finding is a candidate that the pipeline's gates and the holdout still test, and the "2 of 40" is in the rule's words beside any finding. Not taken: a cell has to pass alone (none of the 40; the reach's numbers would describe the test exactly; a real edge a little under the line at several horizons would read as no finding). Section 5, "Library v3 declared: the rule its run is read by" |

| # | Item | State |
|---|---|---|
| 1 | Code: the reach (`research/signal_screen/reach.py`; `atp research signal-screen --library v2 --daily-history <version> --reach`, with `--returns`, `--reach-cells`, `--plants`). For every cell: the edge above which it passes the control alone, and the true edge found four times in five, a holding and a year. Read from luck's draws and the seed, so the run that follows holds each cell to exactly that number; no edge, p-value or hit rate is in the report (a test scans every key) | ✅ merged as PR #216 (`9554e8878`) |
| 2 | Code: the residual return (`sensitivity.py`): each name's slope on the market over the 252 sessions ending on the decision's day (at least 126 of them; else not measured), the market being the members' mean move. Nothing after the day is read (a test changes the future and the past's slopes do not move). In no declared library: only the reach measures it | ✅ merged as PR #216 (`9554e8878`) |
| 3 | Code: the planted check. A known drift is planted in the returns and read by the whole rule (control, both halves, half the names). On a **placebo** only: a row's firings moved to other names, so the row's own edge is never read out. Not on raw returns (a placebo keeps the row's days, and the days can time the market) | ✅ merged as PR #216 (`9554e8878`) |
| 4 | Rehearsal on the laptop on made-up prices with a market and a stormy stretch in them: small, then at the real size (time and peak memory against B's ceiling); suite and hooks; commit and push on the user's word; merge and deploy by the user | ✅ rehearsed 2026-11-29 (`rehearse_reach.py`, rehearsal folder). Small (576 sessions, 50 names, four rows): the shares of the market put in, 0.4 to 1.8, come back 0.44 to 1.60; a drift of the reported size passes in 12 and 14 of 16 placebos where the arithmetic says 12.8. At the real size (2,607 sessions, 736 names, all 52 rows on three kinds of return, declared settings, as 416 / 104 / 40 / 20 cells, 8 rows' placebos): **247 seconds, peak 875 MiB** of B's 3,055; run twice, the same report; a drift of half the reported size passes in 2 of 32 placebos (2.8 expected), of the size in 25 and 23 (25.6), of half as much again in 32 (32.0), and every one that passes is a finding by the whole rule. **The sizes it prints there are of made-up noise and say nothing of the real bars** (v2's real luck was about three and a half times as wide); what carries over is that the machine does what the arithmetic says. **v2 is as it was**: its rehearsal at the real size (`rehearse_longer.py`, declared settings), run again on the changed code, gives the report saved before the change, the same in every field of all 416 cells. Suite, one folder at a time (`suite_reach/`): **6,721 passed, 0 failed** (5 skipped, 1 unexpected pass, 42 deselected; 6,672 before, 49 new cases). Hooks (ruff, format, mypy) pass. Committed and pushed on the user's word ("Commit and push both": `26e654162` the plan, `e4cb6e966` the code), merged by the user as **PR #216 (`9554e8878`)**; checked 04:43 UTC 2026-11-30: A and B both on it, checkout and image, and the two new modules load on B |
| 5 | The reach on B on the real SIP history (go-ahead needed): library v2's 52 rows on the three kinds of return, as one of 416, 104, 40 and 20 cells, placebos planted. Reads the same bars v2 read; nothing from the holdout; no result of any row. Numbers into section 5 | ✅ ran 2026-11-30 04:44 UTC on the user's go-ahead ("Run it"; exit 0, 286 seconds, peak 1,143 MiB of 3,055). **The two changes sharpen the screen by about three tenths, not the several times it needs.** A usual row, to be found four times in five: 12.5 / 10.2 / 8.7 / 7.0% a year (1 / 5 / 10 / 21 sessions) as v2 was set; 9.1 / 6.8 / 6.1 / 4.9% as one of 20 cells on the residual return. The residual return takes off about a tenth (three tenths on made-up prices); twenty cells for 416, about a fifth. In one number: a rule is found only if its edge a year is about 1.1 times its own yearly wobble (1.4 as v2 was set), whatever the rule; that comes from 9.35 years, not from a setting. The planted check holds on the real bars: a drift of the reported size passes in 50 and 53 of 64 placebos (51.2 expected), and every pass is a finding. Section 5, "The reach on the SIP history" |
| 5a | Code: a row that ranks by a score of several ideas (`library.py`: `standing`, `Idea`, `Score`; a row has conditions, or one rank, or one score). Each reading becomes the name's standing among the names counted that session, 0 to 1, turned over where the idea says a high reading is followed by a lower return; an idea's vote is the standing of the average of its readings' standings (one equal vote an idea however many readings it has); the score is the average of the votes; the row holds for the top fifth. No weight is fitted. **Library v3** (`libraries.py`): one row, `s.v2_ideas_top`, its ideas read from the same table v2's ranking rows are built from (a test holds the two together), declared for the daily history on the residual return (`RETURNS`), and **measured only** (`MEASURED_ONLY`): `--reach` works, a run is refused at the command line and again in the service, so no result of the row can be read before the run is declared (row 7) | ✅ built 2026-11-30 UTC; committed and pushed on the user's word ("Commit and push": `70e82e112` the plan, `6cbe36d86` the code), merged by the user as **PR #217 (`ea89d5ec3`)**, whose files are the files tested (no difference between the two). Checked 21:23 UTC 2026-11-30: **B is on it** (the checkout, and the image built 21:13 UTC; inside the image library v3 loads with its one row, the hash below, the residual return, measured only; no job running, the lock free). **A was not at that check: still on PR #216 (`9554e8878`)**, the checkout and both the app and the scheduler, last started 04:35 UTC, and A's own deploy log had no line for this commit. The cause, read from the workflow and the logs: CI finished at about 16:13 New York on a trading day, inside the market-hours freeze (09:00 to 16:30), where A's deploy skips its step and still ends green; B's has no freeze and deployed at 21:13:49 UTC. The user ran A's deploy again after the freeze; **checked 21:47 UTC: A is on it** (the checkout; the app healthy and the scheduler running on the new image, started 21:47:08 UTC, no restarts; a line for the commit in A's deploy log; `NO_LIVE_TRADING` true). The PR changes the screen's library, its service and its command and nothing the scheduler's loop runs, and the reach runs on B alone, so row 5b does not wait for it. Hash of v3 `8375e615c935…`, pinned by a test; v2's hash has not moved. 24 new test cases (standings and ties, one vote an idea, a name without a reading, nothing after the decision's session is read, what the hash covers, the two refusals). Rehearsed at the real size on made-up prices (`rehearse_reach.py v3`: 2,607 sessions, 736 names, declared settings, residual, 4 cells, one placebo): **17 seconds, peak 862 MiB** of B's 3,055; a drift of half the reported size passes in 0 of 4 placebos (1.2 expected), of the size in 3 (3.2), of half as much again in 4 (4.0). The sizes it prints are of made-up noise and say nothing of the real bars. Found on the way: a firing is set against the same name's days more than the row's reach away, so a score that reaches back a year needs some 820 observed sessions (the SIP history has 2,355; a short history is reported as not tested, and a test holds that). Suite, one folder at a time (`suite_v3_score/`): **6,745 passed, 0 failed** (5 skipped, 1 unexpected pass, 42 deselected; 6,721 before). Hooks (ruff, format, mypy) pass |
| 5b | The reach of library v3 on B on the real SIP history (go-ahead needed, after the merge and the deploy): `atp research signal-screen --library v3 --daily-history daily_history_20261130T020905Z_42a94959 --reach --plants 1`. One row, the residual return, as one of 4 cells. Under a minute; the same bars v2 read; nothing from the holdout; no result of the row. Says what edge a year the score would have to earn to be found, which is what decision 3 is taken on | ✅ ran 2026-11-30 21:27 UTC on the user's go-ahead ("Run it now"; exit 0, 30 seconds, peak 951 MiB of 3,055). **Found four times in five: 6.4 / 5.5 / 4.9 / 4.2% a year (1 / 5 / 10 / 21 sessions) against a bar of 5.0: at 10 and 21 sessions the score could show an edge the size of the bar, at 1 and 5 not quite.** The score is about as sharp as a usual v2 row: its luck is 0.73 of a usual ranking row's (the ideas' wobbles cancel by a quarter, not by half), and most of the step from v2's figures comes from 4 cells in place of 20 or 416. The same firings on unrelated names would need 3.1 / 2.6 / 2.2 / 1.9%: over half of the score's luck is its names moving together after the market is taken off (my reading), which is where a gain of two times or more could sit; not measured. The planted check had one placebo (0 / 1 / 4 of 4 for 1.2 / 3.2 / 4.0 expected): too few to say anything; the one that counts is row 5's 64. Section 5, "The reach of library v3" |
| 6 | The leave-out of the listed days and stretches, in code (own PR), before row 7 | ✅ **built on the laptop 2026-11-30 while the user was away (their word: carry on with my recommended option); committed and pushed on the user's word ("Commit and push": `6c73e0ce6` the plan, `bed46973a` the code), merged by the user as PR #218 (`cc4692046`)**, whose files are the files tested (no difference between the two). **Checked 00:08 UTC 2026-12-01: A and B are both on it.** A: the checkout; the app healthy and the scheduler running on the new image, started 23:54 UTC; a line for the commit in A's deploy log; `NO_LIVE_TRADING` true (the merge came at 18:48 New York, after the market-hours freeze, so A's deploy ran). B: the checkout, and the image built 23:53 UTC; inside the image the list has its 22 entries, v3's hash has not moved and it is still measured only; no job running, the lock free. The list is in code beside the named failures (`history.LEFT_OUT`: 18 days, 4 stretches). One table says who is counted (a member, and not left out), and the decisions, the market's move, each sensitivity and the ranks all read it. A name is out from 21 sessions before a listed bar until the session after its 252nd bar past it, or 253 sessions past it, the later. No switch; the result file and the printed report say what was left out. **It takes 3,642 of 1,184,208 decisions (0.31%).** Checked by reading one history twice, right and with the listed bars made wrong: nothing counted changes (all 52 rows of v2, the score, the sensitivities, the three returns), on made-up prices in the suite and on the real SIP bars on the laptop; each margin a step shorter fails the test. **Five days are on the list that were not named on 2026-11-29** (WRK 2016-05-16, XRX 2017-01-03, DD 2019-06-03, TT 2020-03-02, RTX 2020-04-03; the same line, found once look-backs counted; 1,107 of the 3,642 decisions): **kept, decided 2026-11-30 (user: "Keep all five")**. Not taken: striking them, which counts the five names for a year with a false move in their look-backs. Suite and hooks 2026-11-30: **6,760 passed, 0 failed** (5 skipped, 1 unexpected pass and 42 deselected, as before; 6,745 at the last count plus 15 new), in 25 pieces on the laptop; the hooks clean. Rehearsed on the laptop on the real bars: v3's reach with the list is 6.4 / 5.5 / 4.9 / 4.2% a year still. Section 5, "The leave-out of the listed bars" |
| 6a | The planted check for a library of one row: `--plants` with more placebos than rows gives a row several (proposed in section 5, "The reach of library v3"). **New, small, built on my call; rides with row 6** | ✅ built on the laptop 2026-11-30 with row 6. **Kept, decided 2026-11-30 (user: "Keep it")**, in the same PR, merged as PR #218 (`cc4692046`), on A and B. Not taken: striking it (v3's planted check stays at one placebo); a PR of its own. A reach asked for with no more placebos than rows draws the ones it drew before (a test), so v2's can be made again. The placebos of one row share its days: fewer separate checks than their number. Rehearsed on the laptop on the real bars with 20 placebos: a drift of the reach passed in 67 of 80 (64.0 expected); B's run (row 6b) says the same |
| 6b | The reach of library v3 measured again on B, on the bars as row 6 leaves them (go-ahead needed, after the merge and the deploy): the same command as 5b with `--plants 20`. Decision 3's sentences quote these numbers. The laptop's rehearsal of it reproduced B's earlier file to the last figure, so B is expected to say what the rehearsal said (about two minutes, about 1.1 GiB of 3,055) | ✅ ran 2026-12-01 00:09 UTC on the user's go-ahead ("Run it now"; exit 0, 136 seconds, peak 1,187 MiB of 3,055). **Found four times in five: 6.4 / 5.5 / 4.9 / 4.2% a year (1 / 5 / 10 / 21 sessions) against a bar of 5.0, as before the list** (6.42 / 5.48 / 4.88 / 4.19 where it was 6.38 / 5.50 / 4.89 / 4.23). Every cell and every placebo in B's file is the laptop rehearsal's. **The planted check holds: a drift of the reach passes in 67 of 80 placebos (64.0 expected)**, every one a finding; of half the reach in 30 (23.3); of half as much again in 79 (79.0). Found on the way, on the laptop (the piece in between: 20 placebos with nothing left out): **the wrong bars had widened the luck of 8 of the 20 placebos by more than 5% at some horizon, of one by a quarter, and the row's own not at all**; the one placebo of row 5b was one of the eight, so its 3.1 / 2.6 / 2.2 / 1.9% was on the high side; the middle of the 20 with the list is 2.8 / 2.3 / 2.1 / 1.8%. Section 5, "The reach of library v3 with the listed bars left out" |
| 7 | Library v3 declared (after decisions 1 to 3): its reading rule on the residual return, its hash confirmed by the user, `MEASURED_ONLY` lifted in the same change; rehearsed; run on a go-ahead | ✅ **run on B 2026-12-01 01:23 UTC, once, on the user's word ("lets do the test"): no findings, 0 of 4 cells pass. By the rule: 10 and 21 sessions read "no edge large enough to pay its costs", 1 and 5 sessions "no edge above 6.4% (5.5%) a year; a smaller one could not be told". No ranking family is built on the score. Beside the reading, not in its place: the measured edge is positive at every horizon (2.3 to 3.1% a year before costs, p-values 0.05 to 0.10), under what the run can tell from luck, and the control missed passing the four cells together by a little (0.103 against 0.10); about one made-up market in twenty with nothing in it comes that close. Section 5, "Library v3's one run: the result". Next: what comes after, with the user.** Before the run: **built on the laptop 2026-11-30; the rule adopted by the user 2026-11-30 ("Adopt as written") and the row's hash confirmed by the user (`8375e615c935…`: "Confirm"), both before any result of the score was read; decision 5 taken the same day. Committed and pushed on the user's word ("Commit and push"), merged as PR #219 (`8c14f1449`), on A and B, checked 2026-12-01 01:22 UTC.** The rule (`reading_score.py`): a finding is v2's three tests over the run's 4 cells; tradeable above the round-trip cost; a horizon with no finding is read against the run's own reach, by decision 3's two sentences; a cell that passes the control without one half or most of the names reads "passes the control, not a finding" (neither a candidate nor "no edge": my addition, found while writing the rule, shown to the user as such and adopted with it); one run; nothing waits for a feed. Of 40 made-up markets with nothing in them the rule reads a finding in 2. The service works the reach out first, from the same bars, settings and draws of luck, then reads the result. `MEASURED_ONLY` is empty and its refusal is still held by a test; v2 is read as it was. Rehearsed at the real size on made-up prices only (a rehearsal on the real bars would read the result): 15 seconds, peak 821 MiB of B's 3,055. Suite, one folder at a time (`suite_row7/`): **6,778 passed, 0 failed** (5 skipped, 1 unexpected pass, 42 deselected; 6,760 before, 18 new cases). Hooks (ruff, format, mypy) pass. Section 5, "Library v3 declared: the rule its run is read by" |

**Signal screen, stage 2 on a longer history: SIP daily bars from 2016 (done 2026-11-30 UTC: pulled and run on B, 416 cells tested, 0 pass, "could not tell" at every horizon, the last word for library v2; opened 2026-11-29; a screen-only exception to the one-feed rule)**

Where this comes from: stage 2 read "not enough data" at every horizon, and the reading
rule sends that outcome to the feed question (SIP daily bars, a longer history). A
read-only check on B found the free plan serves SIP daily bars from 2016-01-04, about
twice the sessions (section 5, "The SIP check"). The user then decided the screen reads
them. **New work, opened by that decision; not on the plan before it.**

Reused, unchanged: library v2 (52 rows, the same hash), the engine, the reader's rules,
the reading rule, the pull and its report. New: a feed option on the pull; the exception
written where the one-feed rule is written; the feed named in the printed report; two
points of the reading settled before the pull (rows 2 and 3). Untouched: the 5-minute
IEX dataset, the pipeline, the gates, the bench re-sim, Box A and the feed it trades
on, the IEX daily history and its result, the holdout.

**Why it cannot reach the simulations** (the user's question, 2026-11-29: "does this
corrupt the sims if the screener uses sip but nothing else"; checked in the code the same
day). The screen's code is imported only by its own two services and its command. A
daily-history dataset is read only by the screen's loader, by its version id. A dataset
stores its feed and the screen copies it into its result. What the screen writes is a
file a person reads. The risk is a wrong pointer, not a wrong number: a finding that
shows only on SIP would be built and then fail the pipeline's gates on IEX. That costs a
build, and cannot pass a strategy. The question returns if a finding has to be confirmed
on a long daily history, because then a simulation would read SIP: that is D1's switch,
decided then, not here.

| # | Decision | State |
|---|---|---|
| 1 | Whether the screen reads SIP daily bars | ✅ decided 2026-11-29 (user: "Yes, for the screen only"): a written exception to D1 for the screen alone. Not taken: waiting for the full switch at go-live (stage 2 stays at "not enough data"); a wider read-only look first (the pull's report shows the same before any screen runs) |
| 2 | The 9 rows that read volume (IEX's volume is 4% of SIP's and a busy day agrees 0.73) | ✅ decided 2026-11-29 (user: "Keep all 52, label them"): library v2 stays as fixed, the same 416 cells, so this run is the IEX run's test on more data. A volume row that passes is reported and marked as waiting for the feed switch; it is not a candidate to build while Box A trades on another feed. Told to the user before the choice: the row nearest to passing on IEX was a volume row (`d.vol20_strong_up`, p 0.0156). Not taken: a library v3 of 43 rows (the list would change after a run was seen); all 52 with no label (G10 could be pointed at what Box A cannot see) |
| 3 | What "not enough data" sends G10 to on this run: the rule's text says "the feed question is reopened", and this run is that question's answer | ✅ decided 2026-11-29 (user: "The last word for this library"): a horizon that still reads "not enough data" on SIP is recorded as **"could not tell"**, not "nothing there"; no more history is pulled for library v2; G10's direction is weighed with the user from the roadmap's other levers, as for "nothing there". Fixed before the pull so the choice is not made with the result in view (looking again each time the data is short is a way for luck to pass). Not taken: reopening the data question again (paid history from before 2016); deciding when the result is seen |
| 4 | The window | 2016-01-04 to 2026-05-15: everything SIP has before the holdout, which is what "a longer history" says and what the arithmetic in section 5 assumed. It holds the sessions the IEX run read; nothing passed there and the library is unchanged, so nothing was chosen from that run. Stated, not asked; the user can change it |

| # | Item | State |
|---|---|---|
| 1 | Code: `--feed` on `atp datasets build-daily-history`, reaching the provider call; the default stays the feed the platform trades on; the exception written in the pull's docstring and under D1; the printed report names the feed | ✅ merged as PR #215 (`00a8ece92`). `--feed iex\|sip`; before this the service's feed was a label only and never reached the provider call, now the feed named is the feed asked and the feed stored (a test holds the three together). With no feed named nothing changes. The report's "Bars" line names the feed, and says in capitals when it is not the feed the platform trades on |
| 2 | Code for rows 2 and 3 above, if they need any | ✅ merged as PR #215 (`00a8ece92`). The rule (`reading_history.py`) is told the feed of the bars and the feed traded (the screen's service reads the second from the setting live ingestion uses); a row says whether it reads volume, off its indicators, outside what the library's hash covers (v1's and v2's hashes are unchanged; a test checks the hand-kept list of indicators by changing only the volume). 15 new tests (8 on the rule, 2 on the library, 5 on the screen's service), and 5 more on row 1 (4 on the pull, 1 on the command) |
| 3 | Rehearsal on the laptop at the new size (made-up prices, 736 names, 2,607 sessions): time and peak memory against B's ceiling | ✅ 2026-11-29, declared settings, bars labelled sip on a platform that trades on iex (`rehearse_longer.py`, rehearsal folder). **Noise: 137 s, peak 686 MiB**, 416 of 416 cells tested, 0 pass (smallest p 0.0033), 471 blocks, all four horizons "nothing there". At the IEX size the laptop took 385 MiB and B 584, so about 1.0 to 1.1 GiB on B against 3,055 (my estimate). Luck reaches 0.65, 2.78, 5.22 and 9.28 bp, 0.71 of the IEX-size rehearsal's: what the square root of 1.95 times the sessions gives, on made-up prices. **With 6 bp planted after a day of high volume: 26 cells pass, all 26 on rows that read volume; 17 findings wait for the feed, none is a candidate**, and the horizons read "nothing there" for what can be built |
| 4 | Suite and hooks; commit and push on the user's word; merge and deploy by the user | ✅ suite and hooks done 2026-11-29: **6,672 passed, 0 failed** (5 skipped, 1 unexpected pass and 42 deselected, as before), in 25 pieces on the laptop; 6,651 at the last full run, and the 21 more are this change's 20 and the one PR #214 added. ruff, ruff format and mypy clean. Committed and pushed on the user's word (`63f5c335e` code, `4803faf4d` plan), merged by the user as **PR #215 (`00a8ece92`)**, on A and B, verified 2026-11-30 02:04 UTC (B: checkout clean, image built from the merge, job lock free, 3,103 MiB available; A: app healthy, scheduler running, both from the merge). One thing kept as it is and written here so it is not hidden: the rule knows the longer history by its feed's name (`sip`), not by its length, so a later SIP pull over a shorter window would also print "the last word" |
| 5 | The pull on B: plan, then pull (go-ahead needed). Its report to the user before any screen, names that stopped trading between 2016 and 2020 first | ✅ 2026-11-30 02:06 UTC on the user's go-ahead ("Plan, then pull"): exit 0 in 162 seconds, `daily_history_20261130T020905Z_42a94959`, 734 of 736 tickers, 2,355 observed sessions from 2017-01-03, 99.60% of member days with a bar. IEX's thin sessions are gone. **Wrong in the new years:** 13 name-days with a wrong adjusted price on spin-offs and mergers (seven large: DWDP, ARNC, TGNA, APTV, UTX, EQT, AIV), IR carrying another company's prices for about 705 sessions, 0.40% of member days with no bar (DOW none at all, not explained), KORS counted twice. Brought to the user before any screen: **"Run as it stands"**, and a cell that passes is not a finding until it also passes with those left out. Section 5, "The SIP pull" |
| 6 | The run on B (go-ahead needed); results into section 5 | ✅ ran 2026-11-30 02:21 UTC on the user's go-ahead ("Run as it stands"; exit 0, 131 seconds, peak about 1,057 MiB of 3,055): **416 of 416 cells tested, 0 pass; "could not tell" at every horizon.** By the rule of 2026-11-29 that is the last word for library v2. Luck reaches 3.1, 14.0, 25.6 and 46.1 bp against bars of 2, 10, 20 and 42: no sharper than the IEX run, against my arithmetic, because the added years hold 2020 (44% of all squared market moves in the nine years). Section 5, "The signal screen, library v2, on the SIP daily history" |

**Signal screen, stage 2 (done 2026-11-30 UTC: built, rehearsed, the engine repaired, pulled and run on B; 416 cells tested, 0 pass, "not enough data" at every horizon, section 5; decided 2026-11-27, the engine repaired 2026-11-27 after the rehearsal and its last checks done 2026-11-28, see "The rehearsal on noise"; the reading rule amended and the coded rows confirmed by the user 2026-11-28; merged as PR #213)**

Stage 1 could not read horizons of a session and longer ("not enough data", section 5):
18 months of about 20 names are too few. Stage 2 gives the same engine a long daily
history and rows that rank names against each other. Reused: the engine, the statistics,
the report, the shape of the reading rule. New: a daily-bar dataset over years, library v2,
and one engine addition so a row can name "the top fifth of names by X". Untouched: the
5-minute dataset, the pipeline, the gates, trading, library v1 and its result. Decisions
are taken with the user one at a time; nothing is agreed beyond the rows marked decided.

| # | Decision | State |
|---|---|---|
| 1 | Which feed the daily history comes from | ✅ decided 2026-11-27 (user: "lets keep working with A"): **IEX daily bars**, so the one-feed rule (D1) stands. Checked on B the same day (read-only, `AlpacaDailyBarSource`, AAPL, the user's go-ahead "iex only"): first bar **2020-07-27**, 1,593 sessions to 2026-11-25, every full year 250 to 252 sessions; about 1,460 sessions before the holdout date against 371 in stage 1, so a row that reaches back 100 days gets about 14 blocks, not under 4. Limits: IEX volume is a small sample of the market's (AAPL's median about 1.2 million shares a day); the close is taken to be IEX's last trade and was not checked against the official close; one symbol checked, and a name listed later starts later; the history does not reach March 2020. SIP daily bars (an exception to the rule, and D1's deferred free-tier check) are reopened only if stage 2 again reads "not enough data" |
| 2 | How wide the universe is | ✅ decided 2026-11-27 (user: "okay lets do A then"): **all index members on each date**, about 500 names a session, from the point-in-time S&P 500 membership the repo ships (`universe/reference_data/sp500_ticker_start_end.csv`; source and commit in that package's docstring; used by `sp500_point_in_time`): 505 members on 2020-07-27, 503 on 2026-05-15; 100 of the first are no longer members by the second and 98 joined; 623 tickers were members at some time between. Not taken: the 100 most traded each month, or only the 20 or so the platform would have picked (too few to rank; the universe timeline starts 2024-11-18). Not checked yet: IEX daily coverage of the thinner members, reported with the data pull before any screen runs |
| 3 | The names that left (survivorship) | ✅ decided 2026-11-27 (user: "I guess B? its a strange topic so deferring to you", on my recommendation): **a holding whose name stops trading before the exit is valued at the last traded price, and a short named list of failures is valued at zero**; the list (three known in the window: SIVB, FRC, SBNY) is shown to the user before any run, with every ticker whose bars end early. Not taken: the last price for all (too kind to failures), or dropping them as today. Read for it: (1) the engine today does not measure a return whose exit session has no bar (`panel.py`, `forward_returns`), so such a holding is dropped, which flatters rows that buy falling names; (2) checked on B (read-only, IEX daily, same fetcher): bars exist for names that left the market and end where trading did: SIVB 2023-03-09 (last two closes 267.89, 106.08), FRC 2023-04-28 (6.19, 3.52), ATVI 2023-10-13 (94.44; taken over at 95), PXD 2024-05-02 (270.08; taken over); **SBNY has bars to 2025-03-21, flat at 70.00**, the price it was halted at in March 2023, so the pull needs a check for a price that has stopped moving. A name removed from the index and still trading leaves the universe on that date and its open holdings finish on its own later bars. Seen for the build, not decided: the fetcher returns closes only, so a daily decision reads one close and trades at a later one (which one is part of decision 4's design) |
| 4 | Library v2 (daily rows, rows that rank names) and its reading rule, fixed before any run | ✅ **the list of ideas approved as drafted by the user, 2026-11-27** ("A"; below). **Coded 2026-11-27**: 52 rows, hash `f9097c0d1930…`; **the coded rows confirmed by the user 2026-11-28**, shown as the code holds them, and the commit pins the hash. **The reading rule adopted as proposed by the user, 2026-11-27** ("A"; below), coded, and **amended by the user 2026-11-28 in two points**, coded: the bar of a "no findings" reading is the cost for every session held, and a finding is a candidate that the pipeline's gates confirm ("The reading rule for stage 2", below) |


Library v2, the list of ideas (**approved as drafted by the user, 2026-11-27**; 52 rows, 416 cells; coded 2026-11-27 in `research/signal_screen/libraries.py`, hash `f9097c0d19305bed34b6607ad3ece0d2f61da018159cdbd3c3e9f737858c23b6`, a test holds it; v1's hash is unchanged):

- **Part 1: the 40 daily ideas of v1, unchanged.** Same conditions and directions, asked
  again on about 4.8 observed years and about 500 names where stage 1 read "not enough
  data". The two
  things seen after stage 1's run are among them already (`d.sma_20under100`,
  `d.below_sma50`), so nothing is added for them.
- **Part 2: 12 rows that rank names (new).** Each day the index members are sorted by a
  number from today's indicator functions; the row fires for the top or the bottom fifth
  (about 100 names); the prediction is their return against the average member.

| Family | Sorted by | Top fifth | Bottom fifth | The reason |
|---|---|---|---|---|
| Momentum, 12 months | Return from 12 months ago to 1 month ago (`rate_of_change`, 231 sessions, read 21 sessions back) | higher | lower | Winners keep winning (Jegadeesh and Titman) |
| Momentum, 6 months | Return from 6 months ago to 1 month ago | higher | lower | The same, shorter |
| Reversal, 1 week | Return over the last 5 sessions | lower | higher | Short moves come back |
| Reversal, 1 month | Return over the last 21 sessions | lower | higher | The same, longer |
| Volatility | Realized volatility over 60 sessions | lower | higher | Calm names do no worse than jumpy ones |
| Stretch | `z_score` against the 20-session average | lower | higher | v1's reversion, asked across names |

Left out: sorting by volume (IEX volume is a few percent of the market's; decision 1's
limits). Horizons: 1, 5, 10 and 21 sessions (21 added: a month, the horizon momentum is
stated at). Both returns as in v1.

How a ranking row is read (set in the build, 2026-11-27; each can be challenged):

- The names sorted on a session are the ones counted that session (index members with a
  bar that day and the next) whose reading has a value.
- The part is a fifth of them, rounded down, at least one name. Names tied with the last
  one in are in too, so the order names are stored in never decides who is.
- Fewer than 10 names with a value on a session: no name is ranked that session.
- **A limit of the test for slow sorts.** The edge is what the group earns after the
  session against what the same names earn on other sessions. A sort whose members stay
  the same for years (volatility) has almost the same names on every session, so there
  is little to compare: such a row reads "no edge" even if calm names do earn more. It
  is read as "not shown by this test". Written at the top of the library file; the
  report does not yet say it beside the row.

Set by the design, each can be challenged:

- **Entry**: a decision reads the close of day D and trades at the close of day D+1 (the
  bars are closes only; a day's wait cannot flatter a row).
- **Prices**: the provider's adjusted closes (splits, dividends and spin-offs); the
  prices as traded are stored beside them, and the pull's report lists large moves.
- **Days**: nothing from 2026-05-18 on, as in stage 1. The pull refuses a window that
  reaches that day and a bar dated there; the screen refuses the same again.
- **Who is counted**: a decision counts when its name is an index member on the session
  it would trade on (the entry's), not only the session it was read on.
- **What is a bar**: a day with trades. A day the feed fills with the last price and no
  volume is not read as a bar (seen on SBNY, below).
- **One window for every row** (corrected 2026-11-27): every row is observed from the
  session the slowest row (12-month momentum, 252 sessions back) first has a value, so
  each row's luck is measured on the same days as its edge. That leaves about **1,207
  observed sessions (about 4.8 years, 2021-07 to 2026-05-15), halves of about 2.4 years
  each**, not the "six years" and "about three years each" said when the rule was
  proposed. The 1,460 sessions are the bars pulled.
- **Luck** (rebuilt 2026-11-27; "The rehearsal on noise"): the signs of whole weeks are
  flipped. The edge is a sum of returns, each times what it counts for; it splits into
  one part per day, and each draw gives every week a sign. Every return stays on its
  own day. 1,207 sessions are 242 weeks at every horizon, for every row.
  **Withdrawn, twice:** (1) the line here first said 12-month momentum "can pass on its
  own" because the shuffle had thousands of reorderings of it: they were reorderings of
  4 blocks. (2) The line that replaced it, and what I told the user, said such a row
  would read "not tested" because 4.8 years hold "4 independent stretches" of it. That
  was a property of the shuffle, not of the data: a return held 21 sessions is 21
  one-session returns, and luck is now measured on those. On noise at the real length
  the 12-month row has 3.6% and 4.5% of draws in the two tails (5% is honest), and it is
  tested like any other row.

The reading rule for stage 2 (**adopted as proposed by the user, 2026-11-27**, and **amended by the user on 2026-11-28 in two points**, under the table; all of it before any data is pulled). Stage 1's rule with
the pieces, the outcomes and the bar of a "no findings" reading changed for years of daily data:

- **A finding**: a cell that passes the control, has its edge in the predicted direction
  in the first half of the sessions and in the second half, each on its own, and shows it
  in at least half the names measured. **Tradeable as is**: also above the 2 bp round trip.
  A row at a horizon counts once, on either return. Rows that predict higher pick the
  direction (the platform only buys).

| Outcome | Where it sends G10 |
|---|---|
| Tradeable findings among the rows that rank names | A daily ranking family: hold the group the row names, rebalance weekly or monthly |
| Tradeable findings among the 40 daily rows of v1 | Slower single-name strategies: daily decisions on the families that passed |
| Both | Both are candidates; the order is chosen with the user |
| Findings, all under the cost | Nothing to build on: the information is too small to trade even daily |
| Only rows that predict lower | Exits or filters (for example, never hold the bottom group); no direction from that alone |
| No findings, luck under the bar ("nothing there") | No generator build on today's indicators; the roadmap's other levers (new inputs, other markets) are weighed with the user |
| No findings, luck reaches the bar ("not enough data") | The feed question is reopened (SIP daily bars, a longer history) |

Coded as adopted and amended (`research/signal_screen/reading_history.py`). With no
findings the two last outcomes are read horizon by horizon, as in stage 1, and each is
listed with the horizons it covers.

**Amended 2026-11-28, 1: the bar is the cost for every session held** (user: "2 bp per
session held"). 2, 10, 20 and 42 bp at 1, 5, 10 and 21 sessions. As adopted, luck was
compared with the 2 bp cost at every horizon. The cost is paid once a trade, however
long it is held, so that asked a row held 21 sessions to show a quarter of a percent a
year; on pure noise luck reaches 4.0, 7.4 and 13.0 bp at 5, 10 and 21 sessions, and no
horizon beyond one session could read "nothing there", whatever the data held. Now
"nothing there" says the run could have seen an edge of about 5% a year and did not. On
the rehearsal's noise all four horizons read "nothing there". Not taken: 1 bp per
session held (about 2.5% a year; it clears noise only just, and real prices are
rougher), and the rule as it stood. What is a finding, and what is tradeable (an edge
above the 2 bp cost), did not move. Stage 1's rule keeps the cost at every horizon, and
its printed lines are as they were (a test holds both).

**Amended 2026-11-28, 2: a finding is a candidate, not a result** (user: "Candidate;
pipeline confirms"). The one made-up market in 40 that passed anything (seed 13) passed
13 cells that are one idea, "the trend goes on", seen through related rows; **the rule
read all 13 as findings and 12 as tradeable**: by the table above, "slower single-name
strategies". The two halves and the share of names do not catch a market where a trend
happened to pay throughout. So: G10 builds what a finding names, and nothing is benched
until that family clears the research pipeline's own gates, the holdout included. The
report says so beside any finding. Not taken: measuring the found rows on the holdout
before a build (proposed on this board on 2026-11-27 and withdrawn by me when its cost
was worked out: about 134 sessions make it a check of the sign only, by my estimate
dropping about half of noise findings and about 1 real one in 4; it needs a holdout
pull the screen refuses today; and the pipeline scores every strategy on those days
last, so a family picked for looking good there would no longer be tested by them);
and a control of 5% in place of 10% (the 13 cells would not have passed in the
rehearsal, which is indicative only: it drew luck 1,000 times, the declared run 10,000).

**Amended 2026-11-29, for a history on another feed** (two points; both after the first
run, on IEX daily bars, was read, and before any SIP bar was pulled; the top board,
"Signal screen, stage 2 on a longer history", has the choices not taken). Neither
changes what is tested: the 52 rows, the 416 cells and the control over all of them are
as they were, and a history on the feed the platform trades on reads exactly as before
(checked: the IEX result file from B, read again by the amended rule, is the same in
every key it had and in all 416 cells).

**3: a finding on a row that reads volume waits for the feed** (user: "Keep all 52,
label them"). Where the bars come from a feed the platform does not trade on, such a
finding is reported and marked. It is not a candidate to build, it is not counted
tradeable, and it picks none of the outcomes in the table; it is listed beside whichever
outcome applies. A horizon is read on the findings that can be built. Which rows read
volume is read off their indicators (9 of the 52), not kept as a list of rows. The label
follows the two feeds, so it ends by itself on the day the platform trades on the feed
the bars came from.

**4: "not enough data" on the longer history is the last word for this library** (user:
"The last word for this library"). The table sends that outcome to the feed question,
and the longer history is the question's answer: the provider has none longer. A horizon
where luck still reaches its bar reads **"could not tell"**, which is not "nothing
there". No more history is pulled for library v2, and the roadmap's other levers are
weighed with the user, as for "nothing there".

Build (2026-11-27; the order is mine: the rows first, since they need no data and the user checks them before the hash is pinned):

| # | Item | State |
|---|---|---|
| 1 | The daily pull: IEX daily bars for the 623 tickers into a versioned dataset on B, with a report (coverage by name, bars that end early, a price that has stopped moving, large moves) | 🟡 built locally 2026-11-27, merged as PR #213: `atp datasets build-daily-history --start --end (--plan or --enforce)`, dataset `daily_history`, kept by a worker reset; each ticker asked for as of its last member day, as traded and adjusted; 17 tests on a made-up provider. Not run against the provider |
| 2 | The screen reads daily bars: index members by date, the entry above, the value of a holding whose name stops trading | 🟡 built locally 2026-11-27, merged as PR #213 (`research/signal_screen/history.py`, `application/services/history_screen_service.py`): 17 tests on the reader, 11 end to end |
| 3 | Rows that rank names | 🟡 built locally 2026-11-27, merged as PR #213 (`Rank` in `research/signal_screen/library.py`); with row 4, 16 tests |
| 4 | Library v2 and its reading rule, both approved by the user before any run; controls in the tests | 🟡 coded locally 2026-11-27, merged as PR #213: v2 (hash above) and the rule (26 tests). Controls end to end: a planted one-week reversal is found among the ranking rows, in both halves, and read as "tradeable findings among the rows that rank names"; five years of noise through all 52 rows pass nothing. `atp research signal-screen --library v2 --daily-history <version>`; a library runs only on the data it was declared for. 58 of 58 planted faults caught when built (not run again since the engine changed); with rows 4a and 4b the branch has 120 new tests; ruff and the mypy hook clean. **Amended 2026-11-28** (the bar of a "no findings" reading; a finding is a candidate): the rule, the report's lines for a long daily history, 4 more tests; stage 1's rule and printed lines held as they were by a test |
| 4a | The rehearsal: the finished code on made-up prices at the real size, before any real bar | ✅ run locally 2026-11-27 ("The rehearsal on noise" below): four faults found in the engine, none in the data pull, the reader or the library |
| 4b | **The engine repaired** (new work, found by 4a; **decided by the user 2026-11-27: "Repair it first"**, before any pull or run). Luck: sign flips of whole weeks (faults 1 to 3). The edge: each firing against its own other days (fault 4, **found by this row's own acceptance test and not known when the user decided**; flagged to the user) | 🟡 built locally 2026-11-27, merged as PR #213. Accepted so far: the declared run on noise (0 of 416 pass, 80 s, 385 MiB), a planted 6 bp reversal found at every horizon, noise with names that leave earning less (0 cells pass in 4 markets, where the engine as it was passed 84). Checked on the user's word ("Run all, one at a time"): **43 of 43 planted faults caught**; **20 markets of even noise: 5.3% and 5.0% in the tails**, 1 market passes a cluster. On the user's "go" (memory freed, one market per process, each saved): **20 stormy markets with drift: 5.6% and 4.1%**, 1 market passes a cluster; **20 fresh even markets: 5.0% and 5.2%**, none passes. **Closed 2026-11-28**: the small edge on noise for rows that read only volume was an accident of the draw (below: -0.015 bp on 400 fresh markets; the engine equal to a plain-table oracle to 0.0 bp); nothing in the code changes for it. **The full suite, 2026-11-28, on the code as amended that day**: 25 pieces, one folder a process, **6,651 pass, none fails** (the signal-screen files and the files beside them: 260); ruff, the mypy hook and the other pre-commit hooks clean on the branch's 39 files |
| 5 | The pull on B (go-ahead needed), its report to the user; the run on B (go-ahead needed); results into section 5 | ✅ merged as PR #213 (`72fa8e470`), on A and B, verified. **The pull** on the user's go-ahead ("Plan, then pull"), 2026-11-30 00:18 UTC: exit 0 in 85 seconds, `daily_history_20261130T001934Z_c0a1069d`, 623 of 623 tickers, 863,547 rows, 99.90% of member-days with a traded bar; its report read to the user with what a closer look found (two thin sessions, one session built from a tenth of a day, two tickers used again by another security, three days where the adjusted price is wrong). **The run** on the user's go-ahead ("Run on it as it stands"), 00:30 UTC: exit 0 in 74 seconds, peak about 584 MiB of 3,055: **416 of 416 cells tested, 0 pass.** By the rule: no findings; "not enough data" at 1, 5, 10 and 21 sessions; the feed question is reopened. Section 5, "The signal screen, library v2" |

Found while building (2026-11-27; small read-only checks on B, IEX daily, same fetcher):

- **A ticker can be two companies.** `FB` asked for plainly returns 696 bars: Meta until
  2022-06-08, then an unrelated fund that uses the ticker now (last close 44.57). Asked
  for as of 2022-06-08 it returns Meta's whole history (1,459 bars, 2020-07-27 to
  2026-05-15). So each ticker is asked for as of its last day as a member in the window;
  the day asked is stored with every bar.
- **A halted name's bars go on.** SBNY has 509 bars after 2023-03-10, each at 70.00 with
  no volume and no trades. A bar without trades is not read; the report counts them.
- **Spin-offs need the full adjustment.** GE on 2024-04-02 (GE Vernova split off): -22% as
  traded, -2.4% fully adjusted; the split-only adjustment does not take a spin-off out.
  The pull stores the price as traded and the fully adjusted one.
- Daily bars are stamped midnight in New York (04:00 or 05:00 UTC); the bar's day is read
  in New York time.
- Last bars of the names that left the market: SIVB 2023-03-09 (106.08), SBNY last traded
  2023-03-10 (70.00), FRC 2023-04-28 (3.52), ATVI 2023-10-13 (94.44), PXD 2024-05-02
  (270.08). The three failures are named in `history.py` with those days, and a run stops
  if one of them has a traded bar after its day.
- In the membership file only FISV left and came back inside the window.

The rehearsal on noise (2026-11-27, local; nothing here is market data):

Made-up prices with nothing to find: 623 names, 1,460 sessions (1,208 observed), a market
move every name shares and a move of its own, 100 names leaving the index and 118 joining
on random days. Library v2 at the declared settings. Scripts and results:
`Claude outputs/signal_screen_stage2_rehearsal/` (not tracked; its README says which
engine each ran against).

**What it found: four faults in the engine stage 1 merged** (`research/signal_screen/statistics.py`).
None in the data pull, the reader, the library or the commands.

| | Fault | Measured on noise (5% in each tail is honest) | Repair |
|---|---|---|---|
| 1 | **The row's own past was counted as luck.** Other days were as near as the row's memory, so names picked because they rose over 12 months were compared with days inside that rise | The four momentum rankings at 21 sessions: luck reached 62 bp and the edge leaned -7.1 bp against their own prediction | Other days are further off than the memory and the horizon together (`sessions_apart_for`). After it: 12.5 bp and -1.4 |
| 2 | **Few blocks understate luck.** The real pairing was compared only with pairings in which every block of sessions moved | A row with a 60-session memory held 20 sessions, on 400 sessions: 14.5% and 12.5% of draws in the two tails | Sign flips (below): 4.6% and 4.6% |
| 3 | **Calm and stormy stretches.** A firing in a storm, laid on a calm day, finds small moves | Rows that fire in storms, on noise with storms: 9 to 12% in each tail | Sign flips: every return stays on its own day. 4 to 6% |
| 4 | **The edge leaned when names have different amounts of history** (found by the repair's own acceptance test). The mean over other days was taken over every pair of a firing and another day, so a name with a long history weighed more there than among the firings. Where names with a short history earn less than the rest, as names dropped from an index do, the mix of names read as an edge | At the real size, the 100 names that leave earning 10 bp a day less, 4 markets: **42, 20, 22 and 0 cells passed on noise** (84; 55 read as findings); rows that predict a lower return had 26% of cells under p = 0.05 | Each firing is compared with the mean of its own other days. Same 4 markets: **0, 0, 0, 0**; 6.4% and 5.7% |

**The repair, luck: the signs of whole weeks are flipped** (faults 1 to 3).

- The edge is a sum of returns, each times what it counts for (its own firing, less its
  share as an other day of the firings far from it). So it splits into one part per
  session. With nothing to find a part is as likely above zero as below. Each draw gives
  every week a sign, the same for every name, and adds the parts up again.
- **A return held several sessions**: where every entry is a close (the daily history,
  and stage 1's daily rows), it is that many one-session returns added up, and the parts
  are taken per day. No two parts share a day, so a week is the block at every horizon:
  242 weeks for every row. Where entries are inside the session (5-minute rows), or the
  one-session returns are there for under 98% of the days held, the parts stay per
  session and a block is four holding periods.
- **Each name's own average return is taken off first**, so a steady drift, or a time of
  day that always pays, is not counted as luck.
- **Few blocks, few patterns**: K blocks have 2^K sign patterns. Under 10,000 of them,
  every pattern but the real one is used once, so 12 weeks cannot claim better than 1 in
  4,096. A cell whose firings sit in fewer than 8 blocks is not tested.
- Two distances now, each with one job: how far *other days* are (long, fault 1) and how
  long a *block* is (short: only what neighbouring parts share).
- Chosen by measurement, outside the engine first. Parts per session in blocks of twice
  the holding period left luck 7% too narrow; four holding periods 3%, and found a
  planted effect half as often (61% against 30% at 21 sessions). Parts per day in weeks:
  luck's width within 4% of the true one (on the cautious side), and the planted effect
  found 74 to 80% of the time.

Measured through the engine (2,000 draws of noise each): the slow row of fault 2, 4.6% and
4.6%; the 12-month row on 1,207 sessions, 3.6% and 4.5%; rows that fire in storms on
stormy noise, 4.1 to 5.8%. Thirteen rows on four kinds of noise (even, storms, every name
its own drift, both), 2,500 draws: every tail between 3.6% and 6.4%.

**The repair, the edge: each firing against its own other days** (fault 4).

- Before: the mean after firings, less the mean over every pair of a firing and another
  day. After: each firing's return less the mean of *its own* other days, then the mean
  over firings. A name counts as much on one side as on the other, so its own average
  return cancels exactly: the edge is the same whatever is added to every return of one
  name. With every name on the whole history the two are the same number, which is why
  stage 1's tests and the first rehearsal (no drift) did not see it.
- Each name's own edge (the "share of names with the edge" a finding needs) is measured
  the same way. The edge on each half keeps to that half's returns.
- A small panel first (600 sessions, 120 names, half on part of the history and 10 bp a
  day less): before, -6.4 bp on noise where luck is 3.5 bp wide, in one tail 60% of the
  time; after, -0.1 bp. Then the real size, in the table above.

**The corrected engine at the real size** (the same market as the first rehearsal):

| What | Before the repair | After |
|---|---|---|
| The declared run on even noise | 416 tested, 0 pass; 7 min 11 s; peak 1,898 MiB | 416 tested, **0 pass** (smallest p-value 0.028); **80 s; peak 385 MiB** (no shuffle plans) |
| A planted effect (names that fell most over 5 sessions earn 6 bp more the session after the entry, those that rose most 6 bp less) | not run | **found**: the two weekly-reversal rows at all four horizons on both returns (16 of 16 cells; 5.8 and 5.9 bp at one session), read as "tradeable findings among the rows that rank names". 62 other cells pass too: RSI and z-score rows that fire on the same names, the planted effect seen through other rows |
| The reading rule on noise | "nothing there" at 1 session; "not enough data" at 5, 10, 21 | the same: luck reaches 0.9 bp at 1 session and **4.0, 7.4 and 13.0 bp** at 5, 10 and 21, against a 2 bp cost. "Put back to the user", point 2. **By the rule as amended 2026-11-28** (bars of 2, 10, 20 and 42 bp): "nothing there" at all four |

**Twenty markets of even noise, corrected engine** (1,000 draws each; the same 20
markets as before fault 4's fix, where the tails were 5.3% and 4.8%):

| | p under 0.05 | p over 0.95 | Mean edge |
|---|---|---|---|
| All 8,320 cells | 5.3% | 5.0% | +0.03 bp |
| Rows that predict higher / lower | 5.4% / 5.2% | 5.0% / 5.0% | -0.12 / +0.21 bp |
| At 1, 5, 10, 21 sessions | 4.6, 5.1, 5.9, 5.6% | 4.8, 4.7, 4.8, 5.7% | within 0.07 bp of zero |

About 80 seconds a market, peak 403 MiB.

- **Withdrawn: "a lean by family that fault 4 explains".** I wrote that rows that follow
  a trend lean on noise (7 to 9% in the lower tail, +0.9 bp). On even noise no name earns
  less than another, so fault 4 cannot act there, and the same numbers came back after
  its fix (continuation 7.8% and +0.88 bp, reversion -0.91 bp). They are the same 20
  markets, and a family's 640 cells are about 20 observations, one per market: per
  market, continuation is +0.88 bp with a standard error of 1.07 (positive in 11 of 20),
  reversion -0.91 with 1.66. Inside the spread between markets; not a lean.

**Twenty markets of stormy noise with drift, corrected engine** (the same 20 seeds; run
one market per process after the laptop stopped the first attempt at 14 of 20):

| | p under 0.05 | p over 0.95 |
|---|---|---|
| All 8,320 cells | 5.6% | 4.1% |
| At 1, 5, 10 sessions | 4.2, 5.0, 5.7% | 3.7, 3.6, 3.8% |
| At 21 sessions | 7.3% (1.8 standard errors over markets above 5%) | 5.3% |

One market passes a cluster (seed 13, 10 cells; 14 before fault 4's fix); seed 1, which
passed 14 before the fix, passes none. No family's mean edge is more than 1.1 standard
errors from zero. Trend families at 21 sessions sit at 11 to 12% in the lower tail
(1.5 standard errors), the same direction as on even noise: the same seeds, so the same
accident seen twice.

**Twenty fresh markets of even noise** (seeds 21 to 40; the two questions fixed before
the run): 5.0% and 5.2% in the tails, 4.8 to 5.9% at every horizon, **no market passes
anything**.

- **The trend lean is an accident of the draw.** It reversed: continuation -1.40 bp
  (standard error 0.75) where the first 20 markets had +0.88; reversion +2.51 (1.10)
  where they had -0.91. Over the 40 markets neither differs from zero.
- **The volatility rankings were positive again**: +0.76 bp (0.51), 13 of 20 markets,
  after +0.87 (0.32). Closed 2026-11-28 with the volume rows, below: gone on 400 fresh
  markets.

**Closed 2026-11-28: the small edge on noise for rows that read only volume was an
accident of the draw** (the checks are under the table). What was seen, over the
40 even markets, after a firing less the name's own other days:

| Row | 1 session | 5 | 10 | 21 | Markets positive |
|---|---|---|---|---|---|
| Volume above its 20-bar average (excess returns) | +0.04 bp | +0.20 | +0.36 | +0.39 | 28 to 30 of 40 |
| The same, all horizons and both returns | +0.28 bp, standard error 0.07 (4 of them) | | | | 28 of 40 |
| Calmest fifth over 60 sessions | +0.87 bp (0.40) | | | | 23 of 40 |
| Most volatile fifth over 60 sessions | -0.76 bp (0.44) | | | | 15 of 40 |

In the made-up market volume is random numbers that know nothing of prices, and the
volume readings read only volume (`indicators.py`). For such a condition the edge
should average exactly zero: a name's weights sum to zero and do not depend on its
returns. Either a fluke (about 1 chance in 150 after allowing for the 48 conditions
looked across) or something in the engine or the panel breaks that property. The other
44 conditions are within 1.3 standard errors of zero.

Checked 2026-11-28, each point on its own (`volume_by_batch.py`, `volume_redraw.py`,
`volume_direct.py`, `volatility_direct.py` in the rehearsal folder). Not done as first
planned (small panels through the bare engine): the checks below are at the real size
and tell more.

- **The engine computes what it says.** Its edge is the mean, over the firings, of a
  number no row is in: the return after a cell less the mean return of the same name's
  far days. That number worked out again from a plain table of distances (no running
  sums), and its mean over the firings, against the engine's edge: the same to 0.0 bp
  in 48 comparisons on the generator's volume (3 rows, 4 horizons, both returns, each
  row and a row that always fires) and in 48 more on volume drawn again.
- **No lean that every row shares.** A row that always fires reads -0.005, -0.035,
  -0.052 and -0.037 bp at the four horizons (seed 31, excess returns).
- **Fresh volume on the same prices reads nothing.** Seed 31 is where the volume rows
  read highest (+0.06, +0.70, +1.52 and +1.68 bp). Its volume drawn again 100 times,
  through the library's own rows: -0.014, -0.057, -0.070 and +0.019 bp (standard
  errors 0.02 to 0.07). Of the 24 cells (3 rows, 4 horizons, both returns) none is
  further than 1.6 standard errors from the row that always fires.
- **It is in those 40 markets' own numbers, and not in fresh ones.** By hand on what
  the generator draws, with no screen: a name's own moves after a day of volume above
  its average, less every day's. Seeds 1 to 40: +0.19 bp (standard error 0.047; 29 of
  40 above zero), which is the screen's result. **Seeds 41 to 440: -0.015 bp (0.018);
  192 of 400 above zero.**
- **The second batch was not a test of the first.** Seeds 1 to 20 gave +0.12 bp (1.7
  standard errors) and seeds 21 to 40 +0.37 (4.9). The rows were picked out after both
  were in, as the furthest of 52.

The volatility rankings the same way, by hand: seeds 1 to 40, calmest fifth +0.57 bp
(0.35) and most volatile -0.66 (0.35); seeds 41 to 440, +0.09 (0.13) and +0.11 (0.14).

So the 1 chance in 150 came up. Nothing in the engine, the panel or the library
changes for it.

**About one market in forty passes a cluster of cells on pure noise**, to be said
plainly. Corrected engine: 1 of 20 even markets (seed 13, 13 cells), 1 of 20 stormy
(the same seed, so the same accident, 10 cells), 0 of 20 fresh even markets. Before
fault 4's fix: 1 of 20 and 2 of 20. A false discovery rate of 10% promises that when
nothing is real, at most about one run in ten passes something, and related rows then
pass together. Read 2026-11-28 from the saved result: seed 13's 13 cells are all
findings by the rule and 12 are tradeable. It bears on how a stage 2 finding is used:
"Put back to the user", point 3, decided 2026-11-28 (a finding is a candidate).

What this means for the result already recorded: **stage 1's 0 of 720 stands as run.**
Faults 2 to 4 make passing easier, and nothing passed. What can move is a label: "nothing
there" at the intraday horizons rested on how far luck reaches. Both labels pointed to
stage 2. Stage 1's engine is the one changed here, so a re-run of stage 1 under it (4
minutes on B) is a question for the user after stage 2 is unblocked, not a quiet change.

What changed in the code (committed 2026-11-28 with the rest of stage 2): `statistics.py` rewritten (the edge per
firing, sign flips, the reasons a cell is not tested); `panel.py` and `history.py` say
where every entry is a close; `screen.py` hands the one-session returns over;
`--shuffles` is `--flips`; a cell reports `flips`, `flip_blocks`, `flip_block_sessions`,
`luck_parts`, `step_coverage` and `sessions_apart`. **The reading rules are untouched in
what they decide**: `reading.py` has one key renamed (`above_every_draw_bp`) and wording.
(2026-11-28: `by_horizon` there takes a bar per horizon; not given, it is the cost, as
before. Only the long daily history's rule gives one, by the user's amendment.)
Tests: `test_statistics.py` 36 (was 21), with the noise and planted controls, every sign
pattern counted by hand, and a test for each fault. Planted faults: 35 of 35 caught on
the sign flips; after fault 4's fix the list is 43, and **43 of 43 are caught**. One
planted fault was left in `statistics.py` by the run the laptop stopped;
it was found, reverted, and the source checked byte for byte against a clean copy. The
script now plants faults in a scratch copy and never writes the repo's files.

Put back to the user (one at a time, before any stage 2 bar is read):

1. ✅ **The repair** (row 4b): decided 2026-11-27 ("Repair it first") and built. Fault 4
   was found after that decision, by the repair's acceptance test; it changes how the
   edge is computed for names on part of the history (the same number otherwise) and
   is flagged to the user with the report.
2. ✅ **The reading rule's "no findings" branch**: decided 2026-11-28 ("2 bp per session
   held") and coded. It compared luck with the 2 bp cost at every horizon, and on pure
   noise luck reaches 4.0, 7.4 and 13.0 bp at 5, 10 and 21 sessions: the rule could not
   read "nothing there" beyond a session, however little was there. Now the bar is the
   cost for every session held (2, 10, 20 and 42 bp). "The reading rule for stage 2",
   amended 1.
3. ✅ **What a pass on noise means for a finding**: decided 2026-11-28 ("Candidate;
   pipeline confirms") and coded. About one run in forty on pure noise passes a cluster
   of related cells, inside the 10% rate the user approved, and the rule read that
   cluster as tradeable findings. A finding is a candidate; the pipeline's gates
   confirm it. My proposal of 2026-11-27 (the found rows on the holdout first) is
   withdrawn. "The reading rule for stage 2", amended 2.
4. ✅ **The 52 coded rows of library v2**: confirmed by the user 2026-11-28, shown as the
   code holds them with the hash `f9097c0d…`. Rows 1 to 40 are v1's daily rows, row for
   row (the code compared them); rows 41 to 52 match the table approved 2026-11-27. The
   commit pins the hash.
5. Later: whether stage 1 is run again under the repaired engine.
6. ✅ **The three damaged sessions in the pulled bars** (2021-10-25, 2022-03-08,
   2024-12-23; section 5): decided 2026-11-29 ("Run on it as it stands"). The reader's
   rules fixed on 2026-11-27 cover a day without a bar. Not taken: leaving the three out
   by name first, which needs an option the daily screen does not have.
7. **The rule's outcome: the feed question is reopened** (SIP daily bars, a longer
   history). Open, with the user, beside G10's direction. Section 5 has the arithmetic of
   what more sessions would buy. **Looked at first, read-only, on the user's go-ahead
   (2026-11-30 UTC; section 5, "The SIP check"):** the free plan serves SIP daily bars
   from 2016-01-04 (2,355 observed sessions against 1,207); an IEX close is a middle
   2.7 bp from SIP's with no lean; volume does not carry over (correlation 0.73);
   2024-12-23's IEX closes are wrong by a middle 57 bp. ✅ **Decided 2026-11-29: "Yes,
   for the screen only"**; the work is on the board above this one.
8. **Whether the 5-minute results are the feed's** (the user, 2026-11-29: "could
   everything still be failing because we are using IEX overall?"). ✅ **Measured
   2026-12-01 UTC, read-only (section 5, "The five-minute SIP look"): the feed costs
   bars, not prices.** IEX gives the platform 80% of the five-minute bars and SIP
   99.8%; nine of 22 names lose 16 to 85% of theirs; where both feeds keep the bar the
   closes are a middle 0.6 bp apart. The direct test (stage 1 again on SIP bars) is on
   `direction.md` as F1, the user's decision. As written before the look: not measured.
   Stage 1's "nothing there" up to an hour is a reading of IEX 5-minute bars, about 20
   names over 18 months, and no wider. At daily horizons the feed is not the reason,
   volume apart: an IEX close is a middle 2.7 bp from SIP's where a usual daily move is
   95 (section 5, "The SIP check"). For 5-minute bars nothing has been set against SIP.
   What is known points both ways: 6.7% of stage 1's 5-minute returns end on a price
   from before the entry, and three names (CRM, COST, DIA) had 39% to 61% of their
   5-minute bars over 21 live sessions, six more 66% to 86% (D1); and the
   largest edges stage 1 saw there were 0.5 to 1.7 bp against a 2 bp cost. A read-only
   look like the daily one would size it (whether the free plan serves SIP 5-minute
   history, which is D1's deferred probe; bars IEX lacks; closes; stale bars); if the
   gap is large, stage 1 run again on SIP 5-minute bars is the direct test. A signal
   seen only on SIP can be traded only with SIP live (the paid plan), so this is also
   the question of what that plan would buy. New work, not started; with the user,
   after the longer daily run (my recommendation for the order).
9. **G10's options start inside US equities and the stack as it is** (the user,
   2026-11-29: "us equities our current setup i dont believe we just give up that fast
   there has to be some other modification we can do as we go"). A "nothing there" from
   library v2 would be a reading of 52 price-and-volume rules, each taken alone and
   averaged over every day (counted from the library: 40 rows on one name, 12 that rank
   names); it is not a reading of US equities. **Not tested by v2:** the overnight move
   apart from the session's (the daily pull keeps no open; roadmap section 10); the days
   around earnings (needs dates; roadmap lever 5); a rule conditioned on the market's
   state (the platform has a regime join); ranking inside a sector; several weak rows
   combined into one score (roadmap lever 3). Candidates for a library v3, each with a
   written reason, declared before it is run and counted, because every analysis of the
   same history is another look at it (roadmap section 7). Not decided, nothing started:
   weighed with the user at G10, after the longer daily run. The order is mine:
   overnight, earnings, market state, sector, combining.

**Signal screen, stage 1 (done 2026-11-27: built, run, no findings; added 2026-11-27)**

> This board is stage 1 as it was built and run. Its engine's measure of luck and its
> edge were changed locally on 2026-11-27 (stage 2's board, "The rehearsal on noise");
> the result here stands as run.

G10's second measurement. Moved up 2026-11-27 from the strategy-quality roadmap, section 8
(T3), where it is worked through; nothing in it is new except its place in the order. It
checks whether an indicator's value is followed by a different return, with no orders,
fills or cash, so a run takes minutes. The user, 2026-11-27, asked for the most accurate
version over the long term and for all three scopes offered, in two stages: **stage 1**
(this board) the engine and today's 13 indicators at every horizon on the 24-month
dataset; **stage 2** (discussed after stage 1) a long daily history and the rows that rank
names against each other, which 20 names in force cannot test (a top fifth is 4 names).
The engine is built once and reads either. Report only: no gate, no generator change.

How it measures (set by the build from the roadmap's design; each can be challenged):

| What | Rule |
|---|---|
| A row | An indicator (or two), its settings, a condition and the direction predicted, with its reason. Written before the run, versioned, never edited after a result (a variation is a new row in a new version); the library's hash is in every result and a test pins it. Library v1 is fixed with the user (row 5). **Changed in the build, 2026-11-27:** a row is tested at every horizon of its scale, not at one horizon it names. Where today's indicators carry information is the question, and one horizon a row would have left the others unread; the count of horizons tried is paid for under "Many tests" |
| Source of the rows | The rules today's generator and families trade (`composite_generation.py`'s catalogue, the four simple families), so the screen tests the predictions already being traded |
| Scales | 5-minute bars; and daily, one decision per session at its last tick, from the same bars |
| Indicator values | Whole-column versions of the 13 functions in `strategy/indicators/`, held equal to them by a parity test; split terms as the context builder gives a strategy |
| Entry | The close of the name's next bar after the bar the decision read, as the simulator fills |
| Horizons | 5 minutes, 15 minutes, 1 hour (inside the session), to the close, the next close, 5 sessions; daily rows 1, 5 and 10 sessions |
| Return | Total (splits and cash dividends), less the equal-weight mean of the names in force over the same interval; the raw return beside it |
| Names | In force on the universe timeline at the decision |
| Days | Selection and evaluation only. The loader refuses any bar on or after `HOLDOUT_START`, so no return reaches into the holdout |
| The edge | The mean return after the bars where the condition held, less what the same firings find on other days (same names, same times of day), in basis points. Against all bars instead, a condition that only fires at the open would look like an edge |
| Luck | The sessions are shuffled in blocks, pairing each day's indicator with another day's returns: time of day, names firing together and runs of days stay as they were. Up to 10,000 shuffles, each a different reordering, one-sided in the predicted direction |
| Many tests | Benjamini-Hochberg at 10% over every cell tested (row x horizon x return kind) |
| Beside each edge | The range luck gives, the edge on the selection and on the evaluation piece apart, the share of names that have it on their own, the share of returns that went the predicted way, and the edge less a 2 bp round trip |
| Not tested | Fewer than 30 firings, or too few sessions for the block (a daily row that reaches back 100 days needs 300 sessions). Reported with the reason, and not counted by Benjamini-Hochberg |
| Its own controls | A planted indicator that must be found and noise that must not, in the tests (the screen's M1) |
| Reading into G10 | Fixed with the user 2026-11-27, before the run. **A finding**: a cell that passes the control, has its edge in the predicted direction on the selection piece and on the evaluation piece each, and shows it in at least half the names measured. **Tradeable as is**: also above the 2 bp round trip. Rows that predict a higher return pick the direction (the platform only buys). Tradeable findings at intraday horizons (5 minutes to the close): richer 5-minute strategies around the families that passed. Findings mostly at one session or longer, or on daily closes: slower strategies. Findings, all under the cost: slower strategies too. No findings: stop searching variations of today's indicators, stage 2 before any generator build. Only rows that predict lower: exits or filters, no direction from that alone. A horizon with no finding reads "nothing there" only where luck's upper end (97.5%, at the horizon's middle cell) stays under the cost; where it reaches the cost, "not enough data" (both point to stage 2). More than one outcome, or none as written: listed, and chosen with the user |

| # | Item | State |
|---|---|---|
| 1 | Whole-column indicators, with the parity test against `strategy/indicators/` | ✅ merged as PR #211 (`0f6dc4017`), on A and B 2026-11-27, verified: 25 tests, 8 of 8 planted faults caught |
| 2 | Bars to decisions, entries, exits and forward returns; the holdout refusal | ✅ merged (PR #211): 20 tests, 16 of 16 planted faults caught. The refusal is in the loader (row 4): bars are asked for up to the last evaluation session and a bar dated in the holdout stops the run |
| 3 | The edge, the block shuffle, Benjamini-Hochberg; planted and noise controls | ✅ merged (PR #211): 20 tests, 17 of 17 planted faults caught. Controls, on made-up data where days move together and the condition holds on runs of days: noise called an edge at the 5% level 17 times in 300 (5.7%, honest); a planted edge found 40 times in 40; shuffling single bars instead called the same noise an edge 16 times in 60 (27%). A plan holds each reordering once: about 372 sessions give 10,000 at blocks of up to 51 sessions and about 180 at blocks of 100, so a daily row that reaches back 100 days has a smallest p-value near 0.0055 and cannot pass on its own (18 months hold fewer than four such blocks; more history is the only cure, which is stage 2) |
| 4 | Library file, the runner, the report, `atp research signal-screen`; end to end test | ✅ merged (PR #211): the library is a Python module with a content hash, the loader reads by the rules buy and hold uses, `--describe` prints the rows without reading data. End to end on a made-up market with one planted edge (found in its direction, not in the other); 129 tests in all with row 5's, 25 of 25 planted faults caught; ruff and the mypy hook clean. At the real size on made-up random-walk bars (378 sessions, 78 bars a day, 45 names, the 80 rows of the v1 draft, 10,000 shuffles): 207 seconds and 511 MiB at the peak on the laptop, and **0 of 690 cells tested pass** (smallest p-value 0.008; 30 cells had fewer than 30 firings), the noise control at full size |
| 5 | Library v1 and the rule for reading the result into G10, fixed with the user before the run | ✅ **both decided by the user, 2026-11-27**; merged (PR #211). **v1 approved as drafted** (`research/signal_screen/libraries.py`: 40 ideas on each scale, 80 rows, 720 cells; hash `efede93d515a…`, pinned by a test, so a changed row fails the suite). **The reading rule approved as proposed** (the row "Reading into G10" above; `research/signal_screen/reading.py`): the report marks each cell a finding or not and says which outcomes apply; 27 tests, 29 of 29 planted faults caught. Two things set in the build, open to challenge before the run: a row at a horizon counts once whichever return shows it (against the other names, or raw); and beside the luck range the report shows the edge that stands above every shuffle, which is what passing the control alone takes (more than standing above the range), so each "nothing there" shows how firm it is. The label itself is the rule's |
| 6 | The run on B (go-ahead needed); results into section 5 | ✅ ran 2026-11-27 on the user's go-ahead (exit 0, 3 minutes 50 seconds, peak about 584 MiB of 3,055): **720 of 720 cells tested, 0 pass.** By the rule: no findings; "nothing there" at 5 minutes, 15 minutes and 1 hour, "not enough data" from the close on; stage 2 before any generator build. Section 5, "The signal screen, library v1" |

Seen while building it (2026-11-27, not acted on; for task 5, Step 2's design):

- `exponential_moving_average` and `rsi_wilder` depend on how many bars they are handed,
  and a composite hands every indicator the same count: its longest warmup, plus one
  where a crossover reads the bar before. An EMA 10 / 50 crossover is handed 51 bars
  (checked through the registry), so its slow average is the 50-bar simple average plus
  one smoothing step. The screen computes both as traded (the row names the bar count).
- **Three of the 390 composites the generator makes can never trade.** The
  `cmp_sma_N_vs_ema_N` templates (N = 10, 20, 50) have no crossover, so they are handed N
  bars, and an EMA handed exactly its window is the simple average: the two numbers were
  equal to the last bit in 20,000 of 20,000 made-up windows, and the rule is a strict
  "above". (The note here earlier today said "one step apart"; that was wrong.)
- The generator's volatility filter is `roll_std_20 < 5.0`, in dollars: a 20 dollar name
  always passes it and a 900 dollar name rarely does. The screen refuses a dollar reading
  compared with any number but 0, so this filter is not in the library.

**Planted controls, M1 (done 2026-11-26, M1 met; added 2026-11-25)**

Pulled forward from Step 5's box "Planted controls in every campaign" by the user,
2026-11-25, after the run of that day (section 5: 21 through every stage, none beats buy
and hold). G10's decision-point row says controls come first, so that a "nothing found" is
about the strategies and not the pipeline; this is the strategy-quality roadmap's M1 ("the
pipeline can find an edge"). Done before G10 and task 5.

| # | Decision (user, 2026-11-25) | Chosen | Instead of |
|---|---|---|---|
| C1 | How the edge is planted | A **noisy oracle on the real dataset**: a precomputed list of each name's next-session move, built from the run's own dataset version, which the strategy follows and is right a set share of the time | A synthetic dataset with a planted pattern |
| C2 | What the oracle knows | **The next session**: at the session's first bar it knows each name's move to the session's close; about one trade per name per day (turnover near the real survivors') | The next 5-minute bar (moves about the size of costs: a test of the cost model, not the gates) |
| C3 | Where it runs | **Its own controls-only fixture** (about 8 controls, about 2 hours on B); "in every campaign" waits for Step 5's monthly job | Mixed into the normal research run |
| C4 | Expected outcomes | **Fixed before the run** (below); the result file marks each met / not met, report only | Read the numbers afterwards |
| C5 | How the oracle gets its answers | **The simulator hands the run's window** to a strategy that is a planted control (a few lines in `SimulationExecutionEngine.execute`, gated on the class); its answers are the very bars the fills price from | The oracle reading the dataset itself (a strategy doing I/O, and answers that could drift from the fill prices) |

Pre-registered outcomes (C4, written before any control has run):

| Control | Expected | If not |
|---|---|---|
| Oracle 60% | Passes every stage and beats buy and hold of the names in force on the holdout | The pipeline is broken somewhere: trace it before G10 |
| Oracle 55% | The same | The pipeline only sees large edges; G10 takes that into account |
| Oracle 52% | No expectation, reported | The sensitivity probe: where the detection floor sits |
| Noise, 5 seeds | None passes every stage; each stage's pass rate reported (the gates' false-pass rate) | The gates let noise through, and a pass of theirs is not evidence |

A prediction, written down before the run (2026-11-25): the noise controls hold about half
the names on random sessions, so in the evaluation window's rising market (buy and hold
+50%) market exposure alone may carry some of them through stage 1's absolute bar
(Sharpe >= 0.5, return >= 0). If so it is a finding, not a fault of the controls: the
gates reward exposure to a rising market (G9), now measured.

**Built 2026-11-25 on `research/planted-controls`; merged as PR #207 (`6b4d8349f`).**
- `strategy/implementations/planted_control.py`: `PlantedControlStrategy`, the base class
  the simulator checks (an `isinstance` check, so a strategy sharing a method name gets
  nothing); `PlantedControlNotBoundError`, raised by a control asked for a signal without
  its window, so one started outside the research simulator (the live cycle never binds a
  window) refuses to trade; `is_planted_control_type`.
- `strategy/implementations/planted_oracle_strategy.py`: `session_calls` builds the answer
  key from the window (per name and New York session, last close above first close; a
  one-bar session is left out; warm-up bars not read); `oracle_is_right` draws each call
  from `(seed, symbol, session)` alone, so a session gets the same call in every stage,
  window and process; the strategy buys at the session's first bar the names it calls up
  and sells at the last bar, silent between. The first-to-last-close move is exactly what
  it trades: with `latency_bars` 0 an order fills at the close of its bar. The noise
  control is the same strategy at accuracy 0.5, a matched control (the existing `random`
  type signals on a third of all bars, and costs would end it in stage 1, testing nothing
  about the statistical gates). The three oracles share seed 1, so they are nested.
- Registered as `planted_oracle`: `debug=True`, `production_ready=False` (no generation
  draw and no production list includes it), `accuracy` and `seed` not tunable (the
  neighbour stage builds no neighbours of it).
- `SimulationExecutionEngine.execute`: hands the window to a `PlantedControlStrategy`
  before the first bar (C5). Every stage's simulations, and the holdout's, go through it.
- `research/pipeline/controls_report.py`: `PLANTED_CONTROLS`, the table above as code (the
  hook's candidates and the scoring read the same table); `score_controls` writes the
  summary's `controls_report` (each control met / not met with why, `planted_edge_found`,
  `noise_rejected`, each stage's noise pass rate).
- Research hook: option `candidates` (`draw` default, `planted_controls`; needs the
  admission layout; anything else an error); the controls go in as written
  (`parameter_space=None`, nothing generated). They are ranked with the intelligence
  layer like any survivor (in a controls-only run they are the only candidates), and
  **never seeded into governance**, by two checks: held back from the deployable list
  (`_withhold_planted_controls`, counted as `controls_withheld_from_governance`) and
  refused by the seeding itself.
- Fixture `fixtures/platform/replays/medium/research_planted_controls.yaml`: the baseline
  fixture with `candidates: planted_controls` and its own name, nothing else (a test
  holds this), so the controls run on the 2026-11-25 run's dataset, timeline and dates.
- Tests: `test_planted_oracle_strategy.py` (20: the key, the call shares and their
  independence at 0.5, the nesting, the signals, the refusal unbound, and in the real
  engine at zero cost a perfect oracle buying only rising sessions at the first close and
  selling at the last; a strategy that is not a control is handed nothing),
  `test_controls_report.py` (10: the table pinned, each rule), `test_planted_controls_hook.py`
  (14: the option, the set used as written, no draw produces a control, both governance
  checks), the fixture tests (the new fixture against the baseline), and one run through
  the hook on the admission layout (daily fixture bars, so no session can be bought and
  sold: every control falls at stage 1 and the scorecard says so; none seeded).
  Mutation checks (15), each caught: no hand-off; hand-off gated on a method name; key
  from the wrong bar; accuracy ignored; warm-up read; a sell on every bar; UTC dates;
  seeding check off; withholding off; controls sent to generation; scorecard never built;
  admission check off; level with buy and hold counted as beating it; noise always met;
  noise pass rate counting every entrant.

| # | Item | State |
|---|---|---|
| 1 | Oracle-control strategy + its next-session list + exclusion tag, with tests | ✅ merged as PR #207 (`6b4d8349f`), on B 2026-11-26 |
| 2 | Controls fixture (60 / 55 / 52%, noise × 5) and the met / not met lines in the result file | ✅ merged as PR #207 (`6b4d8349f`), on B 2026-11-26 |
| 3 | One run on B (go-ahead needed); results into section 5 against the table above | ✅ ran 2026-11-26 (exit 0, 8 min): planted edge found (60% and 55%), noise **not** rejected (1 of 5 seeds passed every stage); 52% out at stage 1. Section 5, "The planted controls" |
| 4 | Noise sample (user 2026-11-26: "do more coin flippers"): option `noise_seeds` (the three oracles kept as a check on the run, N noise controls on fresh seeds 101 on, never 11 to 15), the noise pass rate with its exact 95% range in `controls_report`, fixture `research_planted_controls_noise40.yaml` (the controls fixture plus `noise_seeds: 40`, a test holds it), the bar of row 5 judged in the summary (`noise_within_bar`), tests, 6 mutation checks caught | ✅ merged as PR #208 (`81e2569fa`), on B 2026-11-26 |
| 5 | Run the 40-seed sample on B (go-ahead needed); results into section 5 | ✅ ran 2026-11-26 (exit 0, 19 min): **4 of 40 noise passed every stage (10%, 95% range 2.8% to 23.7%), over the bar**; oracles as before. Section 5, "The noise sample". The bar was fixed before the run (user, 2026-11-26): at most 2 of the 40 pass every stage (5%); 3 or more, and the gates are tightened before G10. In code as `NOISE_SAMPLE_PASS_RATE_ALLOWED` (the summary's `noise_within_bar`) |
| 6 | Tighten the gate (user 2026-11-26, from the recorded evidence): Monte Carlo at 90% of paths in the admission layout; the overfitting cut weighed and left out (it overrode the two-of-three fold rule); option `noise_first_seed`; fixture `research_planted_controls_check40.yaml`; tests, 3 mutation checks caught | ✅ merged as PR #209 (`3c443b90c`), on B 2026-11-26 |
| 7 | Check the tightened gate on B on 40 fresh noise seeds (141 to 180; go-ahead needed) | ✅ ran 2026-11-26 (exit 0, 19 min): **holds**, 0 of 40 fresh noise passed every stage (95% range 0% to 8.8%), the oracles found again; all 8 noise controls that reached Monte Carlo fell there (61% to 84% of paths). Section 5, "The check of the tightened gate". **M1 met** |

**Step 1b, generation repairs (built and merged)**

Added 2026-11-24 (user: move the settled build tasks up here, as the R boxes were). Each
row is a piece of work built together; the G boxes it closes are in section 3, Step 1b,
with the measurements and the decision behind each. All decided by the user 2026-11-24
(task 3); all six built and merged (PRs #203 and #204, on A and B by 2026-11-25);
the run on B for both started 2026-11-25 04:49 UTC. Order and PR split below agreed by the user 2026-11-24 ("as
proposed").

*Built and merged (in this order)*

| # | Item | What it is | Decision | Boxes | What is left | When |
|---|---|---|---|---|---|---|
| 1 | 🟢 G1 + G2 (merged as PR #203, `fb0a8c8aa`, on A and B; 33 a month, November and December share 9; see G2's box) | The draw: the same 30 candidates every month (the month seed never reaches generation); a draw that breaks a family's rule is thrown away, not replaced | Pass the month seed to generation; draw again until the family has the number asked for or no valid setting is left, and say which in the summary. The 2026-11-23 baseline is reproduced by commit `38a9b2c63`, not by seed | 0 done, 2 open | Build; correct the baseline fixture's header | First: every other row changes what a draw holds |
| 2 | 🟢 G5 (merged as PR #203, `fb0a8c8aa`, on A and B; pool 390, 384 distinct, measured again; see G5's box) | Composite templates: 324 of 652 skeletons behave differently (measured on 21,316 bars) | Repair where the skeletons are made: regime filter compares price with its average; rate-of-change thresholds sized as fractions; one aggregator for single-rule skeletons | 0 done, 1 open | Build; measure the repaired pool again with `g5_measure.py` (B's `~/rehearsals/g5/`) | Before task 4: it sets the grid run's size |
| 3 | 🟢 G3 (merged as PR #203, `fb0a8c8aa`, on A and B; old ids unchanged, draw 6 `return` a month, Nov / Dec share 0; see G3's box) | Momentum's thresholds are in dollars | New setting `measure` (`price` default, `return` for the research draw); the neighbour check treats it as a choice | 0 done, 1 open | Build; size the return thresholds from the dataset | With row 2 (same unit problem) |
| 4 | 🟢 G4 + G8 (factor) (merged as PR #203, `fb0a8c8aa`, on A and B; `0a2d` / `8c07` refused, `4fa1` = `8919`, factor grid 12,336; see G4's and G8's boxes) | Factor configs that can never buy; factor configs that are one behaviour under two ids | A rule of the draw (buy threshold above the reachable score is invalid, redrawn under G2); a canonical form before hashing (zero-weight windows to default, thresholds to the reachable score level) | 0 done, 2 open (G4, G8's second part) | Build; confirm the two zero-trade ids fail the rule and `4fa1` / `8919` get one id | After row 1 (uses its redraw) |
| 5 | 🟢 G9 (merged as PR #204, `1eccf3da9`, on A and B 2026-11-25; names in force, the run's corporate actions, the layout's sessions; B's corporate actions loaded 2026-11-25: see G9's box) | No gate compares a candidate with buy and hold of the same names | Report-only: buy and hold of the run's universe per window; excess return and information ratio per candidate in the gate report | 0 done, 1 open | Build; settle corporate-action jumps (use the split source, not a 30% rule) | Any time; needed before task 5 (Step 2's fitness) |
| 6 | 🟢 G8 (turnover) (merged as PR #204, `1eccf3da9`, on A and B 2026-11-25; result file only, per the user; see G8's box) | Turnover is computed by stage 1's filter and dropped; nothing shows return per dollar traded | Report-only: store daily turnover with the run's metrics; gate report shows it against the 10x cap and net return per dollar traded, beside the stress stage's 2x / 3x costs | 0 done, 1 open (G8's first part) | Build | With row 5 (both gate-report additions) |

PR split (agreed 2026-11-24): rows 1 to 4 as one generation PR (they change the draw; measured
before / after on the draw itself, no run needed to merge), rows 5 and 6 as one gate-report
PR (report-only, no verdict changes). Then one run on B for both, then task 4 (the
composite-grid baseline) and task 5 (revise Step 2).

*Closed or moved, no build here*

| Item | What happened |
|---|---|
| ⚪ G6 | Closed 2026-11-24: covered by G3, G4, G5. A turnover pre-pass is reconsidered in Step 2 |
| ⚪ G7 | Folded into Step 2 2026-11-24: taken in task 5 with the fitness question; the generation cache is wired there |
| ⚪ G10 | Open, decided later (user, 2026-11-24): which search algorithms to use (evolutionary, Bayesian, successive halving, local search, a mix), and so whether Step 2's evolutionary design stands; the code structure follows the choice (methods are hard-wired twice today). Decided after rows 1 to 6 are built, with G9's numbers in hand, before or with task 5. **2026-11-25 (user): the composites' own structure (more conditions, a regime router) is to be part of the generation work**, weighed with G10 and task 5 (Step 1b, G10) |
| ⚪ G10, decision point | Added 2026-11-25 (with the user): if after Step 2's search and the first monthly runs no candidate beats buy-and-hold of the names in force on the holdout (pre-launch 7.1b Research tier), change what is searched, not how hard: slower strategies (daily bars, holding days), cross-sectional ranking, lower turnover by design. Positive and negative controls come first, so a "nothing found" is about the strategies, not the pipeline. The number of runs before this point is set with G10 |

**Step 0, pipeline integrity** (no run left to wait for since 2026-11-24: R3's resume
passed on the rehearsal job and R13's first numbers came with the baseline; what is open
is follow-ups and decisions)

Regrouped 2026-11-16 (user: "can we do some cleanup here"): open items first, in the order
they will be worked, then what is deferred, then what is done. "Boxes" counts checkboxes in
section 3: done, then still open.

*Open: will be worked*

| Item | What it is | Status | Boxes | What is left | When |
|---|---|---|---|---|---|
| 🟡 R2 | Walk-forward folds out of sample | **Partial.** The small set merged in #181. Package A's code-only boxes merged in #184, deployed 2026-11-16 | 20 done, 0 open in this list since 2026-11-24 (the hook layout's own piece boxes not counted; the last of those, the saving on the train run, merged as PR #201, `38a9b2c63`, on A and B 2026-11-24) | Built 2026-11-20 on `research/r2-hook-layout`, merged as PR #194 (`9cf5582d6`) and on A and B 2026-11-23, for a job that names the admission layout: the selection / evaluation split, folds in sessions, fold geometry, the two-part pass rule (2 of 3 folds, and the nine-month record held to the filter), and the holdout (read by no stage, which the validator checks; the final survivors reported on it in the step's summary). The rehearsal on B (piece 5) ran 2026-11-23 (exit 0, 33 minutes, peak 1,850 MiB of 3,055); nothing of the hook layout is open. Built 2026-11-22 on `research/r2-code-boxes`, merged as PR #196 (`19a26dffa`), on A and B 2026-11-23 (checked: A's app and scheduler containers and B's worker image are built from it; B rebuilt once the baseline released the job lock): the walk-forward "entered" count, a minimum test span in the walk-forward config (twelve weeks, with a named exception), and the daily-resample mode refused. Closed 2026-11-22 by the user's decisions, no code: fold count from the history available (answered by the admission layout) and longer folds (delivered by the 24-month dataset). The one box left is a later saving on the train run, not needed for correctness. The two box lists overlap: one was written for the old four-stage file, one for the six-stage hook | Commit and merge the three code boxes. After that R2 has no work left but one optional saving |
| 🟡 R3 | Checkpoint and resume | **Decided 2026-11-24: the saved run is the checkpoint.** Merged as PR #201 (`38a9b2c63`), on A and B 2026-11-24: a completed simulation is read back, not run again, when a job is resumed | 9 done, 5 open | **Resume run on B 2026-11-24: passed** (killed at 14 rows, resumed with `--resume`: 14 read back, none refused, 45 fields equal to the uninterrupted rehearsal, the 3 that differ from code merged since). Left: five follow-ups, one of them a decision (delete the unused checkpoint service or keep it) | No run needed; the follow-ups when the research CLI or the checkpoint service is next worked on |
| 🟡 R13 | No parameter-stability check | **Decided 2026-11-23: build now, report only, every setting one at a time.** Merged as PR #200 (`30b143274`), on A and B 2026-11-24: a seventh stage in the admission layout | 5 done, 5 open | **First numbers 2026-11-24** (baseline on B): 54 neighbour runs, 75 minutes, 1 finding on 8 survivors (momentum `ab29`'s `lookback`); the stable seven also lose on the holdout. Left: thresholds before `enforce`, three decisions (90-day layout, catalogue, feeding the overfitting gate), the zero-valued composite line | The decisions with the user; none needs a run |

*Deferred: nothing to do until its trigger*

| Item | What it is | Why it can wait | Boxes | Trigger |
|---|---|---|---|---|
| ⚪ R8 | Simulator RNG keyed per decision | It only matters when fills are random. Checked in the code 2026-11-16: the three random-fill settings (`partial_fill_probability`, `fill_probability_on_touch`, `order_rejection_probability`) default to off and no config, fixture or experiment sets one; `settlement_days` is 0 everywhere | 0 done, 4 open | Before any random-fill setting or a non-zero `settlement_days` is switched on in research. Not enforced by code: the second box (raise when a probability is set without a seeded RNG) is the guard that would enforce it |
| ⚪ R4 | The 12% drawdown kill is not read on the backtest trading path (was package E; deferred by the user 2026-11-24) | A research run trades on through a drawdown that would have halted it live, so its score overstates such a strategy. That matters when a research score decides what is deployed, which is the hand-off in Step 3, and not while the generator is being worked on (Steps 1 to 2). It touches the trading path: safety doctrine first, then the rehearsal rule | 0 done, 1 open | Before Step 3's hand-off (a box there says so). The observe-only half (record where the kill would have fired, change nothing) can come earlier |
| ⚪ R12 / R7 | Cost bookkeeping in the fill rows: the slippage charged is not written to the row (R12); a commission is recorded and never charged (R7). Was package E; deferred by the user 2026-11-24 | Neither changes a result today: the slippage is inside the fill price already and the row's column says 0.0; commission is zero everywhere | 0 done, 2 open (and R12's two quote-midpoint guards) | Before a `LIMIT` / `TWAP` policy or a non-zero commission is switched on |
| ⚪ D2 | Parquet integrity for research reads, four defects (was package E; deferred by the user 2026-11-24) | Read in the code 2026-11-24: the compaction that can delete fragments runs in a backtest on the replay's own ingestion dataset (`ingestion_hooks.py`), and the research step reads another dataset, the 24-month one a job names. So the first defect does not look able to reach the baseline's bars. **Not traced: the other three against the 24-month dataset** | 0 done, 4 open | First that trace (read-only, short); then either it stays here until the storage layer is next worked on, or it moves back to Open |

R9 (the generator has no selection) has no row: it has no boxes of its own and is Step 2's
work. Its note stays in section 3.

*Done* (anything left is in the parked list below)

| Item | What it is | Status | Boxes | What is left |
|---|---|---|---|---|
| 🟢 R1 | Monte Carlo resamples for real | **Done.** Merged PR #181, deployed to A and B | 4 done, 0 open | Nothing |
| 🟢 R4 | Audit of the remaining gates | **Audit done** 2026-11-15: notes for stress, overfitting, parameter stability, regime; the problems it found are R11 to R15 | 1 done, 1 open | The 12% drawdown kill on the backtest path (parked below, package E). Its "Verify" is R7's work |
| 🟢 R5 | Composite score hides missing evidence | **Done.** Merged PR #184, deployed 2026-11-16. No score without walk-forward and Monte Carlo; report-only measures carry weight 0 | 2 done, 0 open | Nothing |
| 🟢 R6 | Experiment-config and holdout validator | **Validator shipped.** Merged PR #184, deployed 2026-11-16. Holdout rule built 2026-11-20, merged as PR #194 (`9cf5582d6`), on A and B 2026-11-23 | 2 done, 0 open | Nothing open; the holdout rule shipped with the hook layout |
| 🟢 R7 | Test hardening per stage | **Done.** Built 2026-11-22, merged as PR #197 (`fce347f3b`), on A and B 2026-11-23. A real-runner test per stage where the gate drops a strategy (which meets R4's "Verify" for the hook's six stages), the cross-process checksum test, the R7 boxes under R10 and R15, and one production change for speed (the regime label join). Full suite at the time: 6,052 passed, 5 skipped, 1 xpassed | 2 done, 1 open | A finding, not a test: a fill's commission is recorded and never charged (inert at zero commission; parked below, package E) |
| 🟢 R10 | Stale marks when a bar is missing | **Done.** Merged PR #182, deployed to A and B | 7 done, 1 open | The re-sim vs platform correlation was not re-measured. The sparse-bar fixtures were built 2026-11-22 (R7) |
| 🟢 R11 | Stress gate: shocks report-only, costs decide | **Done.** Merged PR #183, deployed 2026-11-16. Rerun done: funnel 30 → 30 → 4 → 2 → 2 → 2, the first run with final survivors | 5 done, 0 open | Nothing. "Verify" met by the all-30 audit pass: 7 pass, 23 fail, for causes that differ. Stress at the new cost is R12's box |
| 🟢 R12 | Research trading cost: 1 basis point per trade | **Done except two boxes.** Merged PR #183, deployed 2026-11-16. Measured on real bars (funnel 30 → 30 → 2 → 2 → 2 → 2, stress passes 3 of 30) and on B's bench re-sim (order unchanged; momentum -1.8% → -7.8%) | 4 done, 3 open | Slippage written to fill rows. Two midpoint guards wait for a `LIMIT` / `TWAP` policy |
| 🟢 R14 | Overfitting gate never exercised | **Report-only shipped.** Merged PR #184, deployed 2026-11-16 (agreed 2026-11-15). Measured first: on all 30 strategies it passed 26, including 16 of 20 losing ones, and changed no outcome | 3 done, 1 open | The prerequisites before `enforce` is switched on; they wait on longer history |
| 🟢 R15 | Regime gate report-only on a short window | **Report-only shipped.** Merged PR #183, deployed 2026-11-16 | 2 done, 3 open | Three prerequisites before `enforce` is switched on. The R7 tests were built 2026-11-22; the per-label analysis is now fast, which the shuffled-labels box was waiting on |
| 🟢 R16 | The deployable decision rests on the three report-only measures | **Decided and shipped.** Merged PR #184, deployed 2026-11-16 (user: "Trusted evidence only"). Deployable is now the average of walk-forward and Monte Carlo. Measured first: nothing was flagged deployable, the regime input was always 0.5, shocks near-constant | 2 done, 2 open | Calibrate the 0.55 threshold (needs longer history); pass the regime profile to the scoring request so the reported regime fields are real |
| 🟢 R17 | Short warmups got no bars at a Monday start, after a holiday, or for a thinly traded name (23% to 68% of starts by warmup size on the 24-month dataset) | **Done.** Merged PR #191, deployed to A and B 2026-11-19. The loader counts each name's own bars before the window. Before / after on identical bars: 0 pass / fail flips and Sharpe moves of up to 0.04 over nine months; 1 flip and up to 0.62 over four weeks | 2 done, 0 open | A name with less history than its warmup is recorded on the run's result and logged (the user's decision 2026-11-18), but nothing reads it yet: showing it in the funnel rides with R2's layout change. Not measured: a 63-session window. Seen, not examined: the same sessions-times-7/5 estimate in four other files |

**Parked follow-ups on green items** (shipped, but these boxes are still open; none is forgotten)

- R4: nothing on the backtest trading path reads the 12% drawdown kill (deferred
  2026-11-24, a row in the Deferred table: before Step 3). The largest item in this list.
- R6: the repo-level holdout date (package B).
- R7: a fill's commission is recorded and never charged (inert at zero commission; deferred 2026-11-24, a row in the Deferred table).
- R10: re-measure the re-sim vs platform correlation. (The sparse-bar fixtures were built with R7, 2026-11-22.)
- R12: write the charged slippage into the fill rows (deferred 2026-11-24, a row in the Deferred table); the two quote-midpoint guards, before any `LIMIT` / `TWAP` policy is switched on.
- R14: the prerequisites before the overfitting gate's `enforce` is switched on (package B).
- R15: the three prerequisites before the regime gate's `enforce` is switched on (package B).
- R16: calibrate the 0.55 deployable threshold (after package B gives more survivors); pass
  the regime profile to the scoring request so the reported regime fields are real (small,
  any time, must be done before the regime gate is switched on).

**Data**

| Item | What it is | Status | Done / open | What is left |
|---|---|---|---|---|
| ⚪ D1 | One feed everywhere (IEX now, SIP at go-live) | Rule and trigger agreed. The free-tier probe (a two-day 5-minute backfill on SIP) has not been run; deferred by the user 2026-11-15 until the other updates are done. Daily bars only were looked at on 2026-11-30 UTC, read-only (section 5, "The SIP check"): served on the free plan from 2016-01-04 | 0 / 13 | Nothing now. The probe and the rest come with the switch |
| ⚪ D2 | Parquet integrity for research reads | Not started (the four defects re-confirmed in the code 2026-11-15). **Deferred by the user 2026-11-24**, see the Deferred table above | 0 / 4 | A trace of what the defects can reach in the 24-month dataset; then compaction deleting unread fragments comes first |

🟡 **Steps 1 to 5 (generator and plumbing): Step 1 started 2026-11-22, the rest not.** Step 1 baseline 6 / 6 since 2026-11-24, when its last box, the composite-grid baseline, moved to Step 1b by the user's decision (Step 1b: 9 done, 11 open since 2026-11-24, task list at its top; the audit's six boxes read, task 1 and task 3 done, findings G1 to G9 each decided, their build rows on the Step 1b board above; G10, the kind of search, left open on purpose). Before that 6 / 7 (rewritten for the long window; first job decided, fixture on B, both conditions decided; the run finished 2026-11-23 06:06 UTC, exit 0: 30 candidates in, 8 through every stage, all 8 negative on the holdout; found on reading it: the job kept no stage's verdict on any strategy, so a gate report was built and merged as PR #198, and the baseline rerun with it on B 2026-11-23, exit 0: the same run, its gates' evidence now readable; open: the composite-grid baseline), Step 1b generation system review 0 / 7 (added 2026-11-15), Step 2
evolutionary search 0 / 3, Step 3 hand-off to A's bench 0 / 4, Step 4 no boxes, Step 5
monthly job 0 / 13. Section 5's results log has its first two rows (2026-11-23: the baseline and its rerun). Step 1 no longer waits on R2: the hook layout is done (2026-11-23) and what R2 has open is code only.

**Work packages (the open boxes grouped by what gets done together)**

The boxes sit under the finding that produced them, so one piece of work is spread over
several R-numbers. This is the same list grouped by piece of work, in the proposed order.
Package A is merged and deployed. Nothing is running.

| # | Package | Boxes it closes | Waits on | Size |
|---|---|---|---|---|
| 🟢 A | **Validators and evidence** (done: merged PR #184, deployed 2026-11-16) | Done: R14's decision and its two-fold test; R6's validator; R2's range guard, `step_days >= test_days`, `min_folds_passed <= n_folds`, validators cover Python-built configs, `WindowType` deleted, hook lookback as a setting, train-failed folds kept as evidence. R5 and R16's decision (trusted evidence only: `research/validation/evidence_policy.py`). Left: nothing in code. Moved to B: folds in sessions, minimum test span, R6's holdout date | Nothing | One PR, no new data (#184) |
| 🟡 B | **Longer history on B** (on IEX; the feed does not change). Chosen by the user 2026-11-16; investigation done; first code merged as PR #185 and deployed the same day; swap on; generator dry run done on B; coverage check (70%) merged as PR #186, deployed and dry-run on B (job memory ceiling, swap installer, bars parsed once per pipeline run, point-in-time pool option on the rotation command); B has a data key; PR #187 merged (failed pool refresh or scoring stops the rotation); universe timeline builder merged as PR #188 and the timeline built on B 2026-11-16 (25 steps, 31 names); five-minute bars backfilled for the 31 names and merged into the 24-month dataset on B 2026-11-18 (PRs #189, #190; 532 sessions); R17 fixed (PR #191); timeline export, loader and the reset that keeps built research data merged as PR #192, exported and reset-checked on B 2026-11-19. Open in this package: the engine reading the timeline (done: merged as PR #193, on A and B 2026-11-20; no job uses it yet), then the hook's 9 / 9 / 6 layout with the holdout date and the two-part fold rule (started 2026-11-20 on `research/r2-hook-layout`: pieces 1, 2, 3a, 3b and 4 merged as PR #194, `9cf5582d6`, on A and B 2026-11-23; the layout is switched on by a research option that only the rehearsal fixture sets; the rehearsal on B ran 2026-11-23, exit 0, 33 minutes, peak 1,850 MiB of 3,055; the hook layout is done), memory at the union's size, corporate actions for the 31 names | R2's selection / evaluation / holdout split and fold geometry (about 8 boxes), folds in sessions, minimum test span, R6's holdout date, removing the hook's `allow_overlapping_test_folds` exception, R15's four prerequisites, R14's prerequisites | The user's decisions (universe for old dates first). Investigated 2026-11-16: history is documented back to 2016; one run over 12 months needs about 1.7 GB and over 24 months about 3.2 GB, against about 3.0 GB usable on B | Investigation done, then one PR or two |
| 🟢 C | **Checkpoint and resume (R3)** (decided 2026-11-24: the saved run is the checkpoint; merged as PR #201, `38a9b2c63`, on A and B 2026-11-24) | R3's five boxes and its scope box, and R2's saving on the train run; six follow-ups stay open under R3 | A resume of a real job on B | One PR |
| 🟢 D | **Test hardening (R7)** (done: merged as PR #197, `fce347f3b`, on A and B 2026-11-23) | R7 both boxes, and the R7 boxes under R10, R14 (done earlier, with R14's change) and R15: all built | Nothing | One PR: tests, and one production change for speed (the regime label join) |
| ⚪ E | **Parity and integrity** (deferred by the user 2026-11-24; nothing of it is started. Its items are rows in the Deferred table, each with its trigger, and this package is no longer a piece of work of its own) | R4's drawdown kill on the backtest path, R12's slippage in fill rows, D2. R8 left this package 2026-11-16: deferred until random fills are switched on | The drawdown kill goes through the safety doctrine and the rehearsal rule | Separate PRs, none blocks A to C |
| 🟢 F | **R13** (decided 2026-11-23: build now, report only; merged as PR #200, `30b143274`, on A and B 2026-11-24) | The decision and the build; six follow-ups stay open under R13 | A run on B for its first numbers | One PR |

After these: Step 1 (baseline; started 2026-11-22, its first job, the hook's full profile on B, ran 2026-11-23), then Steps 2 to 5.

**Open questions for the user** (package A, investigated 2026-11-15; all four decisions
and the score-composition answer implemented the same day, merged as PR #184; nothing is
open)

What the read-only investigation found:

- Rules are checked in two places that have drifted apart: the YAML models
  (`stage_configs.py`) and each stage's own settings class. Settings built in Python (the
  replay hook) only meet the second. Both paths build a `StagedPipelineConfig`
  (`research_hooks.py:726`, `cli/commands/research.py:1914`,
  `run_experiment_pipeline_cycle.py:419`), which today checks only that the list is not
  empty. That is the one place a rule can cover both.
- `step_days >= test_days` rejects the hook's own layout (45 / 30 / 15 on 90 days: two
  folds whose test windows share 15 days). A non-overlapping layout on 90 days leaves one
  fold, or two with a 30-day train window that the 45-day selection window would overlap.
- `ma_sweep_staged.yaml` fails the range guard: its first test fold starts 2023-01-01 and
  the two selection stages end 2024-12-31 and 2025-03-31. It passes the other two rules
  (9 folds, `min_folds_passed` 6, step equal to test).
- `exp_mc_smoke_test.yaml` has thresholds that pass everything (`min_sharpe: -99`,
  `min_trades: 0`) and needs `smoke: true` under the vacuous-threshold rule.
- A minimum test span worth having (about 60 sessions for a Sharpe standard error near 2)
  would also reject the hook, whose test folds hold about 22 sessions. It cannot be met
  before longer history.
- Train-failed folds: `FoldValidationInput` already has `train_passed`, `test_passed` and
  `fold_passed`; what a train-failed fold lacks is test numbers, because the test window
  is never simulated for it. How often this happens on real bars is not measured (the
  harness runs open filters).
- `WindowType` is used nowhere in `src/` or `tests/`. An expanding window would not add
  test folds: the number of folds is set by the span left after the first train window
  and the step, in both layouts.
- R5 has two layers. The composite score spreads a missing component's weight over the
  present ones (same metrics: 0.341 with all five, 0.394 without regime, 0.364 without
  walk-forward, 0.550 with only the overfitting component). Then the ranking fills any
  missing input with 0.5. See R16 for what that does to the deployable decision.

Decided by the user 2026-11-15 (asked one at a time):

1. Overlapping test folds: the rule is on; the replay hook carries a named exception until
   package B extends the window, then the exception is deleted. (User: the real answer is
   a longer window. Agreed; that is package B. Longer train or test stretches inside the
   same 90 days would leave less room to slide, not more.)
2. Train-failed folds: simulate the test window anyway, as evidence only; the fold still
   fails.
3. R5: a minimum evidence set (walk-forward and Monte Carlo) before a composite score or
   a deployable flag. Implemented 2026-11-15 together with the answer to the user's
   follow-up question, next item.
4. Defaults, stated and not objected to: one validator at `StagedPipelineConfig`; fix the
   dates in `ma_sweep_staged.yaml`; delete `WindowType`; the hook's 90-day lookback
   becomes a setting with the same default; folds in sessions, the minimum test span and
   the repo-level holdout date move to package B.

Open, raised by the user 2026-11-15: "if we are doing combined scores and a few of these
are report only now should we rethink this robustness score's composition overall?"
Proposed, not decided: while regime, shock stress and overfitting are report-only, the
scores that decide anything use walk-forward, Monte Carlo and the cost re-simulation
only; the three report-only numbers are shown with zero weight and get weight back when
their gate's `enforce` is switched on. With five components supplied, the three carry
about 41% of the robustness score's weight today (0.35 of 0.85) and are three of the four
inputs to the deployable flag. Measure first (R16's first box), then bring the numbers to
the user as its own decision. R5's change waits for that. Measured 2026-11-15, see R16.

**Answered by the user 2026-11-15: "Trusted evidence only".** The deciding scores use
walk-forward and Monte Carlo only; regime, shocks and overfitting are computed and shown
with zero weight and get weight back when their gate is switched on; a strategy missing
walk-forward or Monte Carlo gets no score. One difference from the proposal above: the
cost re-simulation is not in the scores. It is a pass / fail gate with no 0-to-1
component of its own (the "stress" component is the shock survival rate), and a
strategy that fails it never reaches scoring. Implemented the same day, see R5 and R16.

**Companion backlog:** `interview-study-revisit-backlog.md` (2026-11-12) holds every defect
found while reading the codebase for interviews, tagged `[domain.section #item]`. The
research-side items from it are folded in below with their tags, so the tag is the link
back to the longer note. When one lands, tick it in both files and add a row to that
file's fix log.

---

## 1. Why this exists

The paper soak on Box A is stable (Phase 3.3(0), three clean sessions under the fixed
code) and the data plumbing the research engine needs has landed in the last week: the
63-session rolling bench window with the August–October backfill (Findings 14/15/26), the
nightly dataset pull to Box B, and the Saturday bench re-sim. That makes the generator the
next thing that limits how good the portfolio can get.

What the generator is today:

- **A template enumerator, not a search.** `composite_generation._build_skeletons` combines
  indicators, rule types, aggregators and optional filters from static domain tables into
  **652 composite skeletons** (thresholds with regime/volatility gates, same-family
  crossovers, cross-indicator comparisons, two-rule combinations). `grid` returns all of
  them, `random` draws `n_samples`, and `evolutionary` only flips the aggregator on the
  first `generations` templates: evolutionary in name only.
- **Per-family parameter sweeps** (`GridSearchGenerator`, `RandomSamplingGenerator`,
  `EvolutionaryGenerator`) over each strategy family's `ParameterSpec`s. The
  `EvolutionaryGenerator` is a deterministic mutation pass with no fitness feedback.
- **A real pipeline after generation:** simulation → walk-forward, overfitting, Monte Carlo,
  regime and stress gates (`research/pipeline/stages`), scoring
  (`experiments/filtering/scoring.py`), and within-run clustering that drops parameter spam
  (`intelligence/strategy_clustering_service.py`). Nothing feeds back into generation.
- **No admission against the live bench.** Dedup is within a run only
  (`portfolio-rotation-plan.md`, Step 3 "Admission gate").
- **Runs on demand only.** The worker has a nightly pull and a Saturday bench re-sim; there
  is no monthly research timer and no candidate hand-off to A (`pre-launch-deployment-plan.md`
  3.3(b)).

**Goal:** a generator whose output is measurably better than the template pool on a
held-out window, running monthly on Box B, handing admitted candidates to A's bench.

## 2. Ground rules (agreed with the user, 2026-11-06)

| Rule | Why |
|---|---|
| Nothing here may change Box A's paper record | A's trading loop never imports `research/`; keep it that way. New endpoints on A are additive and uncalled until the worker job exists. |
| `grid` stays the default method everywhere | Every existing fixture, experiment YAML and test keeps producing the same configs. New search lives behind the existing `evolutionary` method name (and new options) until it has earned the default. |
| Every generator change ships with a before/after measurement on the same bars | IEX bars make absolute scores untrustworthy; relative comparisons on identical data are fine, and that is all we need. |
| Holdout is never tuned on | The last ~15 sessions of the window are scored once per candidate set, after selection. |
| Research code is tested by the backtester, not by the soak | "Is the gen changing?" is answered by pipeline runs on B (or a laptop with pulled datasets), never by what A trades. |

## 3. Steps

Order matters. Step 0 comes first because it changes what the pipeline's scores mean: a
better generator scored by a vacuous Monte Carlo and leaky walk-forward folds would look
better than it is. Steps 1 and 2 are one track (the baseline is the "before" for the
generator change). Steps 3–5 are plumbing that follows once the generator produces
something worth handing over, and 3.3(a) on the deployment track gives us the hand-off
pattern to copy. Step 0c (checkpointing) is a cost/convenience fix and can slide to just
before Step 5.

### Step 0 — Pipeline integrity (audited 2026-11-07; R1 and R10 merged, R11 / R12 / R15 merged as PR #183 and deployed 2026-11-16, package A merged as PR #184 and deployed 2026-11-16, the rest open: see "Where we are")

Three suspicions the user raised while studying the backtesting funnel, each confirmed by
reading the code (three parallel audits, key claims re-verified by hand). Fix these before
trusting any before/after number from Steps 1–2.

Order from here (agreed with the user 2026-11-15; the 2026-11-14 proposal had longer
history second, the user moved it after the audits):
1. The low-spread question under "R1 verification" (user: "we need to solve any obvious
   unknown"). Resolved 2026-11-15: the resampling is correct; the cause is a simulator
   defect, recorded as R10. Not an R1 defect. R10 is fixed on its own branch
   (`fix/r10-sim-stale-marks`) and goes before R4 (user, 2026-11-15: "i imagine this
   needs fixing now before anything else?", then chose the fix), because every gate R4
   audits reads the curves R10 distorted.
2. One PR from `research/r1-monte-carlo-bootstrap`: R1, the R1 follow-up (kept, user
   2026-11-15), the small R2 set with these notes. R2 stays open; the PR is "R2,
   partial". Merged as PR #181; deployed to A 2026-11-15 07:02 UTC (`15b4d4b9d`), B on
   the same commit.
3. R4, starting with the stress gate: in every real-bars run on 2026-11-14 it eliminated
   every strategy that reached it. Audit done 2026-11-15 for all four gates; the fixes
   it produced are R11, R12 and R15 (implemented) and R13, R14 (open).
4. R5 and R6 (placed here on the same reasoning as item 5; the user did not name them).
   Done 2026-11-15 as package A, together with R14, R16 and the code-only half of R2;
   merged PR #184.
5. Longer history, then the R2 tasks that wait on it (selection / evaluation / holdout
   split). User's reasoning: running on a longer window is mostly the same code over more
   days, so audits and fixes come first and the window is extended once the gates are
   trusted. Step 1 still waits on R2.
6. R3, before Step 5 (it changes cost, not what a score means).

**R1 — Monte Carlo is not a Monte Carlo (done: merged as PR #181, deployed 2026-11-15).**
`pipeline/stages/monte_carlo_stage.py:371-392` builds `n_runs` identical
`SimulationRunRequest`s whose only difference is `random_seed = base_seed + i`. The seeded
RNG is consumed only by the fill model's `partial_fill_probability`,
`order_rejection_probability` and `fill_probability_on_touch`
(`research/simulation/services/simulated_execution_service.py:183-237, 304`), and research
runs build the execution service through `build_platform_execution_service()`
(`execution/clients/simulated_broker_client.py:54-59`) with all three left `None`, so the
RNG is never drawn. Every trial is identical, `pass_rate` is exactly 0 or 1, and the
verdict equals "did the full-window simulation clear the same `FilterConfig` thresholds".
Tests pass because they feed hand-built results (Sharpe 2.0, `min_sharpe=-999`) or a numpy
toy that varies with the seed, and `experiments/staged/exp_mc_smoke_test.yaml` sets
thresholds its own comment calls "nearly impossible to fail". Also: a strategy whose trials
all return `None` is kept (`monte_carlo_stage.py:276-278`), and `_safe_*` in
`pipeline/aggregation/monte_carlo_aggregator.py:253-281` coerce a missing metric to 0.0,
which always passes the drawdown test.
- [x] Resample something real: block bootstrap of per-bar returns from the single
      full-window simulation (`n_runs` resamples, block length = one session). Built
      2026-11-14 with the gate form the user chose: `min_pass_rate` is the fraction of
      resampled paths that clear the Sharpe, return and drawdown thresholds, not explicit
      tail fields; P5/P95 of each metric are reported beside it. Stochastic fills
      (`SimulatedFillModelConfig` probabilities) stay a separate, opt-in knob: they
      measure execution noise, not strategy fragility.
- [x] Fail closed: a missing base run, an empty or too-short equity curve and a
      non-finite path metric all count as failures. (`n_runs_completed < n_runs` no longer
      exists: the resamples are computed in-process from one run.)
- [x] Seeds: the base run's seed and the resampling seed come from `derive_seed(...)`
      with window roles `mc_base` and `mc_bootstrap`, so they cannot collide with
      neighbouring experiments' base seeds **[7.10 #6]**. There are no per-trial seeds:
      one generator draws every session index up front.
- Alternatives weighed (**[7.10 #1]**, confirmed from saved Parquet rows): MC-only
  stochastic fills, `shuffle_timestamp`, per-run cost perturbation, block bootstrap.
  Bootstrap first because it leaves the simulator untouched (parity rule below); cost
  perturbation is the natural second axis and reuses the stress stage's
  `cost_multiplier` plumbing.
- [x] Tests with realistic thresholds, asserting `sharpe_dist.std > 0` and that the
      verdict can differ from the single-run filter's
      (`tests/research/pipeline/test_monte_carlo_stage.py`: curves with a chosen
      full-window Sharpe and metrics from the production functions). The real
      `SimulationRunner` on synthetic bars is exercised by
      `tests/research/test_research_stages_smoke.py`, with permissive thresholds only.
      The comment in `experiments/staged/ma_sweep_staged.yaml` is fixed.

**Verify (run 2026-11-14, results under "R1 verification" below):** on the rolling window B holds, run the current
six-stage pipeline (`research_hooks.py`: initial_quality_filter → walk_forward →
monte_carlo → regime → stress → overfitting) before and after; before, every strategy's
`sharpe_dist.std` is 0.0; after, it is not, and at least one strategy that entered Monte
Carlo fails it. (User, 2026-11-14: the six-stage pipeline is the current one;
`ma_sweep_staged.yaml` is the older four-stage layout, and its 2022–2025 window is not
on B, so it is not the verification target.)

**R1 design investigation (2026-11-14, code re-read plus a synthetic probe; nothing built).**
- Raw material exists: `SimulationRunResult.equity_curve` is the live (post-warm-up)
  per-bar curve, and `risk_metrics.py` computes Sharpe and drawdown from bar returns of
  exactly that frame. One simulation per strategy is enough; the stage runs `n_runs` today.
- Stages can see earlier results (`bind_prior_results`, `find_reusable_reference`); regime
  and stress already reuse a matching full-window run. Monte Carlo does not bind them yet.
- Three consumers read `sharpe_dist.coefficient_of_variation`, which is 0 today:
  `validation_orchestrator.py:297` (score `1 - cv`), `overfitting_analysis.py:224`
  (`cv / 2`) and `robustness_score.py:153` (`1 / (1 + cv)`, weight 0.20). So every strategy
  currently gets the maximum Monte Carlo stability score. With a real distribution the CV
  is unusable: it divides by the mean Sharpe and reached 12 in the probe for a strategy
  with mean near zero. These three must change in the same PR (overlaps R5).
- Probe (synthetic 5-minute returns, 15% annual vol, 2,000 session-block resamples):

  | Window | Bootstrap Sharpe std | Example: true Sharpe 2 |
  |---|---|---|
  | 63 sessions | 1.7 to 2.2 | P5 Sharpe −1.55, P(Sharpe > 0) 0.83 |
  | 252 sessions | about 1.0 | P5 Sharpe −0.04, P(Sharpe > 0) 0.95 |
  | 756 sessions | about 0.56 | (true Sharpe 1 draw) P5 1.90, P(Sharpe > 0) 1.00 |

  A "P5 Sharpe ≥ `min_sharpe`" gate is close to unpassable on 63 sessions (needs an
  observed Sharpe of about `min_sharpe` + 3.3). A probability gate is workable there.
- Block length: with AR(1) bar noise (φ = 0.2) the Sharpe std was 1.95 for single bars,
  2.39 for one-hour blocks, 2.72 for one-session blocks, 2.52 for one-week blocks. Single
  bars understate the spread by about 30%; one session is the right default.
- Reordering sessions without replacement cannot move Sharpe (std 0.0000) and only varies
  drawdown, so it is not a substitute.
- Cost: 2,000 resamples of a 63-session curve took 228 ms and 79 MB as one array. Longer
  windows need the resamples computed in chunks (756 sessions would be about 940 MB).
- Tests that encode "N simulations per strategy" and must be rewritten: five in
  `test_monte_carlo_artifact_identity.py`, one each in `test_parallel_monte_carlo_stage.py`
  and `test_monte_carlo_resume.py`. `research_hooks.py:599` builds the stage with
  `n_runs=3 if smoke else 5`, which must become a resample count.
- No storage model references the Monte Carlo distribution: it lives in the in-memory
  `StageDiagnostics` and the validation summary only.
- Proposed design (awaiting the user's go-ahead, nothing built):
  1. Reuse a matching full-window run from earlier stages, or run one simulation.
  2. Bar returns from its equity curve, grouped by session date (sessions have unequal
     bar counts: early closes, missing IEX bars).
  3. Draw `n_runs` paths of whole sessions with replacement from one generator seeded by
     `derive_seed`; draw the session-index matrix up front so chunking cannot change results.
  4. Sharpe, total return and max drawdown per path with the `risk_metrics.py` formulas.
  5. Fail closed: no base run, an empty curve or a missing metric eliminates the strategy.
  The simulator is untouched and `grid` stays the default.
- Open decisions for the user, with the recommendation given on 2026-11-14:
  1. Gate form. Recommended: keep `n_runs`, `min_pass_rate` and `filter_config`, with pass
     rate redefined as the fraction of resampled paths that clear the thresholds (a real
     probability; existing YAML stays valid), and report tail statistics alongside. The
     alternative is the new explicit tail fields in the checkbox above. Catch: old configs
     keep loading but mean something different.
  2. What replaces the CV in the three scorers. Recommended: P(Sharpe > 0), already in
     [0, 1] and stable near a zero mean.
  3. `min_trades`. Recommended: apply to the base run only (a resampled path has no trade
     count).
- Scope if approved: the stage, the aggregator, the stage config validators, the three
  scorers, `research_hooks.py:599`; the seven tests above plus new real-runner tests; the
  two staged YAMLs. Not verified: the probe is synthetic; the real before/after on our bars
  is the Verify step above and runs on B once the code exists.
- Full write-up of the investigation: `Claude outputs/r1-monte-carlo-investigation.md`
  (untracked).

**R1 implementation (2026-11-14, branch `research/r1-monte-carlo-bootstrap`, commit
`4dd0671ae`; merged in PR #181).**
- Decisions (user): (1) reuse `n_runs` / `min_pass_rate` / `filter_config`; (2) the three
  scorers read P(Sharpe > 0), with the Sharpe spread and P(Sharpe ≥ `min_sharpe`) reported
  but not scored; (3) `min_trades` on the base run only.
- Code: `pipeline/aggregation/session_block_bootstrap.py` (new, pure numpy),
  `monte_carlo_aggregator.py` (paths in, verdict out), `monte_carlo_stage.py` (one base
  run, reused via `find_reusable_reference` when an earlier stage recorded one), the three
  scorers, `stage_configs.py` (default `n_runs` 30 → 1000), `research_hooks.py`
  (`n_runs` 3/5 → 200/2000), both staged YAMLs.
- Differs from the investigation notes: `SimulationStage` records no `reference_result`,
  so in the usual order (simulation → walk-forward → Monte Carlo) there is nothing to
  reuse and the stage runs one simulation per survivor, where it ran `n_runs`.
- Behaviour changes to expect:
  - The replay hook's Monte Carlo gate (`min_sharpe` 0.3, `min_pass_rate` 0.6) used to
    repeat the single-run filter. It is now a 60% probability test on a window of at most
    90 days, so fewer candidates will reach regime, stress and the bench.
  - `mc_instability` is `1 − P(Sharpe > 0)`: about 0.5 for a strategy with no edge, where
    the old formula reached 1.0 at a coefficient of variation of 2. Whether to rescale it
    is open, and belongs with R5.
  - A resumed stage whose base run is skipped by a checkpoint now eliminates the strategy
    (it used to keep it). Nothing in production resumes; R3's rehydration fixes it.
  - (Found during verification, 2026-11-14; missing from this list when R1 was committed.)
    The gate applies `min_sharpe`, `min_total_return` and `max_drawdown` to each path and
    `min_trades` to the base run. `min_consistency_score`, `min_profit_factor`,
    `min_win_rate` and `max_daily_turnover` in the stage's `filter_config` are not
    enforced here. Corrected 2026-11-14: this note first said R1 had dropped them. It had
    not. `main`'s aggregator checked Sharpe, total return, drawdown and trade count on
    each run and nothing else (`_evaluate_runs`), so these four were never enforced at
    this stage on any version; the real-bars run on `main` shows it (below). The
    follow-up below adds the enforcement; it is new, not a restoration.
  - (Same.) The reasons on a Monte Carlo `FilterScoreOutput` are the base run's single-run
    filter failures, not the gate's own (`MonteCarloAggregation.failure_reasons`, which is
    only logged). `main` did the same; there the two verdicts could never differ. Fixed by
    the follow-up below.
- Checked: the identity path reproduces `risk_metrics.py` to 1e-9 relative; chunk size
  does not change results; research tests pass on the laptop. The Verify step on real bars
  is recorded under "R1 verification" below.

**R1 follow-up (2026-11-14, same branch, commit `0cf733584`; user: "yes this" to "check those four thresholds
on the real run, the same rule you chose for `min_trades`, and report the gate's own
reasons").**
- This is stricter than `main`, not a return to it: `main` never applied consistency,
  profit factor, win rate or turnover at this stage (see the corrected note above). The
  user approved it when the notes still said R1 had dropped those checks; told
  2026-11-14, reverting is a small change if the old leniency is wanted. Decided
  2026-11-15 with the corrected framing: keep it (user: "lets keep").
- Rule: `min_sharpe`, `min_total_return` and `max_drawdown` are checked on every resampled
  path. Every other threshold in the stage's `filter_config` is checked once, on the base
  run, and any failure eliminates the strategy whatever its pass rate. It is done by
  running the existing single-run filter on the base run with those three thresholds
  switched off (`base_run_filter_config` in `monte_carlo_aggregator.py`), so a threshold
  added to `FilterConfig` later is enforced here without a change to this stage.
- Reasons: a failed strategy's `FilterScoreOutput.filter_result.failures` is now the
  gate's own list. Base-run failures come first, prefixed `base run: `; then, when too
  few paths cleared the bar, a count such as `1199/2000 paths clear the thresholds, need
  60%` (a count because 59.95% prints as 60%); then each per-path threshold with the share
  of paths that missed it. A passed strategy has an empty list and the base run's score; a
  failed one has no score.
- `MonteCarloAggregator.aggregate` takes `base_run_failures` in place of
  `base_trade_count`; the stage is its only caller.
- Real bars (2026-11-14, the 30-strategy run under "R1 verification", working tree
  against `4dd0671ae`): all 30 verdicts and every Monte Carlo number are identical (3
  pass, 27 fail). No passed strategy carries a reason and no failed one lacks one. The
  near miss reads `1196/2000 paths clear the thresholds, need 60%`; the high-turnover
  strategy reads `base run: daily_turnover 13.77x > max_daily_turnover 10.0x` first. No
  verdict changed because every strategy that broke a base-run rule here also missed the
  pass rate. A share above zero that rounds to 0% prints as `<1%` (seen in that run as
  "on 0% of paths", fixed after it).
- Why it matters more after the R2 change below: stage 1 now selects on the first 45
  days, so "stage 1 already applied these on the same window" no longer holds in the hook.
- Tests: `test_monte_carlo_aggregator.py` (base-run failure with a full pass rate, both
  kinds of reason together, the count wording, only three fields differ in
  `base_run_filter_config`) and `test_monte_carlo_stage.py` (turnover, consistency, profit
  factor and win rate each fail a strategy whose paths nearly all pass; a near miss
  carries the count; a base run just under `min_sharpe` gets no base-run reason).

**R1 verification (2026-11-14, on the laptop, real bars).**
- Setup: B's rolling raw-bars version `raw_bars_20261113T230046Z_ce936880` copied to the
  laptop read-only (22 symbols, IEX five-minute bars, 2026-08-03 to 2026-11-13, 70
  sessions, 90,310 rows). This is the rolling version from before the 2026-11-14 repair:
  8/31, 9/30, 10/08 and 10/09 are absent, which is why the curves have 60 sessions and
  not 64. The repaired version is `raw_bars_20261114T041002Z_c2faf2e7` (74 sessions,
  99,118 rows). Both sides of every comparison here used the same data. The hook's own six-stage experiment definition for tick
  2026-11-13 (window 2026-08-15 to 2026-11-13; 60 sessions in the resampled curve).
  `main` at `413d16472` and the branch at `4dd0671ae`, side by side in two git worktrees,
  same harness (a pytest file kept outside the repo).
- What the harness is not: production. SQLite test database with the 22 symbols
  registered as the universe; a shortened experiment id (Windows path limit); no
  corporate-action rows (the data has no bar-to-bar gap over 25%); 30 strategies
  generated where the hook asks for 36 (not explained); run on the laptop, not on B.
- Hook as is. Funnel identical on both: 30 generated, 4 pass stage 1, 2 pass
  walk-forward, 2 of 2 pass Monte Carlo, 2 of 2 pass regime, 0 of 2 pass stress. No
  survivors on either.

  | Monte Carlo stage | `main` | branch |
  |---|---|---|
  | Simulations run | 10 (5 identical per strategy) | 2 |
  | Sharpe spread (std), strategy 1 / 2 | 0.00 / 0.00 | 1.54 / 0.95 |
  | Pass rate, strategy 1 / 2 | 1.00 / 1.00 | 0.81 / 0.67 |
  | P(Sharpe > 0), strategy 1 / 2 | not computed | 0.85 / 0.78 |

  Strategy 1: composite rule, base Sharpe 1.61. Strategy 2: mean reversion, base Sharpe
  0.70. The first half of Verify holds (spread 0 before, not 0 after). The second half
  does not show here: both strategies that reached the gate pass it.
- Upstream gates opened so that all 30 strategies reach Monte Carlo (stage 1 and
  walk-forward thresholds made permissive in the harness; the Monte Carlo thresholds are
  the hook's: `min_sharpe` 0.3, `min_pass_rate` 0.6, 2,000 paths):
  - Branch: 3 pass, 27 fail. Passes: base Sharpe 1.61 (rate 0.81), 0.96 (0.61), 0.70
    (0.67). Sharpe spread: 2.0 to 2.3 for 23 strategies, 1.54 for one, 0.47 to 0.95 for
    four with few trades (155 to 729), 0 for two that never traded. With a spread near 2,
    "60% of paths at or above 0.3" needs a base Sharpe of about 0.85; the 0.70 strategy
    passes because its spread is 0.95.
  - Explained 2026-11-15 (R10): the four low spreads, and the 1.54, come from one-bar
    equity spikes the simulator creates when a held symbol has no bar. The spikes cancel
    inside the session, so they add to bar variance and not to session returns. With the
    marks corrected all five spreads are 1.97 to 2.40. The reasoning as written on
    2026-11-14 follows. Independent session returns give a spread
    of about √(252/60) ≈ 2.05 whatever the trade count, so a spread under 1 means the
    bar returns of those curves are not independent within a session (or something else
    is off). It matters because a narrow spread makes the gate easier to pass at a low
    Sharpe, which is how the 0.70 strategy got through. To look at: those four equity
    curves. If the cause is in how the curve is cut into sessions or resampled, it is a
    defect in R1 and is fixed on this branch before the PR; if the bar returns really are
    dependent within a session, the gate is reading them correctly and the note stays as
    a property of those strategies.
  - After the gate in that run: 2 of the 3 pass regime, 0 of 2 pass stress. No survivors.
  - The two cases behind the follow-up above: base Sharpe 0.76 fails with 1,196 of 2,000
    paths (0.598, shown as 0.60) and its result carried no reason; base Sharpe 0.70
    trading 13.77× equity a day (cap 10×) fails on pass rate 0.58, and would not have
    failed on turnover.
  - `main`, same setup: 5 pass, 25 fail, from 150 simulations (the branch: 30). All 30
    strategies have a Sharpe spread of exactly 0 and a pass rate of exactly 0 or 1. Base
    Sharpes are identical on the two versions, strategy by strategy. After the gate: 3 of
    5 pass regime, 0 of 3 pass stress.
  - The two strategies `main` passes and the branch fails are the two cases above: base
    Sharpe 0.76 (1,196 of 2,000 paths) and base Sharpe 0.70 at 13.77× daily turnover.
    `main` passed the second with `daily_turnover 13.77x > max_daily_turnover 10.0x`
    listed on a result marked passed: its Monte Carlo stage never checked turnover. So
    the second half of Verify holds: strategies that entered Monte Carlo and passed on
    `main` fail on the branch.
  - Wrong prediction, recorded: before this run finished the expectation was 4 passes on
    `main`, on the belief that the old stage enforced turnover. It did not.
- Not verified: anything on B itself; the same comparison on a window longer than 60
  sessions.

**R2 — Walk-forward test folds are not out of sample (partial: the small set merged in
PR #181; package A's code-only boxes done, merged PR #184, deployed 2026-11-16; the rest open).**
- Selection leakage: in `ma_sweep_staged.yaml` the `intermediate` simulation stage ranks
  configs over 2022-01-01..2025-03-31 and `heavy_walk_forward` runs over the identical
  range, so every test fold lies inside the window the survivors were picked on.
- No training happens: `walk_forward_stage.py:423, 490` run `config.model_dump()`
  unchanged on train and test; the train fold is a pass/fail filter. This is rolling
  out-of-sample evaluation of a fixed config (fine), not walk-forward optimisation. The
  `WindowType` enum (ROLLING/EXPANDING/ANCHORED) in `validation/walk_forward_validation.py:25`
  is never used; only rolling exists (`walk_forward_stage.py:365-388`).
- Survivorship in the evidence: `_to_fold_input` (`walk_forward_stage.py:133-154`) drops
  folds that failed the train filter, so `OverfittingStage` and
  `WalkForwardValidationService` compute fold consistency and degradation only on folds
  where the strategy already looked good.
- Smaller: folds are calendar days (trading calendar ignored, boundary day in both train
  and test); `step_days < test_days` and `min_folds_passed > n_folds` are not validated;
  with `resample_to_daily=True`, `warmup_bars = 0` (`simulation_runner.py:292`) so the test
  fold starts cold, and Sharpe is annualised with the 5-minute factor (19,656 bars/yr),
  inflating it ≈ 8.8×; `consistency_score` over 4 sub-windows of a 90-day fold is 5 values.
- What is right: each fold is a fresh simulation with its own dates, and 5-minute runs load
  a proper warm-up from before the fold start.
- [x] Range guard: `StagedPipelineConfig` validation rejects a walk-forward stage whose
      first `test_start` is not after every earlier selection stage's `end_date` (or the
      YAML declares a `holdout_from` date that earlier stages may not cross). Fix
      `ma_sweep_staged.yaml` accordingly.
      Done 2026-11-15 (package A, merged PR #184): `research/pipeline/pipeline_validation.py`, called from
      `StagedPipelineConfig.__post_init__`. `ma_sweep_staged.yaml`'s two selection stages
      now read 2022 only; its thresholds were not re-run on the shorter windows (said in
      the file). The `holdout_from` date is R6's second box (package B).
- [x] Feed all folds into the overfitting evidence (train-failed folds with test metrics
      null and `test_passed=False`), and report `folds_skipped_at_train`.
      Done 2026-11-15 (package A, merged PR #184), built differently from the text above (user's decision 2): the test
      window is simulated for train-failed strategies too, so the fold carries real
      test numbers with `train_passed=False`, `fold_passed=False`. No fold is skipped
      any more, so there is no skipped count; the per-fold log line reports how many
      failed train. Gate decisions are unchanged (a fold counts only if both pass).
      What changes: `fold_consistency` and the train/test degradation now cover every
      fold, so a strategy that failed train on one of two folds reads 0.5, not 1.0.
      Cost: one extra test-window run per train-failed strategy per fold. Tests:
      `TestWalkForwardTrainFailedFolds` in `tests/research/pipeline/test_robustness_stages.py`.
- [x] Found while doing the box above (2026-11-15): a walk-forward stage's
      "entered" count in the funnel is `len(filter_outputs)`, which is one verdict per
      strategy per fold per window (now strategies x folds x 2), not the number of
      strategies that entered. `StageResult.n_entered` and `n_failed` are wrong for
      this stage; `n_passed` is right. Shown in the hook's `stage_funnel`, the CLI and
      the stage metrics. Seen on real bars 2026-11-23 (the admission rehearsal on B):
      "entered 12" for the 3 strategies that entered.
      **Fixed 2026-11-22** (branch `research/r2-code-boxes`, merged as PR #196). "Entered"
      is a fact about what a stage is handed, and the pipeline runner is the one that
      hands it over: `PipelineRunner` now records the count on each stage's result
      (`StageResult.entered`), and `n_entered` reads it. A result built outside a
      pipeline counts the strategies it names (those with a verdict and those that
      survived), never the verdicts. Not taken: counting distinct strategy ids among
      the verdicts alone, which stays wrong for a stage that writes no verdict for an
      entrant (walk-forward has such a path, and it read "entered 0, failed negative").
      Tests, 6 (`tests/research/pipeline/test_stage_entered_count.py`), and the hook's
      real-run smoke test now checks that each stage enters what the one before it
      passed. 6 mutations, all caught. The baseline of 2026-11-23 ran
      the image from before this fix, so its walk-forward "entered" reads wrong (32,
      the stage's simulation count; the true count is 8, stage 1's "passed"); its
      "passed" is right.
- [x] Gate on a pooled or median test Sharpe across folds in addition to per-fold pass
      counts. Rule decided 2026-11-18 (the user): both, 2 of 3 folds and the pooled
      nine-month record (Step 5, "Universe over the long window"). Decided
      2026-11-19 (the user): a train-failed fold's test period is in the pooled
      record. Built 2026-11-20 in the six-stage hook's admission layout (hook
      layout piece 3b, committed `f0b2befda`): 2 of 3 folds in the walk-forward stage,
      and the nine-month record held to the filter as Monte Carlo's base run
      (`base_run_clears_filter`, decided the same day after the paths alone were
      measured passing a record with a -47% drawdown). The walk-forward stage
      has no pooled gate of its own; a YAML pipeline gets the rule by setting
      the same two things.
- [x] Validate `step_days >= test_days` and `min_folds_passed <= n_folds` (split from the
      box above). Done 2026-11-15 (package A, merged PR #184): both in `WalkForwardStageConfig.__post_init__`, so YAML and
      Python-built configs meet them. Overlap needs `allow_overlapping_test_folds: true`,
      which the replay hook sets (user's decision 1) until package B lengthens its window.
- [x] Either implement EXPANDING/ANCHORED windows or delete `WindowType` and fix the docs
      (`docs/backend/research/advanced_validation_framework.md`).
      Done 2026-11-15 (package A, merged PR #184): deleted (nothing used it); the doc says folds are rolling only.
- [x] Daily resample: load daily warm-up bars and pass `bars_per_year=252`.
      **Decided 2026-11-22 (the user): the mode is refused, not repaired.** Both defects
      were confirmed still in the code that day, and nothing uses the mode: no source
      file, experiment YAML, fixture or test sets `resample_to_daily`. Built (branch
      `research/r2-code-boxes`, merged as PR #196): `SimulationRunRequest` refuses the flag
      (every simulation is described by one, so no path runs daily bars), and
      `PipelineRunner.run` refuses a pipeline that asks for it before its first stage
      (`DailyResampleRefusedError`, a `ValueError`; the message gives both reasons). The
      stages doc says how to switch it back on. Not taken: the repair (the runner, the
      window loader and the metrics, for a mode with no user), or leaving the box open.
      Tests, 7 (`tests/research/simulation/test_daily_resample_refused.py`); 6
      mutations, all caught. The repair is in section 4, for when a daily-bar run is
      wanted.
- [x] Fold geometry (added 2026-11-14, user's question: "more folds, maybe longer?"; all four boxes closed 2026-11-22). The
      items above make folds honest; none sets how many there are or how long they run.
  - [x] Folds in sessions from the trading calendar, not calendar days (also removes the
        shared boundary day).
        2026-11-20: the admission layout counts its folds in sessions (hook
        layout piece 1), the walk-forward stage takes folds by date and refuses a
        shared boundary day (piece 2), and the hook hands the stage those folds
        (piece 3b, committed `f0b2befda`). The sessions are the NYSE calendar's
        less the ones the dataset left out by name. Rolling folds, in the 90-day
        layout and the YAML pipelines, are still calendar days.
  - [x] A minimum test span per fold, validated in the config. (2026-11-20: the
        admission layout refuses a test fold under 60 sessions, hook layout piece
        1; the walk-forward config itself holds no minimum, so a rolling layout or
        hand-written folds can still be short.) A Sharpe estimate's
        precision depends on the calendar span, not the bar count: a 10-session fold of
        5-minute bars has 780 observations and an annualised-Sharpe standard error of
        roughly 5 (√(252/10)), so short folds are near coin flips and the pooled gate
        above is the one that carries weight.
        **Decided 2026-11-22 (the user): refuse, with a named exception.** Built (branch
        `research/r2-code-boxes`, merged as PR #196): `WalkForwardStageConfig` refuses a
        test fold under twelve weeks unless the config sets `allow_short_test_folds`,
        the same shape as the overlap exception. Twelve weeks is `test_days >= 84` for
        rolling folds and 82 days from first day to last for a fold given by date: sixty
        sessions from a Monday end on a Friday, so a flat 84 would have refused a fold
        the admission layout accepts (found while writing it; a test now checks every
        60-session stretch of the NYSE calendar from 2024 to 2026 clears 82). The hook's
        90-day rolling layout sets the exception for its 30-day folds; the admission
        layout does not, and `ma_sweep_staged.yaml` (90-day folds) needs none. Not
        taken: an optional setting that is off unless asked for, or closing the box by
        note. Tests, 12 (`tests/research/pipeline/test_walk_forward_min_test_span.py`);
        12 mutations, all caught; nine older tests that build short folds on purpose
        now say so.
  - [x] Fold count and length derived from the history available, with EXPANDING as the
        way to get more test folds from a short history (ties to the `WindowType` item).
        On the 74-session rolling window with 15 held out, 20 train / 10 test / 10 step
        gives 3 folds; more folds and longer folds compete for the same sessions.
        **Closed as answered, 2026-11-22 (the user).** The admission layout lays its
        folds out by rule: the nine-month evaluation piece cut into three equal folds in
        sessions, refused under 60 sessions a fold. Three folds on 9 / 9 / 6 is the
        user's decision of 2026-11-16 and 2026-11-18, fixed in advance so the window is
        not chosen after seeing results. EXPANDING windows were deleted in package A and
        are not wanted. No code. Not taken: folds that adapt to the history available
        (the count would change from month to month, and months would compare less
        well). If the window is lengthened, the fold count is decided again then.
  - [x] Longer folds are blocked on more history: schedule with the SIP historical-bars
        check in the data section below.
        **Closed as delivered, 2026-11-22 (the user).** The history came from package
        B's 24-month IEX dataset: test folds are 62 to 63 sessions, where they were 10
        calendar days. The SIP historical-bars check is not part of this box any more;
        it stays under D1, deferred. Not taken: keeping the box open until the probe.
- R2 in the six-stage replay hook (2026-11-14, read-only investigation; the findings above
  were written against the four-stage YAML):
  - Selection leakage applies, and more broadly: `initial_quality_filter` and
    `walk_forward_robustness` both run `start_date → tick_date`
    (`research_hooks.py:553-554, 581-582`), and so do Monte Carlo, regime and stress. No
    stage sees a date the others did not; there is no holdout.
  - Geometry on a 90-day window: 45 train / 30 test / 15 step gives two folds whose test
    windows overlap by half, and `min_folds_passed=1` passes on either.
  - Does not apply: the daily-resample items (the hook never sets `resample_to_daily`).
  - New: with one completed fold, `fold_sharpe_cv` is 0
    (`walk_forward_validation.py:117-123`), so `fold_instability` is 0.0 and counts as a
    present indicator at weight 0.20 (`overfitting_analysis.py:84, 213-214`), lowering the
    overfitting probability. Train-failed folds are dropped, so one-fold evidence is common.
  - New: under 75 days of data the hook builds stage 1 only (`research_hooks.py:576`); the
    other five stages are absent, with no warning.
  - Size of the leak, random daily returns of known true Sharpe in the hook's fold layout,
    Sharpe thresholds only (an illustration, not a pipeline measurement): after stage 1,
    walk-forward passes 68% of no-edge strategies and 80% of true-Sharpe-2 ones. With
    stage 1 restricted to the first 45 days: 55% and 78%.
  - Direction (user, 2026-11-14): the target is a selection / test split plus a final
    holdout over a longer history ("combining A and C and maybe just an overall longer
    timespan"); for now "no other changes to the walk forward aside from anything else you
    recommend ... without a big update". Fold lengths, overlap, the pass rule and the
    holdout wait for more history.
  - Small set (user, 2026-11-14: "the 3 small changes"), implemented the same day:
    1. Stage 1 selects on the first 45 days when walk-forward follows
       (`selection_end` in `_build_replay_experiment_definition`), so the first
       walk-forward test fold starts after the selection window. The second test fold
       still overlaps the first, and Monte Carlo, regime and stress still run the whole
       window, selection days included. Under 75 days stage 1 keeps the whole window, as
       before.
    2. A single completed fold yields no `fold_instability` (`overfitting_analysis.py`).
       Not changed: `research_feature_vector_builder.py:325` and
       `validation_artifact_repository.py:149-150` still read a one-fold CV of 0 as stable.
    3. Docstrings in `walk_forward_stage.py` say what the stage is (a fixed config
       evaluated on rolling sub-periods; no fitting) and where it sits.
    Consequence handled with item 1: stage 1's run now covers 45 days, so the governance
    `source_run_id` is taken from the strategy's full-window run (the reference run of
    the later stages) and falls back to stage 1's run only when no later stage recorded
    one.
    Tests: `test_research_stages_smoke.py` (selection window, the stage-1-only case, the
    source run) and `test_overfitting_analysis.py` (one fold against two).
  - Real-bars check of the small set (2026-11-14; data, harness and caveats as under "R1
    verification"; hook as is, working tree against `4dd0671ae`):

    | Passed | Stage 1 on 90 days (`4dd0671ae`) | Stage 1 on the first 45 days |
    |---|---|---|
    | Stage 1, of 30 | 4 | 2 |
    | Walk-forward | 2 | 1 |
    | Monte Carlo | 2 of 2 | 1 of 1 |
    | Regime | 2 of 2 | 1 of 1 |
    | Stress | 0 of 2 | 0 of 1 |

    The strategy that still reaches Monte Carlo is the composite rule with base Sharpe
    1.61, with the same Monte Carlo numbers as before (its base run is the full window in
    both). The one that no longer does is the mean-reversion strategy with base Sharpe
    0.70; the harness records counts per stage only, so whether it dropped at stage 1 or
    at walk-forward is not known. One window and 30 strategies: this shows the change
    takes effect on real bars, not how much selection leakage it removes.
  - More history, what it takes (not started): the rolling version's length is the
    operator setting `bench_resim_window_days` (default 63,
    `paper_trading_golden_path_orchestrator.py:778`) and is shared with the bench re-sims,
    so research history wants its own dataset; `atp ingestion run-backfill` takes 31 days
    per run by default (`--max-days`) and follows `ALPACA_DATA_FEED`. (All three open points
    in the next sentences were investigated 2026-11-16: see "Package B investigation"
    under Step 5.) Unchecked: how far
    back Alpaca serves IEX five-minute bars, and whether a year fits in B's 3 GB (a
    70-session run used about 1 GB on the laptop). Undecided: which universe applies to
    old dates. The hook resolves the universe active at the window's start and the
    survivorship guard rejects symbols outside it, so a year-old window needs either
    universe versions that reach back that far or a fixed symbol list declared in the
    experiment (the CUSTOM mode), which reintroduces survivorship if it is today's list.
  - Tasks for the six-stage hook (added 2026-11-14; the checkboxes above were written
    against the four-stage YAML and none of them changes the hook. User: "this seems all
    super doable everything in the sprint"). The code is small; what is short is the
    history loaded today (70 sessions on B), not the history that exists (user,
    2026-11-14: backfill can fetch many years, in any span or market condition). On 60
    sessions a three-way split leaves a 15-session holdout whose Sharpe has a standard
    error near 4 (√(252/15)), so these follow the longer-history item except where noted.
    With years loaded the holdout can be a separate period, not the last 15 sessions.
    - [x] The hook's lookback is a hard-coded 90 days (`research_hooks.py:486`). Loading
          more history changes nothing for the hook until this is a setting, or until
          long-window research runs from an experiment file.
          Done 2026-11-15 (package A, merged PR #184): `research.options.lookback_days`, default 90
          (`DEFAULT_RESEARCH_LOOKBACK_DAYS`). The fold lengths (45 / 30 / 15) are still
          fixed numbers, so a longer lookback alone adds folds but not longer ones; that
          is package B's fold-geometry box.
    - [x] Stage 1 selects on days walk-forward does not test (small set, above).
    - Hook layout, investigated 2026-11-20 (read-only; two reading passes, the
      points below then read in the code by hand). Branch `research/r2-hook-layout`,
      off `main` at `495434d6b`. Own PR, five pieces, one commit each.
      **Merged as PR #194 (`9cf5582d6`, 12 commits), 2026-11-23.** Deploy checked
      the same day, 02:46 UTC: A's and B's checkouts on `9cf5582d6`, A's app and
      scheduler restarted and healthy, B's worker image built from that commit
      (`GIT_SHA` inside the image) and holding the rehearsal fixture.
      - [x] Piece 1, the layout in one place (built 2026-11-20, `3deb8f1ce`; full
            unit suite 5,863 passed, 5 skipped, 0 failed). Two new modules that
            nothing calls yet, so
            no run changes until piece 2 wires them into the hook (the option
            that switches the layout on moved to piece 2 for that reason).
            - `research/pipeline/holdout.py`: `HOLDOUT_START = 2026-05-18`, the
              one place the date is written, with the move schedule beside it.
            - `research/pipeline/admission_window.py`,
              `admission_window_layout(...)`: from the holdout date, the day the
              research runs, the days the bars cover and a calendar, it gives
              selection, evaluation, the test folds and the holdout so far, each
              as first session, last session and a count. Pieces are bounded in
              calendar months (9 / 9 before the date), folds are the evaluation
              piece's sessions cut in three, lengths differing by one at most.
            - The calendar is handed in (a function listing the trading days
              between two dates), so the research package does not import the
              runtime clock; the hook will pass `RealMarketCalendar`.
            - Refused with the reason, never shortened to fit: research run
              before the holdout date; bars that start after the selection
              piece's first day or end before the evaluation piece's last
              session; a test fold under 60 sessions; a piece with no session.
            - On the real calendar (pinned in a test): selection 2024-11-18 to
              2025-08-15, 185 sessions; evaluation 2025-08-18 to 2026-05-15, 188;
              test folds 2025-08-18 to 2025-11-13 (63), 2025-11-14 to 2026-02-17
              (63), 2026-02-18 to 2026-05-15 (62); holdout 2026-05-18 to
              2026-11-16, 127 so far.
            - The layout counts the calendar's sessions, not the dataset's: the
              two IEX holes left out of the bars (2024-12-23, 2025-03-10) are
              both in the selection piece, so it holds 183 sessions of bars; no
              fold is touched.
            - Tests: `tests/research/pipeline/test_admission_window.py`, 33.
              Checked that they can fail, with three bugs put in in memory: the
              evaluation piece reading the holdout date (5 fail), two folds
              sharing a session (4), a short fold built instead of refused (2).
      - Suite totals corrected 2026-11-20. The six totals of this stretch (engine
        pieces 1, 2a, 2b and 3, hook layout pieces 1 and 2) were each written 71
        too low: the count read the progress dots and skipped the one line that
        holds an `X`, 71 dots with it. Recounted from the six saved outputs, every
        line: 5,754, 5,788, 5,812, 5,830, 5,863, 5,890. The steps between runs
        were right as written. Totals in this plan from before 2026-11-19 were
        counted the same way and have not been recounted (their outputs are not
        kept). The `X` is one test marked expected-to-fail that passes
        (`test_corporate_action_adjustment_service.py`, a placeholder for
        coverage not written, marked 2026-03-25); pytest's exit is 0 with it.
      - Pieces 2 and 3 cut again 2026-11-20 (first written as "each stage reads its
        piece", then "folds and the pass rule"): the walk-forward stage could only
        lay out rolling folds from three day counts, so the hook could not be
        given the new layout before the stage could take folds by date. Capability
        first, then the hook in one step, so no half-built layout exists between
        two commits.
      - [x] Piece 2, the walk-forward stage takes folds given by date (built
            2026-11-20, `5fd974c98`; full unit suite 5,890 passed, 5 skipped, 0 failed).
            `WalkForwardStageConfig.folds`, a list of `FoldWindow` (train first and
            last day, test first and last day, all four read). With it the stage
            uses those folds as given; without it rolling folds are laid out as
            before, from `train_days`, `test_days` and `step_days` (now given
            only for rolling folds; the config takes its fields by name).
            - Refused for folds by date, each with its reason: a train window
              that ends on or after its test window's first day (no shared day);
              test windows out of order or sharing a day; **a train window
              covering a day of any fold's test window** (the 2026-11-20
              decision, held by the config, with the message "one test period
              would decide two folds"); a fold outside the stage's window; day
              counts or the overlap exception given together with folds; an
              empty list. There is no exception to these.
            - A train window is simulated once. Folds that share one share its
              runs (made under the first such fold's name and seed), and the
              stage's results hold that run and its verdict once.
            - The pipeline's rule that selection ends before the first test fold
              reads the first fold given.
            - Tests: `tests/research/pipeline/test_walk_forward_folds_by_date.py`,
              27, among them: with one train window for all folds, losing any
              one test period still passes 2 of 3 and losing two fails. The 261
              existing pipeline and hook tests pass unchanged. Checked that the
              new ones can fail, with four bugs put in in memory (a train window
              allowed on test days, 2 fail; the train window simulated per
              fold, 3; a shared boundary day allowed, 1; overlapping test
              windows allowed, 2).
            - Left as it is, on purpose: a stage read from a YAML file cannot be
              given folds by date (the hook builds its configs in code).
            - [x] Later saving, not built: the train run on the selection piece
                  repeats what stage 1 simulated for the same strategy and days
                  (about nine minutes of a full run at the laptop's measured 68
                  seconds per nine-month simulation and 8 survivors). Reusing
                  stage 1's run needs stage 1 to keep it where the reuse lookup
                  reads. Measured on B in the baseline of 2026-11-23: 635 seconds
                  for the 8 train runs, 10% of the job.
                  **Built 2026-11-24**, merged as PR #201 (`38a9b2c63`), on A and
                  B the same day. Stage 1 keeps each run as the strategy's reference run
                  over its window; walk-forward looks for an earlier run of the
                  strategy over a train window's very days, on the same universe,
                  takes it, and judges it with its own train filter. In the hook's
                  admission pipeline no train run is simulated any more. A run
                  over other days, other names or another timeline is not taken.
                  That the two are the same run was the open question (they are
                  asked for by different stages with different seeds): shown on
                  the real engine, where every number of every fold is equal
                  whether the train run is taken or simulated
                  (`tests/research/test_train_run_taken_on_real_runs.py`).
                  Checked that the tests can fail: seven bugs put in one at a
                  time, six caught; the seventh (taken runs listed ahead of
                  simulated ones) changes nothing a stage's result shows, since
                  the runs are looked up by strategy from there on.
                  One thing changed besides: Monte Carlo already took an earlier
                  reference run over its own days, so it now takes stage 1's when
                  stage 1 read the same days. No real layout has that (stage 1 ends
                  before the days the gates read); a smoke pipeline has, and its
                  Monte Carlo simulates nothing of its own. The 635 seconds are the
                  baseline's; the saving itself is to be read off the next run on B.
                  Two more places read a stage's reference run, found on re-reading
                  the change. The gate report: stage 1's entry for a strategy now
                  has a `reference_run` block (the selection run's days, Sharpe,
                  return, drawdown and trade count), which it did not have. The
                  final gate: it takes the latest reference run among the stages
                  before it, which stays Monte Carlo's wherever there is a Monte
                  Carlo stage, so nothing changes in the hook's pipelines; a
                  pipeline with the final gate and no Monte Carlo or regime stage
                  would now be judged on stage 1's run where it had none before.
                  No pipeline in the code or the fixtures is built that way
                  (checked 2026-11-24).
      - Found 2026-11-20 while reading for piece 3, and missed when the pieces
        were first cut (the open box under Step 5, "Hook: take the dataset
        version explicitly", already said it): the six-stage pipeline has one
        caller, the platform backtest's monthly research step
        (`platform_backtest_service.py`), and it is always handed that backtest's
        own cumulative dataset, which holds the days the backtest has replayed.
        The 24-month dataset built on B cannot reach the pipeline. The layout
        needs bars from 2024-11-18 and a run date on or after the holdout date,
        so it cannot run at all until a research job can name its dataset. A
        built window dataset's row holds what the hook needs: its names
        (`source_manifest.symbols`), first and last day, and the sessions left
        out (`metadata_json.excluded_sessions`). Piece 3 is cut in two for it.
      - [x] Piece 3a, a research job names its dataset (built 2026-11-20, not
            committed; full unit suite 5,926 passed, 5 skipped, 0 failed): research option
            `dataset_version`, the id of a dataset made by `atp datasets
            build-window`. With it the hook reads that dataset in place of the
            backtest's own. Without the option nothing changes. Works with the
            90-day layout too (which gives the same-bars "before" for the
            layout's measurement). The unused `_sim_workers` is deleted.
            - What a named dataset is, read from its registration and not from
              the bar files: `load_research_window_dataset`
              (`application/services/research_window_dataset_loader.py`) gives a
              `ResearchWindowDataset` (first and last day with bars, names held,
              sessions left out by name). Refused: an id that is not
              registered; raw bars that are not a research window (a replay's
              cumulative dataset, a backfill); one not validated; one
              registered without its days or its names.
            - The window on a named dataset. It ends on the tick's date or the
              dataset's last day, whichever is earlier, and is `lookback_days`
              long counted back from that end. The replay's own dataset is still
              clamped to (a replay starts with little history); a named one is
              not: a window that would start before its first day, a research
              date before its first day, or a window under 15 days is a failed
              research step (`research_window: ...`), where the same shortfall
              on the replay's dataset is a shorter window or a skipped step.
            - Names. "Which names have bars" is asked of the dataset read, no
              longer of who called: the named dataset's names, else what the
              replay ingested. A fixed list is cut to them; a timeline naming
              one the dataset does not hold is refused, as before.
            - A research step's summary now says which dataset it read and the
              window's first and last day (`dataset_version`, `window_start`,
              `window_end`), for every run, named dataset or not.
            - Tests: `tests/application/services/test_research_window_dataset_loader.py`
              (20) and 16 added to `tests/research/test_research_hooks_smoke.py`,
              run through the real hook and engine on bars written for the
              test; the proof that the named dataset is the one read is a
              replay dataset with no bars at all. Checked that they can fail,
              five bugs put in in memory (the replay's dataset read anyway, 1
              fails; a short window not refused, 1; names taken from the
              replay, 3; the window ending on the tick, 2; any raw bars
              accepted, 3).
            - Not used yet: the sessions left out by name. Piece 3b takes them
              out of the calendar the layout counts its sessions on.
            - Not done here: the bench review that follows research in the same
              backtest still reads the backtest's own dataset. What a
              long-window candidate is handed on to is the hand-off's question
              (section on the monthly worker job), looked at with the
              rehearsal.
      - [x] Piece 3b, the hook (built 2026-11-20, committed `f0b2befda`; full unit suite
            5,964 passed, 5 skipped, 0 failed, which is piece 3a's 5,926 and
            the 38 new tests): research option
            `window_layout: admission` switches the layout on. Without it the
            hook lays its window out as before (the existing hook tests pass
            unedited). With it stage 1 reads the selection piece, walk-forward
            gets the layout's three test folds with the selection piece as
            every fold's train window and 2 of 3 to pass, and Monte Carlo,
            regime and stress read the evaluation piece. No overlap exception in
            this layout. The experiment runs from the selection piece's first
            day to the last day a gate may read.
            - How it is built. Which days each stage reads is decided first and
              held in one small record (`_ResearchWindow` in `research_hooks.py`:
              experiment days, where stage 1 stops, where the gates start, the
              fold arguments, whether the gate run answers for the filter); the
              six stages are then built from it and do not know which layout
              they are in. Two ways fill the record: `_lookback_research_window`
              (the 90-day code, moved, not changed) and
              `_admission_research_window`. The layout is laid on the dataset
              before anything else is built (`_lay_out_admission_window`).
            - Sessions are the NYSE calendar's (`RealMarketCalendar`) less the
              sessions the named dataset left out. On the real dataset's two
              left-out days the pieces are the ones written under piece 1, with
              183 sessions in the selection piece (pinned in a test that fails
              when the holdout date moves, until the new dates are written
              here).
            - Options. An unknown `window_layout` is an error, never the 90-day
              layout. The layout without `universe_timeline`, without
              `dataset_version`, or with `lookback_days` (even 90) is an error
              naming the option. These raise out of the hook, as a bad
              `lookback_days` already does.
            - A failed step, not a skipped one, with the reason
              (`research_window: the admission layout cannot be laid on dataset
              ...`): the research date before the holdout date, bars that start
              after the selection piece does, bars that end before the
              evaluation piece does. Nothing is built or simulated. A timeline
              that begins after the selection piece is refused by the
              survivorship check, as in the 90-day layout.
            - Regime labels: one rule for both layouts, the list in force on the
              first day the regime stage reads. That is the window's first day
              in the 90-day layout and the evaluation piece's first day here.
            - **The pooled half of the pass rule was not there, and is now.**
              The plan said Monte Carlo already held its base run to the same
              filter, "to be shown by a test". The test showed otherwise:
              Monte Carlo checks the base run's Sharpe, total return and
              drawdown only on its resampled paths, and a record with a -47%
              drawdown passed with every path clearing. Decided 2026-11-20 (the
              user): the record is checked too. Built as
              `MonteCarloStageConfig.base_run_clears_filter`, set by the hook
              for this layout. Measurement and decision are under Step 5,
              "Universe over the long window".
            - The train check is a formality in this layout, as accepted on
              2026-11-20: stage 1's filter is at least as strict as the fold
              train filter on every threshold (held by a test on the hook's
              filters), and both read the selection piece.
            - A research step's summary says which layout it ran
              (`window_layout`, empty without the option) and, in the admission
              layout, each piece's first and last session and count
              (`admission_window`), the holdout so far included. The holdout is
              listed, not read.
            - Tests, 38 new. `tests/research/test_research_hooks_smoke.py`, 24
              added: one research tick through the real hook and engine on bars
              written for the test, about 21 months of them, every date worked
              out from the holdout date (each stage's days, no holdout day
              given to a stage or read by a simulation, the label list, the
              summary, left-out sessions, the three failed steps, the four
              option errors, the 90-day layout without the option).
              `tests/research/test_research_hooks_admission_pass_rule.py`, 10:
              the pass rule on the stages the hook builds, simulations
              scripted, five candidates, one per case (three folds and the
              record; two folds and the record; two folds and a record with a
              -47% drawdown whose paths all clear; two folds and a losing
              record; one fold). `tests/research/pipeline/test_monte_carlo_stage.py`,
              4 added: the switch off (pins that the base run's drawdown is
              judged by the paths alone) and on.
            - Checked that they can fail: 16 bugs put into the source one at a
              time (file rewritten, the three test files run, file restored
              and compared byte for byte), all 16 caught. Tests failing, by
              name: stage 1 reading the whole window, 19; the gates reading
              from the window's first day, 4; left-out sessions counted, 2;
              one fold of three enough, 5; the nine-month run not held to the
              filter, 4; an unknown layout falling back to 90 days, 1; no
              timeline required, 1; the dataset requirement not checked with
              the options, 1; `lookback_days` accepted, 1; regime labels from
              the window's first day, 1; a layout that does not fit skipped,
              not failed, 1; the gates reading a month of holdout, 5; a fold
              training up to the day before its test, 17; the layout laid as
              of the dataset's last day, 2; the layout not told where the bars
              start, 1; Monte Carlo ignoring the switch, 5.
            - Not done here: the holdout check and score (piece 4); a run on
              real bars (piece 5, the rehearsal on B); `base_run_clears_filter`
              as a YAML key; the walk-forward stage's train run repeating stage
              1's (the "later saving" box above).
      - [x] Piece 4, holdout (built 2026-11-20, committed `c612d0a9d`): a check that no
            gate reads the holdout date or later; the holdout scored once for the
            final survivors, report only.
            - The check. Each stage that runs a simulation tells the validator
              the last day it reads (`StageWindowFacts.last_day_read`: stage 1
              its end date, walk-forward its last test day, Monte Carlo, regime
              and stress their end date; the overfitting stage runs none). Given
              a holdout date, `StagedPipelineConfig` refuses a pipeline in which
              any of them reads that day or a later one, naming each stage and
              its last day. Rule 3 in `pipeline_validation.py`.
            - Who is given the date. The hook in the admission layout (the
              layout's own `holdout_start`). Both loaders of an experiment file
              (`atp research` and the scheduler cycle), always, with
              `holdout.py`'s date: it is not a YAML key, so a file cannot name
              its own. Both files in the repo end before it (2025-03-31 and
              2024-06-30). Not given it: the hook's 90-day layout, which reads
              up to the research date and sets no holdout aside. `smoke: true`
              waives this rule with the other two.
            - The report. `research/pipeline/holdout_report.py`, called by the
              hook after the survivors are chosen and seeded to governance. It
              is not a stage: a stage's output is the next stage's survivor
              list, and code outside that chain cannot remove anyone. Each final
              survivor is run once from the holdout date to the research date
              (or the dataset's last day if earlier), on the timeline's lists
              for those days, with the pipeline's own settings. Reported per
              survivor: Sharpe, total return, drawdown, trade count; a number
              that is not finite is reported as none.
            - Where the numbers go: the research step's summary
              (`holdout_report`: the holdout's first and last session and
              count, how many were scored, one entry per survivor, and the
              reason when nobody was scored), which the backtest keeps in the
              job's result file, and the log. Not the database (decided
              2026-11-20, Step 5): the runs are made with the new
              `SimulationRunRequest.record_run=False`, which writes no
              `simulation_runs`, `metrics_summary` or run-manifest row. The
              run's Parquet artifacts are written as usual, under
              `stage_name=holdout_report`, `window_role=holdout`.
            - It cannot fail the step or change its outcome. Not scored, with
              the reason in the report: no holdout session in the dataset yet;
              no strategy passed every stage; the timeline has no list in force
              during the holdout; the timeline names a symbol the dataset does
              not hold (the universe is not cut down, as for the stages);
              anything else that raises. One survivor's run failing is that
              survivor's `error`, and the others are still run.
            - Tests, 30 new; full unit suite 5,994 passed, 5 skipped, 0 failed
              (piece 3b's 5,964 and the 30). `test_pipeline_validation.py`, 9:
              the rule on stages built from dicts, and both file loaders on
              the repo's experiment file, on a copy that reads the holdout
              date and on that copy marked smoke. `test_holdout_report.py`
              (new), 9: the report on scripted runs.
              `test_research_hooks_admission_pass_rule.py`, 9: each of the
              hook's six stages answers to the rule for its own last day, and
              the hook's report function on scripted runs (every case that is
              not scored). `test_research_hooks_smoke.py`, 3: the hook hands
              the validator the date, the summary carries the report, and one
              holdout run through the real runner, engine and bars leaves the
              three tables as they were, where the same request recorded adds
              its rows.
            - Checked that they can fail: 24 bugs put into the source one at a
              time, 23 caught at first. Not caught: the runner writing the
              metrics row whatever the request says. It changed nothing,
              because that row is only written when the run's own row is
              found, and the start of the run (still guarded) had not written
              one. It matters when a row with the same id is already there: a
              run's id follows from its inputs, so the same run recorded
              earlier is found. A test for that case was added (recorded, then
              repeated unrecorded: nothing more is written) and the bug is now
              caught, a second metrics row. 24 of 24.
            - Found by a test: a timeline with no list in force during the
              holdout handed the runs an empty list of names. Now not scored,
              with the reason.
            - Not done here: a run on real bars (piece 5); the holdout as a
              pass / fail (section 4, to reassess); a table for the scores (to
              build if that review needs one; until then the review reads
              result files); "scored once" across months (each monthly run
              after the holdout date scores the survivors again on a holdout
              one month longer, which is R2's open "Repeated attempts" box).
      - [x] Piece 5, rehearsal on B with memory recorded (run 2026-11-23): a job that names the
            layout and the exported timeline (first written as "the timeline
            option switched on for this layout"; since the 2026-11-20 decision
            the layout cannot run without one, so there is no separate switch).
            - Prepared 2026-11-22: the fixture
              `fixtures/platform/replays/medium/research_admission_rehearsal.yaml`.
              Research runs only inside a platform backtest, monthly, and a
              monthly job fires on a replay's first tick, so the replay is three
              days (2026-11-16 to 2026-11-18) and research runs once, dated
              2026-11-16. The research options name the layout, the 24-month
              dataset and the exported timeline. Profile smoke (10 draws; 9 candidates ran, see below):
              the cheapest run that goes through every stage. The other jobs are
              those of `short/smoke_minimal.yaml` (one symbol; ingestion,
              features, trading cycle), a job set already run on B.
            - Why that date. It is the dataset's last day, so the holdout report
              covers all the holdout there is (2026-05-18 to 2026-11-16).
            - Checked on B, read only, 2026-11-22: both datasets are registered
              and validated under the ids the fixture names
              (`raw_bars_20261118T234501Z_043e50ad`, 2024-10-01 to 2026-11-16,
              the two sessions left out; `universe_timeline_20261119T220329Z_54a0ff84`).
              The timeline's registered end, 2026-10-30, is its last rotation:
              the last list has no end and is in force through the dataset's
              last day (`universe_timeline_export_service.py`, `period_at`). B is
              on `495434d6b`, 2.9 GB available, 4 GB swap unused.
            - Read from the code for this: every backtest retires the active
              universe version and runs the universe screener at start-up,
              whatever jobs the fixture switches off. On B that costs nothing: a
              worker reset already empties the universe tables and keeps the two
              built datasets. On a timeline the engine sizes positions from the
              list in force on each bar, so the replay's own one-symbol list does
              not reach the research simulations.
            - Tests, 3 (`tests/research/test_research_admission_rehearsal_fixture.py`):
              the fixture loads; its research options are all ones the hook
              reads and accepts (the hook ignores a key it does not know, so a
              misspelt `window_layout` would run the 90-day layout and report
              success); research fires on a trading day on or after the holdout
              date. Five ways of breaking the fixture, each caught.
            - The run: through `worker_job.sh worker run`, the path a scheduled
              job will take (pull, reset, backtest, upload), with the job
              container's memory sampled every 5 seconds.
            - **Ran on B 2026-11-23, 02:51:02 to 03:23:51 UTC: exit 0**, on the
              user's go-ahead, image `9cf5582d6`, memory ceiling 3,055 MB. 1,969
              seconds (32 min 49 s), 3 ticks of 3 ok, no error line, bundle and
              summary uploaded. Files in `~/rehearsals/admission_20261123T025102Z/`
              on B (`job.out`, `mem.log`, `before.txt`, `after.txt`, `exit_code`,
              and `research_summary.json`, the first tick's research block cut
              from the bundle). What follows is read from that summary, B's
              database and `mem.log`.
            - The windows are the planned ones. `window_layout: admission`, the
              dataset and timeline named. Selection 2024-11-18 to 2025-08-15, 183
              sessions; evaluation 2025-08-18 to 2026-05-15, 188; test folds
              2025-08-18 to 2025-11-13 (63), 2025-11-14 to 2026-02-17 (63),
              2026-02-18 to 2026-05-15 (62); holdout 2026-05-18 to 2026-11-16, 127.
            - Funnel: stage 1, 9 entered, 3 passed; walk-forward 3 passed (its
              "entered" reads 12, the wrong count already found 2026-11-15, see
              that box); Monte Carlo 3 of 3; regime 3 of 3; stress 3 of 3;
              overfitting gate 3 of 3. Three seeded. A smoke run of nine random
              candidates: nothing about the strategies or the stages' strictness
              is to be read from it.
            - Nine candidates, not the ten written above. Smoke draws 2 per
              family; the rows hold one distinct `moving_average_crossover` id and
              two for each other family. Read from the rows; the cause is not
              traced (the same parameters drawn twice is the likely one).
            - Rows: 27 `simulation_runs`, 27 `metrics_summary`, equal to the
              summary's `total_runs`. Selection 12 (9 stage 1, 3 walk-forward
              train runs), 3 on each fold, 6 on the nine-month evaluation piece
              (3 Monte Carlo records, 3 stress runs at 2x costs; regime adds
              none). **Latest `end_date` 2026-05-15; rows ending on or after
              2026-05-18: 0.** The three holdout runs left no row. Both built
              datasets are still registered after the job's reset.
            - Holdout report, 3 scored, report only (2026-05-18 to 2026-11-16):

              | Survivor | Sharpe | Total return | Max drawdown | Trades |
              |---|---|---|---|---|
              | `momentum__ab294a9f…` | -1.77 | -5.9% | -6.6% | 23,343 |
              | `moving_average_crossover__bf6d39da…` | -0.01 | -0.08% | -2.9% | 879 |
              | `composite_rule__ce0af946…` | -1.60 | -9.0% | -10.9% | 17,677 |

              All three that passed every stage lost on the holdout, and stages
              3 to 6 removed nobody. Three smoke candidates are not evidence
              either way; it is the comparison to look at first on Step 1's
              baseline. Two of the three trade about 140 to 180 times a session.
            - Memory: **peak 1,850 MiB at 03:17:40, 61% of the container's
              3,055 MiB**; swap 35 MB at most. Stage 1 (nine nine-month
              simulations): highs 1,460 to 1,735 MiB, lows rising from about
              1,260 to about 1,470, then about 1,160 once the stage ended, so the
              kept results of nine simulations held about 200 MiB (about 25 MiB
              each, rough: 5-second samples). Three-month fold runs: about 1,200.
              Nine-month evaluation and holdout runs: 1,640 to 1,850.
            - Estimate for the full profile, **not measured**: if stage 1 grows
              by the same 25 MiB a candidate, 36 candidates end near 2,450 to
              2,600 MiB, 80 to 85% of the ceiling. It fits on that estimate with
              little room. The first full run is sampled the same way before any
              is trusted.
            - Time: 30 simulations (27 recorded, 3 holdout) in about 32 minutes,
              64 seconds each on average, the nine-month ones 75 to 90. A
              36-candidate stage 1 is about 45 to 55 minutes at that pace
              (estimate).
            - Warnings, none new: 32 `dataset_pull.no_registry_row` (the same
              line is in the 2026-11-12 bench re-sim dry run's log), 3
              `trading_cycle.no_approved_strategy_found` (one a tick; the fixture
              seeds a strategy and no approval), and the bundle's two universe
              bootstrap warnings (500 candidates rejected for no market data in
              a reset database, as the reading above expected). Not traced: the
              bundle's top-level `research` block reports `passed_filters: 24`,
              which is none of the funnel's numbers.
      What the reading found:
      - Sessions. `RealMarketCalendar` (`runtime/clock.py`, the NYSE schedule from
        the `exchange_calendars` library) lists trading days between two dates and
        is what the window-dataset and timeline builders already use. On it:
        selection 2024-11-18 to 2025-08-17 is 185 sessions (183 in the dataset,
        the two IEX holes are left out), evaluation 2025-08-18 to 2026-05-17 is
        188, holdout to the dataset's end 127. The evaluation piece cut in three
        gives test folds of 63, 63 and 62 sessions (to 2025-11-13, 2026-02-17,
        2026-05-15; first written here as 62, 62 and 64, a cut that put the
        remainder on the last fold). Three other calendars exist with other rules (weekdays only;
        a hard-coded holiday list for 2025 and 2026; the backfill's own list);
        not to be used for this.
      - A window's two dates are both included, counted as UTC days
        (`storage/parquet/reader.py`), and a session never crosses a UTC midnight,
        so a span of dates is a whole number of sessions.
      - Folds today (`WalkForwardStageConfig.fold_windows`) are calendar days with
        the train window's last day equal to the test window's first day, both
        read: one shared day inside every fold. Folds given as session dates do
        not have it.
      - The cross-stage check (`pipeline_validation.py`) holds two rules only: a
        filter that asks for nothing, and stage 1 ending before the first test
        fold. Monte Carlo reports its filter and no dates; regime, stress and
        overfitting report nothing. No code knows a holdout (`holdout` appears
        nowhere under `src/`), so today nothing would stop a gate reading it.
      - Monte Carlo, regime and stress share one simulation: Monte Carlo runs its
        base run and stores it, the other two reuse it when dates and timeline
        match (`find_reusable_reference`). The hook hands the candidate on with
        the latest such run (`collect_overfitting_evidence`), so when these stages
        read evaluation days the governance source run is the evaluation run
        without further change.
      - A fold passes only when its train run and its test run both clear the
        filter; the stage keeps each fold's full test result, and hands later
        stages nine numbers per fold.
      - The research options (`profile`, `lookback_days`, `universe_timeline`)
        come from the job's fixture file (`scheduled_jobs.research.options`), read
        by `atp platform backtest run`. No fixture sets `lookback_days` or
        `universe_timeline` yet. An option that is not known is ignored without a
        word; a bad `lookback_days` or `universe_timeline` raises out of the hook
        instead of failing the tick.
      - Nothing stores a report per candidate: `strategy_governance` has no
        free-form column, and the tick's summary holds no per-strategy fields. A
        holdout simulation is itself stored as a run with its metrics; where the
        holdout report lives is piece 4's question.
        Answered in piece 4 (2026-11-20): in the tick's summary, and the holdout
        simulation is not stored as a run (Step 5, the decision of that day).
      - Seen on the way, not part of this work: `SimulationStage.from_dict` and
        `WalkForwardStage.from_dict` do not pass `universe_timeline_version` on
        (the YAML path, left unthreaded on purpose in the engine PR);
        `_seed_research_governance` in `research_hooks.py` is called by one test
        and by no code under `src/`; the
        hook's `smoke` profile does not set the pipeline's `smoke` flag, so a
        smoke run is still fully checked.
    - [x] Window layout in one place in `_build_replay_experiment_definition`: selection
          days, evaluation days, holdout days, derived from the sessions available, with a
          minimum length for each and a logged reason when the window is too short.
          Built 2026-11-20 (hook layout pieces 1 and 3b, committed `f0b2befda`), for a job
          that sets `window_layout: admission`: the pieces come from the holdout
          date, and a window that cannot hold them is a failed step with the
          reason. The 90-day layout is unchanged for a job without the option.
    - [x] Walk-forward, Monte Carlo, regime and stress read evaluation days only (the
          overfitting stage reads their evidence). Today Monte Carlo, regime and stress
          run the whole window, selection days included, so the run Monte Carlo resamples
          is flattered by the days the strategy was picked on.
          The governance source run becomes the evaluation-window run.
          Built 2026-11-20 (hook layout piece 3b, committed `f0b2befda`), in the admission
          layout: walk-forward tests on the evaluation piece (its train window is
          the selection piece), the other three read the evaluation piece only,
          and the governance source run is Monte Carlo's base run over it. In the
          90-day layout they still read the whole window.
    - [x] Holdout: the last N sessions, read by no gate, scored once for the final
          survivors and stored with the candidate. Decided 2026-11-15: report only, it
          eliminates nobody. Whether it becomes a final pass/fail is a question to come
          back to (section 4, "Holdout as a gate").
          Built 2026-11-20 (hook layout piece 4, committed `c612d0a9d`), in the admission
          layout, with two differences from the text above. The holdout is not
          "the last N sessions": it is every session from the fixed holdout date
          on (decided 2026-11-16). It is not "stored with the candidate": its
          numbers are in the research step's summary and nowhere in the database
          (decided 2026-11-20, after finding that demotion, allocation and
          promotion read a strategy's newest saved run). The 90-day layout has no
          holdout.
    - [x] Fold geometry in the hook: test folds that do not overlap (`step_days >=
          test_days`), no train window covering another fold's test days, and a pooled or
          median pass rule in place of "any one fold" (`min_folds_passed=1`).
          2026-11-20: the first two are held by the walk-forward config for folds
          given by date (hook layout piece 2). Piece 3b (built the same day, not
          committed) hands the stage the admission layout's three folds with 2 of
          3 to pass, and holds the nine-month record to the filter. The 90-day
          layout keeps its rolling folds, its overlap exception and "any one
          fold": it is what a job without the option still runs.
    - [x] The R2 and R6 validators cover stage configs built in Python, not only YAML;
          otherwise the hook can drift from its own rules the way the four-stage file did.
          Done 2026-11-15 (package A, merged PR #184): single-stage rules sit in the stage's config class, cross-stage
          rules in `StagedPipelineConfig`; the hook builds both.
    - [x] Repeated attempts. Research in the platform backtest runs on a monthly cadence
          (`platform_backtest_service.py:1035-1051`; the cadence comes from the run's
          scheduled-jobs config, not traced through every config) with a 90-day lookback,
          so consecutive runs share about two thirds of their days and a strategy that
          fails gets another attempt on mostly the same data. First confirm the cadence
          the real runs use; then decide between counting attempts per strategy identity
          and accepting it with the holdout as the guard.
          **The cadence, read 2026-11-24.** No research runs on a schedule: the monthly
          job (Step 5) is not built, and every run on B so far was started by hand and
          fired research once (the two admission job files span three days). The monthly
          cadence fires more than once only in backtest job files on the 90-day layout
          (`portfolio_rotation_6m.yaml`: six times, smoke profile). The candidates are
          drawn with the research month as the seed (`research_hooks.py`,
          `random_seed=int(tick_date.strftime("%Y%m"))`), so each month draws others.
          **The two layouts differ.** On the 90-day layout it is as written above. On the
          admission layout the selection and evaluation days do not move until the
          holdout date does (2027-05-18), so the same strategy gets the same answer from
          every stage but Monte Carlo, whose resampling takes the month's seed. What
          repeats there is something else: each month about 30 new candidates are tried
          against the same 18 months, and the survivors are scored on the holdout again.
          **Decided by the user 2026-11-24: "Accept, count in Step 5".** The holdout is
          the guard; nothing is counted or refused now; the monthly job keeps the count
          (Step 5, new box). Not decided here: a correction to the scores for the number
          tried (a deflated Sharpe), which needs that count first.

**Verify:** the config validator rejects the current `ma_sweep_staged.yaml`; a fixture with
one train-failed fold shows it in the overfitting evidence; a daily-resampled fold's Sharpe
matches a hand computation within rounding.

**R3 — Research checkpointing is built but never instantiated (cost/convenience;
decided 2026-11-24: the saved run is the checkpoint; merged as PR #201, `38a9b2c63`,
on A and B 2026-11-24).**
`ResearchCheckpointService` is complete and `SimulationStage`, `WalkForwardStage` and
`MonteCarloStage` accept `checkpoint_service` and route through `run_simulation_unit` when
set. No production path passes it: the three stage constructors in
`application/services/platform_replay/research_hooks.py:550, 577, 599` omit it,
`pipeline_runner.py` and `experiment_orchestration_service.py` have no reference, and the
only constructions outside tests are the read-only `research inspect-checkpoints` and
`research plan-restart` (`cli/commands/research.py:1475, 1488`), which read a store file
nothing ever writes. The resume tests pre-populate an in-memory service by hand. The
worker's `<name>.checkpoint.json` (`worker_run_service.py`, runbook "drop the stale
checkpoint") is the platform-replay tick checkpoint, a different and working system.
Trap: a skipped unit returns no `result` (`research_checkpoint_service.py:179-215`) and the
stages treat a missing result as missing evidence (`_gate_stage_support.py:117`), so a
resumed run would drop every already-completed strategy from the survivors. The identity
hardcodes `universe_version="v1"` and omits the seed; `experiment_id` must be stable across
restarts.
- [x] Rehydrate skipped units from `cached_run_id` / `metadata.run_id` (reload the
      `SimulationRunResult` from the SoR) so a resumed stage keeps its survivors. Store
      the pass/fail verdict with the checkpoint as well, and re-filter on resume: resume
      is currently wrong in both directions (a strategy that failed before the crash can
      come back as a survivor, and a partial resume loses earlier passes) **[7.10 #3]**.
      Closed 2026-11-24 by the design below. A run is read back whole, from its row and
      its saved frames, so no stage is handed a missing result. No verdict is stored:
      each stage judges the run it gets back with the rule it applies to a new one, so
      neither wrong direction can happen.
- [x] Identity: thread the real `universe_version`, `random_seed` and `pipeline_id`, and
      include the `SimulationResultCache` key's `key_id` (today the identity lacks seed,
      symbols, date range and cost model) **[7.10 #4]**.
      Closed 2026-11-24 by the design below. The identity of a saved run is its run id
      (strategy id, seed, dataset, price basis, symbols, dates, experiment, stage, window
      role, cost multiplier, universe timeline) and a fingerprint stored on its row for
      what the run id leaves out: the code version, the strategy's settings, cash, the
      cost and fill models, settlement, and corporate actions handed in with the
      request. The cache's `key_id` is not used: the cache is not wired.
- [x] Instantiate in `experiment_orchestration_service.py` (where
      `plan.staged_pipeline_config.stages` is built) with
      `persist_path=<artifacts>/research/<experiment_id>.checkpoints.json`, pass
      `checkpoint_service`, `resume_mode`, `force_rerun`, `dry_run` to the three stages;
      same in `research_hooks.py` if replay research should resume. The concrete call
      sites are `from_dict()` and `_build_replay_experiment_definition`, and
      `SimulationResultCache` is wired there in the same change **[7.10 #2]**.
      Closed 2026-11-24 by the design below: neither is instantiated. The switch is
      `SimulationRunner.reuse_completed_runs()`, which the research hook sets when it is
      called with `reuse_completed_runs=True`; the platform backtest passes it from its
      inputs.
- [x] CLI: `--resume`, `--checkpoint-store`, `--force-rerun` on the full-pipeline command;
      retire the deprecated `resume-experiment` alias.
      Done 2026-11-24 for the path real runs take: `atp worker run --resume` (which
      keeps the database) asks the research step to read back, and
      `atp platform backtest run` has `--reuse-research-runs`. Not done: the research
      CLI's own pipeline command and the alias (open box below).
- [x] End-to-end test: run, kill after the first stage, rerun with `--resume`, assert only
      the missing units execute and the final survivors match an uninterrupted run; plus
      the two directional cases from [7.10 #3] (failed-before-crash still fails, partial
      resume keeps earlier passes).
      Done 2026-11-24, on the real runner, engine, database and Parquet files through
      all seven kinds of stage (`tests/research/test_research_resume_on_real_runs.py`,
      9): a second attempt simulates nothing and says what the first said; an attempt
      killed after 7 simulations (its eighth left RUNNING) and resumed says what an
      uninterrupted one says and simulates only what was missing; a run is simulated
      again when it was made by other code, with other cash under the same run id, or
      when its saved frames are gone or were changed. The rules one at a time:
      `tests/research/simulation/test_completed_run_reuse.py` (32). The whole research
      step twice on one database: `test_research_stages_smoke.py`. The flag from the
      worker to the step: `tests/application/services/test_backtest_research_reuse.py`
      (4) and `test_worker_run_service.py`. Checked that they can fail: eight bugs put
      in one at a time, seven caught by the real-engine tests, the eighth (a run that
      is not COMPLETED read back) hidden behind a later rule and held by a unit test.
- [x] Scope, found 2026-11-23 while building R13: the stress and neighbour stages run
      their simulations through `GateSimulationRunner` (`_gate_stage_support.py`), which
      takes no checkpoint service. In the baseline rerun stress was about 21 minutes of
      the job, and the neighbours are estimated at more than that (R13). Decide with the
      boxes above whether resume covers those runs too.
      Covered 2026-11-24: the read-back sits in `SimulationRunner.run`, which every
      stage's simulations go through, those two among them. The holdout runs leave no
      row (`record_run=False`) and are always simulated.
- [x] **The design, decided by the user 2026-11-24: "Saved run is the checkpoint".**
      Asked against wiring the checkpoint service as written above, and against no
      resume. What was read first: a run id is derived from the run's inputs; the hook's
      experiment id is `replay_research_<YYYYMM>`, the same on a restart; a run's frames
      are saved under its own run id. Measured on real simulations: the saved equity
      curve and trade log equal the returned ones on every column that is saved; the
      saved copy lacks six cash columns of the curve (settled, unsettled and reserved
      cash, buying power, pending settlements, dividend cash) and the trade log's
      `slippage`, which no stage or metric reads.
      Built (`research/simulation/completed_run_reuse.py`, `SimulationRunner`): a run
      is handed back only when its row is COMPLETED, the row's fingerprint is this
      request's and was made by this code version, its saved frames are there and as
      long as the row says, and the metrics computed again from the saved frames equal
      the stored ones. Anything else is simulated again, which costs time and changes
      no result. Off unless asked for. The step's summary says how many runs were read
      back (`runs_reloaded`).
- [x] Not run on B. A resume of a real job, on the user's go-ahead: start the rehearsal
      job, stop it partway, run it again with `--resume`, and compare its summary with
      the rehearsal's of 2026-11-23; record `runs_reloaded` and the time.
      **Run on B 2026-11-24 on `38a9b2c63` (the user: "lets go with both").** Started
      02:05:27 and killed at 14 completed rows (9 stage 1, 5 walk-forward; exit 137,
      833 s; `~/rehearsals/research_admission_rehearsal_killed_20261124T020527Z`).
      Resumed 02:19:39 with `--resume`: exit 0, 2,313 s, peak 2.04 GiB (69%),
      `runs_reloaded` 14, none refused, no error line
      (`..._resume_20261124T021939Z`, summary saved as `research_summary.json`).
      Compared field by field with the uninterrupted rehearsal
      (`~/rehearsals/compare_resume.py`): 45 fields equal, every holdout number
      included; 3 differ, each from code merged after that rehearsal: the
      `parameter_neighbours` stage (R13, 3 in / 3 through), walk-forward's "entered"
      12 -> 3 (now strategies, not runs; PR #196), `total_runs` 27 -> 40 (27 + 16
      neighbour runs - 3 train runs now taken from stage 1, R2). The resume changed no
      result.
- [ ] Decide: `ResearchCheckpointService`, the restart plan, `SimulationResultCache`,
      the three stages' checkpoint arguments and the CLI that reads a store nothing
      writes (`research inspect-checkpoints`, `plan-restart`, `resume-experiment`) are
      all still there and still wired to nothing. Delete them, or keep them.
- [ ] The research CLI's own pipeline command has no way to ask for the read-back
      (the first CLI box above). No real run goes through it.
- [ ] Corporate actions the runner reads from its own source are in neither the run id
      nor the fingerprint. A resume therefore belongs on the database the first attempt
      wrote to, with nothing ingested in between. Not checked: whether B's nightly pull
      can change them between a run that dies in the evening and its resume.
- [ ] The code version is `GIT_SHA` where the image sets it, else the checkout's HEAD,
      which says nothing about uncommitted changes: on the laptop a resume after an
      edit that was not committed reads back runs the edited code did not make. Found
      beside it: the run manifest's `git_commit` asks `git rev-parse` once for every
      simulation, and inside an image there is no checkout to ask, so what the boxes
      have been recording there was not checked. Decide whether the manifest reads the
      same value.
- [ ] A run read back holds the columns the simulation datasets keep. If a stage comes
      to read one of the seven that are not kept, a resumed run will not have it; the
      list is held by `test_a_run_read_back_keeps_the_columns_the_stages_read`.
- [x] Housekeeping while in the file: the replay hook's "42-day lookback" comment is
      stale, the lookback is 90 days **[7.10 #10]**. Already fixed in `e5bbab498` (the R2
      small set); ticked 2026-11-15: the comment at `research_hooks.py:487` now says 90
      days.

**Verify:** the e2e test above. (Was also: `research inspect-checkpoints` lists a real run's store. No store is written under the design decided 2026-11-24.)

**R4 — Audit the remaining gates the same way (audit done 2026-11-15: notes below for
stress, overfitting, parameter stability and regime, problems recorded as R11 to R15; the
one open box, the drawdown kill, is package E).**
Regime, stress, overfitting and parameter-stability stages (`pipeline/stages/regime_stage.py`, `stress_stage.py`,
`overfitting_stage.py`, `pipeline/gates/*`, the `ParameterSensitivityAnalyzer`) were not
read on 2026-11-07 and sit in the same funnel. Stress re-runs the simulation under cost
multipliers (`_gate_stage_support.py` jobs carry `cost_multiplier`), regime slices by the
classifier's labels, overfitting consumes the walk-forward evidence R2 found to be
survivorship-biased. Same method: trace the real input path, compare with what the tests
feed, look for fail-open branches and `None`-coercion.
- Observed 2026-11-14 (R1 verification, real bars, 60 sessions): the stress gate
  eliminated every strategy that reached it in all five runs: 2 of 2 in the hook as is
  on `main` and on the branch, 1 of 1 with the R2 small set, and with the upstream gates
  opened 2 of 2 on the branch and 3 of 3 on `main`. Regime passed 2 of 2, 2 of 2, 1 of
  1, 2 of 3 and 3 of 5.
  So on this window stress decides the outcome. Whether its thresholds are right or the
  gate is too strict for a 60-session window is not known; it has not been read. Audit it
  first.
- **Stress gate, audit note (2026-11-15, code at `b3b82ee67`).**
  - What it measures. Two checks, both must pass (`gates/stress_gate.py:98-146`).
    Shock: seven fixed changes applied to the bar returns of a run already made
    (`validation/stress_test_service.py:83-126`, `:241-280`), no re-simulation, the
    trades stay as they were. A scenario is survived when the changed curve has Sharpe
    ≥ 0 and drawdown no worse than -40%. At least half must be survived, so 4 of 7.
    Cost: the strategy is re-simulated with slippage and commission at 2× and 3×; a run
    is survived on the same two thresholds; at least half, so 1 of 2.
  - Real inputs. The hook's thresholds (`research_hooks.py:675-683`) are the defaults.
    The baseline is the Monte Carlo base run, reused when window and symbols match
    (`_gate_stage_support.py:60-83`), so the curve is five-minute bars over the whole
    window: 4,438 bars in the run below.
  - Result on real bars: the production `StressTestService` with the hook's thresholds,
    run on the 28 traded base curves saved from the post-R10 run. Survivors per scenario:

    | Scenario | What it does to the curve | Sharpe > 0 (8 strategies) | Sharpe ≤ 0 (20) |
    |---|---|---|---|
    | `volatility_spike_2x`, `_3x` | every bar return × 2, × 3 | 8, 8 | 0, 0 |
    | `return_shock_neg5pct`, `neg10pct` | one bar at the midpoint loses 5%, 10% | 0, 0 | 0, 0 |
    | `drawdown_amplification` | every losing bar loses twice as much | 0 | 0 |
    | `trend_reversal` | every bar return changes sign | 0 | 20 |
    | `liquidity_collapse` | every bar pays 0.50% | 0 | 0 |

    Every strategy with a positive Sharpe survives the same 2 of 7, every other one the
    same 1 of 7. The best is 2 of 7 and the gate needs 4. The shock check alone fails
    every strategy, so the cost check never decides anything. Recorded as R11.
  - Why, on the best curve (composite rule, Sharpe 2.34, return 2.95%, drawdown 1.75%):
    - × 2 and × 3: Sharpe stays 2.34 (mean and volatility scale together), drawdown
      becomes 3.5% and 5.2%. Passes for any positive Sharpe unless three times the
      drawdown exceeds 40%.
    - One bar of -5% / -10%: return becomes -2.19% / -7.34%, Sharpe -0.77 / -1.44. The
      sign of Sharpe is the sign of the average bar return, so surviving needs more than
      about 5% / 10% earned inside the window. Over 57 sessions no curve here has that.
      The same strategy over a year would pass, so this scenario measures the length of
      the window.
    - Losing bars doubled: return becomes -28.97%, Sharpe -18. Surviving needs gains per
      bar of twice the losses per bar. A five-minute curve is close to half up bars and
      half down bars of similar size, whatever the strategy.
    - Sign change: Sharpe becomes -2.34. A profitable strategy always fails; a losing
      one always passes.
    - 0.50% per bar: 4,437 bars of it, return -100%. The penalty is per bar and there are
      78 bars a day.
  - Cost check, measured on the same run (R12): research charged 0.011 to 0.062 basis
    points per dollar traded. Estimated with the trades held fixed (the cost
    re-simulations were not re-run): 7 of the 8 positive strategies keep a positive
    return at 2× and at 3×; the one that does not traded 684 times its capital.
  - A strategy that never trades passes. A flat curve has Sharpe 0.0
    (`risk_metrics.py:91-92`) and the test is `>=` 0.0: it survives 4 of 7 (measured on a
    flat 2,000-bar curve). A cost re-simulation with no trades also reports Sharpe 0.0
    (read, not run). What stops such a strategy today is the earlier stages' trade
    minimums, not this gate.
  - Passes with no evidence. No usable baseline curve (`stress_stage.py:262-263`) or no
    cost results (a runner returning `None`, `_gate_stage_support.py:117-118`) each add
    a warning and no failure (`stress_gate.py:117-118`, `:134-135`); with both missing
    the verdict is a pass. `test_missing_evidence_is_warned_not_failed`
    (`tests/research/pipeline/gates/test_stress_gate.py:140-145`) asserts that pass.
  - What the tests prove. The gate test's "steady" strategy
    (`test_stress_gate.py:33-35`) earns 0.04% per five-minute bar: measured Sharpe 109.5,
    +119.5% in 2,000 bars (about 26 sessions), survives 5 of 7. Its "fragile" one
    (`:38-40`) measured Sharpe -6.5, -17.3%. No test puts a curve of realistic size
    through the gate. The stage tests use a scripted fake runner
    (`tests/research/pipeline/test_robustness_stages.py`), and the full-pipeline test
    sets `min_shock_survival_rate=0.0`.
  - Not done: the per-strategy failure reasons of the 2026-11-14 runs were not saved, so
    the table is a re-computation on the saved curves, not a read-back of those runs.
    The cost re-simulations were not re-run.
- **Overfitting gate, audit note (2026-11-15; first read by a Sonnet agent, every line
  below re-read by hand unless it says otherwise).**
  - It has never run on real data: stress has eliminated every strategy before it.
  - What it measures. A weighted average of up to seven indicators, each between 0 and
    1 (`validation/overfitting_analysis.py:168-176`, `:304-317`). The code calls the
    result a probability; it is a score. A strategy fails above 0.6
    (`gates/overfitting_gate.py:177-178`; hook `research_hooks.py:694-699`). Weights:
    drop from train Sharpe to test Sharpe 0.30, spread of test Sharpe across folds 0.20,
    share of Monte Carlo paths with Sharpe not above zero 0.20, share of regime buckets
    without a positive Sharpe 0.15, fewer than 10 trades 0.05, share of absolute return
    in the top 10% of bars 0.05, parameter fragility 0.05. A missing indicator drops out
    and the others are re-weighted.
  - Nothing in it depends on how many strategies were tried. The usual defence against
    overfitting, a stricter bar the more candidates are tested, is absent.
  - Folds. Train 45, test 30, step 15 calendar days (`research_hooks.py:560`,
    `:605-607`). `_generate_folds` (`walk_forward_stage.py:388-411`) gives two folds on a
    90-day window, whose test periods share 15 days, and one fold on 75 to 89 days. A
    fold reaches the gate only if its train run passed the train filter
    (`walk_forward_stage.py:156-164`), so the train Sharpe is already a selected one.
    - Drop = (mean train Sharpe − mean test Sharpe) / |mean train Sharpe|
      (`walk_forward_validation.py:114`), halved and clipped to 0..1. With two folds it
      is a ratio of two averages of two numbers, each a Sharpe over 30 or 45 days.
    - Spread = standard deviation of the test Sharpes / |their mean| (`:117-120`), with
      two folds the spread of two numbers. It grows without limit as the mean nears
      zero, and two equally negative test Sharpes read as perfectly stable.
    - With one fold the spread is left out (`overfitting_analysis.py:211-214`, the R2
      change).
  - Monte Carlo share. The same resampled paths of the same base run that already passed
    the Monte Carlo gate, so the same evidence is counted a second time (agent's reading
    of `monte_carlo_aggregator.py:238`; not re-read).
  - Regime share. Every bucket that has any Sharpe counts, with no minimum number of
    bars (`overfitting_analysis.py:249-255`), across five regime dimensions. The regime
    gate uses two dimensions and needs 390 bars per bucket. A bucket of one day weighs
    the same here as one of thirty.
  - Passes with thin evidence. Fewer than two of the four main indicators gives a pass
    with a warning (`overfitting_gate.py:162-175`, hook `on_insufficient_evidence="pass"`).
  - Parameter fragility is never supplied: the stage passes no sensitivity score
    (`overfitting_gate.py:152-159`), so that indicator is always missing.
  - Tests (agent's reading, not re-read): hand-set Sharpes of 1 to 3 with three folds,
    and a scripted runner with one strongly overfit strategy. Nothing with two folds or
    with Sharpes the size of real ones.
  - Not measured: what the gate does on real folds. The agent's rough simulation
    suggested most strategies with no edge would pass; it fixed two of the indicators by
    hand and is not a result. The first real reading needs R11 done. Recorded as R14.
- **Parameter stability, audit note (2026-11-15; same method).** It is not in the funnel.
  `ParameterSensitivityAnalyzer` has one caller, `ValidationOrchestrator`
  (`validation/validation_orchestrator.py:426-438`), behind
  `enable_parameter_sensitivity`, default off (`:82`), and three request fields that no
  code in `src/` sets (searched for `sensitivity_run_fn`: no assignment outside the
  orchestrator). The validation layer runs on final survivors only. So no stage checks
  whether a strategy still works with its parameters moved slightly, which is the plain
  meaning of parameter stability. If it were switched on: the score is the standard
  deviation of Sharpe over its range across the sweep (agent's reading of
  `parameter_sensitivity_analysis.py:192`, not re-read), which does not depend on whether
  the Sharpes are good or bad. Recorded as R13.
- **Regime gate, audit note (2026-11-15; first read by a Sonnet agent, the pass rule and
  the hook's settings re-read by hand, then measured).**
  - What it does: each session gets a trend label and a volatility label from the bars
    (`regime_labels.py`, 10/20-day trend windows, volatility percentiles 80/20). The
    strategy's five-minute returns are grouped by label. A label is judged only with at
    least 390 bars, about 5 sessions (`research_hooks.py:649-658`), and a dimension only
    with two such labels. The strategy fails if, in either dimension, the worst label's
    Sharpe is under -1.0, its drawdown is past -20%, or fewer than half the labels made
    money (`regime_gate.py`). With too little coverage it passes (`on_insufficient_
    coverage="pass"`).
  - Measured on the 28 traded strategies of the post-R10 run, with the production
    classifier, analysis service and gate (`regime_on_real_curves.py` in the session
    scratchpad). The 60 sessions label as: trend bear 30, bull 19, sideways 2, no label
    9; volatility normal 42, high 18, low 0. So each dimension is judged on two labels,
    and the smaller one is 18 or 19 sessions. The 9 unlabelled sessions (the classifier's
    warm-up, with the history loaded on B) drop out of the trend dimension.
  - Result with the real labels: 4 of 28 pass. All 20 with Sharpe at or below zero fail;
    4 of the 8 above zero pass.
  - Control: the same labels dealt to random days, 100 times per strategy, so that a
    label says nothing about the market that day. The gate still fails the best strategy
    (Sharpe 2.34) in 48 of 100, the second (1.53) in 55, and the eight profitable ones in
    73 of 100 on average (48 to 91). Losing strategies fail 92 to 100.
  - Why: an annualised Sharpe measured over 19 sessions has a standard error of about
    3.6 (√(252 ÷ 19)). A floor of -1.0 is under one standard error below a true Sharpe
    of 2, and there are four such buckets. The per-label numbers show the scale: the best
    strategy's labels range 1.07 to 2.67, the fourth's 3.87 in bear and -5.37 in bull.
  - So on this window the gate fails every losing strategy, which the earlier stages
    already do, and among profitable ones its verdict is not distinguishable from chance:
    4 of 8 passed with the real labels where random labels pass 2.2 of 8 on average, one
    draw. Three strategies of one family (c25, c27, c20) earn in bear and lose in bull
    sessions; whether that is a real dependence cannot be told from 19 sessions.
  - The -20% drawdown rule never fired: no failure reason of the 28 names it, and the
    worst per-label drawdown among the top eight is -3.2%. Inside one label over 60
    sessions it is out of reach.
  - Not confirmed, from the agent's read only: several branches pass on thin coverage
    (no label provider, fewer than two judged labels); none was hit on this run, all 28
    were judged in both dimensions. The tests were not re-read by hand.
  - Recorded as R15.
- [x] One audit note per stage under this heading (what it measures, where its inputs
      really come from, what the tests prove, fail-open paths); each confirmed problem
      becomes its own R-number with a fix list. Done 2026-11-15: stress (R11, R12),
      overfitting (R14), parameter stability (R13), regime (R15). The "Verify" line
      below was not met then: no stage had a test on a real runner where the gate fails
      (R7). Met 2026-11-22 for the six stages of the hook's pipeline, by
      `tests/research/test_stage_gates_on_real_runs.py`; the parameter-stability stage is
      not in that pipeline and has none (R13).
- [ ] First confirmed gap to carry in: nothing on the backtest trading path reads the 12%
      `max_drawdown_limit`, so a research run never experiences the kill that the live
      path would apply at the same drawdown **[9.8 #5]**. Research scores therefore
      overstate strategies that would have been halted. Wire it (observe-mode first, as
      a recorded event; then enforce) and rerun the two-year backtest with
      `ACTIVATE_KILL_SWITCH`. Read `docs/architecture/safety-doctrine.md` first; this is
      a parity item, so it goes through the rehearsal rule.

**Verify:** every stage has a note here, and each stage has at least one test on a real
runner where the gate fails.

**R5 — Composite score hides missing evidence (implemented, merged PR #184, deployed 2026-11-16).** The validation framework
redistributes an absent component's weight to the present ones
(`docs/backend/research/advanced_validation_framework.md`, "When a component is absent"),
so a strategy with no Monte Carlo or regime evidence is never penalised for the gap. After
R1 that is exactly the hole that lets a thinly tested candidate outrank a well-tested one.
- [x] Decide and implement one of: a missing-evidence penalty per absent component, or a
      required minimum evidence set before a composite score is produced at all (score
      `None` + reason otherwise). Record the choice here.
      Done 2026-11-15 (package A, merged PR #184). Choice (the user's): a required minimum
      set, walk-forward and Monte Carlo. One object says which components count,
      `EvidencePolicy` in `research/validation/evidence_policy.py` (`deciding` and
      `required`), and the three scores read it: the robustness score
      (`RobustnessScoreBuilder`), the ranking composite and the deployability score
      (`CandidateRankingService`). Built differently from the text above in one
      respect: a strategy missing required evidence gets 0.0 with
      `evidence_complete=False` and `missing_evidence=(...)`, not `None`. The scores
      are stored in Parquet columns that do not allow nulls, and a `None` would have
      changed three schemas and every reader; the flag says the same thing. Such a
      strategy fails `overall_passed`, is never deployable (even at a threshold of 0)
      and ranks below every scored one. `EvidencePolicy.unrestricted()` gives the old
      arithmetic for analysis. Docs: `advanced_validation_framework.md`, "Evidence
      policy".
- [x] Test: identical metrics with and without the Monte Carlo component must not produce
      the same (or a higher) composite score for the one missing it.
      Done 2026-11-15: `tests/research/validation/test_robustness_scoring.py`
      (`TestDefaultEvidencePolicy`: missing walk-forward, missing Monte Carlo, only the
      overfitting component, nothing at all; "less evidence never scores higher than
      more") and `tests/research/intelligence/test_candidate_ranking.py` (missing
      evidence is not scored, ranks last, not deployable at threshold 0). The
      end-to-end smoke test now also asserts that every survivor the hook scores
      arrives with both pieces of evidence, since a hook that stopped passing one
      would otherwise silently seed nothing.

**R6 — Experiment-config and holdout validation (validator done, merged PR #184, deployed 2026-11-16;
holdout date moved to package B).** R2's range guard belongs
in a general validator so the rules are enforced, not written in docs: no stage may read
past a declared holdout date; walk-forward `test_start` after every earlier selection
stage's `end_date`; `step_days >= test_days`; `min_folds_passed <= n_folds`; vacuous
thresholds (e.g. `min_sharpe <= 0` with `min_trades == 0`) rejected unless the YAML says
`smoke: true`. Home: `research/config/stage_configs.py` validation plus the existing
`atp research validate-config` / `plan-experiment` commands. This is also what makes the
suite `v1` rule "holdout never tuned on" (`pre-launch-deployment-plan.md` §5) enforceable.
- [x] Validator + tests; the current `experiments/staged/ma_sweep_staged.yaml` must fail
      until fixed, `exp_mc_smoke_test.yaml` must carry `smoke: true`.
      Done 2026-11-15 (package A, merged PR #184). Home changed from the text above: the rules live in the stage config
      classes and in `StagedPipelineConfig`, not in `stage_configs.py`, because the
      replay hook never goes through the YAML models. `smoke: true` waives the two
      cross-stage rules only. Tests: `tests/research/pipeline/test_pipeline_validation.py`
      (16, including the old `ma_sweep_staged.yaml` layout failing and both experiment
      files loading). Rules table: `docs/backend/research/research_robustness_stages.md`.
- [ ] A repo-level holdout declaration (one date, one place) that every experiment YAML is
      checked against. Moved to package B (2026-11-15): a holdout needs history long
      enough to set one aside.
      Decided 2026-11-16: the date is 2026-05-18, moved forward six months at a time on a
      schedule (see Step 5, "Universe over the long window"). The declaration is
      written 2026-11-20 (`research/pipeline/holdout.py`, hook layout piece 1); the
      check against it is piece 4 of the hook layout.
      Checked since piece 4 (built 2026-11-20, committed `c612d0a9d`): both loaders of an
      experiment file hand `StagedPipelineConfig` the date, and a stage that reads
      that day or a later one is refused. Tests: `test_pipeline_validation.py`,
      `TestHoldoutRule` and `TestExperimentFilesAgainstTheHoldoutDate` (the repo's
      file loads through both loaders; a copy whose Monte Carlo stage ends on the
      holdout date is refused by both; the same copy marked smoke loads).

**R7 — Test hardening per stage (built 2026-11-22, branch
`research/r7-test-hardening`).** Every stage audited so far is tested with
`MagicMock` results and permissive filters, so gating logic is never exercised.
- [x] One integration test per stage on synthetic bars with a real `SimulationRunner` and
      realistic thresholds, asserting the gate can fail and that survivors change when the
      inputs change. These are the regression net for every other item in this sprint.
      **Built 2026-11-22.** Inventory first: two files ran the stages on a real runner
      (`test_research_stages_smoke.py`, `test_research_hooks_smoke.py`), every threshold
      in them passed everything, and no real-runner test showed a gate dropping a
      strategy; stage 1 had no failing-gate test even on a fake runner.
      `tests/research/test_stage_gates_on_real_runs.py`, six tests, one per stage. The
      stage under test is the hook's own stage object, thresholds included; the stages
      before it, where it needs any, pass everything, so the verdict is that stage's
      alone. Three strategies (one draw each of momentum, mean reversion, moving-average
      crossover) on three price paths of daily bars in `tests/research/real_run_support.py`
      (rises then falls, falls then rises, turns late). Each test shows a strategy
      dropped for a reason that is true of its real run, and different survivors on
      different bars: stage 1 keeps 1 of 3 on falling prices and 2 of 3 on rising;
      walk-forward 0 and 1; Monte Carlo 0 and 2, with one strategy out on the paths and
      one out on the base run although 84% of its paths cleared; stress 1 and 2, and
      the last one too at 200x costs; overfitting drops the strategy that did well in
      the train windows and badly in the test windows (probability 0.70 against 0.60)
      and keeps it on rising prices. Two stages are not quite as the hook has them and
      the tests say so: regime and overfitting are report-only in the hook, so the
      tests run them enforced as well (report-only: findings recorded, nobody dropped),
      and the regime gate's minimum of bars per regime is sized for five-minute bars.
      Not taken: tuning the bars until a fixed threshold happens to fail, or thresholds
      of the tests' own. Known limit: the bars are daily and the platform annualises
      with the five-minute count, so a Sharpe here is several times too large; the
      tests lean on its sign only. 11 mutations, all caught, among them the real runner
      dropping the cost multiplier, which no earlier test could see. About 50 seconds.
- [x] A cross-process replay test: the same experiment run twice in separate processes
      produces artifacts with identical checksums **[7.4]**. This is the determinism
      guarantee R8 and the cache work depend on; without it "same seed, same result" is
      a hope.
      **Built 2026-11-22, and it passes: the guarantee holds today.**
      `tests/research/test_real_run_across_processes.py` starts
      `tests/research/real_run_child.py` twice, each with a different `PYTHONHASHSEED`,
      so anything that leans on the order of a set or on `hash()` of a string comes out
      differently in each. The child runs the hook's six-stage experiment (validated, not
      smoke) on the same synthetic bars with the real runner. Compared: who entered and
      survived each stage, every simulation's run id and numbers, the Monte Carlo and
      overfitting numbers, and a checksum of the rows of every output file under its
      path (the path holds the run id). The rows, not the bytes: a Parquet file also
      carries writer metadata. Not taken: comparing in one process (the existing tests
      do, on in-memory results), or raw file bytes. 4 mutations, all caught: seeds from
      `hash()`, a run id that depends on the process, a commission that does, a
      positions file written in an order that does. About 25 seconds.
- Found while building R7 (2026-11-22); the first two are not fixed, the third is:
  - [ ] The research simulator records a fill's commission and never charges it. The
        cost model computes it, `SimulatedExecutionService` puts it on the fill as
        `fees`, and `SimulationExecutionEngine` reads `fill.fees` in one place, the
        trade-log row. Cash is never reduced by it. Inert today: commission is zero in
        the research cost model (costs are in the fill price). It turns live the day a
        commission is configured, and the stress stage's cost multiplier is documented
        as scaling it. Found by a mutation that changed a commission and moved no
        number. Same family as R12's fill-row box; belongs with package E.
  - The real-runner smoke tests write every run's output files into the repo's own
    `data/simulations/` (the simulation repository's base path is the relative `data`):
    2,881 files on the laptop, ignored by git, overwritten by path. The new tests write
    under a temporary folder. That folder has to have a short path
    (`short_data_root`): a run's output path is about 190 characters below its root,
    and Windows without long-path support stops at 260, which pytest's `tmp_path`
    alone uses 95 of. The two older smoke files were left as they are.
  - Changed, for speed alone: `RegimeJoinService.join_equity_curve`, the one change
    to production code in R7. To put a regime label on each row of an equity curve it
    took the most common label at each timestamp, with a Python function called once
    for every timestamp and column. One regime-stage run on a 60-session five-minute
    curve took 13.2 seconds, nearly all of it there, which made R15's realistic-curve
    tests too slow to write. When no timestamp repeats in the labels there is nothing
    to vote on, and the join now takes the labels as they are: 0.6 seconds, the same
    verdict. Labels with repeated timestamps go the old way, unchanged. Nine tests
    (`tests/research/regimes/test_regime_join_one_row_per_timestamp.py`) hold the two
    ways to the same answer, a missing label and a row with no timestamp included; 5
    mutations, all caught, one of them seen from the regime stage's tests. Not taken:
    leaving the join alone and testing on fewer sessions, which is not what R15's box
    asks for.

**R8 — Simulator RNG is positional, not keyed (deferred 2026-11-16: inert until random
fills are switched on; checked in the code that day, nothing sets one).** The fill model draws from
one RNG stream in intent order, so adding or removing one symbol changes every other
symbol's fills in the same run **[7.5 #1]**; a config that sets any stochastic
probability without a seeded RNG runs unseeded instead of failing, and
`reset_for_run(rng=None)` keeps the previous RNG **[7.5 #2]**. Inert today only because
the probabilities are `None` (R1); the moment stochastic fills become an opt-in knob
this is live.
- [ ] Keyed RNG per decision derived from (run seed, `intent_id`, bar timestamp, decision
      kind), so one symbol's fills do not depend on which other symbols are in the run.
- [ ] Raise when any stochastic probability is set and no seeded RNG was passed; make
      `reset_for_run(rng=None)` either reset to a seed-derived RNG or raise.
- [ ] `settlement_days` is applied as a count of bars: rename to `settlement_bars` or
      convert with `BARS_PER_DAY` **[7.10 #8]**. Check which the existing fixtures assume
      before changing the number.
- [ ] Tests: same run with and without an extra symbol gives identical fills for the
      shared symbols; the unseeded-stochastic case raises.
- [ ] Noted 2026-11-24 (R2's saving, R3): a run one stage takes from another was drawn
      with the other stage's seed (Monte Carlo's run taken by the regime, stress and
      neighbour stages; stage 1's taken by walk-forward). Today the seed changes
      nothing, which the real-engine test of the taken train run shows. Once fills are
      random, decide whether a taken run is still the same evidence.

**Verify:** R7's cross-process checksum test passes before and after; the 5c parity
check is re-run because this touches `research/simulation/`.

**R9 — Generator has no selection (folds into Step 2).** `evolutionary_generator.py`
mutates without fitness, so today it is a mutation search, not evolution **[7.10 #7]**.
Step 2 is the fix; if Step 2 slips, the fallback is to rename the method honestly. No
separate checklist.

**R10 — Simulator marks a held position at its last-fill price when its bar is missing
(found and fixed 2026-11-15; merged as PR #182, deployed to A 2026-11-15 20:31 UTC
(`b3b82ee67`), B on the same commit; it distorted Sharpe and volatility on every run).
Line numbers below are the engine before the fix.**
- What happens. `Position.market_price` is written only when a fill is applied
  (`simulation_execution_engine.py:1038-1048`) and on a split; the bar loop never
  refreshes it. `_calculate_positions_value` (`:1160`) and `_build_position_rows`
  (`:1200`) use it as the price of any held symbol that has no bar at the timestamp. So
  for that bar the position is valued at the close of the bar of its last fill, and at
  the symbol's next bar it returns to the market. Equity moves by quantity × (latest
  close − price at last fill) and back.
- How often. In the 60-session window (2026-08-15 to 2026-11-13, IEX five-minute bars,
  22 symbols) 96.6% of timestamps have at least one symbol with no bar. Share of
  timestamps with no bar: DIA 83%, COST 71%, MA 50%, TLT 42%, ADBE 39%, CRM 38%, HD 38%,
  UNH 34%, V 21%, AMD 20%, the other twelve under 10%.
- Proof (the 30-strategy real-bars run of "R1 verification" repeated on the laptop with
  each base run's equity curve and fills saved; 28 strategies traded). Equity rebuilt
  outside the simulator from its own cash column, its fills and the bars, with missing
  bars marked at the close of the last fill's bar, matches the simulator's curve on every
  bar of all 28 runs (largest difference 3e-11 dollars). Rebuilt with the latest close
  instead, it differs by up to $65 to $1,446 on a $100,000 account, depending on the
  strategy.
- Effect on Sharpe (bar returns; "corrected" = latest-close marks, same fills and cash):

  | Strategy | Trades | Sharpe, simulator | Sharpe, corrected | Spread, simulator | Spread, corrected |
  |---|---|---|---|---|---|
  | composite rule (passed the hook's Monte Carlo) | 4,139 | 1.61 | 2.35 | 1.56 | 2.32 |
  | mean reversion (passed the hook's Monte Carlo) | 203 | 0.70 | 1.53 | 0.94 | 2.03 |
  | mean reversion | 155 | -0.14 | -0.66 | 0.52 | 1.97 |
  | moving-average crossover | 729 | -0.04 | -0.42 | 0.60 | 2.27 |
  | moving-average crossover | 448 | -0.07 | -0.84 | 0.49 | 2.40 |

  The spikes cancel within the session, so total return is unchanged and bar variance is
  inflated: Sharpe is pulled toward zero, good and bad alike. For the other 23 strategies
  the Sharpe moves by a median of 0.015 (largest 0.06). Max drawdown moves by under 0.4
  percentage points everywhere (these curves draw down 0.2% to 3.5%).
- The bootstrap is not at fault: its 2,000-path spread equals √(bars per year / bars) ×
  √(sum of squared session sums / sum of squared bar returns) for every strategy, and a
  plain re-computation of 200 paths per strategy (concatenate the bar returns, mean / std)
  matches it to rounding.
- Not measured: the corrected curve keeps the simulator's fills. Order sizes read the
  previous bar's equity (`capital_scale`, `:303`), so a fixed simulator will size some
  orders differently and its numbers will not equal the "corrected" column exactly. The
  gates were not re-run on corrected curves, so no verdict change is claimed. Which
  positions drive the five large cases (holding time, symbol) was not broken down.
- Reach. Every user of `SimulationExecutionEngine`: all research stages, the bench hooks,
  the rotation hooks, and the worker's bench re-sim that A's portfolio review reads
  (`portfolio_review_mode` is `off`, so no decision has used it). Live and paper trading
  do not use it; the broker sync takes the broker's `current_price`
  (`broker_runtime_sync_service.py:415-426`, seen, not traced further).
  `simulated_broker_client._marked_equity` is a separate marking path and was not read.
- Second stale value, same cause (read 2026-11-15, not measured). `Position.unrealized_pnl`
  and `market_value` are also computed only at a fill (`position_ledger_service.py:109-126`).
  The engine writes `position.unrealized_pnl` into the per-symbol position rows (`:1214`)
  and the per-bar metric rows (`:1078`) on every bar, so those columns hold the value from
  the last fill on every bar, whether or not the symbol has a bar. Equity does not use
  them. Files that mention these rows: `result_recorder_service.py`, `regime_join_service.py`,
  `regime_analysis_service.py`; whether any gate reads the stale column was not traced.
- The platform backtest already does it the other way: `simulated_broker_client._marked_equity`
  (`:268-285`) marks each position "at the close of the last bar stamped before the tick",
  and its docstring says research "marks every bar". So the fix moves research toward the
  platform side (parity 5c), not away from it.
- Orders for a symbol with no bar (read 2026-11-15, not measured). `_construct_orders`
  creates no order for a symbol with no price on the bar (`:822`). An order already
  scheduled for a later bar is dropped if the symbol has no bar there:
  `simulated_execution_service.fill` skips it with no fill and no carry-forward
  (`simulated_execution_service.py:98-100`), and the engine releases its cash
  reservation. So a fill never happens without a bar (the `fill.price` fallback at
  `:1038` cannot be reached), and with delayed fills an order for a thin symbol can
  vanish where a broker would leave it open. How many orders that is on real bars was
  not counted; see the unchecked box below.
- Strategies and their positions (checked 2026-11-15, no defect). In the simulator
  `StrategyContextBuilder.build_from_window` takes `positions` and does not use it, so
  `context.position` is always the empty default. The same is true everywhere: nothing
  in `src/` reads `context.position`, and `StrategyPositionSnapshot` is defined and never
  constructed, the live path included. Research and live agree (a strategy is never told
  what it holds), so there is no parity gap and nothing to fix. It is a dead field; it
  starts to matter only if a strategy is written to read it, and then both paths need it
  filled the same way.
- The platform backtest's broker keeps an order open when the symbol has no bar
  (`simulated_broker_client.py:209`, "leave as open/pending"); the research fill service
  drops it. The fill settings the research runs really use (recorded from the runs, box
  below): fill at the current bar's close, no fill delay (`latency_bars=0`), at most 5%
  of the bar's volume (`max_volume_participation_rate=0.05`), no execution policy, no
  settlement delay. So an order is created only on a bar the symbol has and fills on
  that bar; the only orders that wait for a later bar are the remainders the 5% cap
  leaves over.
- Fix options:
  - (a) The engine keeps the latest close per symbol, updated from each bar, and uses it
    as the fallback in `_calculate_positions_value` and `_build_position_rows`. Fixes
    equity and the recorded price. Leaves `unrealized_pnl` in the rows stale unless it is
    also computed there from the same mark.
  - (b) After a bar's fills, refresh each held position that has a bar: `market_price`,
    `market_value`, `unrealized_pnl` from that close. The existing fallback then already
    reads the latest close, and every reader of the position sees current values.
    Recommended 2026-11-15 after the reading above (the first recommendation was (a),
    before the stale `unrealized_pnl` was seen). Cost: one position object rebuilt per
    held symbol per bar, negligible beside the strategy evaluation. A name-based search
    found no strategy or sizer reading these three fields in the research path (not
    exhaustive), so the trades change only through sizing, the same as (a).
  - (c) Forward-fill the bars when the window is loaded. Rejected: strategies would see
    bars that never printed.
- [x] Decided (b) (user, 2026-11-15: "B seems to make the most sense"). Fix:
      `SimulationExecutionEngine._mark_positions`, called once per live bar right after
      the bar's prices are extracted. That is after the strategy was evaluated, so this
      bar's close reaches nothing a strategy could see, and before fills, sizing, the
      position rows and the equity row. Each held position with a bar is rebuilt with
      that close (price, value, unrealized P&L), the way the split path in the same file
      builds a position; a symbol with no bar is skipped and keeps its latest close. The
      shared `PositionLedgerService` was left alone (it is under `execution/`).
- [x] Tests: `tests/research/simulation/test_missing_bar_marking.py`, six tests on a
      two-symbol window where the held symbol has no bar at one timestamp. Before the fix
      five failed: equity fell $394.40 on the gap bar (493 shares × (101.40 − 102.20)) and
      unrealized P&L was 0.0 on every bar after the fill. All six pass after it. The
      other simulator tests (477 passed, 3 skipped) and the full suite without
      integration / external / alpaca pass; ruff clean.
- [x] Neighbours read: `_apply_fills` and orders with no bar (bullets above);
      `simulated_broker_client._marked_equity` already marks at the latest close.
- [x] The 30-strategy run repeated on the fixed engine (same bars, same harness):
  - The simulator's curve now equals the latest-close rebuild on every bar of all 28
    runs (largest difference 3e-11 dollars).
  - Sum of squared session sums / sum of squared bar returns is 0.87 to 1.33 for all 28
    (before: 0.05, 0.06, 0.07, 0.20 and 0.57 for the five in the table). Sharpe spread
    is 1.97 to 2.44 for all 28.
  - Sharpe, simulator after the fix, for the five: 2.34, 1.53, -0.66, -0.42, -0.83. The
    largest difference from the "corrected" estimate over all 28 is 0.017.
  - Trade counts changed for 19 of 28 strategies, by 1 to 16 trades (sizing reads the
    previous bar's equity). Max drawdown moves by under 0.4 percentage points (largest:
    2.3% → 1.9%, the 448-trade crossover).
  - Monte Carlo gate: 3 pass before, 4 after. The one change is the 2026-11-14 near miss
    (composite rule, 1,196 of 2,000 paths): base Sharpe 0.76 → 0.82, pass rate 0.598 →
    0.601. The other three pass on both. After the gate: regime 2 of 3 → 2 of 4, stress
    0 of 2 on both. No survivors on either.
- [ ] Parity 5c. Done: `tests/platform/test_research_trading_parity.py` (same signals,
      same trades) passes, and passed again 2026-11-15 with the 1 basis point cost and
      the regime change in. Not done: the re-sim vs platform daily-return correlation
      (0.993 to 0.998 on 2026-10-02). It is a measurement on the recorded six-month
      platform backtest, not a test, and was not re-run. Expected direction only: the
      platform side already marks at the latest close.
- [x] After merge and deploy to A and B (same SHA): re-run the bench re-sim on B and
      compare with `bench_resims_2026-11-14` (macd 0.87, mean reversion -0.16, momentum
      -1.21) before `portfolio_review_mode` goes to `advisory`. Done 2026-11-15 20:37 UTC
      on B at `b3b82ee67`: `worker bench-resim --as-of 2026-11-14 --run-id
      bench_resims_2026-11-14_r10 --no-pull --no-publish` (nothing posted to A; payload
      `artifacts/worker/bench_resims/bench_resims_2026-11-14_r10.json`, log
      `~/rehearsals/bench-resim-r10-2026-11-15.log`). Same window (2026-08-17 to
      2026-11-14), same dataset (`raw_bars_20261114T041002Z_c2faf2e7`), same 63 daily
      returns, market series identical.

  | Strategy | Sharpe, Saturday | Sharpe, rerun | Score, Saturday | Score, rerun | Trades | Daily returns, Saturday vs rerun |
  |---|---|---|---|---|---|---|
  | `macd_crossover_v1` | 0.87 | 1.21 | 1.727 | 1.863 | 2,704 → 2,704 | correlation 0.99997, largest daily difference 0.016% |
  | `mean_reversion_v1` | -0.16 | -0.19 | 1.313 | 1.303 | 2,643 → 2,646 | correlation 0.9998, largest 0.038% |
  | `momentum_v1` | -1.21 | -1.23 | 0.943 | 0.943 | 20,088 → 20,097 | correlation 0.999998, largest 0.003% |

  - Order of the three is unchanged on Sharpe and on score. Total return moves by at most
    0.008 percentage points, max drawdown by at most 0.07 points.
  - The Sharpe in the payload is computed on five-minute bar returns, which is where the
    spikes were. Computed from the 63 daily returns instead it barely moves (macd 1.144 →
    1.141, mean reversion -0.19 → -0.19, momentum -1.04 → -1.04), because the spikes
    cancelled inside the session. macd's bar Sharpe now sits next to its daily Sharpe
    (1.21 vs 1.14); on Saturday it was 0.87 vs 1.14.
  - Pairwise correlations of the daily series, which the redundancy check reads, move by
    0.001 or less (macd ~ mean reversion 0.54, macd ~ momentum 0.78, mean reversion ~
    momentum 0.62).
  - A still holds the Saturday submission (`bench_resims_2026-11-14`, pre-fix numbers,
    not applied because review mode is `off`). The rerun was not posted. The timed run on
    Sat 2026-11-21 posts the first post-fix submission. Whether a review started before
    then would read the Saturday one was not checked.
- [x] Dropped orders counted on real bars (2026-11-15, the 30-strategy run on the fixed
      engine with a counter around `SimulatedExecutionService.fill` and
      `SimulationExecutionEngine.execute`): 184 simulations, 883,119 orders handed to the
      fill service, 883,111 fills, 36 remainders carried to the next bar by the 5% volume
      cap, 8 orders with no bar when they came due, all TLT (42% of timestamps without a
      bar). 8 in 883,119 is not material: no code change, no R-number. It does become
      material if a fill delay is ever switched on (`latency_bars=1`, which
      `fill_model.py` calls the realistic setting): every order would then wait one
      timestamp, and for DIA 83% of timestamps have no bar. Before that switch, the fill
      service has to keep such an order open the way the platform broker does.
      The same run repeated the first post-fix run exactly (all 30 strategies: verdict,
      Sharpe, trades, pass rate, spread, return, drawdown; same funnel).
- [x] R7: more sparse-bars fixtures (the new test file is the first). The synthetic bars
      of the R1 harness have a bar for every symbol at every timestamp, so they could not
      show this; whether any other simulator test has a gap was not checked.
      **Built 2026-11-22** (branch `research/r7-test-hardening`):
      `tests/research/test_sparse_bars_on_real_runs.py`, five tests. The first file pins
      the engine on a hand-built eight-bar timeline; this one asks the same of the whole
      path (bars on disk, window loader, real runner, engine, recorded files).
      `seed_dataset(..., no_bar_on=...)` leaves a symbol's bar out on chosen days: two of
      three symbols each lack one day in five. One momentum strategy holds positions
      across the gaps, and every position row it records is checked against the bars:
      marked at the symbol's latest close, value and unrealized P&L to match, the same
      mark as the day before on a gap, equity equal to cash plus the marked positions,
      and no fill on a day its symbol has no bar. 4 mutations in `_mark_positions`, all
      caught, the R10 bug put back among them.

**Verify (met 2026-11-15 on the laptop run above):** on the 30-strategy run, sum of
squared session sums / sum of squared bar returns is between 0.85 and 1.35 for every
strategy that traded, and the rebuild with latest-close marks matches the simulator's
curve to the cent.

**R11 — The stress gate's shock check cannot be passed by a strategy that trades (found
2026-11-15 under R4; option (a) chosen and implemented 2026-11-15, commit `b6860b6b7`; merged as PR #183, deployed to A and B 2026-11-16 03:38 UTC (`7cf1c0ba1`)).**
Correction to the title, found while writing the tests: a strategy that earned more than
about 10% inside the window would have survived both one-bar shocks and reached 4 of 7.
The best real strategy earned 2.95%. A synthetic Sharpe-3 curve with 5% earned reaches
3 of 7. Evidence and per-scenario reasons are in the R4 stress note. In short: the pass rule counts seven scenarios and needs four; two of them
(× 2, × 3) cannot change Sharpe, one (sign change) fails every profitable strategy, two
(per-bar penalty, doubled losing bars) are written per bar and applied to five-minute
bars, and two (one-bar -5% / -10%) pass or fail on how long the window is. On real bars
the result is fixed by the sign of Sharpe: 2 of 7 or 1 of 7. Nothing downstream of
stress has ever received a strategy.
- None of the seven uses anything the earlier stages do not already have: each is a
  fixed function of the same bar returns (drawdown, return over the window, gains
  against losses, the sign of the mean). The trades do not change, so no scenario shows
  how the strategy would have acted in the shock.
- Fix options ((a) chosen 2026-11-15, see the first box below):
  - (a) Take the shock check out of the pass rule and keep its numbers in the report.
    The gate is then the cost re-simulations alone, which only means something after
    R12. Smallest change.
  - (b) Keep a shock check but rewrite it in units that do not depend on bar size or
    window length: a one-day crash judged against a loss or drawdown limit and not the
    sign of Sharpe; drop the sign change and the × 2 / × 3 from the count; leave the
    liquidity case to the cost re-simulations.
  - (c) Lower the bar to 2 of 7. Not recommended: every positive Sharpe then passes and
    every negative one fails, which the earlier stages already decided.
  - Later, either way: the stress test the gate's own docstring describes and defers
    (`stress_gate.py:24-26`), which changes the bars and re-simulates, so the strategy
    trades through the shock.
  - Recommended, and agreed 2026-11-15: (a) now, with the zero-trade and no-evidence
    cases below closed, then R12, then the bar-changing re-simulation as its own item
    (not scheduled).
- [x] Decide (a) / (b). **(a), agreed 2026-11-15.** What changed:
  - The pass rule is the cost re-simulations alone (`stress_gate.py`,
    `evaluate_stress_gate`). The shock scenarios still run on every strategy and their
    results stay on the verdict (`shock_summary`, `shock_survival_rate`) and in the
    stage's debug log, marked report only.
  - `min_shock_survival_rate` is removed from `StressGateConfig`, the YAML model and
    the hook. A YAML file that still sets it is rejected with a message; without that
    the key would have been ignored silently.
  - `cost_multipliers` may no longer be empty. With the shocks out of the rule, an empty
    list would be a gate that passes everything.
- [x] A strategy with no trades in a stress run fails the gate (or is reported as not
      evaluated), not passed on Sharpe 0.0. A cost run with zero trades does not count
      as survived; the reason reads "2x costs: no trades". A zero Sharpe with trades
      still meets a threshold of 0.0.
- [x] Missing evidence fails, or the stage raises, when the config asked for that
      evidence; the test that asserts the pass changes with it. Any requested multiplier
      without a result fails the strategy, even when the others survive. A missing shock
      curve stays a warning, because the shocks no longer decide anything.
- [x] Tests on curves of realistic size (five-minute bars, a 60-session window, Sharpe
      between -2 and 3): the gate passes some and fails some, and the survivors change
      when the inputs change (R7). `tests/research/pipeline/gates/test_stress_gate.py`:
      curves at Sharpe 0.5 / 1.5 / 2.3 all survive the same two scenarios, -0.5 / -2.0
      only the sign change, 3.0 adds the -5% bar; same curve with different cost results
      gives different verdicts. Stage-level cases (zero trades, a cost run that returns
      nothing, the removed key) are in `test_robustness_stages.py`. The old "steady"
      (Sharpe 110) and "fragile" fixtures are gone.
  - Checked: the two stress test files pass (43 tests), `tests/research/pipeline`,
    `validation` and `config` pass (337), ruff clean, mypy error count on the touched
    files unchanged (all in untouched lines of `research_hooks.py`). The full suite
    passed later the same day on R11 + R12 together (5,396 passed, 5 skipped).
- [x] Rerun the 30-strategy real-bars run and record what reaches overfitting. That stage
      has never run on real data. Done 2026-11-15 on the R11 code (before the 1 basis
      point cost and before the regime gate went report-only; same bars and harness as
      the post-R10 run; 2,505 s, slower because tests ran beside it).
  - Funnel: 30 → 30 → 4 → 2 → 2 → 2 (quality, walk-forward, Monte Carlo, regime, stress,
    overfitting). Post-R10 it was 30 → 30 → 4 → 2 → 0. First run with final survivors:
    c24 composite rule (Sharpe 2.34, 4,139 trades) and c06 mean reversion (1.53, 203
    trades).
  - Stress: both pass both cost re-simulations. Shocks: 2 of 7 each, reported only.

    | Strategy | Sharpe at 1× / 2× / 3× cost | Return at 1× / 2× / 3× |
    |---|---|---|
    | c24 composite rule | 2.34 / 2.28 / 2.23 | 2.95% / 2.88% / 2.82% |
    | c06 mean reversion | 1.527 / 1.525 / 1.522 | 0.23% / 0.23% / 0.23% |

    At the old cost, tripling it takes 0.11 off the best Sharpe. The cost test cannot
    fail anything until the base cost is real, which is R12 (in the next run).
  - Regime, still enforcing in this run, removed the same two as before (c25, c27).
  - Overfitting: both pass, numbers under R14.
  - Audit pass, same run: all 30 strategies sent through regime, stress and overfitting
    whatever the funnel decided (901 s). Stress passes 7 and fails 23.
    - Pass: seven of the eight profitable strategies. c26, which trades 820 times its
      capital, only just: Sharpe 0.71 → 0.44 → 0.12 at 1× / 2× / 3×.
    - Fail, cost: c22 (684 times its capital), 0.10 → -0.16 → -0.43. The one strategy
      the gate removes that the sign of its Sharpe had not.
    - Fail, no trades: the two factor strategies that never traded, reason "2x costs: no
      trades". Before R11 these passed on a Sharpe of 0.0.
    - Fail, already losing: the other 20, Sharpe at or below zero before any multiplier.
  - "Verify" below is met by the audit pass: strategies pass and fail, and the reasons
    differ by cause.

**Verify:** on the 30-strategy run at least one strategy passes stress and at least one
fails it, and each failure reason names a cause that differs between strategies.

**R12 — Research trades almost for free (found 2026-11-15 under R4, measured; 1 basis
point per trade agreed and implemented 2026-11-15, commit `bb2f09329`; merged as PR #183, deployed to A and B 2026-11-16 03:38 UTC (`7cf1c0ba1`); re-baseline
done).** Every research and bench simulation is built by
`build_platform_execution_service` (`execution/clients/simulated_broker_client.py:47-59`):
zero commission, and slippage of 25 basis points × the order's share of that bar's
volume (`volume_share_slippage_model.py:23`, `:58-62`). Orders are capped at 5% of the
bar, so the most any fill pays is 1.25 basis points. There is no bid-ask spread on this
path: the spread estimate at `:64-75` is used only when a bar has no volume.
- Measured on the 28 traded strategies of the post-R10 run (each fill's price against its
  bar's close; every fill matched a bar): average cost per dollar traded 0.011 to 0.062
  basis points, largest single fill 1.24. The median order is 0.01% to 0.12% of the
  bar's volume. Total paid over the window: 0.000% to 0.505% of capital.

  | Strategy | Sharpe | Return | Traded (× capital) | Cost paid | Cost at 1 basis point per dollar traded |
  |---|---|---|---|---|---|
  | composite rule (best) | 2.34 | 2.95% | 126.9 | 0.075% | 1.27% |
  | composite rule | 0.71 | 1.15% | 820.2 | 0.505% | 8.20% |
  | momentum | 0.29 | 0.30% | 133.6 | 0.061% | 1.34% |
  | mean reversion | 1.53 | 0.23% | 2.4 | 0.000% | 0.02% |

  The last column is arithmetic for scale. What a realistic cost per trade is for these
  22 symbols was not established.
- What follows from it:
  - The stress gate's 2× and 3× multiply close to nothing (R4 stress note), so the cost
    check passes almost everything.
  - Sharpe, return and the bench score are all before any spread. Strategies that trade
    most are flattered most: `momentum_v1` on the bench made 20,097 trades in 63 sessions
    (`daily_turnover` 9.73 in the payload; its unit was not checked).
  - The share of volume is taken against IEX bars, which count IEX trades only, so it is
    larger than the share of the whole market. That pushes the other way; its size was
    not measured.
- The recorded slippage is always zero. `simulation_execution_engine.py:1219` writes
  `"slippage": 0.0` into every fill row; the cost is inside the fill price and nowhere
  else. All 4,139 fills of the best strategy show 0.0. Who reads that column was not
  traced.
- Calibration path, read 2026-11-15. `SlippageCalibrationService`
  (`research/calibration/services/slippage_calibration_service.py`) reads A's
  `fill_quality_metrics` rows and returns a snapshot that
  `VolumeShareSlippageModel.from_calibration_snapshot` (`:87-103`) turns into a model.
  Nothing outside `research/calibration/` calls either (searched `src/`), so research
  has never used a measured cost. As written it would not fix this: it divides the mean
  cost by an assumed order size of 2% of the bar (`calibration_snapshot.py:21`) to get
  the volume coefficient, and research orders are 0.01% to 0.12% of the bar, so the
  result still charges well under 1 basis point (arithmetic from its formula; the service
  was not run). The model has no cost that a small order pays, which is what a spread is.
- What A's paper fills say (read-only queries on A, 2026-11-15). Each row compares the
  fill price with the quote midpoint taken at submission (`execution_policy_engine.py:212`,
  `:247`), positive = cost. Two live strategies, 2026-10-19 to 2026-11-13, 2,628 fills,
  $4.08M traded, 2,628 of 2,634 submitted orders filled.
  - All fills: mean 5.65 basis points (standard error 1.57), median 0.62. The mean is
    not usable: 346 fills are more than 100 basis points from their reference and carry
    $2,790 of the $3,033 net.
  - Those 346 are a wrong reference price, not expensive fills. Eight symbols (UNH, HD,
    MA, V, ADBE, CRM, BKNG, COST) hold 311 of them, and the quote at submission was very
    wide on these fills (median half-spread 254 basis points against 4 for the rest). Example,
    HD on 2026-11-04: fills at 350.88 to 351.68 all afternoon, our own five-minute bars
    close at 350.5 to 351.9, and the reference alternates between about 340 and about
    351.5 from one order to the next. They split evenly four ways (buys above 109, buys
    below 78, sells above 73, sells below 86), so they add noise, not cost.
  - Fills whose quote was tight (half-spread under 10 basis points, where the midpoint
    can be trusted): 1,513 fills, $2.36M, all 22 symbols.

    | | Fills | Mean (bps) | Standard error | Median | Dollar-weighted |
    |---|---|---|---|---|---|
    | Half-spread under 2 bps | 845 | 0.47 | 0.05 | 0.49 | 0.87 |
    | 2 to 10 bps | 668 | 1.56 | 0.29 | 1.25 | 1.01 |
    | Both | 1,513 | 0.95 | 0.13 | 0.59 | 0.93 |

    Buys 0.97, sells 0.92. **About 1 basis point per trade**, against the 0.011 to 0.062
    research charges.
  - Limits of that number: paper fills (whether the broker's paper engine models impact
    was not checked; orders average $883 and $4,486); a median 99 seconds between
    submission and recorded fill, so each number includes price drift (which timestamp
    that is was not checked); four weeks, mostly the last two; picking tight-quote fills
    leans toward the liquid moments. Left out: `macd_crossover_v1` (29,717 replay rows
    from 2023 to 2024 with no fill, and 63 filled rows in October 2026 of untraced origin).
  - Side observation, traced 2026-11-15, not urgent: for those symbols the live quote
    midpoint on A is at times about 3% from the traded price. `get_latest_quotes` has one
    live caller, `ExecutionPolicyEngine._fetch_quote` (`execution_policy_engine.py:228`).
    The policy defaults to `passthrough` unless an intent carries its own
    (`run_order_submission_job.py:75-79`), and all 32,357 recorded rows are passthrough,
    where the midpoint only feeds recorded numbers (reference price, expected fill,
    adverse-fill flag: 37% of fills flagged). Order sizing reads last trade prices
    (`run_trading_evaluation_job.py:79-93`), a different source; our bars come from the
    same trades and matched the fills. So no order has been sized or priced from it.
    - [ ] Before any `LIMIT` or `TWAP` policy is switched on: the limit price is the
          midpoint ± an offset (`order_type_resolver.py:105-107`), so a midpoint 3% off
          would price the order 3% off. Guard it (for example fall back to the last
          trade when the quote is wider than a set number of basis points).
    - [ ] The fill-quality statistics for these symbols are not usable as recorded
          (adverse-fill rate, anything the simulation-vs-paper comparison or a future
          calibration reads). Fix the reference or filter on quote width where read.
- Break-even cost of the eight profitable strategies of the post-R10 run (return ÷
  dollars traded, trades held fixed; a re-simulation would differ):

  | Strategy | Sharpe | Return | Traded (× capital) | Break-even (bps per dollar traded) |
  |---|---|---|---|---|
  | c24 composite rule | 2.34 | 2.95% | 126.9 | 2.32 |
  | c06 mean reversion | 1.53 | 0.23% | 2.4 | 9.58 |
  | c25 composite rule | 0.99 | 1.02% | 50.8 | 2.01 |
  | c27 composite rule | 0.82 | 0.68% | 34.5 | 1.97 |
  | c26 composite rule | 0.71 | 1.15% | 820.2 | 0.14 |
  | c01 momentum | 0.29 | 0.30% | 133.6 | 0.22 |
  | c20 composite rule | 0.12 | 0.10% | 59.0 | 0.17 |
  | c22 composite rule | 0.10 | 0.10% | 684.3 | 0.01 |

  At 1 basis point four of the eight keep a profit. At 2, c24 keeps 0.4%, c25 is at
  zero, c27 is just under and c06 is untouched. At 3 only c06 is left. With a base of 1,
  the stress gate's 2× and 3× would separate these strategies, which they do not today.
- Reach: the same factory fills the platform backtest ("so both sides always fill
  identically"), so a change here goes through parity 5c and moves every score, the bench
  re-sims included. Real paper orders go to the broker. The on-deck shadow tier uses it
  too (traced, see "Reach" in the decision box below).
- [x] Read the calibration path and report what cost it would set from A's fills. Done
      2026-11-15, above.
- [x] Decide the cost assumption: a spread per trade (flat, or per symbol) on top of the
      volume term, and where the number comes from. **1 basis point per trade, flat,
      agreed 2026-11-15**, from the tight-quote fills above. Implemented (commit
      `bb2f09329`):
  - `VolumeShareSlippageConfig.half_spread_bps`, default 1
    (`research/simulation/models/volume_share_slippage_model.py`). A fill now costs
    1 basis point plus the volume term. The no-volume fallback (floor 5) is unchanged.
  - The number is the config's default, not an argument at the factory, so the three
    places that build the model (the factory, `cache_key_builder.py:38`, the calibration
    path) agree, and a new one cannot go back to free trading by omission.
  - It is in `config_summary()`, which the result cache hashes, so results simulated at
    the old cost are not reused.
  - The stress gate needs no change: its multipliers scale the whole distance from the
    bar close, so 2× and 3× now test 2 and 3 basis points plus the volume term (tested).
  - Reach, confirmed by reading: `build_platform_execution_service` is called by
    research (`build_simulation_context.py:124`), platform replay
    (`runtime_hooks.py:141`) and the on-deck shadow tier (`shadow_fill_service.py:73`,
    `:74`, `:94`). **On deploy, `macd_crossover_v1`'s shadow fills on A cost 1 basis
    point more per trade from that day**, so its on-deck record has a step there. The
    bench re-sims on B change with it. Real paper orders are untouched.
- [ ] Write the slippage actually charged into the fill rows. Not done with the 1 bp
      change. `Fill` has no slippage field; its `metadata` is copied onward at
      `broker_order_mapper.py:97` (`meta=fill.metadata`), so carrying it there may also
      change what A stores for fills; that path was not traced. Decide where it should
      live first.
- [x] Re-run the stress cost re-simulations on the 30-strategy run with the new costs and
      record how many survive 2× and 3×. Done 2026-11-15 (code as committed in `1ca8c33e1`: 1 basis
      point, regime report-only; same bars and harness as the R11 rerun; funnel 1,289 s,
      audit pass 752 s). Of all 30: 3 survive 2× (c24, c06, c27), 1 survives 3× (c06).
      The gate passes 3 of 30 (old cost: 7 of 30).
  - Funnel: 30 → 30 → 2 → 2 → 2 → 2 (old cost: 30 → 30 → 4 → 2 → 2 → 2). Same two final
    survivors. c25 and c27 no longer pass Monte Carlo (pass rates 0.61 → 0.51 and
    0.60 → 0.54 against 0.60).
  - The eight strategies that were profitable at the old cost; four still are:

    | Strategy | Sharpe, old → 1 bp | Return, old → 1 bp | Sharpe at 2× / 3× | Stress |
    |---|---|---|---|---|
    | c24 composite rule | 2.34 → 1.34 | 2.95% → 1.67% | 0.28 / -0.82 | pass (1 of 2) |
    | c06 mean reversion | 1.53 → 1.37 | 0.23% → 0.21% | 1.21 / 1.05 | pass (2 of 2) |
    | c25 composite rule | 0.99 → 0.45 | 1.02% → 0.45% | -0.06 / -0.53 | fail |
    | c27 composite rule | 0.82 → 0.40 | 0.68% → 0.32% | 0.01 / -0.39 | pass (1 of 2, by 0.01) |
    | c26 composite rule | 0.71 → -4.12 | 1.15% → -6.83% | -9.26 / -14.32 | fail |
    | c01 momentum | 0.29 → -0.85 | 0.30% → -0.98% | -2.10 / -3.31 | fail |
    | c20 composite rule | 0.12 → -0.50 | 0.10% → -0.53% | -1.10 / -1.69 | fail |
    | c22 composite rule | 0.10 → -3.98 | 0.10% → -6.58% | -8.24 / -12.56 | fail |

  - The break-even table above predicted this from the old run's trades: c24 at 2.32
    basis points (re-simulated: still positive at 2, negative at 3), c25 at 2.01 and c27
    at 1.97 (re-simulated at 2: -0.06 and 0.01), c26 / c01 / c20 / c22 under 0.25 (all
    negative at 1). c24's return fell by 1.28 points against 1.27 predicted (126.9 times
    capital at 1 basis point), which is the "Verify" line's second half.
  - c06 trades 203 times and loses 0.02 points of return; c24 trades 4,139 times and
    loses 1.28. At the old cost the stress gate could not tell these two apart.
  - Regime, report-only for the first time in a real run: nobody eliminated, findings
    recorded for 28 of 30 (none for c24 and c06). Overfitting: under R14.
- [x] Re-baseline: the 30-strategy run and the bench re-sim, before / after, in the
      results log. The 30-strategy half is the box above (section 5's table is laid out
      for the generator baseline, so the numbers stay here). Bench re-sim, done
      2026-11-16 03:40 UTC on B at `7cf1c0ba1`: `worker bench-resim --as-of 2026-11-14
      --run-id bench_resims_2026-11-14_r12 --no-pull --no-publish` (nothing posted to A;
      payload `artifacts/worker/bench_resims/bench_resims_2026-11-14_r12.json`, log
      `~/rehearsals/bench-resim-r12-2026-11-15.log`). Before is
      `bench_resims_2026-11-14_r10` at `b3b82ee67`. Same window (2026-08-17 to
      2026-11-14), same dataset (`raw_bars_20261114T041002Z_c2faf2e7`), 63 daily returns.

  | Strategy | Sharpe | Return | Max drawdown | Score | Trades | Traded per day (× capital) |
  |---|---|---|---|---|---|---|
  | `macd_crossover_v1` | 1.21 → 0.51 | 1.70% → 0.70% | -2.24% → -2.50% | 1.863 → 1.559 | 2,704 → 2,704 | 1.64 |
  | `mean_reversion_v1` | -0.19 → -0.66 | -0.32% → -1.01% | -2.71% → -2.87% | 1.303 → 1.096 | 2,646 → 2,648 | 1.14 |
  | `momentum_v1` | -1.23 → -5.54 | -1.82% → -7.79% | -3.55% → -7.82% | 0.943 → 0.750 | 20,097 → 20,015 | 9.73 |

  - The falls match the cost: traded per day × 63 sessions × 1 basis point is 1.03, 0.72
    and 6.13 points; returns fell 1.00, 0.70 and 5.97.
  - Order of the three is unchanged on Sharpe and on score. Daily returns before and
    after correlate at 0.9992 or more: the same trades, each a little worse.
  - `macd_crossover_v1`, on deck, is the only one still positive. `momentum_v1` and
    `mean_reversion_v1` are the two trading on A's paper account.
  - Not checked: how the re-sim's turnover for `momentum_v1` (9.7 times capital a day)
    compares with what it trades on A. A's fills for both live strategies together were
    $4.08M over four weeks.
  - A still holds the Saturday submission (pre-R10, old cost). The timed run on Sat
    2026-11-21 posts the first one at the new cost.

**Verify:** the fill rows' slippage sums to the difference between fill prices and bar
closes, and the cost of the best strategy in the table is within the range the chosen
assumption implies.

**R13 — No stage checks parameter stability (found 2026-11-15 under R4; decided
2026-11-23: build now, report only; merged as PR #200, `30b143274`, on A and B 2026-11-24).**
The analyzer exists and is unreachable from the funnel (R4 note). A strategy tuned to
one exact setting, the commonest form of overfitting in a parameter sweep, is not
tested for it anywhere.
- [x] Decide: a neighbour check in the funnel (re-simulate each survivor with each
      parameter moved one step down and one step up, and require the result to hold),
      or leave it out and say so in the funnel's description. Cost of the first: two
      simulations per parameter per survivor, on survivors only.
      **Decided by the user 2026-11-23: "Build now, report-only"**, and on what is
      moved: **"Every setting, one at a time"**. What the baseline rerun added to the
      question: the overfitting gate's parameter-fragility input was empty for all
      eight survivors.
- [x] If built: judge on the level of the neighbours' Sharpe against the strategy's own,
      not on the analyzer's current score, which ignores the level. Built so: a
      neighbour holds when it traded and its Sharpe is at least half the strategy's
      own over the same days and at least 0.0; a setting is fragile when none of its
      neighbours that were run holds (`gates/neighbour_gate.py`). The old analyzer is
      not used and is still unreachable.
- [x] The neighbours (`gates/parameter_neighbours.py`). Found on reading the generator:
      the values research draws a setting from cannot be the step (a momentum lookback
      is drawn from 10 or 60 bars), so the move has a rule of its own. A window or
      lookback moves by 20% of its value, one bar at least; a number with a declared
      range by 10% of the range (a threshold of 0.0 has no share of itself to move by);
      a number with no declared range by 20% of its value. A neighbour that cannot be
      built is kept with the reason and not run: outside the registry's range, refused
      by the strategy's own validation, or no scale. The four plain families have 2 to
      10 settings (factor-based 10). A composite declares none: its settings are its
      indicators' parameters and the lines its rules and filters draw, 1 to 6 of them;
      the aggregator's thresholds are wiring and are not moved (they sit just under the
      rules' fixed confidences: moved up by a fifth, the strategy never trades). A test
      holds every number of all 652 templates to be a setting or named as wiring.
- [x] The stage (`stages/neighbour_stage.py`), the gate report's `neighbours` section,
      and the hook: a seventh stage, `parameter_neighbours`, between stress and
      overfitting, **in the admission layout only**, report only. Each survivor's own
      run is Monte Carlo's, reused. A neighbour has its own content-hash id and is
      never run under the id of the strategy it came from (the runner stores a run's
      config under the run's strategy id and would overwrite it); it is never a
      survivor and never reaches governance. Its verdict is not handed to the
      overfitting gate as parameter fragility. Tests: 68 for the builder, the gate and
      the stage on a scripted runner; one for the report's section; four on the hook's
      admission pipeline; and one on the real runner, engine and database (each
      neighbour's run stored under its own id, each survivor's stored settings still
      its own).
      Estimated, not measured: about 64 simulations for the baseline's eight
      survivors, about 75 minutes at the baseline's 72 seconds a simulation.
- [x] Its first numbers: the next run on B (on the user's go-ahead). Record each
      survivor's neighbours in section 5 beside its holdout Sharpe, and the stage's
      real time and memory. The neighbours read the evaluation piece like the other
      gates, so by themselves they say nothing about the holdout months.
      **Read 2026-11-24 from the baseline run on B** (section 5, "The baseline with
      the neighbour check"): 54 neighbour simulations, 16 not built, 75 minutes
      (04:23 to 05:38 UTC, 1.39 minutes a simulation; the estimate was about 64 and 75
      minutes), the job's peak memory 2.515 GiB (84.3%) inside the stage. One finding
      on 8 survivors: momentum `ab29`'s `lookback` 60 -> 48 drops its Sharpe from
      1.53 to 0.20. The other seven hold on every neighbour run. Every survivor is
      negative on the holdout, the stable seven included, so on this run the check
      does not separate what held up later from what did not. 12 of the 16 not built
      sit at the edge of their declared range (the draws' short value lists put
      settings on the bounds); 4 are a zero with no range (the box below).
- [ ] Before `enforce`: the two thresholds (half the own Sharpe, a floor of 0.0) are
      the gate's defaults and have not been measured against anything. The regime
      gate's floor of -1.0 raised nothing on seven strategies that lose on bear days;
      read the neighbours' numbers, not the count of findings.
- [ ] Decide: the 90-day layout. It does not get the stage, so a job without the layout
      option runs what it ran. Its jobs run research every month of a long backtest,
      and what the stage would add to them was not worked out or asked.
- [ ] Decide: the experiment catalogue (`strategy_catalog_service.py`) lists one row for
      each strategy id with a run, so an experiment's strategies will include its
      neighbours (their runs carry the window role `neighbour`). Filter them out of
      that list, mark them, or leave them.
- [ ] A composite's rule line at 0.0 (the trend-following threshold variant) is not
      moved: no declared range and no scale. 880 neighbours across the pool's 652
      templates are left out for it. The components' own parameter bounds could give
      the scale; not read.
- [ ] Decide after the first numbers: whether the verdict becomes the overfitting gate's
      parameter-fragility input. It is kept out because that input moves a score the
      intelligence layer reads.

**R14 — Overfitting gate: read, never exercised (found 2026-11-15 under R4; measured,
then made report-only, merged PR #184, deployed 2026-11-16).** Confirmed by reading: two overlapping folds at most on today's window,
so both walk-forward indicators are statistics of two numbers; no term for the number of
strategies tried; the Monte Carlo evidence counted twice; a pass when evidence is thin;
regime buckets of any size counted. Not known: whether on real folds it separates
anything.
- [x] After R11, on the 30-strategy run: record each indicator and the score for every
      strategy that reaches the gate. First reading, 2026-11-15 (R11 rerun, two
      strategies reached it, both pass; a strategy fails above 0.6):

  | Indicator (weight) | c06 mean reversion | c24 composite rule |
  |---|---|---|
  | Score | 0.13 | 0.24 |
  | Drop from train to test Sharpe (0.30) | 0.00 | 0.23 |
  | Spread of test Sharpe across folds (0.20) | 0.09 | 0.39 |
  | Monte Carlo paths with Sharpe not above zero (0.20) | 0.22 | 0.15 |
  | Regime buckets without a positive Sharpe (0.15) | 0.27 | 0.20 |
  | Fewer than 10 trades (0.05) | no | no |
  | Return concentrated in the top 10% of bars (0.05) | 0.50 | 0.46 |
  | Parameter fragility (0.05) | missing | missing |

  - The scores reproduce by hand from the weights (the stored `regime_concentration`
    is the share of buckets *with* a positive Sharpe, 0.73 and 0.80; the score uses one
    minus it, `overfitting_analysis.py:71-74`).
  - What those two rows do not show: whether the gate can fail a bad strategy. Both had
    already passed five gates.
  - Audit pass, all 30 strategies (same run; walk-forward thresholds opened, so every
    strategy has fold evidence): 26 pass, 4 fail.

    | Group | Strategies | Pass | Scores |
    |---|---|---|---|
    | Sharpe above zero | 8 | 8 | 0.13 to 0.57 |
    | Never traded | 2 | 2 | 0.42 |
    | Sharpe below zero | 20 | 16 | 0.29 to 0.59 passing, 0.61 to 0.79 failing |

    - It passes 16 of 20 losing strategies, the worst of the run included (Sharpe -1.79,
      score 0.54), and both that never traded.
    - It fails no profitable strategy. c27 comes closest at 0.57: train Sharpe 2.69, test
      -0.22, the one case that looks like what the gate is for.
    - The four it fails are all losing strategies with the train-to-test drop at its
      maximum, and the drop is large because the train Sharpe in the denominator is near
      zero or negative: train 0.10 and test -0.98 reads as a drop of 11.18, train -0.24
      and test -1.78 as 6.36.
    - The drop is 0.00 for 22 of 30 and the fold spread is at its cap of 1.0 for 13 of
      30. Both are ratios over a mean of two fold Sharpes.
    - Reading: on this run the gate changes no outcome. Everything it fails had already
      failed earlier stages, and everything profitable passes. The score measures whether
      train and test agree, not whether the strategy is good, so one that loses steadily
      in both scores as not overfit. The two walk-forward indicators carry half the
      weight and are unstable near zero.
  - Same audit at 1 basis point (R12 run, 2026-11-15): 27 pass, 3 fail. It now fails
    one profitable strategy, c27 (Sharpe 0.40, score 0.57 → 0.61), the case named above
    as what the gate is for. It still passes 22 of the 24 losing strategies and both
    that never traded. c24's score rose from 0.24 to 0.43. In the funnel both survivors
    pass (0.15 and 0.43).
- [x] From that, decide what the gate should be. **Report only until longer history,
      agreed 2026-11-15** (user: "lets do your rec"). Implemented the same day on
      `research/r6-r2-validators`, not yet committed:
  - `OverfittingGateConfig.enforce`, default `False` (`overfitting_gate.py`). The score
    is computed as before; what the rule found is on the verdict as `findings`. With
    `enforce` off the strategy passes and `failure_reasons` is empty; with it on,
    behaviour is as before. Same shape as the regime gate (R15).
  - The verdict is now stored per strategy (`StageDiagnostics.overfitting_verdict`);
    before, only the score was kept, so a "would have failed" reason had nowhere to go.
  - The hook sets `enforce=False` explicitly; the YAML key is `enforce`. The stage's
    summary log line counts strategies with findings and says which mode.
  - The funnel that eliminates is now: quality filter, walk-forward, Monte Carlo, stress
    costs. Regime and overfitting report.
  - Checked: `tests/research/pipeline`, `config`, `validation` and the smoke test pass,
    ruff clean. Full suite not yet run with it.
- [x] R7: a test with two folds and Sharpes between -2 and 3. Done with the change:
      `tests/research/pipeline/gates/test_overfitting_gate.py`,
      `TestTwoFoldsRealisticSharpes`. A steady strategy is not flagged (score 0.14); a
      train-to-test collapse (2.9 → 0.1, 2.5 → -0.5) is (0.60); test better than train
      gives a drop of zero. Two tests pin the known weaknesses: a strategy that loses
      steadily in train and test is not flagged (0.25), and a train Sharpe near zero
      sends the drop to its maximum.
- [ ] Before `enforce` is switched on (package B, waits on longer history): a minimum
      number of folds before the two walk-forward indicators count; the train-to-test
      drop made safe for a train Sharpe near zero; a bar that rises with the number of
      candidates tried; the thin-evidence case failing; then re-measure on all strategies
      as on 2026-11-15.

**R15 — On a 60-session window the regime gate's verdict on a profitable strategy is
close to chance (found 2026-11-15 under R4, measured; option (a) agreed and implemented
2026-11-15, commit `1ca8c33e1`; merged as PR #183, deployed to A and B 2026-11-16 03:38 UTC (`7cf1c0ba1`)).** Evidence in the
R4 regime note: with labels dealt to random days the gate fails a Sharpe-2.34 strategy
48 times in 100. The cause is the window, not the rule's logic: a bucket of 18 or 19
sessions cannot support a Sharpe floor of -1.0. In the open-upstream runs so far regime
removed 2 of the 4 Monte Carlo survivors (post-R10 run) and 1 of 3 and 2 of 5 before
that.
- Fix options ((a) chosen 2026-11-15, see the first box below):
  - (a) Report only until the history is long enough: keep the per-label numbers on the
    verdict, take them out of the pass rule, as done for the stress shocks. Smallest
    change. The funnel is then quality, walk-forward, Monte Carlo, stress costs,
    overfitting.
  - (b) Keep it as a gate but judge against noise: fail only when the worst label is
    worse than the random-label control would give (for example worse than 95 of 100
    shuffles), or when the Sharpe is under the floor by more than its standard error.
    Answers the question the gate is for. Needs a fast version of the per-label
    analysis; the current service took hours for 2,800 evaluations.
  - (c) Longer history (item 5 of the order). With two years a label holds 100 or more
    sessions and the standard error falls to about 1.5. This is the root cause; (a) or
    (b) is what to do until then.
  - Recommended, and agreed 2026-11-15: (a) now, (b) when the history is there.
- [x] Decide (a) / (b). **(a), agreed 2026-11-15.** What changed:
  - `RegimeGateConfig.enforce`, default `False` (`regime_gate.py`). The rules run as
    before; what they found is on the verdict as `findings`. With `enforce` off the
    strategy passes and `failure_reasons` is empty; with it on, behaviour is as before.
  - A switch here, where R11 removed its setting: the rule is sound and lacks data, so
    turning it on again is the planned path. The default is off so a stage built without
    the flag does not gate on a short window by omission. The hook sets it off
    explicitly; the YAML key is `enforce`.
  - The stage's summary log line counts strategies with findings and says which mode.
  - Checked: `tests/research/pipeline`, `config` and the cost-model tests pass (323),
    ruff clean. The full suite passed on R11 + R12 before this change (5,396 passed) and
    has not been re-run with it.
- Before `enforce` is switched on (all open):
- [ ] A label needs a minimum number of sessions stated in sessions (about 100), and the
      verdict says how many sessions each judged label had.
- [ ] The -20% drawdown rule: drop it or restate it against the window's size.
- [x] R7: tests on five-minute curves over 60 sessions with Sharpe between -2 and 3,
      including one where random labels are the input.
      **Built 2026-11-22** (branch `research/r7-test-hardening`):
      `tests/research/pipeline/test_regime_stage_on_realistic_curves.py`, six tests on
      the real `RegimeStage` with the hook's thresholds, enforced. Six curves at Sharpe
      -2.0, -0.5, 0.5, 1.5, 2.3 and 3.0 over 60 sessions of 78 five-minute bars. The
      labels are dealt at random, twenty sessions to each of three trend labels and
      three volatility labels, so a finding against a good curve is chance and
      nothing else. What the tests hold: the same six curves keep two strategies under
      one deal and none under another; the two losing curves are found out under
      every one of ten deals; a Sharpe-2.3 curve draws a finding more often than not;
      report-only records the finding and keeps the strategy; asking 100 sessions of
      each label leaves nothing judged on 60 (the first box above). Measured: five
      curves at 2.3 under twenty deals each drew a finding in 70 of 100 judgments,
      between 10 and 17 of 20 for a single curve. The audit's 48 in 100 was one
      curve; the number moves with the curve and the conclusion does not: on 60
      sessions this gate cannot tell a good strategy from an unlucky label. 5
      mutations in `regime_gate.py`, all caught, the last only after a test was added
      for it: every losing curve trips the Sharpe floor first, so the
      profitable-regimes rule was never the one speaking, and the sixth test moves
      the floor away to hear it. Possible only once the label join was fast (R7,
      "Found while building R7"). About 10 seconds.
- [ ] Option (b), judging against shuffled labels, once the per-label analysis is fast
      enough. 2026-11-22: it is, since the join change under R7 (13.2 seconds a run
      to 0.6 on 60 sessions; a hundred shuffles is about a minute a strategy). Not
      designed.

**Verify:** on the 30-strategy run, a strategy's verdict under the real labels differs
from its verdict under shuffled labels more often than chance, or the gate does not
decide.

**Definition of done for any change under `research/simulation/`:** the research ↔
trading-cycle parity check from `portfolio-rotation-plan.md` 5c (re-sim vs platform
correlation ≥ 0.99 on the shared fixture) stays green. R1's bootstrap does not touch the
simulator; stochastic fills or any execution-model change would, and must re-run it.

**R16 — The "deployable" decision still rests on the measures the funnel now only reports
(found 2026-11-15 while investigating R5; measured, decided and implemented the same day,
merged PR #184).** After the
pipeline, the replay hook scores each survivor and seeds governance records for the ones
marked deployable (`research_hooks.py:328-335`). Deployable means the plain average of
four numbers is at least 0.55 (`candidate_ranking_service.py`, `_score_vector`):
walk-forward fold consistency, overfitting resistance, "regime robust" (1 or 0) and the
shock survival rate. The last three are the measures R14, R15 and R11 took out of the
funnel's pass rules: the shock rate was the same 2 of 7 for every profitable strategy,
the regime verdict on about 19 sessions per regime is close to chance, and the
overfitting score does not track quality. A missing number counts as 0.5
(`research_feature_vector_builder.py:29`), which is higher than the 0.29 a profitable
strategy gets for shocks and the 0 it gets when "regime robust" is false. By the formula,
with shocks at 0.29 and regime at 0 the other two would have to average 0.96, so the
decision probably turns on the regime flag. That last step is an inference.
**The inference was wrong (measured below): the regime input is never 0 or 1, it is
always 0.5.**
- [x] Measure: record the four inputs, the average and the deployable flag for every
      survivor of the real-bars run (the harness does not record them today).
      Measured 2026-11-15 on real bars (window 2026-08-15 to 2026-11-13, 30
      strategies, 1 bp costs, tree before the train-failed-fold change). The harness
      repeats the hook's own scoring calls. Two runs: the pipeline as it is, and
      "open upstream" (stage 1 and walk-forward made permissive so all 30 carry full
      evidence; in that run every fold counts as passed, so its walk-forward input is
      inflated and its flags are not what production would give).

      | Run | Survivor | Walk-forward | Overfitting | Regime | Shocks | Average | Deployable | Robustness score |
      |---|---|---|---|---|---|---|---|---|
      | As it is (30 → 2 → 1 → 1 → 1 → 1) | composite rule `5a748d50` | 0.17 | 0.57 | 0.50 | 0.29 | 0.38 | no | 0.34 |
      | Open upstream (30 → 30 → 2 → 2 → 2 → 2) | mean reversion `55442143` | 1.00 | 0.85 | 0.50 | 0.29 | 0.66 | yes | 0.65 |
      | Open upstream | composite rule `5a748d50` | 0.67 | 0.57 | 0.50 | 0.29 | 0.51 | no | 0.51 |

      What the numbers show:
      - **As the pipeline stands, research flags nothing deployable**, so it seeds no
        governance record on this window. The one survivor scores 0.38 against 0.55.
      - **The regime input is 0.50 in all 60 rows.** The hook gives the regime profile
        to the validation step but not to the scoring request
        (`research_hooks.py:269`), so the scorer reads it as missing. It tells
        strategies apart by nothing and pulls every average toward 0.5.
      - **The shock input takes three values**: 0.14 or 0.29 for every strategy that
        trades, 0.57 for the two that never trade. It lowers every trading strategy by
        about the same amount and is highest for doing nothing.
      - So the flag is decided by the other two. With regime at 0.50 and shocks at
        0.14 to 0.29, walk-forward consistency plus overfitting resistance must reach
        1.41 to 1.56 out of 2.
      - **The formula never looks at whether the strategy makes money.** In the open
        run 15 of 30 are flagged, including strategies with a full-window Sharpe near
        -4 and the two that never traded (0.69, the highest averages in the table).
        Production does not reach those rows, because only funnel survivors are
        scored; the flag relies on the funnel for that entirely.
      - **Less evidence scores higher (R5, now measured).** In the as-it-is run the 28
        strategies that never reached walk-forward would score 0.46 to 0.52, above
        the real survivor's 0.38, and the two that never traded get the highest
        robustness score (0.55 against the survivor's 0.34).
      - Robustness score: with five components supplied the weights are walk-forward
        0.35, Monte Carlo 0.24, regime 0.24, shocks 0.12, overfitting 0.06. The three
        report-only ones carry 0.41 and, for the survivors, sit at 0.13 to 0.17
        (regime) and 0.29 (shocks). On walk-forward and Monte Carlo alone (0.6 / 0.4)
        the three rows above read 0.39, 0.90 and 0.69 in place of 0.34, 0.65 and 0.51.
      - The train-failed-fold change does not move these numbers: no strategy that
        reached walk-forward failed a train filter in either run (4 folds as it is,
        60 with permissive filters, which cannot fail). How often it happens on real
        bars with real filters is still a sample of 4.
      - Mean reversion `55442143` has a full-window Sharpe of 1.37 and never reaches
        walk-forward in the real pipeline: its Sharpe on stage 1's 45-day selection
        window is 0.04. Noted, not acted on; it is one strategy on one window.
      Outputs: session scratchpad `out_r16/r16_before_d2_real_{hook_as_is,open_upstream}.json`.
- [x] Decide with R5 what "deployable" should rest on while those three measures are
      report-only.
      Decided by the user 2026-11-15: **trusted evidence only**. Implemented the same
      day (merged PR #184) through the same `EvidencePolicy` as R5:
      - Deployability = plain average of walk-forward consistency and Monte Carlo
        stability (was: walk-forward, overfitting, regime, shocks). Threshold still
        0.55.
      - Robustness score = 0.6 x walk-forward + 0.4 x Monte Carlo (their old weights,
        0.30 and 0.20, rescaled). Ranking composite = 0.625 x robustness score + 0.375
        x walk-forward.
      - Regime, shocks, overfitting and parameter stability are still computed, stored
        and listed, with weight 0. Tests check that moving them from worst to best
        moves no deciding score.
      - To give a measure weight again, add it to `DEFAULT_EVIDENCE_POLICY.deciding`
        in the change that sets its gate's `enforce=True`. A smoke test
        (`test_report_only_gates_do_not_feed_the_deciding_scores`) fails if the hook's
        gates and the policy disagree.
      - On the measured window the three table rows above become: survivor as it is
        0.45 (was 0.38), not deployable; open-upstream mean reversion 0.88 (was 0.66),
        deployable; open-upstream composite rule 0.70 (was 0.51), deployable. The last
        one changes flag, in a run whose walk-forward input is inflated by permissive
        filters. In the real pipeline no outcome changes.
      - **Confirmed by a second real-bars run 2026-11-15** (same window and 30
        strategies, source frozen after the change; full suite passing). As it is:
        funnel unchanged (30 → 2 → 1 → 1 → 1 → 1); the survivor reads deployability
        0.45 and robustness 0.39, not deployable; the other 29 are not scored (before,
        28 of them would have read 0.46 to 0.52, above the survivor). Open upstream:
        funnel unchanged (30 → 30 → 2 → 2 → 2 → 2); the two survivors read 0.88 and
        0.70 (robustness 0.90 and 0.69), both deployable.
      - In the open run 17 of 30 rows are flagged (was 15), and it is a different set.
        No longer flagged: the two that never traded (0.50, were the highest at 0.69)
        and every row with a full-window Sharpe below -2. Flagged now: every row with
        Sharpe above -1.8 except three. It still includes losing strategies, because
        permissive filters put walk-forward at 1.00 for nearly every row, and with
        walk-forward at 1.00 a Monte Carlo share of 0.10 is enough to reach 0.55.
        Production does not reach those rows (only funnel survivors are scored, and
        the Monte Carlo gate has its own bar), but it is why the threshold box below
        matters. Outputs: session scratchpad
        `out_r16/r16_after_policy_real_{hook_as_is,open_upstream}.json`.
- [ ] Calibrate the 0.55 threshold. It was picked for the old four-input average and
      has never been checked against outcomes; with two inputs it means "walk-forward
      and Monte Carlo average at least 0.55" (for example 1 of 2 folds with no drop
      from train to test, which scores 0.50, plus a 0.60 Monte Carlo share lands
      exactly on it). Needs more survivors than one window gives: do it after
      package B.
- [ ] The hook does not give the regime profile to the scoring request
      (`research_hooks.py`, the `ResearchIntelligenceRequest` call), so the reported
      regime fields in the ranking are always the neutral 0.5. No effect on any
      deciding score while regime is report-only; fix before the regime gate is
      switched on, or sooner so the reports are true.

Consequence to know (follows from the rule, not a new decision): with under 75 days of
data only stage 1 runs, so no survivor has walk-forward or Monte Carlo evidence and
research seeds no governance record at all in that case. Before, such survivors were
scored on defaults. `scripts/analyze_validation.py`, which works from an equity curve
alone, likewise reports "not scored" and exits 1.

**R17 — Short warmups get no bars when a window starts on a Monday (found 2026-11-16
while testing the bar cache; not fixed; timing decided 2026-11-18).**

Decided 2026-11-18 (the user, asked with "before the long results", "after the first
long run" and "park it" as the choices): **R17 is fixed before the long run's results
are read**, as a small PR of its own with a before / after on identical bars, ahead of
the engine change, so the two result-changing changes are measured apart. Given with
the question: all three piece boundaries of the 24-month window are Mondays
(2024-11-18, 2025-08-18, 2026-05-18), so every piece starts in the broken case for a
warmup of one session or less. The size of the effect on a nine-month run is not
measured.

`SimulationWindowLoader` reaches back for warmup bars by calendar days: trading days
needed × 7/5, rounded up. The comment calls that conservative; it is not across a
weekend. A warmup of up to one session (78 bars) reaches back two calendar days, which
from a Monday is Saturday. Checked on generated sessions with the real loader:

| Window starts | Warmup 20 | 61 | 100 | 201 |
|---|---|---|---|---|
| Monday | 0 | 0 | 78 | 201 |
| Tuesday | 20 | 61 | 78 | 201 |
| Wednesday | 20 | 61 | 100 | 201 |

Effect: such a run starts with indicators not warmed up, so its first signals differ
from what the trading cycle would produce on the same bars (the runner's comment asks
for "same bars in, same signals out"). Walk-forward folds start every 15 days, so the
weekday varies from fold to fold. A day after a market holiday behaves the same way.
Size not measured on real runs. A fix changes results, so it gets a before / after on
identical bars like R10.

**Measured 2026-11-18 on the real 24-month dataset: R17 is wider than Monday starts.**
The loader's reach-back rule was applied to the bar timestamps of
`raw_bars_20261118T234501Z_043e50ad` (31 names, a copy on the laptop; nothing
simulated). Every session from 2024-11-18 was taken as a possible start (498 starts,
15,438 start-and-name pairs), and "short" means the loader hands over fewer bars than
exist before the start.

- What a run asks for: `max(strategy warmup, 20)` (`simulation_runner.py`, the 20 is the
  sizer's volatility closes). By parameter range the hook's families ask for 20 to 61
  (momentum), 20 to 100 (mean reversion), about 20 to 101 (factor based), 20 to 201
  (moving-average crossover); composite not read. So most candidates ask for one
  session or less.
- The three piece starts (all Mondays): a warmup of 20 to 78 gets **no bars for any of
  the 31 names** at each of the three; 101 and 156 are short for all 31; 201 is short for
  11 to 20 of the 31.
- All starts, share of pairs handed fewer bars than exist:

  | Warmup | Mon | Tue | Wed | Thu | Fri | All | None at all | Mean bars missing |
  |---|---|---|---|---|---|---|---|---|
  | 20 | 100% | 13% | 2% | 2% | 2% | 23% | 21% | 4 |
  | 61 | 100% | 38% | 10% | 9% | 11% | 33% | 21% | 16 |
  | 78 | 100% | 79% | 18% | 14% | 18% | 46% | 21% | 22 |
  | 101 | 100% | 100% | 28% | 11% | 11% | 50% | 3% | 21 |
  | 156 | 100% | 100% | 86% | 28% | 26% | 68% | 3% | 52 |
  | 201 | 49% | 53% | 51% | 48% | 25% | 45% | 0% | 30 |

- Three causes, not one. (1) The weekend, as found. (2) A start after a market holiday:
  70% to 98% of pairs short. (3) **The rule assumes 78 bars per session, and on this feed
  only NVDA has them**: mean bars per session run from BA 34, CVX 39, JNJ 39, UNH 42,
  NFLX 43, V 46 up to AAPL 76, NVDA 78 (ingestion drops a five-minute bar unless all five
  minutes traded). On Tuesday to Friday starts a warmup of 61 is short for 49% of pairs
  among those six thin names against 5% among the 11 names with 70 or more.
- Many shortfalls are small (a name with 76 bars a session asked for 78 is two bars
  short). With a warmup of 78, 21% of pairs get nothing, 5% under half, 13% between
  half and all but five bars, 6% within five bars.
- What a short warmup does, read from the strategies: with fewer bars than it needs a
  strategy returns no signal, so it is silent at the start of the window until the
  bars have accumulated; the sizer's volatility measure starts on fewer closes too.
  How far results move is not measured (the second half of the box below).
- Script: `r17_count.py` in the 36f17a09 session scratchpad (may be cleared).

- [x] Measure: how many of the hook's runs start short, and how far their results move
      when the warmup is complete. First half done 2026-11-18 (above): counted on the
      real dataset for every possible start, not for the hook's own runs. Second half
      done 2026-11-18 (below).

**Before / after, 2026-11-18, identical bars** (laptop copy of
`raw_bars_20261118T234501Z_043e50ad`; the 20 names of the timeline's first step, read
from B's database; the hook's 30 candidates, seed, cash and fill settings; one
simulation each over the whole window, judged by the hook's stage 1 filter; old and
new run side by side in two processes). "Old" is the fix with its search replaced by
the old estimate; 100 windows on the real dataset compared against the committed
loader loaded as its own module gave no difference.

| | Four weeks from 2024-11-18 (19 sessions) | Selection piece, 2024-11-18 to 2025-08-17 (183 sessions) |
|---|---|---|
| Warmup handed, old | none for warmups of 20 to 61 (every name, every load); 46 to 100 of 100; 169 to 201 of 201 | the same |
| Warmup handed, fix | complete for every name on every load | the same |
| Candidates whose equity curve changed | 26 of 30 | 26 of 30 |
| Pass / fail flips at stage 1 | 1 (a mean reversion candidate, Sharpe 0.23 to 0.84, fail to pass) | 0 (8 pass both ways) |
| Change in Sharpe, absolute | median 0.20, largest 0.62 | median 0.014, largest 0.042 |
| Change in return | up to 0.33 points | up to 0.35 points |
| Sharpe ranking | rank correlation 0.982; 21 change rank, by up to 4 places; the top five are not the same five | 0.998; 7 change rank, by up to 2; the same top five |
| Run time, old / new | not comparable (the old run shared the machine with two others) | 863 s / 860 s, side by side |

- The four that do not change: the two moving-average crossovers (warmup 201, where the
  old reach was short for 6 of 40 name-loads only) and two factor-based candidates
  that never trade.
- **It is a first-session effect that is then carried.** On the nine-month run the gap
  between the two equity curves is, at the median over the 26, 9.8 basis points of
  equity at the end of day 1, 10.0 at day 21, 9.6 at the end (largest: 30, 31, 34);
  95% of the final gap is already there after day 1. Bar-by-bar returns still differ on
  nearly every later session, at a size that does not grow the gap; my reading, not
  traced, is that sizing follows current equity. So the cost of the bug is about ten
  basis points of return per window start, in either direction, and how much that
  matters depends on the window's length: a fifth of a Sharpe point at the median
  over four weeks, about a hundredth over nine months.
- Not measured: a 63-session window (the evaluation folds' length). It lies between
  the two measured lengths, and every fold start pays the effect once, so the fix
  matters more to the fold verdicts than the nine-month column suggests.
- The Sharpe levels of the four-week column (5 to 7 for many candidates) are an
  artefact of annualising 19 sessions; only the changes are to be read.
- Harness and outputs (session scratchpads, may be cleared): `test_zz_r17.py`,
  `run_r17.sh`, `compare_r17.py`, `r17_old_equiv.py`, `out_r17/` in the 36f17a09
  scratchpad.
- [x] Fix: reach back by sessions found, not by a calendar multiplier (read further
      until enough earlier bars exist or the dataset starts). After the 2026-11-18
      measurement this has to count **each name's own bars**, not sessions: a thin name
      needs more sessions than a full one for the same warmup.
      **Written and measured 2026-11-18 (before / after above); merged as PR #191
      (`b25fedc30`), on A and B 2026-11-19.**
  - What it does (`SimulationWindowLoader._warmup_read_start`): for each name it
    counts the bars before the window, starting from the old estimate and doubling the
    reach until the warmup is there or a fixed earliest date (2000-01-01) is reached,
    then reads the window once from that date. Counting builds no bar objects. The
    old trim to exactly the warmup asked for is unchanged, so a run whose warmup was
    already complete reads from the same date and gets the same bars as before.
  - Not chosen: a larger multiplier (still an estimate); stopping at the first stretch
    with no bars (a gap in a name's feed would end the search early).
  - A name whose history is shorter than the warmup is handed every earlier bar it
    has and the run starts. **Decided 2026-11-18 (the user, asked with "record it",
    "refuse the run" and "leave as is" as the choices): record it.** Built the same
    day: the window carries `warmup_shortfall_by_symbol` (name to bars
    missing), the runner logs `simulation.warmup_short` at warning level with the
    run, strategy, start date, warmup asked and the names, and
    `SimulationRunResult.warmup_shortfall_by_symbol` holds it. It does not occur on
    the 24-month window (all 31 names have 201 earlier bars at the three piece
    starts). Limit: nothing reads the field yet. No stage, funnel line or stored run
    row shows it; that belongs with the hook's layout change (R2), where a result is
    turned into evidence.
  - Tests: `tests/research/simulation/test_simulation_window_loader_warmup.py` (52
    cases on generated sessions: a Monday start, a start after Memorial Day, a
    30-bar-a-session name mid-week, a three-week gap in a name's history, a name whose
    history runs out, every start of five weeks against every warmup size). 41 of them
    fail on the old loader; the 11 that pass are cases it already handled (a warmup of
    201 on a Monday, bars inside the window, history that runs out, no warmup asked).
    The reuse tests' fake reader now records the count reads apart from the window
    reads; its assertions are unchanged. The shortfall record added five loader cases
    to that file and three runner cases to `test_simulation_warmup_resolution.py`
    (the run completes, the result and the log name the symbol and the bars missing). Full unit suite passes with the fix
    (`-m "not integration and not external and not alpaca"`, exit 0), and pre-commit
    passes on the three changed files.
  - On the real dataset (real loader, real Parquet reader, the laptop copy): at the
    three piece starts, warmups of 20 to 201, **all 31 names are handed the full
    warmup** (the old rule: none for 20 to 78). Cost of the counting: 45 to 73 count
    reads per load of 31 names, about 8 ms a name.
  - Seen, not examined: the same "sessions × 7/5" estimate sizes windows in
    `bench_hooks.py`, `rotation_simulator.py`, `rolling_raw_bars_service.py` and
    `alpaca_intraday_coverage_source.py` (the last adds seven days). They count
    sessions, not a name's bars, and may or may not have the same weakness.

**Step 0 follow-ups (trail the fixes above; do before Step 5):**
- Cache and identity hygiene: `SimulationResultCache` keys and the checkpoint identity
  disagree about what makes a run unique (seed in one, hardcoded `universe_version="v1"` in
  the other; neither knows a bootstrap spec). Fix in one place before R3 wiring and before
  the monthly job reuses cached runs. Add the git SHA or an engine version string to the
  cache key so a code change invalidates cached results **[7.10 #5]**.
- Research observability (pre-launch plan 2.3, unchecked): `run.mode`, `backtest.run_id`,
  `fixture`, `sim_timestamp` span/log attributes; heavy trace sampling for backtests; a
  worker/research-runs dashboard. The checkpoint metrics
  (`observability/metrics.py:1314-1321`) start firing once R3 lands. Known breakage to
  fix on the way: `research_pipeline.json` never loads (wrong folder and a
  `${DS_PROMETHEUS}` import variable) **[1.8 #1]**; research stage survivor counts are
  recorded as histograms and should be gauges **[1.8 #4, 7.10 #9]**; every duration
  histogram uses ms-scale default buckets for second-scale values, so research p95s read
  ~4.75 s regardless **[1.8 #7]**.
- Worker resource budget: one measured full pipeline run on B with peak memory and
  wall-clock recorded in section 5, and a memory cap in `infra/ops/worker_job.sh` before
  Step 5's timer (the runbook already warns research jobs are memory-hungry). The cap
  was built 2026-11-16 (merged PR #185; see "Package B investigation"); the measured run
  on B is still open.

**D1 — SIP bars: one feed everywhere, switched together (check now, switch later).**
The window B holds is IEX: the backfill cycle takes its feed from the same
`ALPACA_DATA_FEED` setting as live ingestion (`scheduler/cycles/run_market_backfill_cycle.py:270`,
`get_data_feed()`), A leaves it at the default `iex`, and `atp ingestion run-backfill` has no
feed flag. The 2026-11-06 backfill itself had no problems; the bars are just IEX-thin.
Measured over the 21 live sessions since 10/09 (audit `BAR_MISSING` rows): coverage is
94-100% for AAPL / NVDA / GOOGL / SPY / TSLA / META / AMZN / MSFT / AVGO / IWM / QQQ, 92%
for V / BKNG, 66-86% for AMD / UNH / MA / HD / ADBE / TLT, and 39-61% for CRM / COST / DIA.
It is a price-per-share effect (fewer prints on IEX for $500-$5,000 names), not a liquidity
effect, and the gaps cluster 11:00-15:00 ET. The universe machinery reads IEX too: the
screener hardcodes `feed="iex"` (`universe/providers/alpaca_screener_provider.py:205`) and
the daily bar source uses `get_data_feed()` (`alpaca_daily_bar_source.py:116`), so the
pool's dollar-volume scores are IEX volume (the 11/30 dry run removed CRM and DIA, the two
worst-coverage names).

**Rule (2026-11-08):** research, universe and live must read the same tape. Validating a
strategy on SIP bars and trading it on IEX bars scores signals it will never see live; a
SIP-ranked pool promotes names the live loop cannot follow; a SIP backfill under IEX daily
versions puts a seam in the rolling window on 10/09. So no half-measures:
- **One written exception (user, 2026-11-29: "Yes, for the screen only").** The signal
  screen may read SIP daily bars from 2016, because IEX's daily history is too short for
  it to tell an edge from luck (section 5, "The signal screen, library v2" and "The SIP
  check"). It does not break the reason for the rule: no simulation and no trading reads
  a daily history or the screen's result (checked in the code), a finding is a candidate
  that the pipeline confirms on the tape that is traded, and a finding on volume, which
  the two feeds see differently, waits for the switch. The feed is stored with the
  dataset and printed on the screen's report. Nothing else may read SIP before the
  switch below. Top board, "Signal screen, stage 2 on a longer history".
- The probe below has not been run (user, 2026-11-15), and SIP work waits until the
  other updates are done: the switch is mostly on the data provider's side, not in our
  code. Longer history for research (package B) is loaded on IEX and does not wait on it.
- [ ] Now, free, no data change: confirm the free tier serves SIP *historical* bars older
      than 15 minutes with a one-symbol, two-day backfill run with `ALPACA_DATA_FEED=sip`
      set on that command only (success = a validated version; a subscription error means
      the research side of a future switch is not free). Do **not** re-pull the window or
      touch the screener yet. Delete the test version afterwards.
- [ ] Through the paper soak: everything stays IEX. Live cannot be SIP without the paid
      plan (real-time), and the live feed decides the others. Step 0 (R1-R7) is
      feed-independent and proceeds now; Steps 1-2 run on IEX with every results-log row
      labelled `feed=iex` (they are relative comparisons on identical bars, so the
      conclusion survives a switch; only the absolute scores need a re-run).
- [ ] **Trigger (agreed 2026-11-08): the feed switch happens when a go-live date is set,
      at least six weeks before the first real dollar**, so the switch gets one full
      universe rotation, several weekly reviews and a re-baselined bench on SIP before real
      money, and the soak sessions after it are the ones that count as the clean record.
      Put the switch weekend on the deployment plan's calendar the day the date is set.
- [ ] If the go-live decision is the paid real-time SIP plan
      (`pre-launch-deployment-plan.md` §6, Algo Trader Plus, ~$99/mo as of 2026-11), flip
      in one weekend, all together: `ALPACA_DATA_FEED=sip` for the scheduler; make the
      screener's feed configurable and set it to SIP; re-pull the three backfill chunks
      (2026-08-01..08-31, 09-01..09-30, 10-01..10-08) on SIP and retire the IEX versions
      (confirm `bar_id`s do not collide); record `feed` in each version's `metadata_json`
      (add the field to `run_market_backfill_cycle` if missing). Then re-baseline: rerun
      Step 1 and the rotation dry run, and mark every results-log row with the feed, because
      coverage, volume levels (20-50× on SIP) and ranges all move for feed reasons alone.
- [ ] **Switch-weekend checklist (do all, in this order; by then the plumbing bugs are
      closed and these are plain to-dos).** The switch is a break in the *inputs*, not in
      the strategies: fills before it are real outcomes and keep their P&L; signals and
      evidence change. Price-driven signals barely move (closes differ by cents, gaps
      vanish); volume-driven rules move a lot (SIP volume is 20-50× IEX and smooth, so
      ratio rules fire at a different rate and absolute volume thresholds are simply wrong);
      every scorecard / re-sim / health reading before the switch was made on IEX inputs.
      1. [ ] **Tag everything with the feed** before the switch: `feed` on dataset
             versions (`metadata_json`), fills (`fills.metadata` or a column), portfolio
             scorecards, bench evaluations, worker result submissions. Nothing is compared
             across the seam by accident afterwards.
      2. [ ] **Re-pull the whole research window on SIP**, the live period since
             2026-10-09 included, not only the Aug-Oct backfill chunks (historical SIP is
             free). Re-sims and the bench then read one tape from day one. Keep the IEX
             versions (tagged) as the audit trail of what live actually saw.
      3. [ ] Flip `ALPACA_DATA_FEED=sip` for the scheduler; make the screener's feed
             configurable (`alpaca_screener_provider.py:205` hardcodes `iex`) and set it.
      4. [ ] **Re-baseline the same weekend:** rerun the bench re-sim on the SIP window and
             the rotation dry run; those become the backtest evidence of record. Forward
             evidence from the switch date onward is the record that counts for the Phase 5
             gate.
      5. [ ] **Freeze demotions / restart health windows** for the first two weeks after
             the switch (operator setting or a dated exemption), so no incumbent is demoted
             for a behaviour change that is really an input change. The bucket skew is
             expected: incumbents were partly selected for coping with IEX gaps; candidates
             rejected for trading COST / DIA into empty windows may come back on the first
             post-switch monthly run. That is the switch working, provided SIP-era
             candidates are never ranked against IEX-era incumbents on mixed evidence.
      6. [ ] **Re-derive volume thresholds** in the composite generator from the SIP
             distribution, or make them quantile-based so the feed level cannot matter
             (`_THRESHOLD_VARIANTS["ratio"]` and `_volume_confirm` in
             `composite_generation.py`). Rerun Step 1 so the results log has a `feed=sip`
             baseline next to the `feed=iex` one.
      7. [ ] Record the switch date here and in `pre-launch-deployment-plan.md` Phase 5;
             the scorecard's Data row gets a new SIP `SLA_BREACH` baseline (expected ≈ 0).
- [ ] If the go-live decision is to stay IEX: give the rotation scorer IEX coverage as a
      weighted input (not a hard gate), so thin names must earn a seat on merit, and accept
      the tilt toward lower-priced names and index ETFs that this implies.

**Verify:** the free-tier check is recorded here with the result; after any switch, no
rolling version mixes feeds (`metadata_json.feed` uniform across `source_versions`).

**D2 — Parquet integrity for research reads (not started).** The research engine, the
bench re-sim and the dataset pull all read the Parquet layer, and the study found four
ways it can hand them the wrong rows while every registry row still says `validated`
(the same shape as Findings 26 and 27 on the deployment side):
- [ ] Compaction in `platform_replay/ingestion_hooks.py` deletes fragments it failed to
      read: delete only what was read, raise or log on read errors **[6.5 #2]**. Data
      loss, do first.
- [ ] The reader ignores fragments once `data.parquet` exists: read each file, normalise
      with `_with_partition_columns`, then concat **[6.5 #1]**. Live appends after a
      compaction are invisible until this is fixed.
- [ ] The table checksum depends on chunk layout (confirmed): `sort_by` the key columns
      and `combine_chunks()` before hashing in `compute_checksum.py` **[6.5 #5]**. Until
      then a pull-side checksum comparison can fail on identical data, or pass on
      reordered data.
- [ ] Partition dates are UTC dates, not exchange dates **[6.5 #8]**: a 5-minute bar at
      19:55 ET lands on the next UTC day. Any window built from partition dates (not
      bar timestamps) is off by the after-hours tail. Decide whether the rolling window
      and the bench window read by timestamp (then this is cosmetic) or by partition.
- Not research-blocking, tracked in the backlog only: in-place `data.parquet` rewrite
  [6.5 #4], `_metadata.json` overwritten per cycle [6.5 #3], checksum verification never
  called on A [6.5 #6], small-file compaction [6.4], stale storage doc [6.5 #9].

**Verify:** a fixture with one unreadable fragment keeps every readable row after
compaction; a fixture with `data.parquet` plus a later fragment returns both; the same
table written in two chunk layouts hashes identically.

### Step 1 — Baseline measurement (started 2026-11-22; first job ran on B 2026-11-23, exit 0, numbers in section 5)

Note, 2026-11-16 (not a decision): this section was written 2026-11-06, before package B.
Its window (about 54 sessions, a 14-session holdout), its 22-symbol list and its pinned
rolling dataset describe the short window. Once package B is done the baseline would run
on the long window, the timeline's universes and the long dataset, so the boxes below need
rewriting then. What Step 1 waits on, read from this plan: R2 (through package B), and the
two conditions in the next paragraphs (the D1 check, which the user deferred 2026-11-15,
and the Finding 27 re-pull, which a newly built long dataset may replace). Whether those
two still apply is the user's call when Step 1 is reached. R17 is not named as a condition
anywhere; it changes results, so fixing it first avoids measuring the baseline twice.
R3, R7, R8 and R13 do not block Step 1.

Run the existing pipeline on the window B now holds and record the numbers, so the
generator change has a "before". Run it **after R1, R2 and the D1 check land** (and after the SIP re-pull if it
turns out free), or the baseline is scored by a vacuous Monte Carlo and leaky folds on thin
bars and has to be redone.

Also wait for the Finding 27 re-pull (`pre-launch-deployment-plan.md`): the 2026-11-12
bench dry run on B showed the rolling window is missing 8/31, 9/30 and 10/08 (each
backfill chunk's last session, dropped by a midnight-UTC `--end`), 10/09 (an empty daily
version) and runs thin on 10/12–10/14. Pin the baseline to the first rolling version
built after those sessions are back.

**Rewritten for the long window, 2026-11-22** (the evening of the admission rehearsal;
2026-11-23 UTC). The boxes of 2026-11-06 below this block are the short-window version
and are kept for the record; the last box here carries what is still wanted from them.

What changed under Step 1 since it was written:

- The six-stage pipeline with the admission layout runs only from the hook, inside a
  platform backtest. An experiment YAML cannot ask for that layout, and the hook's
  candidates are fixed in code (`_replay_strategy_set`): 36 random draws over five
  families in the full profile, seeded by the research month, so one research date
  always draws the same candidates.
- Cost, extrapolated from the rehearsal (9 candidates; piece 5 of the hook layout) and
  **not measured**: 652 nine-month simulations are about 14 hours for stage 1 alone, and
  at about 25 MiB of kept results a candidate about 16 GB, on a box whose job ceiling is
  3 GB. The 652-skeleton grid cannot run on B as the pipeline stands.

- [x] Which run is the baseline's first job. **Decided 2026-11-22 (the user): the full
      profile first**, the pipeline exactly as it exists (the rehearsal's fixture with
      `profile: full`, 36 candidates), no new pipeline code. The other two offered: build
      the 652-skeleton grid first (several changes before a first number), or a sized
      sample of the grid (one change, memory estimated over the ceiling at 50). The
      full-profile run is also the "measure first" box of the monthly job (section on
      the worker's month) and gives the measured numbers the grid run is sized from.
- [x] The fixture `fixtures/platform/replays/medium/research_admission_baseline.yaml`,
      on B. Written 2026-11-22: the rehearsal's replay, differing in name and profile
      alone (a test holds that, and the profile named in the file). Fixtures are built
      into the worker image and `worker run` has no profile override, so it ships by PR
      and deploy. **Merged as PR #195 (`e7f4ea8d2`), on A and B 2026-11-23 04:20 UTC,
      checked:** both checkouts on that commit, B's worker image built from it and
      holding the fixture with `profile: full`.
- [x] The two conditions this section names, settled by the user before the run (the
      note at the top: "the user's call when Step 1 is reached"). Both **decided
      2026-11-22 (the user)**, asked one at a time:
      - The D1 check: **run on IEX now.** The baseline reads the 24-month IEX dataset
        and its results-log row is marked `feed=iex`; the probe stays deferred, and
        Step 1 is rerun at the SIP switch as the data section already says. Not taken:
        run the probe first (a SIP dataset would then have to be built), hold the
        baseline.
      - The Finding 27 re-pull: **replaced by the long dataset** for Step 1. The
        baseline reads the 24-month dataset (532 sessions, none missing but the two left
        out by name), not the rolling window. Finding 27 stays open in the deployment
        plan for the rolling window, which the weekly bench re-sims read. Not taken:
        query the seven named sessions first, wait for the re-pull.
- [x] The run on B through `worker_job.sh worker run`, memory sampled as in the
      rehearsal, on the user's go-ahead. Estimated 1.5 to 2.5 hours and a peak at 80 to
      85% of the ceiling; exit 137 means the ceiling was reached and is itself the
      result. **Started 2026-11-23 04:22:05 UTC** on the user's go-ahead, image
      `e7f4ea8d2`, ceiling 3,055 MB; files in
      `~/rehearsals/research_admission_baseline_20261123T042205Z/` on B. The job's
      reset wiped the rehearsal's 27 rows (their numbers are in hook layout piece 5).
      **Finished 06:06:54 UTC, exit 0:** 6,289 seconds (1 hour 45 minutes), peak
      2,493 MiB (82% of the ceiling) at 05:58:35, the end of the stress stage; nothing
      at error level in the log; the result uploaded under
      `artifacts/worker/research_admission_baseline/20261123T042212Z/`. Both estimates
      held. 30 candidates entered, 8 passed stage 1, no later stage dropped any of
      the 8, and all 8 lost money on the holdout. Recorded in section 5, "The first
      baseline": candidates entered, survivors per stage, clusters, the holdout report
      beside the evaluation numbers of the same survivors, wall-clock, peak memory
      and memory per kept candidate.
- [x] A job keeps what each stage said about each strategy. **Found 2026-11-22**, on
      trying to read what Monte Carlo and the two report-only gates said about the
      eight survivors: nothing had kept it. The result file had the funnel's counts.
      The database has no row for a gate's verdict. The job's log had no research
      line at all: the pipeline's modules took their logger from `logging.getLogger`,
      which has no handler in a job's process (only
      `observability/logging.py::get_logger` attaches one), so every INFO line was
      dropped. A report-only gate removes nobody, so what it finds shows in no count
      and reached no reader. **Decided 2026-11-22 (the user): "Fix it, then rerun".**
      **Built 2026-11-23 on `research/gate-report`** (not merged):
      - `research/pipeline/gate_report.py`: one record per strategy, from the stage
        results the run already holds. How far the strategy got, and for each stage
        it entered: the verdict and its reasons, the folds, the Monte Carlo paths
        and the nine-month record they were drawn from, and the regime, stress and
        overfitting verdicts with their findings and warnings. It reads and
        reports: no simulation, no row, no effect on the survivors. It is in the
        research step's summary as `gate_report`, beside `holdout_report`, under
        either window layout. A report that cannot be built says so and does not
        fail the step.
      - The nine modules under `research/pipeline/` and the hook take their logger
        from `get_logger`. Measured on the six-stage test pipeline run outside
        pytest, the same script before and after: 0 lines from the stages and the
        runner before, 33 after. The gate report adds one line per strategy that
        got past the first stage.
      - Seen in the tests' own run, and to be read on B: with no regime labels the
        regime gate judges nothing and passes everyone, and says so only in a
        warning that nothing kept. Whether the baseline's run had labels is one of
        the things the rerun will show.
      - Tests: the report's rules on stage results built by hand; the report of a
        real six-stage scripted run checked against that run (its entries for a
        stage count what the funnel counts); and through the hook with the real
        runner under both layouts. Research and application suites pass.
      - Not built: the runner's own lines (`step_started` and the like) carry their
        numbers as structured fields, which the log exporter keeps and the console
        line does not show.
- [x] The baseline rerun on B with the gate report. Merged as PR #198 (`869b21114`);
      B's checkout and worker image on it, checked 2026-11-23 21:29 UTC (A was still
      on `fce347f3b`, PR #197; the rerun does not touch A). **Started 21:30:15 UTC on
      the user's go-ahead, finished 23:12:16, exit 0:** 6,121 seconds, peak 2,567 MiB
      (84% of the ceiling), nothing at error level. It is the same run as the first:
      21 of the summary's 22 fields are equal, the holdout numbers among them, and the
      22nd is walk-forward's "entered" count (8, where the older image wrote 32). The
      log has 44 lines from the pipeline and the hook where the first run's had none.
      What Monte Carlo, the regime gate, the shocks and the overfitting gate said about
      the eight survivors is in section 5, "The baseline rerun with the gate report".
      The R13 decision was taken 2026-11-23 (build now, report only): see R13.
- **Moved to Step 1b (task 4) by the user, 2026-11-24:** the composite-grid baseline
  (the 2026-11-06 boxes: all 652 skeletons by `grid`, and `random` with
  `n_samples: 50`). Asked against running it here as written, and against dropping it.
  Why: Step 1b's audit asks what decides the run's shape (which candidates can never
  trade, what can be rejected without a simulation), and the run as written is about
  14 hours of stage 1 alone on B (652 simulations at the 79 seconds measured for a
  nine-month run; an estimate, not measured). With that, this step has no open box and
  closes with the baseline run of 2026-11-24.

The 2026-11-06 version:

- (superseded 2026-11-22, see above) Experiment YAML `experiments/research/baseline_composite_grid.yaml`: `composite_rule`
      via `grid` (all 652 skeletons), the 22-symbol A universe, dataset pinned to the rolling
      version B pulled (`raw_bars_20261107T005243Z_8097b17d` or newer), **search window**
      2026-08-03 → 2026-10-17 (~54 sessions), **holdout** 2026-10-20 → 2026-11-06
      (~14 sessions), `random_seed: 42`.
- (superseded 2026-11-22, see above) Run on B with `infra/ops/worker_job.sh research run-pipeline --config …` (one job at a
      time, lock respected) or on a laptop after `atp datasets pull --version <id>`.
      (2026-11-14: the CLI command that exists is `atp research run-experiment --config`;
      there is no `run-pipeline`.)
- Entry points (2026-11-14): the six-stage layout exists only as Python in
  `research_hooks.py`, which runs inside a platform backtest (the backtest creates its own
  universe version first, `platform_backtest_service.py:618-673`). This YAML therefore has
  to declare the six stages itself, or it will measure the older four-stage layout. B's
  `universe_versions` table is empty at rest (the worker reset clears it before every
  run), which is fine here: a YAML with a `symbols` list resolves in CUSTOM mode and needs
  no universe version.
- (superseded 2026-11-22, see above) Record in section 5: candidates generated / accepted / rejected / duplicates
      (`GenerationSummary`), survivors per gate, cluster count after dedup, best and
      median walk-forward score, best and median **holdout** Sharpe / return / drawdown of
      the top 10 by search score, wall-clock and peak memory.
- (superseded 2026-11-22, see above) Same run with `random` (`n_samples: 50`) so we know how much the pool alone buys.

**Verify:** the run completes end to end on B against pulled Parquet (no Alpaca call), the
summary JSON lands under `artifacts/worker/`, and the numbers are in section 5.

### Step 1b — Generation system review (audit and repairs done; G7, G10, tasks 4 and 5 open; added 2026-11-15)

**Status at a glance (2026-11-25).** The boxes below keep the full record; this table is
what is finished and what is not.

| Item | What it was | State |
|---|---|---|
| Task 1 | Read the 2026-11-23 baseline | ✅ done 2026-11-24 |
| Task 2 | The six-question audit | ✅ done 2026-11-24 |
| Task 3 | Decisions on G1 to G9 | ✅ done 2026-11-24 (G10 left for later by the user) |
| G1 + G2 | Month seed reaches the draw; refused draws redrawn | ✅ merged PR #203, on A and B |
| G3 | Momentum `measure: return` | ✅ merged PR #203, on A and B |
| G4 | Factor configs that can never buy refused | ✅ merged PR #203, on A and B |
| G5 | Composite templates repaired (pool 390, 384 distinct) | ✅ merged PR #203, on A and B |
| G6 | Cheap rejection before simulating | ✅ closed: covered by G3, G4, G5 |
| G7 | Nothing a run learns reaches the next draw | ⏳ open: folded into Step 2, closes when task 5 writes it in |
| G8 | Factor canonical form (PR #203); turnover and return per dollar traded (PR #204) | ✅ both parts merged, on A and B |
| G9 | Buy and hold of the names in force, report only | ✅ merged PR #204, on A and B; corporate actions loaded on B. **Open:** whether to enforce it (a gate or Step 2's fitness), taken with task 5; the first numbers are in section 5 (2026-11-25) |
| Run on B | Rows 1 to 6 + corporate actions | ✅ ran 2026-11-25, exit 0, section 5 |
| Planted controls (M1) | Does the pipeline find a known edge? | ⏳ **next**, top board "Planted controls, M1" (added 2026-11-25, before G10) |
| G10 | Which search method(s) | ⏳ open, decided after the controls |
| Task 5 | Revise or confirm Step 2's design | ⏳ open, with G10, G7 and G9's enforcement |
| Task 4 | The composite-grid baseline | ⏳ open; it is what Step 2's search is compared with (Step 2's **Verify**) |

Order from here: controls first (user, 2026-11-25), then G10 + task 5 and task 4 (their
order not decided), then Step 2's build.

User, 2026-11-15: "the strategy generation and structure of the generation system needs
overhauling/update"; not urgent, later in this sprint. What the plan had before this
section: a description of the generator (section 1), R9 (the evolutionary generator has no
selection) and Step 2, which changes one thing (a real search for composites) with a
design written on 2026-11-06 as "minimal, additive", before anything was audited. Nothing
reviewed the generation system's structure the way Step 0 reviewed the pipeline. This
section is that review. It comes before Step 2, because its findings may change Step 2's
design.

What is already measured (R4 / R12 runs, 2026-11-15, 30 candidates from the replay hook on
real bars): 2 of 30 never traded; 20 of 30 lost money at the old cost and 24 of 30 at
1 basis point; 2 survive the funnel. So most of the simulation budget goes on candidates
that were never viable.

**Task list (agreed with the user 2026-11-24).** In this order:

1. Read the baseline: why every survivor lost money on the holdout.
2. The audit: the six read-only boxes below. Started 2026-11-24.
3. Options for the user, in plain terms, one decision at a time, before any code. The
   design decisions about the search (what is generated, what is rejected before a
   simulation, what a run hands the next, which search method) are taken here.
4. The composite-grid baseline, in the shape tasks 1 to 3 give it (came from Step 1).
5. Revise Step 2's design or confirm it.

- [x] Task 1. Read the baseline of 2026-11-23 from its saved result files, no new run:
      30 entered, 8 passed stage 1, the five stages after it dropped none of the 8, and
      all 8 lost money on the holdout (median Sharpe 2.03 on evaluation, -1.60 on the
      holdout). Which of three readings holds: the holdout months were bad for
      everything (buy and hold of the same names over the same three windows would
      show it; no such number is in the results log); the 8 were the lucky ones of 30;
      or the gates after stage 1 do not tell strategies apart. Each leads somewhere
      else. Also: name the numbers Step 2 has to beat (for instance the median holdout
      Sharpe of the survivors, survivors per 100 candidates, simulation time per
      survivor).
      **Read 2026-11-24.** Buy and hold of the dataset's 31 names (equal weight,
      rebalanced daily, raw closes, no costs; `~/rehearsals/buy_and_hold.py` run in
      the worker image on B, output `~/rehearsals/buy_and_hold_20261124.txt`):
      selection 22.3% / Sharpe 1.20, evaluation 36.1% / 2.67 (folds 2.64, 0.71, 4.50),
      holdout -1.8% / -0.10. Its 30% one-day rule takes three jumps as corporate
      actions and counts them flat: NFLX 2025-11-17 -90.1% (the split), ORCL
      2025-09-10 +35.9% (likely a real move, so the benchmark is if anything low),
      MRVL 2026-06-02 +32.5% (not checked). The three readings: (a) the holdout was
      bad for everything: partly, the market was flat (-0.10) but the survivors'
      median is -1.60; (b) the 8 were the lucky ones of 30: supported, none of the 30
      beat buy and hold on selection (best 10.1% against 22.3%) and the survivors'
      median evaluation Sharpe 2.03 is below the market's 2.67; (c) the gates after
      stage 1 do not tell strategies apart: supported, they dropped none of the 8,
      and five of the 8 make under 0.35 bp a trade (G8). Opened from it: G9.
      Numbers Step 2 has to beat (from the 2026-11-23 baseline): median holdout
      Sharpe of the survivors -1.60, and buy and hold's -0.10; 8 survivors per 30
      candidates, about 4 behaviours (G8); median survivor evaluation Sharpe 2.03
      against buy and hold's 2.67. Simulation time per survivor: 20.8 minutes (the
      2026-11-24 run, seven stages: 9,984 s for 8 survivors of 30, 132 simulations).

Read-only audit first (task 2), then findings become boxes here, as in Step 0:

How the audit was done (2026-11-24): the code was read by a reading agent against these
six questions; then the claims that carry a finding were checked again by reading the
lines and by running the hook's own draw on the laptop (nothing written). Below, "run"
means that draw was run, "read" means the lines were read in the second pass, and
"reported" means the first pass said it and it was not checked again.

- [x] Map the system as built: `research/strategy_generation/` (engine, the three
      generators, `composite_generation.py`, the cache), who calls it (replay hook,
      `run-experiment`, the worker), and how many candidates each caller asks for and
      from which families.
      **Read 2026-11-24.** The engine (`strategy_generation_engine.py`) sends
      `composite_rule` to `composite_generation.py` and every other family to a
      generator (`generators/`: grid, random, evolutionary), and drops candidates with
      the same config hash within one call. Callers: the replay hook
      (`research_hooks.py`, `_replay_strategy_set`) asks by `random` for momentum 6,
      mean reversion 6, moving-average crossover 6, factor 8, composite 10 (2 each on
      smoke); the worker never calls generation, it runs a fixture that reaches the
      hook. Reported: `run-experiment` passes one base strategy with no method, so it
      falls back to grid, and only the `generate-strategies` CLI offers all three
      methods.
- [x] How the replay hook picks its candidates (30 on the full profile, 10 on smoke): which
      families, which parameters, whether the choice is fixed or varies run to run, and
      why two never trade.
      **Run 2026-11-24: the draw is the same every month.** The hook hands generation
      `{"n_samples": n}` and nothing else. The month seed
      (`random_seed=int(tick_date.strftime("%Y%m"))`) goes to the experiment and the
      simulations, not to the generator, whose own seed defaults to 42
      (`GenerationOptions.seed`). Drawn twice on the laptop: the same 30 ids both
      times, and they are the baseline's 30 ids one for one. With the month as the
      seed (202612, by hand) the draw gives 26 candidates and shares 2 with it.
      Why 36 draws give 30: a draw that breaks a rule of its family is thrown away and
      not drawn again, and a draw equal to an earlier one is dropped. Momentum 6 drawn,
      2 thrown away (`sell_below` above `buy_above`), 4 kept. Crossover 6 drawn, 3
      thrown away (short window not below long), 1 equal, 2 kept. With seed 202612
      crossover comes back with none of its 6.
      The two that never trade are the factor draws `0a2d5aed` and `8c07c0ec`: both
      have `buy_score_threshold` 1.0, the top of its range.
- [x] Parameter ranges per family against the bar size and window actually used
      (5-minute bars, about 60 sessions): which settings cannot produce a trade or can
      only produce very high turnover.
      **Read 2026-11-24** (the ranges themselves are reported; the lines named were
      read). Each family is drawn from two or three values a setting: momentum
      `lookback` {10, 60} and two thresholds {-0.1, 0, 0.1}; mean reversion `window`
      {10, 20, 100}, z thresholds {-4, -2, -0.5} and {0.5, 2, 4}; crossover `short`
      {10, 50}, `long` {10, 30, 200}; factor four windows, two thresholds and four
      weights {0, default, 1}. Windows are counted in 5-minute bars: 10 bars is 50
      minutes, 200 bars about two and a half sessions.
      - Momentum's thresholds are in dollars. `momentum()` is the price now less the
        price `lookback` bars ago (`strategy/indicators/momentum.py`), and the
        thresholds drawn are 10 cents either side of zero. The survivor is lookback
        60, buy above +0.10, sell below -0.10, and trades 234 times a day.
      - The factor family's scores are constants (momentum +1 or -1, mean reversion +1
        or -1 only past a z of 2, volume 1 / 0 / -0.5, volatility always -0.25 when
        there is any; `factor_based_strategy.py`). The settings drawn only weight
        them, so a draw can ask for a score the constants cannot reach, or weight all
        four at zero.
      - Reported, by reasoning from the code, not measured: mean reversion at a z of 4
        on a 10-bar window cannot be reached (the largest z ten values can give is
        2.85); at 0.5 it trades almost every bar.
- [x] What is known before simulating: can a cheap check (no trades possible, turnover
      above the research cap, duplicate of another candidate) reject a candidate without
      a simulation.
      **Read 2026-11-24: nothing of the kind exists today.** Before a simulation a
      candidate is checked against its family's schema and against the ids already
      drawn in the same call. Zero trades and turnover above the cap are found by
      stage 1, after the simulation. What a check could know without simulating, from
      the findings here: a threshold the indicator cannot reach; a factor draw whose
      weights cannot reach its threshold; two composites that differ only in a part
      that never acts.
- [x] Feedback: what a run leaves behind that the next run could use (scores, clusters,
      the bench's current members) and what uses it today (nothing, per section 1).
      **Read 2026-11-24: nothing feeds back.** A run leaves scores, clusters and
      governance rows; generation reads none of them. `StrategyGenerationCache` is
      built into the simulation context and nothing calls it. Reported: the
      evolutionary generator has no fitness and no selection (R9): each generation
      copies every parent and redraws each setting with probability 0.25 from the same
      short lists; a setting's `mutation_strategy` is declared and never read.
- [x] Structure: where a new family, a new operator or a new search method would plug in,
      and what would have to change in three places to do it.
      **Reported 2026-11-24, not checked again.** A new family: its registration
      with its settings, a schema, an implementation, and a count in the hook's
      candidate mix; the generators pick it up from the registration. A new search
      method: a generator class, a branch in the engine's method lookup, the CLI's
      choices, a branch of its own for composites (they do not go through the
      generators), and the hook's method name. A new mutation operator: one place in
      the evolutionary generator, which has no result to work from today.

Composites, read with the audit (2026-11-24). The 652 are counted again: 364 skeletons
with one rule (182 by `voting`, 182 by `weighted_score`) and 288 with two rules (144
`logical_and`, 144 `logical_or`). A skeleton is a whole config with nothing left to
draw: `grid` gives all 652, `random` shuffles them with the same default seed and takes
the first n. The baseline's three surviving composites are all "rule A or volume ratio
high": `logic_or_roc_20_v1_vol_r_10_hi`, `logic_or_roc_20_v2_vol_r_10_hi` and
`logic_or_z_20_v0_vol_r_30_hi`. The first two have the same numbers in every run.

**Findings (opened 2026-11-24), each a box.** Ticked = built and merged (or closed); G7
and G10 are still open. The status table at the top of this step summarises them.

- [x] G1. The candidates never change. The month seed does not reach generation, so
      every month's job draws the baseline's 30 again. A monthly job as built would
      test nothing new. The baseline fixture's header says the month changes the
      candidates drawn; it does not. This also changes what R2's "repeated attempts"
      box read (2026-11-24, "about 30 new candidates a month"): today it is the same
      30 each time. To decide in task 3: what should vary from month to month.
      **Decided by the user 2026-11-24 (task 3, with G2): repair it in this step,
      before the grid baseline.** Pass the month seed to generation, so each month
      draws a fresh set; the baseline of 2026-11-23 stays reproducible, its draw being
      seed 42. Asked against keeping one fixed set until Step 2, and against leaving
      both to Step 2. Not built; correct the fixture's header with it.
      **Corrected by the user 2026-11-24: reproducible by commit, not by seed.** G2's
      redraw, G4's rule and G5's template repair each change what seed 42 draws on new
      code, so the 2026-11-23 baseline is reproduced by running the commit it ran on
      (`38a9b2c63`, with its fixture, seed and dataset version), not by seed 42 on
      later code. Asked against keeping a legacy draw option in the code.
- [x] G2. Draws that break a family's rule are thrown away and not replaced, so a family
      returns fewer than asked: 4 of 6 momentum, 2 of 6 crossover, and with another
      seed none of 6 crossover. Crossover has three settings that pass its rule in all.
      **Decided by the user 2026-11-24 (with G1): repair it in this step, before the
      grid baseline.** Draw again until the family has the number asked for or has no
      setting left that passes its rule, and say in the summary which it was. Not built.
      **G1 + G2 built 2026-11-24 on `research/generation-repairs` (off main
      `4419c04cf`), merged as PR #203 (`fb0a8c8aa`).** The hook hands every family the research month
      as `seed` (`_replay_strategy_set(smoke, seed)`; the same `month_seed` the
      simulations use). The random generator draws without replacement: every
      combination listed once, shuffled by the seed, walked until `n_samples` distinct
      valid configs or the list is used up (`GenerationSummary.requested_count`,
      `exhausted`; the engine now also carries the generator's repeat count). The
      composite random draw walks the whole shuffled pool and stops at n (the same
      skeletons as the old slice while none is rejected). The orchestration service
      keeps one line per family on `PipelineRunResult.generation` and logs it
      (`Generation | <family> | asked | delivered | rejected | repeats | full count /
      ran out of valid settings`); the research summary carries it as `generation`.
      **Measured on the draw** (laptop, `draw_check.py`, months 2026-11 and 2026-12,
      before / after): before, both months drew the 2026-11-23 baseline's 30 ids
      exactly (momentum 4 of 6, crossover 2 of 6 with one repeat); after, 33 a month
      (momentum 6, mean reversion 6, crossover 3 of 6 and `exhausted`, factor 8,
      composites 10), November and December share 9 of 33 (crossover 3 of 3,
      momentum 4 of 6, mean reversion 2 of 6, factor 0 of 8, composites 0 of 10), and
      each shares 7 or 8 with the baseline. The small families cannot vary much
      (crossover has 3 valid settings, momentum 12), so they meet the same configs
      most months: worth knowing for R2's count of attempts. Tests: 16 new
      (`test_draw_without_replacement.py`, `test_research_draw_by_month.py`), two
      generation tests rewritten to the new contract, the two stub signatures in the
      stage smoke test, and `test_stage_gates_on_real_runs.py`'s three strategies
      pinned to the configs the old draw gave (gate tests should not move with the
      draw; with them pinned all six pass with every expected value unchanged).
      Mutation checks: seed not passed, caught (2 tests); no redraw, caught (3);
      repeats not dropped, not caught: no space today has two settings that make one
      config, so the generator's repeat check is unobservable until row 4's factor
      canonical form; its test goes with row 4. (Done in row 4:
      `test_two_draws_of_one_behaviour_are_one_candidate_and_a_repeat` fails without
      the check.)
- [x] G3. Momentum's thresholds are in dollars and are documented as a return. Ten cents
      is a different bar for a 20 dollar name and a 500 dollar one.
      **Decided by the user 2026-11-24 (task 3): a new setting, `measure`.** The
      momentum strategy takes `measure: price` (today's meaning, the default) or
      `measure: return` (`rate_of_change`, a fraction); the research draw uses
      `return`. Asked against switching the strategy to returns outright (existing ids
      would change meaning and the 2026-11-23 baseline would not reproduce) and against
      taking momentum out of the draw until Step 2. Read before asking: the change
      belongs in the strategy, not in `momentum()`, because composites use `momentum`
      and `rate_of_change` as two separate components (`mom_*`, `roc_*`); Box A's
      active `momentum_v1` has `config_json` `{}`, so its thresholds are 0.0, where
      price and return give the same signals, so it is unaffected. Open with it: the
      return thresholds the draw uses, to be sized from the dataset (the spread of
      `rate_of_change` at the drawn lookbacks on 5-minute bars), not picked by hand.
      The neighbour check (R13) has to treat `measure` as a choice, not a number.
      **Decided by the user 2026-11-24, building it:** the research grid for both
      thresholds is -0.02, -0.01, 0, 0.01, 0.02 (shared by lookbacks 10 and 60, as the
      resolver multiplies settings independently). Measured on the G5 bars
      (`rate_of_change`, 5-minute, March-April 2026, 31 names, ~88k values each): std
      0.0102 at lookback 10 and 0.0253 at 60; |change| reaches 0.01 on 15.5% / 57.8% of
      bars and 0.02 on 4.6% / 30.3%; the old grid's 0.1 on 0.06% / 0.66%. 30 valid
      configs (sell_below <= buy_above), was 12. Asked against three points (+-0.02, 0)
      and against bands per lookback. And, a knock-on: the declared range of both
      thresholds goes from +-0.1 to +-0.05, so R13's nudge (a tenth of the range) is
      0.01, one grid step, not 0.02. Asked against keeping +-0.1 and against +-0.02
      (the grid's edges would lose their outward neighbour).
      **Built 2026-11-24 on `research/generation-repairs`, merged as PR #203 (`fb0a8c8aa`).**
      `MomentumParameters.measure: Literal["price", "return"] = "price"`;
      `MomentumStrategy` reads `rate_of_change()` for return, `momentum()` for price.
      Ids: normalising fills defaults and ids hash the result, so a plain new field
      would have moved every momentum id; the schemas now have
      `omitted_at_default` (a setting left out of the canonical dict while it holds
      its default), momentum names `measure`. Checked: 25 momentum ids taken before
      the change (lookbacks 1, 5, 10, 60 by the old threshold grid, and `{}`, Box A's
      `momentum_v1`) are all unchanged; naming `measure: price` gives the same id. A
      price signal's params carry no `measure` either (they feed the signal id).
      `default_parameters` lists `measure` (every setting with its default); the
      normalised form leaves it out, and the registry tests now say which is which.
      `ParameterSpec.search_values`: the values research tries when they are not the
      ones min / max / default give; search only, validation never reads it. `measure`
      has `("return",)`, the thresholds the grid above; a stored config outside the
      grid or the range still loads with its id. `required_indicators` for momentum
      is `momentum, rate_of_change`. R13 already skips string settings: a return
      config's neighbours move lookback and the thresholds by one grid step and keep
      `measure: return`. The evolutionary generator's first member is still the plain
      default (a price config); it is not used by the hook. **Measured on the draw**
      (`draw_check.py`, 2026-11 and 2026-12): momentum delivers 6 a month, all
      `return`, 2 rejected by its rule each month; November and December share 0 of 6
      (4 of 6 after row 1). Tests: `test_momentum_measure.py` (14: the three pinned
      ids, naming the default, a return config is another, an unknown measure refused,
      the same 1% rise on a 20 and a 500 dollar name signals alike in returns and only
      on the dear name in price, a price signal has no `measure`, the research grid, the
      grid is not validation, R13's step and kept measure); the draw and neighbour
      tests moved to the new grid and range (values at 0.05 now sit on the range's edge,
      so they use 0.02); five registry tests read `omitted_at_default`. Mutation checks:
      the default kept in the hash, the strategy ignoring `measure`, price signals
      carrying it, the resolver ignoring `search_values`, and the draw not asking for
      return: each is caught. The full suite then failed five real-run tests (the
      cross-process artifact test, two hook smoke tests, the neighbour stage smoke
      test, the sparse-bars test): they ran "whatever the first momentum draw gives",
      which is now a return config, so their scenarios gave other signals or none. As
      row 1 did for the gate tests, the real-run tests now take fixed configs
      (`tests/research/real_run_support.PINNED_STRATEGIES`, the draw these tests were
      written against, with `parameter_space=None`) wherever they set the strategies
      themselves; the two that go through the hook's own draw keep it. All seven
      real-run files pass with their expected values unchanged.
- [x] G4. The factor family draws configs that cannot trade: both of the baseline's
      zero-trade candidates. Each costs a simulation to find out.
      **Decided by the user 2026-11-24 (task 3): a rule of the draw.** Read before
      asking (`factor_based_strategy.py`): the score is momentum +1 / -1 (sign only),
      mean reversion +1 at z <= -2 / -1 at z >= 2, volume +1 at ratio >= 1.5 / -0.5 at
      <= 0.5, volatility -0.25 whenever it is above zero; so the highest score a bar
      can give is `momentum_weight + mean_reversion_weight + volume_weight`, and a
      config whose `buy_score_threshold` is above that can never buy. The research
      draw treats that as breaking the family's rule, so under G2 it is drawn again.
      Not in `FactorBasedParameters`: hand-written configs and stored rows are not
      touched. Asked against a schema rule (stored rows that break it would fail to
      load) and against leaving it to stage 1 (about 2.5 minutes a month, the family
      returns 6 of 8). The check catches "can never buy" only; a reachable maximum
      still needs all three parts at their top on one bar. To confirm when built: the
      two zero-trade ids (`0a2d5aed`, `8c07c0ec`) fail it.
      **Built 2026-11-24 on `research/generation-repairs`, merged as PR #203 (`fb0a8c8aa`) (with G8's
      canonical form, row 4).** `research/strategy_generation/family_rules.py`,
      `research_form(type, params)`, applied by the random and grid draws before a
      config is made; other families pass through; schemas, stored rows and
      hand-written configs untouched (`0a2d`'s config still loads under its id).
      **Correction to the rule above, found on the real configs** (read from B's
      `run_manifests`): "the highest score is momentum + mean reversion + volume
      weights" does not catch `8c07` (momentum 1.0, volume 0.2, volatility 1.0: 1.2 >=
      1.0), yet it never traded. Volatility scores -0.25 whenever price moves and 0
      only on a window of identical closes, and when its window is no shorter than
      mean reversion's that window is flat too, z-score is undefined and there is no
      signal: so the flat score is reachable only when `volatility_window <
      mean_reversion_window`. `8c07` (100, 100) tops out at 0.95 and is refused; `0a2d`
      (all weights 0) at 0. The rule computes every reachable score the way the
      strategy does (same terms and order, so floats compare exactly), with the part
      scores read from the strategy's own scoring functions (a test checks they are
      all of them). Exact up to one floating-point corner, written in the code: z-score
      is undefined only at a std of exactly 0, and identical closes can leave float
      noise in one window's mean and not another's; it needs `volatility_window`
      identical closes in a row. **Measured:** the 2026-11 and 2026-12 draws refused 2
      and 3 (the same configs the old draw delivered and could never buy) and still
      delivered 8; the grid refuses 8,208 of 39,366.
- [x] G5. Composites that behave the same are counted and simulated as different. The
      template's name is part of the config, so of the id. Seen: two survivors with
      the same numbers in every run. Reported, by reasoning, not measured: the rule
      variants at 1.5 and 2.0 on a rate of change cannot fire (it is a fraction);
      with one rule, `voting` and `weighted_score` decide alike; the two "regime"
      filters (`sma_50 > 0`, `ema_50 > 0`) and the volatility filter (`< 5.0`, in
      dollars) pass nearly always. If all of that holds, far fewer than 652 behave
      differently. Measure it before task 4: it sets the size of the grid run.
      **Measured 2026-11-24** (laptop, read-only; all 652 `grid` skeletons evaluated on
      the same bars: every second 5-minute bar of April 2026, all 31 names, 21,316
      bars, each with its 300 bars of history; composites keep no state between bars,
      so bars can be sampled; script and output in B's `~/rehearsals/g5/`). Two
      composites "behave the same" when their direction is equal on every bar:
      - **324 distinct behaviours of 652** (326 with confidence counted too). By kind:
        one-rule threshold 240 -> 47, crossover 56 -> 39, comparison 68 -> 33,
        two-rule logic 288 -> 211. On 124 bars it was 291, so the count is near its
        limit for this month; one month only.
      - 56 never signal. The 80 with a rate-of-change rule at +-1.5 / +-2.0 act as 7
        behaviours (a fraction cannot move 150% in ten bars).
      - One-rule `voting` vs `weighted_score`: 78 pairs, all 78 identical.
      - Regime filters (`sma_50 > 0`, `ema_50 > 0`) passed 100.00% of 2,557,920
        checks (a price average is above zero); the volatility filter (`< 5.0`)
        98.1% of 1,278,960.
      - The baseline's two equal survivors (`logic_or_roc_20_v1_vol_r_10_hi`, `_v2_`)
        are one behaviour.
      - Seen with it: the threshold-at-zero momentum and z-score skeletons signal on
        about 99.6% of bars.
      **Decided by the user 2026-11-24 (task 3): repair the templates.** Fix the three
      causes where the skeletons are made (`composite_generation.py`): the regime
      filter compares price with its average, not the average with zero; the
      rate-of-change thresholds are sized as fractions (as G3); single-rule skeletons
      take one aggregator. Task 4's grid run is sized from the repaired pool, which is
      measured again with the same script before it. Asked against a behaviour check
      before simulating (sample-based, a pass each run; G6's ground) and against
      recording only.
      **Decided by the user 2026-11-24, building it:** the regime gate is one filter,
      `dist_50 > 0` (price minus its 50-bar SMA; a filter compares one indicator with a
      constant and there is no price-minus-EMA indicator, so the EMA variant is
      dropped); rate-of-change's two mean-reversion variants are 1.5 and 2 standard
      deviations of rate-of-change itself, per lookback, measured on the G5 bars
      (5-minute, March-April 2026, 31 names, ~88k values each): lookback 10, std
      0.0102, bands 0.015 / 0.020 (reached on 7.6% / 4.4% of bars); lookback 20, std
      0.0144, bands 0.022 / 0.029 (8.9% / 4.9%); today's +-1.5 / +-2.0 on 0% of bars.
      The per-name std runs 0.005 to 0.019 at lookback 10, so a fixed fraction is still
      a higher bar for a quiet name. Asked against one pair for both lookbacks and
      against dropping rate-of-change from mean reversion. **Recorded, left to Step 2
      (the user's choice):** `mom_*` and `dist_*` thresholds of +-1.5 / +-2.0 are in
      dollars (G3's problem in the composites), and the volatility filter
      `roll_std_20 < 5.0` is in dollars and passes 98.1%.
      **Built 2026-11-24 on `research/generation-repairs`, merged as PR #203 (`fb0a8c8aa`).** In
      `composite_generation.py`: `_ROC_MEAN_REVERSION_BANDS` and
      `_threshold_variants_for` (a rate-of-change lookback with no measured band is
      refused, not given the z-score variants), the regime list is `dist_50`, one-rule
      skeletons take `voting` only, and a skeleton gated by its own rule indicator is
      skipped. Pool **652 -> 437** (threshold 240 -> 87, crossover 56 -> 28, comparison
      68 -> 34, two-rule 288 unchanged). **Measured again** (same script, bars, stride
      2; 381 s): **384 distinct behaviours of 437** (386 with confidence), was 324 of
      652; by kind threshold 87 -> 78, crossover 28 -> 26, comparison 34 -> 33, two-rule
      288 -> 252; never signal 0 (was 56); regime gate passes 59.22% of 575,532 checks
      (was 100.00%); the volatility filter still 98.10%; the baseline's equal pair
      (`logic_or_roc_20_v1_vol_r_10_hi`, `_v2_`) now behaves differently. **Left
      over, found by the measure, exact by arithmetic, not by the data:** at threshold
      zero, momentum and rate-of-change of one lookback are one rule (a price is
      positive, so `p - p0 > 0` exactly when `p / p0 - 1 > 0`), and so are `z_20` and
      `dist_20` (z is distance over a positive std); `cmp_mom_N_vs_roc_N` compares
      dollars with a fraction and acts as the same rule. These make most of the 53
      repeats (largest group 3). Outside the three decided causes.
      **Removed after all, the user's go-ahead 2026-11-24 (own commit):** exact by
      arithmetic, so no behaviour can be lost on any bars (the research simulator sizes
      without the signal's confidence, so equal direction is equal trading). The
      at-zero rule is kept for the indicator in its own scale and not built for its
      dollar twin (`_SAME_SIGN_TWIN`: `mom_10` / `mom_20` give way to `roc_10` /
      `roc_20`, `dist_20` to `z_20`; `dist_50` keeps its, there is no `z_50`), and
      `cmp_mom_N_vs_roc_N` is not built. Pool **437 -> 390** (threshold 78, crossover
      28, comparison 32, two-rule 252). **Measured again:** 384 distinct of 390, the
      same 384 as before (none lost); 6 pairs left, again exact: `mom_10` against
      `mom_20` and `roc_10` against `roc_20` in crossover and in comparison (both are
      "price 20 bars ago above price 10 bars ago"), and a volume rule gated by
      `dist_50 > 0` against `logic_and_dist_50_v0_vol_r_N_hi` (a gate and an AND do
      the same there). Left as they are: 1.5% of the pool. Tests for it: the dollar
      twins have no at-zero rule and the scaled ones and `dist_50` keep theirs, no
      `mom_N` against `roc_N` comparison, and the arithmetic itself checked on the real
      indicator functions over 300 random walks of positive prices with flat stretches
      (z-score has no value where distance is exactly zero; the strict threshold gives
      no signal on either). Mutation checks: each removal undone alone is caught, and
      so is a twin check that ignores the window (it would drop `dist_50`'s rule). Tests:
      `test_composite_template_repairs.py` (10: pool size by kind, every regime gate
      reads price minus its average, no self-gating, one aggregator for one rule,
      rate-of-change bands, a missing band refused, other indicators unchanged, and on
      the real composite strategy: below its average the gate blocks a buy its ungated
      twin makes, above it lets one through, a 2% fall fires the mild band and a 1%
      fall does not); the neighbour test that needs a `weighted_score` composite builds
      one from a pool template. Mutation checks: each of the four repairs undone alone
      is caught (the regime one by its behaviour tests too).
- [x] G6. Nothing rejects a candidate before its simulation except the schema and an
      equal id (the fourth audit box).
      **Closed by the user 2026-11-24 (task 3): covered by G3, G4 and G5.** The exact
      cases are fixed where they are made: thresholds an indicator cannot reach (G3,
      G5's rate-of-change sizing), factor configs that cannot buy (G4, a rule of the
      draw), composites that behave the same (G5, repaired templates). Left over:
      predicting turnover above the cap from a signal pass on sampled bars; taken with
      G8 (the high-turnover survivors passed the cap), and a signal pre-pass is to be
      reconsidered in Step 2, where a search evaluates hundreds of candidates a run.
      Asked against building the pre-pass now and against moving the box to Step 2
      undecided.
- [ ] G7. Nothing a run learns reaches the next draw; the generation cache is built and
      never used (the fifth audit box, and R9).
      **Decided by the user 2026-11-24 (task 3): folded into Step 2.** G1's month seed
      ends the repetition; what is left is learning, which is Step 2's search. Taken in
      task 5 with the fitness question (which waits for G9's benchmark numbers); the
      cache is wired there (Step 2's "Bounds" line). Asked against wiring the cache now
      (small saving with fresh seeds) and against closing it. The box closes when
      task 5 has written it into Step 2.
- [x] G8. The baseline's eight survivors are about four behaviours: the factor survivor
      and the three composites are within a hair of one another on every window
      (evaluation return 17.8% to 18.5%), two of them equal. Five of the eight trade
      139 to 278 times a day.
      **Read 2026-11-24 from the 2026-11-24 baseline's stage 1 runs on B**
      (`simulation_runs` + `metrics_summary`, selection window, 183 sessions; same 30
      and same 8 as 2026-11-23). Return per trade = total return / trades (rough: no
      compounding or size): the five fast survivors trade 181 to 311 times a day and
      make 0.08 to 0.31 bp a trade after the 1 bp cost (composite `93a0` = `ce0a`
      0.31, `bf32` 0.16, factor `e7d4` 0.21, momentum `ab29` 0.08); the three slow ones
      trade 1.9 to 6.9 a day and make 2.9 to 7.7 bp (crossover `0cdb` 7.7, `bf6d` 2.9,
      mean reversion `8ac1` 5.4). The 10x notional cap (`RESEARCH_MAX_DAILY_TURNOVER`)
      does not see them: many small trades. Turnover itself is not stored; the filter
      computes it and drops it. Also found: factor `4fa1` and `8919` are one behaviour
      (only `mean_reversion_weight` 1.0, others 0; thresholds 1.0 / -1.0 and 0.5 /
      -0.1 pick the same bars of a score that can only be -1, 0, 1).
      **Corrected 2026-11-24, same session:** return per trade misleads here. Costs
      are charged on the notional traded and these strategies make many small trades,
      so dividing by the trade count makes the edge look thin. The 2026-11-23 gate
      report's stress stage (evaluation window, costs at 2x and 3x) shows four of the
      five fast survivors well positive at 3x (composites `ce0a` / `93a0` 13.3%,
      `bf32` 11.9%, factor `e7d4` 12.1%); only momentum `ab29` turns negative (2.4% at
      2x, -2.5% at 3x). Their weakness is G9 (18% to 19% against buy and hold's
      36.1%), not costs. A first decision, "edge per trade, report-only", was taken on
      my wrong reading and replaced.
      **Decided by the user 2026-11-24 (task 3), two parts:**
      - Store turnover and report net return per dollar traded, report-only: stage 1
        keeps the daily turnover its filter already computes (today dropped after the
        check) with the run's metrics, and the gate report shows each candidate's
        turnover against the 10x cap and its net return per dollar traded, next to
        the stress stage's 2x / 3x cost results. Nothing is eliminated by it. Asked
        against withdrawing the part (the stress stage covers cost sensitivity) and
        against keeping return per trade.
        **Found when building (2026-11-25): turnover was not dropped, only unread.**
        Every run's `TradeMetrics.daily_turnover` is computed and held on the run's
        result; no report showed it and no database column holds it. **Decided by the
        user 2026-11-25: the result file only** (as the holdout's numbers, 2026-11-20),
        no column. Asked against a migration for a number no code reads.
        **Built 2026-11-25 on `research/gate-report-benchmark`, merged as PR #204 (`1eccf3da9`) (row 6).**
        `notional_traded(trade_logs)` in `trade_metrics.py` (every fill's |quantity| x
        price; turnover now uses it, so the two share one measure of dollars traded);
        every `reference_run` in the gate report gains `daily_turnover`,
        `share_of_turnover_cap`, `notional_traded` and `net_return_per_dollar_traded_bp`
        ((last equity - first equity) / notional traded: net, since fills, slippage and
        commissions are in the equity); the report gains `turnover_cap` (the research
        filters' 10x, from the hook), and each strategy's log line the first stage's
        turnover and bp per $ traded. The stress stage's entry carries its baseline as
        `reference_run`, so the two figures sit beside its 2x / 3x cost runs. Tests: 4
        in `test_gate_report.py` (worked by hand: three fills, 50,550 traded, a net 500,
        98.91 bp; a run with no trade; no cap), 3 existing tests updated for the new key
        and log piece, and the hook's end-to-end test (the cap is passed; the per-dollar
        figure has the run's own sign). Mutation checks (5): the ends of the equity
        swapped, percent for bp, the share not divided by the cap, sells counted
        negative, the hook not passing the cap: each is caught.
      - G5's repair extended to factor: the factor draw puts a config in a canonical
        form before hashing (a zero-weight part's window set to its default; buy and
        sell thresholds moved to the score level the weights can reach that selects
        the same bars), so one behaviour has one id and the engine's same-hash check
        in a draw drops the repeat. Asked against leaving factor repeats.
        **Measured before building (laptop, G5 bars):** the zero-weight-window part is
        not exact by arithmetic (a part with weight 0 still withholds the signal while
        its indicator has no value, and its window sets the warm-up), so it was checked:
        of 5,370 groups of grid configs that merge only by zero-weight windows, 120
        sampled (308 configs, 10,665 bars each, signals on 52.8% of them): **0 ever act
        differently**. The threshold part is exact (the score takes finitely many
        values; a threshold moves to the reachable score that picks the same ones).
        **Built 2026-11-24 on `research/generation-repairs`, merged as PR #203 (`fb0a8c8aa`) (with G4,
        row 4).** A zero-weight part's window goes to the research floor, 10 (the user
        agreed 2026-11-24; the schema default would put momentum at 5, under the
        floor), then the buy threshold moves to the smallest reachable score at or
        above it and the sell threshold to the largest at or below it; a config that
        can never sell gets min(reachable) - 1, so all such configs share it. Windows go
        first, so the thresholds are exact for the config that will run. `4fa1` and
        `8919` are one id. **The factor grid is 12,336 configs** (39,366 combinations,
        8,208 refused; the prototype that set thresholds before windows gave 13,056 /
        7,830): task 4's factor size. Tests: `test_factor_family_rules.py` (16: the two
        zero-trade configs refused and why `8c07` is, a refused draw is drawn again,
        stored configs untouched, `4fa1` = `8919`, windows to the floor and weighted
        ones kept, exactness over 2,000 random configs, never-sell configs share one
        threshold, two draws of one behaviour are one candidate and a repeat, the grid
        size, other families pass through, the part scores, and on the real strategy
        `e7d4`, `4fa1`, `8919` trade as their canonical forms on three random walks).
        Mutation checks: no rule, no window step, thresholds not moved, the flat
        volatility score always counted (the first rule above), the random draw
        skipping the family rules, and the random draw keeping repeats: each is
        caught.
- [x] G9. No gate compares a candidate with holding the same names (opened 2026-11-24
      from task 1). Stage 1's bar is absolute (Sharpe >= 0.5, return >= 0), so in a
      rising market a strategy that is long most of the time passes on market
      exposure alone. None of the 30 beat buy and hold on the selection window.
      **Decided by the user 2026-11-24 (task 3): report-only first.** Each run computes
      buy and hold of its own universe per window (the dataset's names, the way
      `buy_and_hold.py` does it, from the bars the run already loads), and the gate
      report shows every candidate's excess return and information ratio on the
      selection, evaluation and holdout windows. Enforced only after a run has shown
      the numbers. Step 2's fitness question (task 5) is to be taken with this data.
      (G10 below is the other question that waits for it.)
      Asked against enforcing it in stage 1 now (all 30 would go) and against using
      it only as Step 2's fitness. To settle when built: the corporate-action jumps
      (the 30% rule flattens a real ORCL move; the split source the context builder
      uses is the better input).
      **Decided by the user 2026-11-24 (row 5): the names in force.** Buy and hold is
      equal weight across the names the universe timeline has in force each day, the
      set the candidate may trade, not all the dataset's names: excess return then
      measures the strategy's choices, not a difference of universe. (This replaces
      "the dataset's names" above; buy_and_hold.py's numbers in section 5 are of all
      31.) Asked against all 31 names and against both side by side. Corporate actions
      settled in the build: the run's own source, splits and cash dividends, since the
      simulator credits both to the candidate's equity.
      **Built 2026-11-24 on `research/gate-report-benchmark`, merged as PR #204 (`1eccf3da9`) (row 5).**
      `research/pipeline/benchmark_report.py` (pure functions, plus a reader of each
      name's first and last bar of a day: ~33k points for 24 months of 31 names, not
      1.3M bar objects) and three pieces in the hook, run after the survivors are
      seeded, beside the holdout report. Rules: equal weight over the names in force,
      rebalanced daily; bought at each name's first bar of the window, as a candidate's
      equity starts at its first; a split multiplies the shares, a dividend pays on the
      ex-date to the shares held then; a name with no bar on a day counts its move on
      its next bar; days are the layout's sessions (one helper, shared with the layout:
      NYSE calendar less the dataset's left-out days), and a bar on any other day is not
      read, for buy and hold and candidate alike (found by the end-to-end test: the
      synthetic fixture has bars on market holidays, 195 days against 185 sessions).
      Output: the gate report's `benchmark` (selection, evaluation, each test fold: total
      return, Sharpe, max drawdown, names held; the names in force with no bars; the
      corporate actions read) and each strategy's `versus_benchmark` (return, buy and
      hold's, excess, information ratio, days) for every window a stage kept a run of
      (stage 1: selection, for every entrant; Monte Carlo's base run: evaluation, for
      walk-forward's survivors) and the excess return per test fold (walk-forward keeps
      only totals); the holdout report's `benchmark` and each candidate's
      `versus_benchmark`. Report only: an error is written in the report's place.
      Tests: `test_benchmark_report.py` (12, every number worked by hand: a split, a
      dividend on post-split shares, a name entering the list, a missing bar, a day that
      is no session), 3 in `test_holdout_report.py`, and one through the hook with the
      real runner and bars, which checks the candidate side against the engine: the
      selection return rebuilt from the equity curve equals stage 1's total return
      (to 1e-9). Mutation checks (11): no split, no dividend, names out of force held,
      non-session days read (each side), population std, fold off by one, any run taken
      for a window, every bar kept, the first day measured from the previous close, the
      holdout not compared: each is caught.
      **Found while building: B's `corporate_actions` table is empty** (0 rows, read
      2026-11-24), and research reads the actions from the database it runs on: so
      every research run on B so far has had no splits or dividends. The package B box
      "corporate actions for the 31 names over the span" was open; its consequence is
      that NFLX's 10-for-1 split on 2025-11-17 reads as a -90% day for any candidate
      holding NFLX then (and for buy and hold), inside test fold 2, and the history the
      strategies read is not split-adjusted. The report now says how many splits and
      dividends it read, so the next run shows it. **Decided 2026-11-24: load them on
      B first; done 2026-11-25** (package B's box: 280 dividends, 4 splits with NFLX's,
      the five other jumps market moves).
- [ ] G10. Search methods are hard-wired in two places, and only one new search is
      planned (opened 2026-11-24, from the user's question whether the generator should
      be extended for other kinds of search). **Read 2026-11-24** (this checks the sixth
      audit box, which was reported only): simple families go through generator classes
      picked by an `if method == "grid" / "random" / "evolutionary"` chain
      (`strategy_generation_engine.py`, `_generator_for_method`); composites never reach
      them: `composite_generation.py` has its own method switch (`_selected_templates`).
      A new search method is written twice, plus the CLI's choices and the hook's method
      name. Step 2 plans one method (evolutionary, composites only), designed 2026-11-06
      before the audit. Also: composites' `evolutionary` today flips `voting` and
      `weighted_score`, which G5 measured as identical on one-rule skeletons (78 of 78),
      so it mostly yields copies. **The open question (the user's meaning, clarified
      2026-11-24): which search algorithms to use**, beyond the random sampling, grid
      and in-name-only evolutionary methods of today, and so whether Step 2's
      evolutionary design stands. Candidates named, none weighed against measurements
      yet: evolutionary / genetic programming (structure: rules, filters, crossover;
      needs many evaluations), Bayesian optimisation such as TPE (few expensive
      evaluations of numeric settings; weak on structure), successive halving /
      Hyperband as a budget wrapper (cheap short tests first, full simulations for the
      promising; fits the staged pipeline), local search around survivors (the R13
      neighbour builder already makes neighbours), or a combination. Constraints that
      decide it: about 1.4 minutes per simulation on B; a mixed space (structure with
      numbers inside); and that a stronger search on the selection window buys more
      luck (R2's repeated attempts: the holdout and the count of attempts are the
      guard). The code structure follows the choice: a method that learns needs a
      propose, evaluate, propose loop, which today's two hard-wired switches cannot
      give. **The user, 2026-11-24: not sure yet; decide after the Step 1b build rows
      are done.** Not decided, nothing to build. **2026-11-25:** the build rows are done
      and the run with them found nothing above buy and hold (section 5), which is G10's
      decision-point reading; the user put the planted controls first (top board), so
      G10 is decided after them. **2026-11-27:** controls done (M1 met). The user,
      unsure what to search first, chose to measure first ("whatever we can measure"):
      (1) alpha, beta, exposure and costs of the 2026-11-25 survivors, read only,
      **done** (section 5, "The 2026-11-25 survivors against buy and hold"): no edge
      before or after costs, a 0.3-beta slice of buy and hold, which points away from
      richer intraday composites first; (2) a horizon signal screen (roadmap T3: how
      well simple signals predict returns at several horizons, across all names, no
      simulation), **built as stage 1 and run 2026-11-27** (top board, "Signal screen,
      stage 1"; section 5): 0 of 720 cells pass, no findings by the rule fixed before
      the run, which sends G10 to stage 2 before any generator build. Small pilots of
      each direction
      were left out (they spend holdout looks). The direction is picked from (1) and (2).
      **Added 2026-11-25 (with the user, during the controls run): what is searched,
      not only how.** Nothing decided or built; options for G10 and task 5:
      - **Composite structure: in scope (user: "should be part of the generation
        structure").** The composite language already has several weighted entry rules,
        filters (block a trade), confirmations and aggregators (`logical_and`,
        `logical_or`, `voting`, `weighted_score`; `composite_strategy_config.py`), but
        the generator writes only the simplest: at most two rules, one filter (regime or
        volatility), an optional volume confirmation (`composite_generation.py`,
        `_build_skeletons`). Two directions: (a) deeper combinations within today's
        language (A and (B or C), only when D); (b) a **regime router**, the one piece
        the language lacks: a filter can only block, not switch rule sets ("trending:
        momentum rules; choppy: mean-reversion rules"). Proposed (not decided): add one
        kind of structure at a time and keep it only if it beats the same rules without
        it on the holdout; each condition costs trades (evidence) and each switch
        doubles the settings. Tree-shaped strategies are what evolutionary search and
        genetic programming handle and TPE does not, so this weighs on G10's method.
      - **Genetic programming of formulas (alpha mining), an option for later.** Needs
        tens of thousands of evaluations, so not on full simulations (about 1.4 minutes
        each on B): a cheap stand-in score first (the information coefficient of a daily
        cross-sectional ranking, vectorised), full simulation for the top few, every
        formula counted (deflated Sharpe). Fits the decision point's "cross-sectional
        ranking, daily bars"; needs a wider universe than about 22 names to rank.
      - **Reinforcement learning: discussed, my assessment a poor fit for finding
        strategies** (532 sessions against the millions of steps it needs; it learns the
        simulator's flaws; our gates and neighbour check assume a rule with settings).
        Its use in trading is mostly execution. Not proposed; not decided by the user.
      - Not part of generation and already elsewhere: blending whole strategies (A's
        portfolio mode) and running whichever did best lately (rotation,
        `portfolio-rotation-plan.md`).
- [x] Task 3. Options for the user from the above, in plain terms, before any code.
      **Done 2026-11-24:** G1 to G9 each decided (G1's reproducibility wording
      corrected; G8's first part replaced the same session after a wrong reading; G6
      closed as covered; G7 folded into Step 2). To build before task 4: G1 + G2
      (draw), G3 (momentum `measure`), G4 + G8 (factor rule, canonical form), G5
      (composite templates, then measured again), G8 (turnover stored, return per
      dollar traded), G9 (benchmark in the gate report). All report-only where they
      touch the gates. **Not taken in task 3, although this list's item 3 names it:**
      which search method, and where the generator is extended for other kinds of
      search. Opened as G10 on 2026-11-24; the user chose to decide it later, after
      the Step 1b build rows are done.
- [ ] Task 4. The composite-grid baseline (from Step 1, 2026-11-24; the 2026-11-06
      boxes: all 652 skeletons by `grid`, and `random` with `n_samples: 50`), designed
      from the measured numbers and from tasks 1 to 3. Needs, as read 2026-11-22: a way
      for the hook to take a candidate set, and results not kept for every candidate
      (or the grid split into jobs). A job longer than a night can now be resumed (R3,
      PR #201). To decide in task 3: all 652, a sample, or the set left after the
      cheap rejections. Its numbers go in section 5 (the `grid` and `random n=50` rows).
- [ ] Task 5. Revise Step 2's design or confirm it. Includes, since 2026-11-25 (user),
      the composites' structure (G10's "what is searched" above: deeper combinations, a
      regime router), and where it sits against the search method.

### Step 2 — A real evolutionary search for composites (not started; design under review)

**Status (2026-11-25).** Nothing built. Step 2 is the search that replaces today's random
draw: it proposes candidates, learns from their scores and proposes better ones. What it
waits on, in order:

| # | Waits on | State | Why it matters here |
|---|---|---|---|
| 1 | Planted controls (M1, top board) | ⏳ next | If the pipeline cannot find a planted edge, a better search cannot help |
| 2 | G10: which search method(s) | ⏳ open | The design below assumes evolutionary; Bayesian, successive halving or local search are also on the table. Since 2026-11-25 also what is searched: richer composite structure (user: in scope), genetic programming (later option) |
| 3 | Task 5: revise or confirm this design | ⏳ open | Takes G10's answer, G7 (the run-to-run memory, the cache) and G9 (whether beating buy and hold is the fitness or a gate) |
| 4 | Task 4: the composite-grid baseline | ⏳ open | The **Verify** below compares the search with `grid`'s top 10 |

Already done that Step 2 builds on: the draw varies by month and redraws refused configs
(G1, G2), the families' settings are repaired (G3, G4, G5, G8), every candidate is measured
against buy and hold (G9) and its turnover reported (G8), and the neighbour builder (R13)
exists for local search.

Numbers to beat, from the 2026-11-25 run (section 5): 21 survivors of 33; median holdout
Sharpe -1.44 against buy and hold's -0.55; 0 of 21 above buy and hold on evaluation (they
trail by 28 to 48 points); 18.7 minutes of B per survivor (6 h 32 min for 21). These
replace task 1's numbers from the 2026-11-23 baseline.

Note for task 5: the **Verify** below was written before G9 and judges the search against
`grid` only, on Sharpe. Since G9, beating buy and hold of the names in force is the bar that
matters (pre-launch 7.1b, Research tier); task 5 decides whether Verify changes.

> **Under question since 2026-11-24 (G10, Step 1b):** whether the search should be
> evolutionary at all, or another method or a mix. The design below is from 2026-11-06,
> before the audit; it stands until G10 is decided.

Replace the aggregator flip with a search that uses fitness (R9, **[7.10 #7]**). Branch
`feat/composite-evolution`.

Design (minimal, additive):

- **Population** seeded from the skeleton pool (`population_size`, default 40).
- **Fitness** = the pipeline's search-window score from the simulation stage (reuse
  `scoring.py` weights; never the holdout).
- **Operators:** mutate a threshold (within the ±10 schema cap), a lookback, a filter
  (add / drop / swap regime ↔ volatility), an aggregator parameter; crossover = take the
  rule list of one parent and the aggregator + filters of another; keep every config valid
  through the existing `make_config` + `_validate_template_components` path (invalid →
  `summary.reject`, counted).
- **Selection:** tournament, `elitism` top-k carried over, `generations` default 5,
  `mutation_rate` default 0.25 (the option already exists).
- **Determinism:** everything from `options.seed`; same seed → same configs (test).
- **Lineage:** `metadata.generation_template` keeps the ancestry chain
  (`…_mut3_x_cross7`), so a candidate's origin is readable in the bench later.
- **Bounds:** a hard cap on evaluations per run (`max_evaluations`) so a monthly job has a
  known cost; skeletons already simulated in the run are cached
  (`research/cache/strategy_generation_cache.py` exists).

Files: `research/strategy_generation/composite_generation.py` (operators),
`generators/evolutionary_generator.py` (loop), `generation_result.py` (new options),
`strategy_generation_engine.py` (wire fitness callback), plus the pipeline call site in
`experiments/services/experiment_orchestration_service.py` if generation needs the
simulation stage as a fitness function.

- [ ] Operators + loop behind `method: evolutionary`; `grid` and `random` unchanged.
- [ ] Unit tests: fixed seed is reproducible; the output contains configs that **no
      skeleton in the pool can produce** (that is the "is it changing" test without a
      backtest); invalid mutations are rejected and counted, never raised; evaluation cap
      honoured.
- [ ] Rerun Step 1's experiment with `method: evolutionary` on the same dataset version,
      seed and windows; record the same numbers in section 5 next to the baseline.

**Verify:** on the holdout, the top-10-by-search-score set from `evolutionary` beats
`grid`'s top 10 on median Sharpe with no worse median drawdown, and at least a third of the
survivors are off-pool configs. If it does not, the search is not yet worth a timer; iterate
on operators, not on the gates.

### Step 3 — Candidate hand-off to A's bench (not started)

Copy the bench re-sim hand-off (`POST /api/v1/worker/...`, `worker` role, idempotent by
`run_id`, dataset version + git SHA checked, A rejects stale or mismatched results).

**Found 2026-11-25 (read-only): research and A trade different names.** Research runs on
B's 31-name universe timeline; A's newest published dataset
(`raw_bars_20261124T230055Z_1aa92f2e`) holds 22. They share 11 (AAPL, AMD, AMZN, AVGO,
GOOGL, META, MSFT, NVDA, TSLA, UNH, V). A only: ADBE, BKNG, COST, CRM, HD, MA and the ETFs
DIA, IWM, QQQ, SPY, TLT. Research only: BA, BAC, C, CSCO, CVX, GOOG, INTC, JNJ, MRK, MRVL,
MU, NFLX, ORCL, PFE, PLTR, SCHW, UBER, WFC, WMT, XOM. A candidate's holdout numbers are
of names A may not trade, and A's re-sim of it would run on names research never tested.

- [ ] Before automatic admission: the Research and Admission tiers of the
      pre-launch plan's 7.1b quality benchmarks pass (decided by the user 2026-11-25:
      quality gates the automatic switches, not go-live), including the positive and
      negative controls (a planted edge is found, planted noise is rejected).
- [ ] Decide which universe a handed-off candidate is judged on (research's, A's, or both
      with the gap recorded), before the contract below is fixed.

- [ ] Before the hand-off is switched on: the 12% drawdown kill on the backtest
      trading path (R4's open box, deferred here by the user 2026-11-24). Until it is
      there, the holdout numbers a batch carries are of runs that traded on through a
      drawdown the live path would have halted. Observe-only first, then enforce;
      safety doctrine and the rehearsal rule.
- [ ] Contract `WorkerCandidateBatch`: run id, dataset version, git SHA, window, per
      candidate the `StrategyConfig`, search score, holdout metrics, lineage, cluster id.
- [ ] Admission gate on A (the rotation plan's "novel or better"): correlation vs each
      group champion from the bench re-sim results; admit if novel or if it beats its
      group's champion, else record the rejection with the reason. Cap respected
      (weakest bench member retired when full).
- [ ] Audit every admission / rejection (`governance_audit_events`, worker run id).

**Verify:** a hand-made batch posted with a stale dataset version is rejected; a fresh batch
of two candidates (one duplicate of an ACTIVE strategy, one novel) admits exactly one, and
the bench shows it with `worker_run_id`.

### Step 4 — Recorded-dataset source for scheduled replays (not started)

`pre-launch-deployment-plan.md` 3.4 verbatim; it is the prerequisite for any *scheduled*
replay or research run on B, so it is listed here for ordering only. Additive source class
behind a fixture flag; default stays `alpaca`.

### Step 5 — Monthly research job + timer (not started)

- [ ] `atp worker research-campaign [--as-of] [--run-id] [--no-pull] [--no-publish]`:
      pull pinned datasets → Step 1's experiment with `evolutionary` → clustering → post
      the admitted set via Step 3 → summary to S3. Same shape as `bench-resim`.
- [ ] `ratp-worker-research.timer` in `infra/ops/install_worker_timers.sh`, first Saturday
      of the month after the bench re-sim; `worker-box.md` table row and runbook section.
- Spreading the campaign over several days (user, 2026-11-14: the long windows are what
  the scheduled worker is for, "maybe a way to split those long hours over the last week
  or last 2 weeks of month"; not written down before in either plan, which has one job
  on one Saturday). Why it is needed, a linear scaling from the laptop and not a
  measurement on B: 30 strategies over 60 sessions took 17 minutes on 2026-11-14; 652
  skeletons over two years is tens of hours. B runs one job at a time and must yield to
  the nightly pull (20:30 ET) and the Saturday bench re-sim (06:00 ET).
  - [ ] Measure first: one full pipeline run on B at the intended window, wall time and
        peak memory (the worker resource budget item above).
  - [ ] Split by piece of work: the month is a list of independent jobs (selection on
        the long window; one regime window per job; holdout and hand-off last), each
        finishing and recording its own result. This is the "campaign YAML" of
        `pre-launch-deployment-plan.md` ("which fixtures and research jobs run when").
  - [ ] R3 (checkpoint and resume) for any single job longer than one night. This moves
        R3 from "before Step 5" to "before the first long run".
  - [ ] The window comes from a rule fixed in advance and rolls forward each month (for
        example the most recent 24 months with the last 6 held out). Choosing it after
        seeing results is one more way to fit.
  - [ ] The count of what was tried (from R2's repeated-attempts box, decided
        2026-11-24). Between two moves of the holdout date every month's candidates meet
        the same selection and evaluation days, and the holdout is read once more each
        month. The job keeps, somewhere a worker reset does not wipe (the summary it
        sends to S3, or a table the reset keeps): candidates tried and admitted since
        the holdout date last moved, how many times the holdout has been scored, and for
        a strategy that comes round again, how many times it has been through. Each
        run's result file already holds its own in / through counts (the stage funnel).
        The 90-day layout is left as it is: no real run uses it.
- Window design (proposed 2026-11-14 in answer to the user's "is 90 days the correct
  timing ... does extending the time overall help or adding the market condition
  timespans"; not agreed, and not to be fixed before the history depth is known):

  | Question | Data that answers it |
  |---|---|
  | Is the edge real? | One long continuous stretch. Sharpe uncertainty is about 1/√years: ±2.0 on 60 sessions, ±1.0 on one year, ±0.7 on two, ±0.5 on four. |
  | Does it break in bad conditions? | Regime windows of 2 to 6 months, chosen by classifier coverage (`suite_v1`, deployment plan section 5, not built). Each is as noisy as today's window, so the pass rule is "does not blow up", not "is profitable". |
  | Is it still working now? | The recent 60 to 90 days. This is what the hook's 90-day window is good for; it is not enough to admit a strategy on. |
  | Did we fool ourselves? | A holdout, read once at the end. Six months still has an uncertainty near ±1.4: it can reject, it cannot prove. |

  Proposed ranges: about two years at five-minute bars, split near 12 months selection,
  6 evaluation, 6 holdout; 3 or 4 regime windows as a robustness gate beside the
  synthetic stress scenarios; the recent 90 days kept as the "still working" check. Named
  periods are legitimate for robustness and become training data the moment strategies
  are adjusted until they pass them, hence a frozen suite and an untouched holdout. The
  90 days itself was chosen so walk-forward's 75 days always fit (`research_hooks.py:486`
  comment), not for statistical reasons.
- Research-history dataset (noted 2026-11-14 for when work returns to deployment
  logistics; user: "our rolling dataset currently on B will still be useful ... just
  fetch historical to fill in the past?"). Yes to both, as two datasets:
  - The rolling version keeps its job: the weekly bench re-sims and the "still working
    now" check. Its length is `bench_resim_window_days` and it slides, so making it
    longer would slow every bench re-sim and move bench scores for a reason unrelated to
    the strategies.
  - The long history is a second dataset built the same way the bench window was filled
    on 2026-11-04/06: `atp ingestion run-backfill` chunks (each a validated
    `historical_backfill` version) for the past, live daily versions for the recent end.
  - [ ] Decide where it is built and how it reaches B (the rolling version is built on A
        and pulled from S3; a multi-year build on A is a write on the trading box).
  - [ ] Check the dataset after building and before scoring anything on it: the same
        number of bars per session throughout, no missing sessions, no unexplained
        bar-to-bar price jumps. Known seams, all from `pre-launch-deployment-plan.md`
        3.3(a): backfill chunks used to skip their last day (fixed, PR #175; 8/31, 9/30,
        10/08 and 10/09 re-fetched 2026-11-14 02:10 UTC); live days ended at the 15:50
        bar where backfilled days end at 15:55 (fixed going forward, PR #178; whether the
        live days recorded before the fix were repaired beyond 10/09 and 10/12 to 10/14
        is not checked here).
  - [ ] Splits: none in the 60 sessions used so far; a multi-year window will cross
        some, and the hook reads raw prices (`PriceBasis.RAW`).
  - **Package B investigation (2026-11-16, read-only; measured where it says so).**
    - *How far back the data goes.* The provider's documentation gives historical stock
      bars "since 2016" on the free plan, 200 requests a minute, and restricts only the
      latest 15 minutes. Documented, not yet probed with a request for our symbols.
      - Probed 2026-11-16 (read-only request from A's app, the laptop's key is
        rejected): one-minute IEX bars for one mid-November session in each of six
        years, seven names. Each cell is minutes present of 390 / five-minute buckets
        with all five minutes, of 78 (the rule ingestion uses to keep a bar):

        | Session | AAPL | NVDA | SPY | XOM | COST | CRM | DIA |
        |---|---|---|---|---|---|---|---|
        | 2026-11-12 | 390 / 78 | 390 / 78 | 390 / 78 | 351 / 46 | 283 / 23 | 236 / 11 | 181 / 4 |
        | 2025-11-12 | 390 / 78 | 390 / 78 | 389 / 77 | 380 / 70 | 188 / 6 | 296 / 24 | 333 / 39 |
        | 2024-11-18 | 386 / 74 | 390 / 78 | 380 / 69 | 372 / 64 | 107 / 1 | 340 / 43 | 80 / 2 |
        | 2023-11-15 | 387 / 75 | 353 / 54 | 390 / 78 | 359 / 52 | 160 / 6 | 278 / 22 | 115 / 1 |
        | 2020-11-16 | 390 / 78 | 374 / 66 | 385 / 73 | 380 / 68 | 208 / 13 | 293 / 24 | 74 / 1 |
        | 2017-11-15 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

      - A two-year window is served. "Since 2016" does not hold for this feed's
        minute bars: nothing came back for 2017 (where between 2017 and 2020 it starts
        is not checked). Daily IEX bars for the 20 sessions before 2024-11-18 are
        complete for all seven, so the universe generator's ranking has its input.
      - Thinly traded names keep few five-minute bars, in every year, not only old
        ones. The bars stored on B agree with the probe to within one bar: on
        2026-11-12 COST has 22 of 78, CRM 10, DIA 3; over the last six stored sessions
        COST 5 to 52, CRM 10 to 57, DIA 3 to 25. All three are in today's universe.
        One session per year is a small sample.
    - [x] Decide what the long window does about names with few five-minute bars: the
          generator ranks on daily dollar volume and cannot see minute coverage. Open
          choices: a minimum-coverage rule when picking, leave as is and report
          coverage per name, or the fuller feed (D1, deferred by the user).
          Box ticked 2026-11-19, it had been left open: **decided 2026-11-16 (the
          user): a minimum-coverage rule when picking, 70%** to enter (PR #186),
          with a lower line of 55% for a name already held (PR #188); recorded
          under "Measured for the threshold" below. Both lines are in the rules
          stamped on B's timeline (`min_intraday_bar_coverage` 0.7,
          `held_min_intraday_bar_coverage` 0.55).
    - *Size on disk is not a constraint.* The newest rolling version holds 22 symbols,
      mid-August to mid-November, in 13 MB (99,118 five-minute bars). Two years is on
      the order of 100 MB; B has 25 GB free, A 18 GB.
    - *Memory is the constraint (measured).* One simulation over the last 30 / 60 / 90
      days of the real bars, 22 symbols, each in its own process, on the laptop: peak
      above the pre-run level 175 / 288 / 409 MB for 1,688 / 3,034 / 4,438 bar
      timestamps. That is a straight line, 0.085 MB per bar timestamp (about 4 KB per
      symbol-bar), on a 222 MB baseline. Extrapolated peak for one run: 6 months about
      1.0 GB, 12 months about 1.7 GB, 24 months about 3.2 GB, 36 months about 4.7 GB.
      B has 3.8 GB, about 3.0 GB usable, no swap; A has about 1.9 GB usable.
      - Cause, read from the code: every run loads the whole window for every symbol
        as one Python object per bar with `Decimal` prices, builds one row dictionary
        per symbol per bar for the metrics, and reloads for the next run (no shared
        cache). As plain numeric arrays the same bars would be around 0.1 KB each.
      - Where it goes (profiled 2026-11-16, one 60-day run, 53,244 bars): at the
        point where the bars and the result tables are both alive, 128 of 135 MB
        traced is the bar objects (about 2.4 KB per bar: the pydantic model, its
        `Decimal` fields and timestamps); the result tables are small. The traced
        peak is 210 MB, so about 75 MB more is short-lived bookkeeping inside the run
        (row dictionaries, table copies). Roughly two thirds bars, one third
        bookkeeping. The same bars as numeric columns would be about 4 MB.
      - What a cache would and would not do: the bars are re-read and rebuilt for
        every run, so reusing one loaded window across runs on the same dates saves
        time and costs no extra memory if it holds one window at a time. It does not
        lower the peak of a run, and a cache holding every window at once would
        raise it (24 months of bar objects for 22 symbols is about 1.8 GB by itself).
        Lowering the peak needs a smaller way of holding bars.
      - Kept results add to it: three runs in one process at 90 days peaked 89 MB
        higher than one (about 45 MB per further run), and memory is not handed back to
        the system after results are released. The 30-strategy pipeline run of
        2026-11-15 was seen at about 1.07 GB, which puts the long-run figure nearer 15
        MB per kept 90-day run. Not measured at longer windows.
      - Consequence: no single run can span two years on B, and the proposed layout
        (12 months selection, 6 evaluation, 6 holdout) never needs one. Its longest
        run is 12 months, about 1.7 GB, which fits with a thin margin. Stage 1 with 30
        strategies each kept for 12 months is the part most likely to run out.
      - Nothing runs in parallel (every stage is serial, one worker). The hook
        computes `_sim_workers` and never uses it; wiring it in would double the peak.
      - Time: 13.5 s for one 90-day run on the laptop, so about a minute per 12-month
        run. Monte Carlo's resampling time grows with the square of the window; its
        memory is capped at about 64 MB by chunking.
    - *Universe for old dates.* The hook takes the universe version in effect on the
      window's first day and fails the tick when there is none (no fallback to today's
      list). The point-in-time S&P 500 file in the repo covers 1996-01 to 2026-08, so
      membership on any date in 2024 or 2025 is answerable (503 names on each date
      checked). Missing: only a platform replay that itself starts on that date writes
      universe versions; a standalone research run has none. The universe is frozen at
      the window's start for the whole window.
      - User's question, 2026-11-16: "cant we technically run the universe generator on
        the backfill BEFORE starting a sim?" Yes, read from the code the same day. The
        generator a replay runs (`run_universe_at_timestamp`) takes any date: with
        `screener_source="sp500_point_in_time"` its pool is the index members on that
        date ranked on the 20 days before it, it scores the pool, picks 20 and writes a
        universe version effective on that date. Scoring reads either a stored dataset
        (bars for the whole pool, up to 500 names, must already be backfilled) or daily
        bars fetched for the pool (`alpaca_daily`, what the live monthly rotation
        uses). With the second there is no chicken-and-egg: generate first, then
        backfill five-minute bars only for the names picked.
      - Two gaps for doing that outside a replay: the `atp universe monthly-rotation`
        command has no option for the point-in-time pool (it ranks today's active
        names), and B has no market-data key, so the generator runs where a key is and
        the version moves to B with `atp universe export-version` / `import-version`.
    - *Getting a long window to the hook.* A read uses exactly one dataset version.
      Each backfill run writes its own version, fetches its whole window into memory
      in one call, and cannot resume (a failure discards the run and leaves a failed
      directory that the publish step would still upload). The only merge of several
      versions is the 63-session rolling one. So a long history is monthly or
      quarterly chunks plus a merge step that does not exist yet.
    - *Traps found.* (1) Without an explicit version id the hook takes the newest
      validated `raw_bars` version of any kind, which would be a one-day live version,
      not the long one. (2) Inside a replay a longer `lookback_days` is silently cut
      back to the replay's start; a window under 15 days is reported as
      `no_validated_dataset`. (3) The backfill's holiday list covers 2022 to 2025 only,
      so holidays in 2026 show as missing days in the coverage table (noise, not a
      failure). (4) A five-minute bar needs all five one-minute prints, so thinly
      traded names lose more bars than their coverage percentage suggests; validation
      never fails on thin coverage.
    - *Splits.* Bars are stored unadjusted (no adjustment is requested from the
      provider) and adjusted when read, from the corporate-actions table, which a
      backfill does not fill. Not verified: that every research read path applies the
      adjustment. A two-year window across 22 or more names will cross splits.
    - [x] Decide the universe for the long window. User, 2026-11-16 ("okay that makes
          sense"): the existing generator, run as of the window's first day, before
          any simulation. Candidates are the index members on that date; it scores
          them on daily bars and picks 20; five-minute bars are then backfilled for
          those 20 only. Not today's 22 symbols.
    - **Universe over the long window: a monthly timeline, built before any simulation
      (user's design, 2026-11-16, later the same day; replaces "one list for the
      whole window" above for long windows).** Builder built 2026-11-16 and run on
      B the same day (25 steps); exported there as a versioned dataset 2026-11-19;
      the engine reads it since PR #193 (merged 2026-11-20), when a run names it.
      - Why. The user: "i always thought our experiement variable should always be
        the strategy but the simulation itself should get as close to our A box's
        logic". A rotates its universe every month. A list fixed for 12 to 24 months
        is honest (it uses nothing from the future) and unrealistic: names fade or
        are delisted, new liquid names never enter. A list that changes monthly is
        still the same for every strategy, because it depends on the dates and not on
        the strategy, so the strategy stays the only variable. (My earlier point that
        a fixed list is the "controlled" choice was wrong for that reason.)
      - The design, in the user's words: "map out the simulation timeline, THEN we
        compute a universe for window A, B, C, D ... a registry of universe lists and
        we slot in the corresponding when we reach that point in time ... precomputing
        before the sim starts ... saving that universe in the db for later".
      - What exists already (read from the code 2026-11-16): `universe_versions` rows
        carry `effective_from` / `effective_to`, a `config_hash` and their members
        with rank and score; `get_version_effective_at(date)` answers any past date,
        retired versions included; `UniverseHistoryService.reconstruct_timeline(start,
        end)` returns the ordered (start, end, symbols) entries for a window and
        `build_replay_transitions` the names added, removed and kept at each
        rotation; `export-version` / `import-version` move versions between boxes.
      - What research does today: one list, the version in effect on the run's first
        day, handed to every stage (`research_hooks.py`, `_resolve_research_universe_
        scope`). A simulation request carries one `symbols` list; the universe label
        in the runner is the constant `"v1"`.
      - A's rule for a name that leaves (`portfolio_construction_service.py`,
        `hold_symbols`): a held position in a universe name with no signal is kept; a
        held position in a name outside the universe, with no signal, is sold at the
        next evaluation. The research engine does not use that code: it has its own
        order path and shares only the sizing function (`sleeve_sizing`).
        `OrderSimulatorService`, which wraps A's order builder, is not called from
        the research package. So the exit rule has to be added to the engine.
      - [x] Timeline builder (2026-11-16): `atp universe build-timeline --start
            <first day> --end <day after the last> [--min-bar-coverage 0.70] --plan |
            --enforce` (`application/services/universe_timeline_service.py`). It holds
            no picking logic: it calls the scheduler's own month-end step
            (`run_universe_at_timestamp`, churn guard on) once for the window's first
            day and once per month end, oldest first, and commits after each. In order,
            each month sees the month before, so A's rule (add at rank 20 or better,
            keep until rank 30) applies as it does live. Step times: midnight UTC of
            the first day (a pick from nothing, on bars up to the day before), then
            each month's last session at 18:00 New York, when A's end-of-day chain
            opens; A's holiday calendar. `--plan` prints the dates and fetches nothing
            (24 months from 2024-11-18 is 25 steps). Each step's outcome is one of
            rotated / unchanged / refused / failed. A failed step (pool, scoring or a
            broken rotation) stops the build, exit 1; the months before it are kept
            and a second run continues from there. A refused step (the rotation's
            safety check, see the churn guard below) keeps the list in force and the
            build goes on, as on A. The output lists every step and the union of all
            member names, which is the list to backfill.
      - [x] An overlap in the stored timeline is an error, on the building side
            (2026-11-16): the builder refuses a database that holds any universe
            version in force on or after the window's first day that the timeline did
            not make. The shared lookup (`get_version_effective_at`, "the most recently
            created version wins") is unchanged, because A reads it. The reading side
            is part of the engine box below.
      - [x] Reuse only on equal rules (2026-11-16). Not through `config_hash` (see
            below): every step leaves one rotation record, and the builder stamps it
            (`summary_json["timeline"]`) with the timeline's first day, pool source,
            bar source and coverage minimum. One database holds one timeline. A run
            with the same first day and rules reuses every stored step and continues;
            any other first day or rule is refused with the stored values named. A
            later window inside a stored timeline is read from it, not rebuilt,
            because a month's list depends on the month before it.
      - [x] Engine: take the timeline (read once before the run, no database calls
            inside the loop); refuse a window whose stored versions overlap; signals
            only for names that are members on the bar's date; holdings in names that
            left are sold, A's rule; a name that enters needs bars from before its
            first month for its indicators.
        - **Merged as PR #193 (`495434d6b`), on A and B 2026-11-20 07:37 UTC,
          verified the same hour:** both checkouts on the merge commit with no
          local changes; main's code is the tree that was tested; A's app and
          scheduler restarted on the rebuilt image and import the new code
          (health 200, no restart, no error line, scheduler asleep until the
          open, `NO_LIVE_TRADING` true); B's rebuilt image imports it. No job
          sets the `universe_timeline` option yet, so neither box runs on a
          timeline until the hook-layout work switches it on.
        - Status 2026-11-19: all four pieces built and measured on the branch
          (below). Of the box's own wording: overlapping lists are refused
          where the timeline is exported (the export refuses a gap or an
          overlap, and the loader checks the file against the registered
          hash); the engine does not check again.
        - Investigated 2026-11-19 (read-only; two reading passes, the points
          below then read in the code by hand). Branch
          `research/package-b-engine-timeline`, off `main` at `7e02d071e`. Own PR:
          this is the change that moves results.
        - *The engine today.* One loop per bar time over a fixed list
          (`SimulationExecutionEngine.execute`; `_evaluate_signals` walks
          `window.symbols`). Orders are built only for names that gave a signal
          (`SimplePositionSizer.compute_targets`): a sell or flat signal gives a
          target of 0, a buy a sized target, and a held name with no signal is
          left as it is. **No code sells a position for any other reason**: no
          exit for a name that left, no stop, no sale at the end of the window.
          A held name with no bar keeps its last mark (R10).
        - *A's rule, as coded* (`execution/services/portfolio_construction_service.py`,
          `generate_order_intents`): targets come from signals; then every held
          name with no target that is in `hold_symbols` gets its current size as
          target; every other held name has no target and is sold in full, one
          market order. `hold_symbols` is the universe for an active strategy
          (`portfolio_evaluation.py`). Signals are computed only for universe
          members at the bar's time (`StrategyEvaluationService.evaluate`), so a
          name that left gets no signal and is sold at the first evaluation after
          the rotation. No grace period, no minimum hold. **With no price the
          sale is skipped and tried again at the next evaluation**
          (`order_intent.skipped_missing_price`). The rotation itself touches no
          position.
        - *Position size depends on the number of names, and the two sides count
          differently.* Both divide the budget by a count (`sleeve_sizing.
          position_budget_usd`). A divides by the universe's member count at each
          evaluation (`manifest.universe_member_count`). The engine divides by a
          number fixed once per run (`build_simulation_context`, from
          `_resolve_active_universe_size`: the universe active in the database at
          the tick, else the length of the list it was handed). On B the universe
          tables are empty since the reset, so a run handed the timeline's 31
          names would divide by 31 where 20 are in force: every position a third
          smaller. The engine has to take the count from the timeline.
        - *A name with no bars in the window fails the run* (`load_window`,
          `strict`, the default). So the names loaded for a run have to be the
          members during that run's dates, not the timeline's whole union.
        - *The universe label is the constant `"v1"`* in the runner's identity,
          the `simulation_runs` row, the manifest and the cache key's default;
          the real version the hook resolves stops at the experiment row. The run
          id is derived from the bars version and the sorted names, not from a
          universe version. Two runs on the same names and dates under different
          timelines would share a cache key today.
        - *Every stage is handed the same list* (`research_hooks.py`, one
          `symbols` for the simulation, walk-forward, Monte Carlo, regime and
          stress configs; walk-forward gives every fold the same list). The bars
          version reaches the hook as an override, else the newest validated
          `raw_bars` row; there is no such path for a timeline yet.
        - *Already there and unused by the hook:* `ExperimentUniverseResolver.
          _resolve_replay` (transitions between lists, read from the universe
          tables). Not the route here: the decision of 2026-11-18 is that the
          engine reads the exported dataset and not the tables.
        - Not verified: the fill timing of A's exit order on the paper broker;
          delisting inside the window (A drops a delisted member from the hold
          set; the timeline carries no delisting).
        - Plan agreed 2026-11-19 (the user: "Yes, start with piece 1"): four
          pieces, one commit each. Without a timeline nothing changes, so fixture
          runs and the Saturday bench re-sim are untouched.
          - [x] Piece 1, the engine core (built and committed 2026-11-19, not
                pushed; full unit suite 5,754 passed, 5 skipped, 0 failed).
                `SimulationExecutionEngine.execute` takes an optional
                `universe_timeline`. With one: the strategy is asked only about
                names in the list in force at the bar's time; a held name outside
                that list is sold in full (no price on the bar: tried again on the
                next); the budget is split by the number of names in that list
                (`SimplePositionSizer.compute_targets(symbol_count=...)`), not by
                the number fixed when the sizer was built. Choices made in the
                build, each A's way where A has one:
                - No second exit while an order for the name is still waiting to
                  fill. A waits the same way while a broker order is open. Checked
                  by switching the guard off: the run then fails on a sale of
                  shares already sold.
                - Refused before the first bar: a bar that can trade with no list
                  in force (before the timeline, or in a gap), a list with no
                  names, a list naming a symbol whose bars were not loaded.
                - Warmup bars are left as they were: they trade nothing and may
                  lie before the timeline's first list.
                - A new result frame, `universe_exit_log` (one row per exit
                  ordered: name, bar, shares, the list that dropped it). Its
                  row count is recorded per run (piece 3); the rows themselves
                  are not stored.
                Tests: `tests/research/simulation/test_universe_timeline_engine.py`,
                20. The one the rest leans on: a timeline of one list in force on
                every bar gives every result frame identical to the run with no
                timeline. Research and execution suites pass; pre-commit passes.
          - [x] Piece 2, threading: the timeline's version id from the hook
                through every stage; each run and each walk-forward fold loads the
                names that are members during its own dates. Cut in two
                (2026-11-19): the first part changes nothing until the second
                gives a run a timeline. Both parts built 2026-11-19.
            - [x] 2a, request, runner and stages (built 2026-11-19, committed
                  locally `7339aeaa6`; full unit suite 5,788 passed, 5 skipped, 0
                  failed).
                  A request names the timeline by its dataset version
                  id (`SimulationRunRequest.universe_timeline_version`), beside
                  its symbols; the five stage configs and the gate window carry
                  the same field and pass it to every request they build. The
                  runner does the rest in one place: reads the timeline once (a
                  loader function it is given, as it is given the corporate
                  actions; the research package does not import the application
                  layer), loads bars for the names of the lists in force during
                  the run's own dates (`UniverseTimeline.symbols_between`), and
                  hands the timeline to the engine. So a fold loads the names of
                  its own months without the stage knowing.
                  - Refused by the runner: a timeline named with no loader; a
                    request whose symbols do not cover the lists in force during
                    its dates; dates with no list in force; a timeline together
                    with shuffled bar timestamps.
                  - A run's span is counted in whole days, so a run that ends on a
                    rotation day also loads the incoming list (never traded). One
                    name more than needed, never one fewer.
                  - Gate stages reuse an earlier full-window run. A run on a
                    timeline reports the names it loaded, not the config's list,
                    so matching on names alone stopped the reuse (measured: 8
                    simulations where 6 are needed). Runs on a timeline are now
                    matched by timeline and dates; a run on a timeline never
                    stands in for one without, or for one on another timeline.
                  - Tests: 34 in `tests/contracts/test_universe_timeline_contract.py`,
                    `tests/research/simulation/test_simulation_runner_universe_timeline.py`,
                    `tests/research/pipeline/test_stage_universe_timeline.py`.
                  - Left as they are, on purpose: stage configs read from a YAML
                    file do not take a timeline (the hook builds its configs in
                    code); the older single-stage path
                    (`ExperimentOrchestrationService.run_experiment`) is not
                    threaded.
                  - Open, for 2b: the regime stage labels market regimes from the
                    bars of the config's symbol list for the whole window
                    (`OnTheFlyRegimeLabelProvider.load_daily_regimes`; a name with
                    no bars is skipped, not refused). On a timeline that list
                    holds names that were members for part of the window only, so
                    a name's bars would shape the labels of months before it was
                    picked. **Decided 2026-11-19 (the user, asked with "window-start
                    list", "every name in the window" and "members on each date"
                    as the choices): the window-start list**, the names in force
                    on the window's first day, as today. No hindsight, and the
                    labels are the same in the before and the after run, so the
                    measurement shows the engine change alone. Known cost: late in
                    a 24-month window the labels come from a list that has since
                    rotated.
                  - **Must not merge without piece 3:** the cache key does not hold
                    the timeline yet, so a run on a timeline and one without, on
                    the same names and dates, would share a key. Closed by piece
                    3, which is in the same PR.
            - [x] 2b, the hook (built 2026-11-19, committed locally
                  `02b5d3982`; full unit suite 5,812 passed, 5 skipped, 0
                  failed). A research tick
                  is told its timeline by one research option,
                  `universe_timeline: <dataset version id>`, beside `profile` and
                  `lookback_days`; never "the newest". With it
                  (`research_hooks.py`):
                  - The timeline is read once and checked against its registered
                    hash before anything runs; a timeline that cannot be read
                    fails the tick (`universe_timeline: ...`).
                  - The universe tables are not read (decided 2026-11-18). The
                    scope the survivorship checks take is built from the timeline
                    (`universe/services/timeline_universe_scope.py`), in the shape
                    they already know for a universe that rotates inside the
                    window; the guard runs on it unchanged.
                  - The stages are handed every name of the window and the
                    timeline's id; the experiment's universe version is the
                    timeline's id, where it was the window-start list's.
                  - Market regimes are labelled from the window-start list
                    (`RegimeStageConfig.label_symbols`), decided above.
                  - Refused, as a survivorship failure: a window that starts
                    before the timeline's first list; in a replay, a timeline
                    naming symbols the replay did not ingest (without a timeline
                    the list is cut down to what was ingested; a timeline's lists
                    are not cut down).
                  - The tick's summary names the timeline
                    (`universe_timeline_version`; none when it ran on a fixed
                    list).
                  - One rule for dates, used by the window and by every run in it
                    (`UniverseTimeline.symbols_on_dates`, whole UTC days, both
                    ends included), so a run never needs a name its window lacks.
                  - Tests: the hook end to end on real bars with the real runner
                    and engine (`tests/research/test_research_hooks_smoke.py`, 10
                    added: the id reaches the experiment, every stage config and
                    the engine; a name is asked for signals only while it is in
                    the list; the tables are not read; the refusals), the scope
                    (`tests/universe/test_timeline_universe_scope.py`, 10), the
                    label list and the date rule.
                  - Found in the build: two existing test fixtures wrap the
                    function that builds the simulation context with a fixed
                    list of arguments, so the hook's new argument failed their
                    smoke tests. Both now pass extra arguments through.
                  - Not changed, and it matters for the long run: the hook's
                    window is still `lookback_days` back from the tick with 45 /
                    30 / 15-day folds. The 9 / 9 / 6 layout is the hook-layout
                    work (R2) that follows the engine.
                  - Not changed: `_resolve_active_universe_size` still asks the
                    universe tables for the number the sizer is built with. On a
                    timeline the engine does not use that number (it takes the
                    count from the list in force).
          - [x] Piece 3, records (built 2026-11-19, `b0cf55b3c`; full unit
                suite 5,830 passed, 5 skipped, 0 failed). A run's universe was
                recorded as the constant `"v1"` everywhere, so two runs on the
                same names and dates under different universes had one identity.
                One rule now (`universe_version_for` in `simulation_runner.py`):
                a run's universe is its timeline's id when it has one, `"v1"`
                when it has none. Used for:
                - the cache key (`simulation_request_cache_key`) and the
                  checkpoint identity a job resumes by
                  (`simulation_request_checkpoint_identity`; a universe named by
                  the caller still wins);
                - the run row (`universe_version`, and
                  `execution_config.universe_timeline_version`), the run manifest
                  and the identity the result files are stored under;
                - the run id, which gains the timeline's id only when there is
                  one (the way a cost multiplier other than 1 is added).
                Without a timeline every one of these is what it was: run ids,
                cache entries and checkpoints written before this stay valid. A
                test builds the run id the old way and compares.
                - **Decided 2026-11-19 (the user, asked with "count per run",
                  "full log as a stored file" and "count now, full log later" as
                  the choices): count per run.** A run on a timeline records how
                  many sales were ordered because the name left the universe
                  (`SimulationRunResult.universe_exit_count`; `result_summary` in
                  the run row and the manifest's summary, beside the trade
                  count). Zero is recorded as zero; a run on a fixed list has no
                  count. The rows themselves are not stored: the runner stores
                  five result frames and drops the engine's dividend and
                  corporate-action logs the same way, and each forced sale is in
                  the trade log as an ordinary sell. Known cost: afterwards the
                  forced sells cannot be told apart from the others.
                - Tests: 18 added (`test_simulation_runner_universe_timeline.py`,
                  `tests/research/checkpoints/test_research_checkpoint_service.py`),
                  among them: a cached or completed fixed-list run does not
                  answer for the run on a timeline, nor one timeline for another.
                  Checked that they can fail: with the old rule put back in
                  memory, 8 fail.
                - Not changed: `ExperimentConfig.universe_version` (the YAML
                  path's own `"v1"` default) and the experiment plan's universe
                  version, which the hook already sets to the timeline's id (2b).
          - [x] Piece 4, measured before and after, 2026-11-19, identical bars
                (laptop copy of `raw_bars_20261118T234501Z_043e50ad` and of the
                timeline, content hash equal to B's; the hook's 30 candidates,
                one simulation each over the selection piece, 2024-11-18 to
                2025-08-17, 183 sessions, judged by the hook's stage 1 filter;
                three runs side by side in three processes, pieces 1 to 3 as
                built). The window holds 7 lists: 6 rotations, 8 names out, 7
                names new to the window, 27 names in all.
                - **Fixed list** (before): the window-start 20 names held
                  throughout. Identical on Sharpe, return, drawdown, trade count
                  and verdict, 30 of 30, to the R17 "after" run of the same
                  window made before this branch existed: without a timeline the
                  branch changes nothing, at real scale.
                - **Control**: a timeline holding that one list throughout.
                  Every equity curve identical to the fixed run, bar for bar, 30
                  of 30; no forced exit. So what differs below comes from the
                  rotations, not from the new code path.
                - **The real timeline** (after), against the fixed list:

                  | | Fixed list to timeline |
                  |---|---|
                  | Candidates whose equity curve changed | 28 of 30 (the other two never trade) |
                  | First bar that differs | 2025-02-03 14:30 UTC for 19 of the 28, the first bar after the first rotation; none earlier |
                  | Pass / fail flips at stage 1 | 0 (the same 8 pass) |
                  | Change in Sharpe, absolute | median 0.075, mean 0.10, largest 0.47 |
                  | Change in Sharpe, signed | median +0.01; 17 up, 11 down |
                  | Change in return | median +0.13 points, largest 1.48 |
                  | Change in trades | median 164 fewer, largest 1,524 |
                  | Forced exits per candidate | median 4, largest 8 (every name that left), 132 in all; at most 0.39% of a candidate's trades |
                  | Names traded | up to 20, then up to 27 |
                  | Sharpe ranking | rank correlation 0.942; 18 change rank, by up to 9 places; the same six on top, fifth and sixth swap |
                  | Run time | 2,054 s / 2,073 s, side by side (three runs sharing the machine) |

                - Read on one candidate with 8 forced exits, fill by fill: each
                  name that left has exactly one fill while it is out, a sell at
                  the next session's first bar (13:30 or 14:30 UTC; 13:35 on two
                  days, not traced). Over all 30 candidates: no fill in a name
                  before it entered, and every entering name is traded by some
                  candidate at its first session's open, so its history from
                  before its first month is there.
                - Reading: on this window the change is the size of the R17 fix
                  over four weeks, not a different picture. No verdict moves and
                  the six leaders are the same six; 7 of the 30 candidates move
                  by more than 0.15 of a Sharpe point either way. By
                  strategy type the mean change is between -0.13 (moving
                  average, 2 candidates) and +0.14 (momentum, 4): too few of
                  each to say a type gains or loses.
                - Not measured: the whole 24 months (14 rotations), the
                  evaluation folds' 63-session length, memory at 27 to 31 names
                  (the three runs here held 1.7 to 1.9 GB each at nine months),
                  the stages after stage 1 on a timeline with real bars.
                - Harness and outputs (session scratchpad, may be cleared):
                  `test_zz_engine_timeline.py`, `run_engine_timeline.sh`,
                  `compare_engine_timeline.py`, `out_engine/` in the 677269d4
                  scratchpad.
      - [x] Dataset: backfill the union of the names in the timeline, not 20. Done
            2026-11-18 on B: 31 names, 26 monthly backfill versions, merged into
            `raw_bars_20261118T234501Z_043e50ad` (532 sessions, two IEX holes left out
            by name). Box ticked 2026-11-19; it had been left open.
      - [x] Export: the timeline as a versioned dataset (decided 2026-11-18): the
            dataset definition, a command that writes it from the database (only
            from versions that stamped, completed rotation records name as new), a
            loader, and the export's lifecycle added to the reset's keep list. All
            four pieces were written 2026-11-19 (the user: "okay yes lets do 1 and
            2", then the loader and the keep list the same day), one commit each
            for the export, the loader and the keep list, **merged as PR #192**
            (`7e02d071e`) and run on B the same day (last box below). Box ticked
            2026-11-19:
        - [x] Dataset definition (`UNIVERSE_TIMELINE_DATASET`, folder
              `universe_timeline/`): one row per name per list (list id, in force
              from, in force to, name, rank in the candidate pool). No partition
              columns, so a version is one file; the 24-month timeline is 300 rows
              in about 4 KB. Asked first by the user ("does 1 mess up our parquet
              runtime?"), checked in the code: nothing walks every dataset
              definition; "newest validated version" lookups filter on the dataset
              name, so a timeline is never read as bars; the writer adds the
              symbol / year / month columns for bars and corporate actions only (a
              dataset with no partition columns was written and read back on the
              project's pyarrow); publish and pull go by path. Two things the change
              had to bring: an entry for the new name in the dataset-version
              validator (`SUPPORTED_SCHEMA_VERSIONS`), and its own read path later,
              because the bar reader walks symbol / year / month folders.
        - [x] `atp universe export-timeline --plan | --enforce [--data-root]`
              (`UniverseTimelineExportService`). The timeline is read from the
              rotation records (what each step did) and checked against the
              universe versions (what was in force when); they must agree. Refused,
              with nothing written: no timeline, steps under different rules or
              with none, a first step that is not the window's first day, a step
              naming a list that is missing, was never in force, has no members or
              starts at another time than its step, a gap or an overlap between two
              lists, a last list something else retired, a no-change step naming
              another list than the one in force. A second export of the same
              timeline writes nothing (`up_to_date`); a timeline one month longer
              is a new version. The check is a content hash over the rules, each
              step's time and outcome and each list's dates and members, without
              database ids, so two databases holding the same timeline give the
              same value. Registered through the validating path, with the
              checksum row; a failed registration removes the written folder.
              The registry table requires a price basis and a bar interval, which a
              timeline does not have: the row carries the stand-ins the corporate
              actions dataset uses (raw, one day) and names them in its metadata
              (`registry_stand_ins`).
          - Tests: `test_universe_timeline_export_service.py` (29: what is
            written, the registry row, written once, the hash, 17 planted
            faults), one export of a timeline built by the real rotation in
            `test_universe_timeline_service.py`, the command in
            `test_universe_cli.py`, the validator entry in
            `tests/contracts/validators/test_dataset_version.py`.
          - Run on a copy of the laptop's 24-month scratch timeline (the one that
            equalled B's step for step): 25 steps (15 rotated, 10 unchanged), 15
            lists, 300 rows, 31 names, last list open from 2026-10-30 22:00 UTC;
            content hash `b3c483d6b66e…b62ce4`. A second run reported `up_to_date`
            with the same version id. B's own export should give the same hash;
            that is the check to make there.
        - [x] Loader (`load_universe_timeline`, written 2026-11-19):
              one timeline read by its version id, never "the newest", so a run
              names the timeline it traded on the way it names its bars. Returns a
              `UniverseTimeline` that answers `members_at(moment)` and
              `period_at(moment)`. A list is in force from its start up to, not
              including, its end, so the moment of a rotation belongs to the new
              list; before the first step there is no list (no names). The time
              must carry a zone. The file has its own read
              (`ParquetUniverseTimelineRepository`), because the bar reader walks
              symbol / year / month folders. On load the content hash is computed
              again from the file and the row's steps and rules and compared with
              the registered one. Refused: a version that is not registered, is
              not a validated timeline (a bars version, for one), is registered
              without its rules, steps or hash, has no file, or whose file does not
              match (a name swapped, rows cut off, a step dropped from the row).
          - Tests: `test_universe_timeline_loader.py` (19) and
            `tests/storage/test_parquet_universe_timeline_repository.py` (5).
        - [x] The export's lifecycle (`universe_timeline`) added to the reset's keep
              list (`BUILT_RESEARCH_LIFECYCLES`; written 2026-11-19).
              A reset deletes the universe versions and rotation records the export
              was made from, so after one the export is the only copy. Tests in
              `test_worker_state_reset_service.py`, one of them the real export,
              then the real reset, then the real loader.
          - Rehearsed on a throwaway copy of the laptop's 24-month timeline
            database: before the reset 40 universe versions, 12,066 member rows,
            25 rotation records; after it none of the three, and the export's row
            and checksum row still there (`kept built 1`). The timeline loaded
            with the same content hash before and after, 20 names on every date
            asked from 2024-11-18 on and none on 2024-11-15. An export after the
            reset is refused ("holds no universe timeline"); it does not write an
            empty version over the kept one.
          - Seen beside this, not fixed here: `test_reset_clears_state_but_keeps_pulled_dataset_versions`
            fails when its file is run alone, on `main` too
            (`skipped_missing == ['fill_quality_metrics']`). The model for that
            table is not imported by `storage/sor/models/__init__.py`, so the test
            database has the table only when another collected test file imports
            it. It passes in the full suite. Not a new finding (the user,
            2026-11-19): it is [5.8 #2] in `interview-study-revisit-backlog.md`,
            seven model files missing from the package, fix recorded there as the
            imports plus a test that every model file is imported. Reproduced
            2026-11-19: loaded the way Alembic loads them, the models declare 83
            tables and those seven are not among them. Fixed the same day in its
            own commit on this branch (the user: "Now, own commit"); the record is
            in the backlog file, and its box there stays open until the merge and
            an autogenerate check against Postgres.
        - [x] On B, after the merge and deploy: `atp universe export-timeline
              --plan`, then `--enforce`; the content hash should equal the
              laptop's (`b3c483d6b66e…b62ce4`). Then the real reset that checks the
              keep rule (the "Merge and deploy the reset's keep rule" box).
              **Done 2026-11-19**, after PR #192 (`7e02d071e`) was on both boxes.
              `--plan`: `planned`, 25 steps (15 rotated, 10 unchanged), 15 lists,
              300 rows, 31 names, content hash equal to the laptop's, nothing
              written. `--enforce`: `created`
              `universe_timeline_20261119T220329Z_54a0ff84` (one Parquet file of
              4,114 bytes, registered `validated`, one checksum row). A second
              `--enforce`: `up_to_date`, same id. Loaded on B through
              `load_universe_timeline`: 15 lists, 31 names, the same hash, no
              names on 2024-11-15 and 20 on each date asked from 2024-11-18 on.
              Outputs in `~/rehearsals/timeline_export_20261119/` on B.
      - [x] Memory measured again at the union's size (it grows with the number of
            names; a 12-month run at 22 names is about 1.7 GB of 3.0 GB). Measured
            2026-11-23 by the admission rehearsal on B, on the timeline's names
            for each window out of the 24-month dataset (31 names): nine-month
            runs peak at 1,850 MiB of 3,055 with nine candidates' results kept.
            The numbers are in hook layout piece 5.
      - Measured 2026-11-16 (five more dry runs on B through `worker_job.sh`, 89 to
        133 s each, all exit 0, outputs in `~/rehearsals/churn_20261116/` on B;
        nothing kept, five more candidate rows as audit records). Each run starts
        from no universe, so each is a fresh top 20 and not what A's keep-until-rank-30
        rule would produce month to month:

        | As of | Names passing 70% coverage | Same as the 2024-11-18 list | Changed since the previous sample |
        |---|---|---|---|
        | 2024-11-18 | 37 | 20 | |
        | 2024-12-16 | 29 | 17 | 3 |
        | 2025-05-19 | 45 | 17 | 3 |
        | 2025-11-17 | 73 | 17 | 4 |
        | 2026-05-18 | 79 | 14 | 5 |
        | 2026-08-17 | 90 | 13 | 4 |

        - A fixed list is 17 of 20 right for the first year and 13 of 20 by month 21.
          Twelve names are in all six lists (AAPL, AMD, AMZN, AVGO, BAC, GOOG, GOOGL,
          INTC, MSFT, NVDA, PLTR, TSLA).
        - 35 different names across the six samples. Four left and came back (CSCO,
          MU, PFE, WMT): names near rank 20 flicker, which is what A's rule damps, so
          the true month-by-month figure needs the timeline builder.
        - Early in the window the list is decided mostly by coverage: 20 names are
          picked from 29 to 37 that pass. By 2026 there are 79 to 90 to choose from.
          The dip from 37 to 29 a month later is not explained.
        - Consequence for memory: bars are needed for more names than 20. Loading
          every name for a whole run would scale the 1.7 GB of a 12-month run by the
          number of names; loading a name only for the months it is a member (plus
          warm-up) would not. To be designed with the engine change.
      - Read 2026-11-16: `config_hash` cannot carry the rules. A candidate's hash
        includes the coverage minimum; the active version's hash covers only its
        symbols and the rotation thresholds; neither includes the pool source. And a
        month whose list does not change writes no new version (`config_hash_
        unchanged`, the earlier version stays in effect), so "computed, unchanged"
        and "never computed" look alike. The builder needs its own record of the
        rules and of the months done.
      - Read 2026-11-16, what the builder has to copy from A
        (`paper_trading_golden_path_orchestrator.py`, `universe_rotation_service.py`):
        - When: the end-of-day chain runs the rotation on the last trading day of
          each month, after the close, so the new list is in force for the first
          session of the next month. The window's first entry is a start from nothing.
        - The churn guard is on (`force_rotation=False`). A proposal that would change
          more than 30% of the list is refused: the step fails and the universe stays
          as it was. In a timeline that month is "unchanged, guard", which the
          builder must tell apart from a failure of the pool or the scoring (stop the
          build).
        - A month whose proposal equals the current list is skipped and nothing is
          stored: the rotation record is built and not saved. On A too, "ran and
          changed nothing" cannot be told from "did not run".
      - [x] Decided by the user 2026-11-16 ("Save the skipped record"): the builder's
            record of the months done is the rotation record, and a month with no
            change now saves one (`UniverseRotationService.rotate`, status `skipped`,
            reason `config_hash_unchanged`). No new table, no migration. The record and
            the result name the version that stays in force; before, they named a
            proposed version that was never stored, so the step reported 0 symbols.
            Its rebalance-run reference is empty, since that run is not stored either.
            What changes on A: one more audit row in a month with no change. Readers
            checked: `rotation-history` and `rotation-status` list the row with its
            status; the replay summary's "last churn" is empty after a no-change month
            (it showed the earlier month's figure); rollback and the version history
            do not read it.
      - Read 2026-11-16, while building: when the churn guard can refuse. The
        rotation has its own budget of six changes for a 20-name list, so changes
        driven by rank alone never exceed 30%. Only names that are no longer
        candidates at all are removed regardless of the budget: gone from the pool, or
        failing a filter such as the 70% coverage check. Seven or more of those in one
        month is over 30%, the proposal is refused and the list stays, with those
        names still in it. The removals also use up the budget for additions, so six
        such removals in a month leave the list at 14 names until later months refill
        it. Both are A's behaviour and the timeline will show them (`refused` steps,
        `symbol_count` per step). Not measured: whether either happens on real data
        is read off the first real build. The coverage check was added for research;
        A's scheduler runs without it.
      - Measured 2026-11-16 on the laptop (a throwaway SQLite file, real provider
        calls, the real command with `--min-bar-coverage 0.70 --enforce`; not yet on
        B). First run, window 2024-11-18 to 2025-01-02, three steps in 286 s, exit 0.
        Second run on the same file with the end moved to 2025-02-03: the three
        stored steps reused, only January fetched, 103 s. A third run without the
        coverage option was refused with both sets of rules named, exit 1.

        | Step | Outcome | Names passing 70% coverage | Added | Removed |
        |---|---|---|---|---|
        | 2024-11-18 (start) | rotated | 37 | the 20 of the earlier dry run | |
        | 2024-11-29 | unchanged | 34 | | |
        | 2024-12-31 | rotated, 30% | 22 | GM, KO, SMCI | BA, MRK, MSFT |
        | 2025-01-31 | rotated, 20% | 40 | JNJ, MSFT | GM, SMCI |

        - 24 names in the union after four steps.
        - **Finding: the coverage check removes MSFT for January 2025.** All three
          December removals were coverage exclusions, not rank: MSFT's share of
          complete five-minute bars over the last 20 sessions went 0.84, 0.83, 0.68;
          BA 0.78, 0.72, 0.63; MRK 0.74, 0.76, 0.65. Nearly every name dipped in the
          sessions to 2024-12-31 (AAPL 0.95 to 0.90, NVDA 1.00 to 0.95) and the
          number passing fell from 37 to 22. The half days (11-29, 12-24) are counted
          at their real length, so this is thin trading on IEX over the holidays,
          not a counting error. It fits the earlier unexplained dip (37 to 29 on
          2024-12-16). MSFT is back a month later.
        - What it means: a 70% line chosen on November's numbers sits inside the
          seasonal swing of names near it, so the list changes for a reason that has
          nothing to do with the stocks. Three such removals used half of the month's
          budget of six changes; a fourth would have left the list at 18 names.
        - [x] Decided by the user 2026-11-16 ("yes lets do 2 then"), after the three
              options were explained (leave as is; a lower line to stay than to
              enter; a longer measuring window than 20 sessions): **two lines**. A
              name needs the minimum (70%) to enter; a name already in the universe
              in force stays eligible down to a lower line. Same idea as the rank
              rule (add at 20, keep until 30).
        - [x] Built 2026-11-16, off unless asked for: `--held-min-bar-coverage` on
              `monthly-rotation` and `build-timeline`
              (`CandidateGenerationConfig.held_min_intraday_bar_coverage`). The
              scoring job reads the members of the universe in force on the scoring
              date and hands them to the scorer; the scorer keeps a held name that is
              under the minimum and at or above the lower line, ranks it with the
              rest, and lists such names in the candidate's stored settings
              (`held_below_entry_coverage`), which the timeline shows per step. The
              lower line needs the minimum and cannot be above it. It is part of the
              candidate's hash and of the timeline's stamped rules, so a one-line and
              a two-line build are different timelines. The first step of a timeline
              has no universe in force, so every name needs the minimum there. A's
              scheduler passes neither option and is unchanged.
        - [x] The lower line is **0.55**, chosen by the user 2026-11-16 ("okay 0.55")
              from the numbers below. The research timeline's rules are therefore:
              pool `sp500_point_in_time`, daily bars from Alpaca, enter at 70%
              five-minute coverage, stay down to 55%
              (`--min-bar-coverage 0.70 --held-min-bar-coverage 0.55`). Neither
              number is a default in the code; both are given on the command and
              stamped on the timeline.
        - Checked 2026-11-16 with the real command and real provider calls (laptop,
          a fresh scratch file, 0.70 / 0.55, four steps, 356 s, exit 0): at
          2024-12-31 the list is unchanged, with BA, MRK and MSFT listed as kept by
          the lower line (one line removed all three); at 2025-01-31 BA, now at 0.47,
          is removed and JNJ added. The remaining 21 steps were then built on the same
          file (1,938 s, exit 0, no warnings), giving the same 24 months under both
          rules:

          | 24 months, 2024-11-18 to 2026-11-16 | One line (0.70) | Two lines (0.70 / 0.55) |
          |---|---|---|
          | Month ends that changed the list | 19 of 24 | 15 of 24 |
          | Names swapped in after the start | 27 | 16 |
          | Removals of a held name for coverage | 17 | 7 |
          | of those, back at 70% within three months | 12 | 2 (ORCL, GOOG) |
          | Different names over the window (to backfill) | 38 | 31 |
          | List size, every month | 20 | 20 |
          | Months refused by the churn guard | 0 | 0 |

          - Names were kept by the lower line in 8 months, 14 name-months in all (BA,
            MRK and MSFT in 2024-12; JNJ; MRK, MSFT and AVGO in mid-2025; CVX and
            GOOG in 2026-04; MRVL in 2026-09). MSFT is a member in all 24 months.
          - The two lists are identical in 9 of 25 steps and differ by one to three
            names in the others; the final lists differ by one name (JPM / MRVL).
          - The seven coverage removals left: BA, JNJ, META, UNH and CVX, which did
            not recover, and ORCL (0.52) and GOOG (0.54), which did. As predicted
            from the one-line build.
          - Laptop scratch files, not the timeline of record: that is built on B once
            the window is decided.
        - Measured 2026-11-16: the full 25-step build, 2024-11-18 to 2026-11-16, one
          line at 70%, on the laptop's scratch file (2,381 s for the 21 new steps,
          exit 0, no warnings). 19 steps rotated, 6 unchanged, none refused; the list
          held 20 names in every month; 38 names in the union. Names passing 70%
          ranged from 22 (2024-12) to 98 (2026-06): 22 to 64 through 2025-08, 54 to
          98 from 2025-09 on.
          - A held name fell under 70% 17 times in 24 months, so 17 of the removals
            under one line were for coverage. They are not only holiday months: three
            in December 2024, eight in June to August 2025, the rest scattered.
          - Twelve were temporary (back at 70% within one to three months): MRK,
            MSFT twice, JNJ, AVGO, KO, ORCL, FCX, NKE, GOOG twice, UNH. Four were a
            name thinning out for good (BA, META, UNH in 2025-06, CVX). One is too
            recent to tell (SNDK, 2026-09).
          - Each dip followed month by month under a lower line (a name is kept while
            it is at or above the line, until it is back at 70%):

            | Lower line | Temporary dips ridden out (of 12) | Temporary dips still removed | Name-months held under 70% |
            |---|---|---|---|
            | 0.65 | 3 | 9 | 6 |
            | 0.60 | 8 | 4 (ORCL, GOOG twice, UNH) | 17 |
            | 0.55 | 10 | 2 (ORCL at 0.52, GOOG at 0.54) | 19 |
            | 0.50 | 12 | 0 | 26 |

          - The four names that thinned for good are removed under every line, at
            most one month late at 0.55 or above. At 0.50 CVX is held four months at
            51 to 60%.
          - At 0.60 two of the eight sit on the line (KO 0.601, JNJ 0.604).
          - Limits: 17 cases in one two-year window; counted on the one-line build,
            so the two-line build will differ a little because different names are
            held; the line is chosen on the same window the strategies will be tested
            on (it is a rule about data, the same for every strategy, and uses no
            returns).
      - [x] The hook reports a refused rotation as `rotation_refused: ...`
            (2026-11-16): still a failed step for the scheduler and the command, now
            with the candidate's counts. The builder records it as a `rejected`
            rotation record.
      - Not decided: A's own refused month still leaves no record, because its chain
        rolls the step back. Whether A should keep one has not been asked.
      - Decided 2026-11-16 (the user, asked with 12 / 18 / 24 months as the choices):
        **the admission window is 24 months in total.** Reasons given with the
        question: both timeline builds covered 24 months with a full list every
        month; it allows about a six-month holdout (yearly Sharpe uncertainty about
        1.4, against about 2.0 for three months); no single run spans the whole
        window, so the longest run stays at or under 12 months (about 1.7 GB of B's
        3.0 GB). Known cost: only 22 names passed the 70% coverage line at the old end
        (2024-12). Before this, "about two years" was a proposal and never agreed
        (the user, earlier the same day: "so 2 year is that too long though?"). The
        split into selection / evaluation / holdout is the next decision.
      - Decided 2026-11-16 (the user, asked with 9 / 9 / 6, 12 / 6 / 6 and 12 / 8 / 4
        as the choices): **the split is 9 months selection, 9 evaluation, 6 holdout.**
        This replaces the 12 / 6 / 6 pencilled in above. Reasons given with the
        question: nine months of evaluation fit three test folds of about 63 sessions
        (the minimum useful fold is about 60), so a "most folds must pass" rule has a
        middle (2 of 3) where six months fit only two; selection only ranks, and its
        yearly Sharpe uncertainty goes from about 1.0 to about 1.15; the longest run
        drops from 12 months to 9 (about 1.4 GB on B, interpolated between the measured
        6- and 12-month points, not measured). Known cost: selection sees three fewer
        months, and Monte Carlo over nine months takes about 2.25 times as long as
        over six. On the window the timeline builds used (2024-11-18 to 2026-11-16)
        the pieces are: selection 2024-11-18 to 2025-08-17, evaluation 2025-08-18 to
        2026-05-17, holdout from 2026-05-18.
      - Decided 2026-11-18 (the user, asked with "both", "2 of 3 folds", "pooled
        only" and "keep any 1 of 3" as the choices): **the pass rule over the three
        test folds is both: at least 2 of 3 folds pass, and the three test periods
        joined into one nine-month record clear the same filter.** This is R2's
        "pooled or median" box; with three folds a median rule is the 2-of-3 rule.
        Numbers given with the question, from a simulation on random numbers
        (independent folds, normal, fold standard error √(252/63) = 2.0 against the
        0.3 line; not measured on our data): share that passes at a true Sharpe of
        0.0 / 1.0 / 2.0 is 82% / 95% / 99% under today's any-1 rule, 41% / 70% / 90%
        under 2 of 3, 40% / 73% / 93% pooled, 33% / 64% / 88% under both. The two
        single rules disagree on about 16% of no-skill strategies. No rule is very
        selective at a 0.3 line over nine months; the line itself is the calibration
        parked under R5 / R16. Built 2026-11-20 (hook layout piece 3b, not
        committed): 2 of 3 in the walk-forward stage, the nine-month record as
        Monte Carlo's base run held to the filter (the two 2026-11-20 decisions
        below; the curves are not joined).
      - Decided 2026-11-19 (the user, asked with "include it always", "leave it out"
        and "leave it out, and require 9 months" as the choices): **a fold whose
        train window failed still puts its test period into the pooled record.**
        The pooled record is the full nine months for every strategy, so all are
        judged on the same days and the same length; the failed train check counts
        against the strategy in the 2-of-3 part only. Reasons given with the
        question: a strategy's parameters are the same in every fold (nothing is
        fitted on the train window, `walk_forward_stage.py`), so the test period is
        an out-of-sample record either way; leaving folds out shortens the record
        to six or three months (yearly Sharpe uncertainty about 1.4 or 2.0 against
        1.15 for nine). Met by construction since piece 3b (2026-11-20): the
        record is one run over the whole evaluation piece for every candidate
        that reaches Monte Carlo.
      - Decided 2026-11-20 (the user, asked with "selection piece", "rolling, as
        today" and "no train check" as the choices): **every fold's train window is
        the selection piece.** Found while reading for the hook layout: a fold
        passes only if its train run and its test run both clear the same filter
        (`wf_mc_filter`), and with rolling windows of one fold's length, fold 2's
        train window is fold 1's test window and fold 3's is fold 2's. A strategy
        that fails test period 1 then fails folds 1 and 2, so "2 of 3 folds" would
        in effect require test periods 1 and 2; the pass rates given with the
        2026-11-18 question assumed three independent test periods. With the
        selection piece as the train window no train window touches a test day and
        "2 of 3" means two of the three test periods. Known and accepted: the train
        check is then a formality (stage 1's filter is stricter than the
        walk-forward's on every line, on the same days), so the 2026-11-19 rule for
        train-failed folds stands but should have nothing to apply to; fold 3's
        train window ends six months before its test starts; the overfitting
        report's train-against-test drop compares a nine-month Sharpe with
        three-month ones. Built 2026-11-20 (piece 3b, committed `f0b2befda`). "Stricter on
        every line" is now held by a test on the hook's own filters.
      - Decided 2026-11-20 (the user, asked with "required" and "optional" as the
        choices): **a job that switches the admission layout on must name its
        dataset**, one made by `atp datasets build-window`. With the timeline
        decision below, a layout job names three things (layout, timeline,
        dataset) or is refused with the missing one named. Reasons given with
        the question: a built window dataset is the only kind checked for
        missing sessions and price jumps; and the fallback (the backtest's own
        dataset, when long enough) has no use while the holdout date is
        2026-05-18, because the layout refuses any run dated before it, so a
        historical replay cannot use the layout either way. Built 2026-11-20
        (hook layout pieces 3a, committed, and 3b, committed `f0b2befda`).
      - Decided 2026-11-20 (the user, asked with "refuse it" and "allow it" as
        the choices): **the admission layout requires a universe timeline.** A
        research job that names the layout and no timeline is refused with the
        option to add, not run on the list in force on the window's first day
        for 18 months. Reason given with the question: that run would finish and
        report believable numbers on a universe the platform never traded, and
        could happen by leaving one option out. A fixed-list comparison stays
        possible through a timeline that holds one list (it reproduced the
        fixed-list run exactly in the engine measurement). Built 2026-11-20
        (hook layout piece 3b, committed `f0b2befda`).
      - Decided 2026-11-20 (the user, asked with "evaluation's first day" and
        "selection's first day" as the choices): **in the admission layout the
        regime labels are built from the list in force on the evaluation piece's
        first day.** The 2026-11-19 rule said "the window's first day" when there
        was one window; the regime stage now reads the evaluation piece only, so
        the rule is applied to the days it reads. The selection piece's first-day
        list would be nine months and six rotations old when those days begin.
        The stage is report only either way. Built 2026-11-20 (hook layout piece
        3b, committed `f0b2befda`), as one rule for both layouts: the list in force on
        the first day the regime stage reads.
      - Decided 2026-11-20 (the user, asked with "one continuous run", "joined
        folds" and "measure both first" as the choices): **the pooled nine-month
        record is one continuous simulation over the evaluation piece**, not the
        three fold test runs stitched end to end. Reasons given with the question:
        every simulation starts with the full cash and no positions, so a stitched
        record has two restarts in it and needs code to chain the curves and merge
        the trade lists; the continuous run is the run Monte Carlo needs anyway and
        already holds to the same filter (`monte_carlo_aggregator.py`, a base run
        that fails the filter fails the stage), so it costs no simulation. With it
        the 2026-11-19 rule is met by construction: the record is the full nine
        months for every strategy, whatever its folds did. Known cost: the two
        halves of the pass rule come from different simulations (the folds
        restart, the continuous run does not). Expected to agree closely (a
        restart moved a curve by about ten basis points in the R17 measurement);
        not measured on this window.
        **Corrected 2026-11-20, the same day, when the pass rule was put under
        test:** the reason above about Monte Carlo is wrong. Monte Carlo holds
        the base run itself only to the thresholds a resampled path cannot
        measure (trades, consistency, profit factor, win rate, turnover). Sharpe,
        total return and drawdown are checked on the resampled paths, 60% of
        which must clear (`monte_carlo_stage.py`, "Two kinds of threshold"). The
        mistake was in the reading given with the question: `passed = base_run_ok
        and enough_paths` was quoted without reading what `base_run_ok` covers.
        The decision itself stands (one continuous run); what holds that run to
        the filter is the next decision.
      - Decided 2026-11-20 (the user, asked with "check the record too" and "keep
        Monte Carlo as it is" as the choices): **in the admission layout the
        nine-month run must itself clear Sharpe, total return and drawdown,
        besides Monte Carlo's check on its resampled paths.** Measured before the
        question, on the stages the hook builds, with scripted daily returns (a
        loss through all of fold 1, gains in folds 2 and 3, so two folds of three
        pass; the filter's drawdown limit is -35%):
        - record +94%, drawdown -47%: 2,000 of 2,000 paths clear (deepest path
          drawdown -14.5%, median -5.0%). Monte Carlo passed it.
        - record +31%, drawdown -40%: 1,997 of 2,000. Passed.
        - record +15%, drawdown -47%: 1,818 of 2,000. Passed.
        - record -22%, drawdown -47%: 0 of 2,000. Failed.

        Resampling keeps the sessions' returns and discards their order, so a
        losing streak is scattered and the paths' drawdowns are shallow. Sharpe
        and total return hardly depend on order, so a record that fails on those
        fails on its paths as well; drawdown is the gap. The stress gate
        eliminated the three that passed (its own limit, -40%, on its cost
        re-runs, which in a scripted run repeat the base run), which leaves a
        real drawdown between -35% and -40% unguarded and is a different rule.
        Scripted returns, not our bars: this shows the mechanism, not how often a
        real candidate falls in the gap.
        Built the same day (hook layout piece 3b, committed `f0b2befda`):
        `MonteCarloStageConfig.base_run_clears_filter`, off by default, set by the
        hook for the admission layout only, not a YAML key. With it the base run
        is filtered on all of `filter_config` and a failed record's reason reads
        like `base run: max_drawdown -0.272 < threshold -0.2`. The 90-day layout
        and the YAML pipelines judge the base run as before.
      - Decided 2026-11-20 (the user, asked twice): **the holdout score is kept in
        the research step's summary, and the holdout run leaves no row in the
        database.** Asked first with "existing tables", "pointer on the candidate"
        and "new report table" as the choices, and "existing tables" was chosen:
        the run saved like any other with `window_role = "holdout"`. I had
        described that as costing nothing. That was wrong (my mistake, found by
        reading before anything was built): about ten lookups in five services
        take the newest run or metrics row of a strategy without asking what
        kind of run it is. `auto_demotion_service._latest_metrics_for_strategy`
        and `quality_based_reallocation_service._latest_metrics` take it as the
        strategy's latest performance (the second leaves out bench re-simulation
        runs and nothing else); `auto_promotion_service` and
        `strategy_governance_service` fall back to it for a candidate with no
        source run; `strategy_catalog_service` shows it. A holdout run is
        written last, so it would have been that row, and a bad holdout would
        have demoted a strategy or cut its allocation: the holdout as a gate by
        the back door, against the 2026-11-15 decision. Asked again with that
        said, with "result file only", "own table, no run row" and "existing
        tables + filters" as the choices. Chosen: result file only. Known cost:
        comparing holdout scores across months means reading result files, not
        one query; a table can be built when the "holdout as a gate" review is
        planned. Built the same day (hook layout piece 4, committed `c612d0a9d`).
      - Found 2026-11-20, read from the code, not measured, not changed: **those
        lookups already read a run that is not the candidate's record.** After a
        six-stage research run the last simulation written for a survivor is the
        stress stage's re-run at a multiple of costs (two times, then three in
        the full profile), not its evaluation run. Promotion and governance
        read the candidate's source run first and reach the newest row only
        without one; demotion and allocation quality take the newest row. Not
        traced: how often those two are reached for a research-born strategy
        before it has live performance snapshots of its own, and whether a
        cost-stressed row there has changed any decision. It belongs to the
        portfolio plan, not this sprint; recorded here because this is where it
        was seen.
      - Decided 2026-11-16 (the user, asked with "fixed, moved on a schedule", "rolling
        monthly" and "fixed now, decide later" as the choices): **the holdout date is
        fixed at 2026-05-18 and moves on a schedule.** One date in one place, checked
        by the validator (R6's open box): no gate reads that day or a later one. It
        only moves forward, six months at a time, and each move is recorded here.
        Between moves the holdout grows from 6 to 12 months and every month's
        candidates are judged on the same selection and evaluation days. Read from
        that rule, not asked separately: the first move falls due when the holdout
        reaches 12 months, 2027-05-18, and takes the date to 2026-11-18. Known cost:
        the gates do not see the newest 6 to 12 months; that stretch is covered by the
        holdout report and by the bench's shadow tier. This matches the deployment
        plan's "most recent 6-12 months, never tuned on". Not decided: whether the
        selection and evaluation pieces move with the date at each move (the natural
        reading, each six months later) and what is recorded about days that leave
        the holdout after having been scored.
      - Found 2026-11-16, read from the code, not decided: **an ordinary worker run
        deletes the timeline.** `atp worker run` resets B's database unless
        `--no-reset` or `--resume` is given (`cli/commands/worker.py`, `reset=not
        (args.no_reset or args.resume)`), and the reset's table list includes
        `universe_versions`, `universe_members`, `universe_rotation_records`,
        `universe_rebalance_runs` and `universe_snapshots`
        (`worker_state_reset_service.py`). Pulled datasets are the only thing a reset
        keeps. Neither of B's timers runs `worker run` today (nightly `datasets pull`,
        Saturday `worker bench-resim`; the re-sim command checks the environment and
        does not call the reset in the part read, not traced further). So a stored
        timeline is safe until someone runs a fixture on B. Also open with it: a
        platform replay creates its own universe version, which the timeline builder
        would refuse to share a database with. The engine change (next box) has to
        say where the timeline lives while other jobs use B: kept by the reset the way
        pulled datasets are, rebuilt before each long run (about 25 provider-backed
        steps), or exported to a file the engine reads. To be asked before that PR.
      - Decided 2026-11-18 (the user, asked with "versioned dataset", "reset keeps
        it" and "rebuild each run" as the choices): **the timeline is exported as a
        versioned dataset and the research engine reads that.** It is built once in
        the database, exported through the versioned dataset store next to the bars
        (no raw files), survives a worker reset the way the bars do, and a result
        names the timeline version it used. The engine does not read the universe
        tables, so a replay's own universe version does not collide with it. To
        build with the engine PR (built ahead of it instead, in PR #192, so the
        engine PR holds only the change that moves results): the export command,
        the loader, and the rule that
        an export is only ever produced from a database timeline (with its stamp:
        first day, pool source, bar source, both coverage lines). Until the export
        exists the timeline on B is still only in the database: do not run `atp
        worker run` on B without `--no-reset`. (Lifted 2026-11-19: the export is
        on B and a real reset kept it; see the reset box below.)
      - Found 2026-11-19, read from the code and checked on B (read-only query), not
        decided: **a worker reset would also drop the 24-month dataset's
        registration, not only the timeline.** The reset keeps a `dataset_versions`
        row only when its metadata has `pulled_from`
        (`worker_state_reset_service.py`, `_delete_unpulled_dataset_versions`), and
        `build-window` does not write that key. On B today: the window dataset
        (`raw_bars_20261118T234501Z_043e50ad`, lifecycle `research_window`) is not
        marked pulled, and neither are the 26 backfill versions it was merged from;
        52 other rows are. The Parquet files are never touched by a reset, so the
        bars would stay on disk with no row pointing at them. So "survives a worker
        reset the way the bars do" (the decision above) holds for pulled bars only.
        A timeline export written on B would be in the same position.
      - [x] Decided 2026-11-19 (the user, asked with "keep built research data", "publish
        from B and pull back" and "leave the reset as is" as the choices): **a reset
        keeps research datasets built on the worker.** Built the same day, committed
        and pushed on branch `research/package-b-timeline-export`; the PR opens
        together with the export (the user, 2026-11-19, asked with "PR later", "PR
        now" and "leave uncommitted" as the choices):
        `BUILT_RESEARCH_LIFECYCLES` in `worker_state_reset_service.py` (today the
        research window; the timeline export joins it when it exists). A reset keeps
        a row with one of those lifecycles and each version it names in
        `source_versions`, and deletes every other row that is not pulled, as before.
        Kept by lineage, not by type: a backfill no kept window names is still run
        state. `--drop-pulled-datasets` drops pulled rows only; built rows, and a
        pulled version a kept window was merged from, stay. There is no switch that
        drops built rows. The summary gains `kept_built_dataset_versions`. Tests:
        seven added to `test_worker_state_reset_service.py`; the four that test what is kept fail under the old
        rule (emulated by emptying the list), the others pin what did not change (a
        merged dataset of a run does not protect its sources; unreadable metadata is
        run state). Checked against B's rows with a read-only query, not by running a
        reset: the window names 26 sources and all 26 have a row; the new rule would
        keep 27 as built and 60 as pulled and delete none, where the old rule deleted
        those 27. Not on B until merged and deployed, so the `--no-reset` warning
        stands until then, and for the timeline until its export exists.
      - [x] Merge and deploy the reset's keep rule to B, then check it there (a
        reset's summary shows `kept_built_dataset_versions` 27). Until then the
        `--no-reset` warning stands. The check is a real reset, and a real reset
        deletes the timeline, so it waits for the export to be on B as well; that
        is why the rule's PR opens with the export and not on its own. Checked
        2026-11-19: no timer on B resets (the Saturday bench re-sim and the nightly
        pull do not call it); only `atp worker run` and `atp worker reset` do.
        - **Done 2026-11-19** (PR #192, `7e02d071e`; the user chose "Back up, then
          reset"). First a read-only preview with the reset's own rule: 88 dataset
          rows, 28 kept as built (the window, its 26 backfill versions, the
          timeline, so 28 and not the 27 written above), 60 kept as pulled, none
          deleted. Then a full `pg_dump` (10.4 MB, 91 tables, listed back with
          `pg_restore -l`), then `atp worker reset` through `worker_job.sh`.
          Its summary: `kept_built_dataset_versions` 28,
          `kept_pulled_dataset_versions` 60, `rows_deleted` 307,120 over 16
          tables, none missing. The preview and the reset agree row for row.
        - What it deleted, the large ones: `missing_bar_incidents` 258,251,
          `ingestion_checkpoints` and `symbol_date_coverages` 16,523 each,
          `universe_members` 15,359, `feature_dataset_versions` 180,
          `universe_versions` 47, `universe_rotation_records` 25, and the 6
          experiments and 16 simulation runs of earlier work.
        - After it: both built registrations are there and `validated`
          (`raw_bars_20261118T234501Z_043e50ad`,
          `universe_timeline_20261119T220329Z_54a0ff84`), all 26 backfill
          versions the window names are registered, the 1,613 checksum rows are
          untouched, the data root holds the same 44,013 files (1,227 MB), and
          the timeline loads with the same content hash. An export after the
          reset is refused ("holds no universe timeline") and one timeline
          version remains on disk and in the registry.
        - **The `--no-reset` warning is lifted.** From here the timeline on B is
          the export only. Extending it by a month means building it again in
          the database first (`atp universe build-timeline`, which calls the
          provider) or restoring the universe tables from the backup.
        - Kept on B in `~/rehearsals/reset_check_20261119/`: the backup
          (`before_reset.dump`), counts before and after, the reset's output.
          The backup is the only copy of the 32 candidate lists, among them the
          7 no rotation record names (trace still owed), and of the backfill's
          ingestion bookkeeping. Not traced: whether anything reads that
          bookkeeping later (a later backfill that resumes from checkpoints,
          for one).
      - [ ] Seen while building it, not traced: a kept window is registered `validated`,
        and a platform replay's feature and summary hooks fall back to the newest
        validated raw-bars version when they are not handed one
        (`get_latest_validated`; `features_hooks.py`, `ingestion_hooks.py`). So after
        a reset a fixture run could read the 24-month window through that fallback.
        The same was already true of the 60 pulled rows, and of the window between
        resets. Whether the fallback fires in a fixture run was not followed.
      - Traced 2026-11-19 (read-only query on B): the 47 `universe_versions` rows are
        15 versions that were in force (14 retired, 1 active, source `rebalance`: one
        per rotated step) and 32 candidate lists (source `custom`) that never were.
        The 25 rotation records (15 completed, 10 skipped) all carry the builder's
        stamp, the 15 completed ones name the 15 in-force versions, and no two
        in-force versions overlap. 25 of the 32 candidates are named by a record;
        the other 7 are named by none (where they came from was not followed). So
        the export is: the versions that stamped, completed rotation records name as
        new, with their members and dates.
      - Started 2026-11-16 20:32 New York on B: `atp universe build-timeline --start
        2024-11-18 --end 2026-11-16 --min-bar-coverage 0.70 --held-min-bar-coverage
        0.55 --enforce` through `worker_job.sh`, output in
        `~/rehearsals/timeline_20261116/` on B. `--plan` first: 25 steps, first
        2024-11-18, last 2026-10-30 18:00 New York.
      - **Built on B 2026-11-16** (finished about 21:16 New York, 44 minutes, exit 0,
        status `complete`, no errors): 25 steps, 15 rotated and 10 unchanged, none
        refused or failed; 20 names in every month; names passing the 70% line 25
        (2024-12) to 98 (2026-06); names kept by the lower line in 8 months, 14
        name-months (BA, MRK, MSFT, JNJ, AVGO, CVX, GOOG, MRVL). Every step equals the
        laptop's two-line build of the same afternoon on outcome, names added and
        removed, list size, eligible count, churn and names kept by the lower line,
        so two builds on two machines and two databases (SQLite there, Postgres
        here) gave the same timeline. The union is 31 names: AAPL AMD AMZN AVGO BA
        BAC C CSCO CVX GOOG GOOGL INTC JNJ META MRK MRVL MSFT MU NFLX NVDA ORCL PFE
        PLTR SCHW TSLA UBER UNH V WFC WMT XOM. This is the list the five-minute
        backfill covers. B's database now holds the timeline; see the reset finding
        above before running any fixture there.
      - Three lengths to keep apart: how long a platform
        replay runs (`two_year_full.yaml`: 2023-2024), the research lookback inside
        each monthly run (90 days), and the window a strategy is admitted on (this
        one).
    - [x] `atp universe monthly-rotation --screener-source sp500_point_in_time`
          (2026-11-16, merged PR #185): the generator can run for an old `--timestamp`
          outside a replay. The default stays `alpaca_active`, so the scheduler's
          month-end step is unchanged. Tested at the command level; not yet run
          against the provider for an old date.
    - B's database holds no universe versions today (checked 2026-11-16), so a
      back-dated run there writes the first record. A rotation retires the version
      active on its date and activates the new one, so if several dates are ever
      generated they must be run oldest first.
    - [x] Dry run on B (2026-11-16, PR #185 deployed as `28eadfd86` on A and B), through
          `worker_job.sh`, so also the first real job under the memory ceiling (3055m):
          `--timestamp 2024-11-18T00:00:00Z --screener-source sp500_point_in_time`,
          9.5 s, exit 0. Pool 465 index members, 464 scored, 20 proposed: AAPL, BA,
          BKNG, COST, ELV, GOOG, GOOGL, HD, INTU, LIN, MA, MCD, META, MSFT, NFLX, NVDA,
          PFE, UNH, V, XOM. Nothing active was kept; one `candidate` row remains as an
          audit record. The timestamp must be midnight UTC of the window's first day:
          research looks the universe up at that instant and the version is stamped
          with the time given.
    - What the proposed list shows (measured 2026-11-16, six sessions from 2024-11 to
      2026-11, five-minute bars with all five minutes, of 78 a session, averaged):
      NVDA 100%, AAPL 97%, GOOGL 95%, MSFT 87%, PFE 86%, GOOG 85%, META 81%, XOM 78%,
      V 61%, BA 60%, UNH 60%, NFLX 56%, HD 38%, MA 33%, MCD 33%, ELV 25%, BKNG 24%,
      LIN 23%, INTU 22%, COST 8%. Eight of twenty are under 40%.
      - Cause: this feed is one exchange with a few percent of trading, so a
        high-priced share often has no trade there in a given minute, and ingestion
        keeps a five-minute bar only when all five minutes traded. A quiet minute is
        treated as missing data. The same rule and feed run on A (COST, CRM and DIA are
        in today's universe), so this is not only a research matter.
      - GOOG and GOOGL are two share classes of one company: 19 companies, not 20.
      - No index funds in the list: the pool is index members only, while today's
        universe holds some.
    - *Decision, 2026-11-16 (user, after asking whether research should move to
      full-market history now): one feed for research and live until the go-live
      switch (D1's rule stands).* Research on full-market bars and trading on this
      feed would be training-serving skew: lookbacks, volume thresholds and ranges
      tuned on data the live loop never sees. Thin names are handled in the stock
      list instead: a coverage check in the universe generator, written against the
      data (share of five-minute bars over the 20 sessions before the pick), not
      against the feed, off by default. On a full-market feed nearly every name
      passes, so nothing is rolled back at the switch; it stays as a guard.
    - Measured for the threshold (2026-11-16; every index member, 20 sessions before
      each date, names at or above each coverage level):

      | As of | 90% | 80% | 70% | 60% | 50% |
      |---|---|---|---|---|---|
      | 2024-11-18 | 9 | 17 | 37 | 54 | 74 |
      | 2025-11-17 | 26 | 48 | 73 | 99 | 117 |
      | 2026-11-16 | 31 | 57 | 82 | 129 | 158 |

      Passing on all three dates: 16 at 80%, 31 at 70%, 43 at 60%. Of the generator's
      20 for 2024-11-18, 8 pass 70% and 9 pass 60% (BKNG 0%, COST 4%, INTU 6%, LIN 8%
      over those 20 sessions). Median share price: 74 dollars above 80% coverage, 159
      below 40%. Box A's universe today: COST 40%, CRM 44%, ADBE 53%, HD 61%, MA 64%.
    - *Decision, 2026-11-16 (user): 70%.* 80% leaves 17 names at the window's start,
      fewer than the universe holds; 60% admits names missing about 31 of 78 bars a
      day.
    - [x] Coverage check built (2026-11-16, merged as PR #186, deployed to A and B as
          `32ad47995` the same day): `CandidateGenerationConfig.
          min_intraday_bar_coverage` (None = off, the default) and
          `atp universe monthly-rotation --min-bar-coverage 0.70`. A name that passed
          the other checks is rejected as `insufficient_intraday_coverage` when its
          share of five-minute bars over the last 20 sessions is under the minimum;
          every checked name's coverage is stored with its quality metrics.
          `AlpacaIntradayCoverageSource` fetches one-minute bars for the pool and
          counts buckets with all five minutes, ingestion's rule. Sessions are taken
          from the data (a day nobody traded is not a session), because the static
          calendar lists holidays for 2025-2026 only.
      - It checks every name that passed the other checks, not the top of the
        ranking as first planned: the rotation acts on a name's rank among eligible
        names (add at rank 20 or better, keep until rank 30), so a name is judged
        before ranks exist. Cost measured: 84 s for 501 names, paced at one batch of
        20 names every 3 s because the request allowance is shared with A.
      - Checked on real bars: the source agrees with the independent probe on all
        501 names (largest difference 0.0). End to end on the laptop against a
        scratch SQLite file (provider calls real): without the option, the same 20
        names B proposed; with 0.70, 37 of 465 eligible and the 20 are AAPL, AMD,
        AMZN, AVGO, BA, BAC, CSCO, GOOG, GOOGL, INTC, MRK, MSFT, MU, NVDA, PFE, PLTR,
        TSLA, UBER, WFC, XOM (coverage 72% to 100%).
      - About 14 of the 20 are technology or close to it, and GOOG and GOOGL are one
        company. User, 2026-11-16: that is fine; the universe is chosen on data
        quality, not on sector.
    - [x] The rotation uses the candidate it just scored (same change). It used to
          take "the latest candidate by effective date", so a second candidate for
          the same date (B has one from the dry run) or a later-dated one would have
          been picked up instead. Live behaviour is the same whenever the scoring
          step succeeds.
    - [x] A failed scoring step stops the rotation, for every caller (user's decision
          2026-11-16: "Stop the rotation"; built the same day, committed, PR pending, branch
          `research/package-b-window-split`). Before, the rotation went ahead on the
          latest stored candidate with only a warning, which on A's month-end path
          meant a rotation on last month's scores that looked like a normal one. Now
          the result is `failed`, the universe stays as it was, and A's end-of-day
          chain records the step as failed with the error. A normal month-end is
          unchanged. Not yet deployed; A's next month-end rotation is the first place
          it matters.
    - [x] A failed pool refresh stops the rotation too, for every caller (user's
          decision 2026-11-16, later the same day: "Stop the rotation"; built the same
          day on `research/package-b-window-split`, not yet deployed). Before, the
          step only warned and scoring ran on "the newest stored pool at or before the
          rotation date". On A's month-end that is last month's 500 names, a small
          effect. On B's historical runs it is whatever pool is stored for an earlier
          date, labelled as point-in-time for the date asked for, which is the case
          the point-in-time pool exists to prevent. Now the result is `failed`, the
          universe stays as it was, scoring is not run. Known cost, accepted: on A,
          stopping leaves last month's 20 names in place where the old fallback would
          have re-scored last month's 500. The hook does not roll the session back
          itself; the end-of-day chain and the operator command already do when the
          result is `failed`.
    - [x] A backtest reports a failed universe step as an error on its tick (user's
          decision 2026-11-16: "Record it as an error"; built the same day, same
          branch, not yet deployed). The universe step was the only backtest step
          whose errors were dropped (the run read its summary only), so a run whose
          monthly rotation failed kept its universe and finished `ok` with no message.
          With the box above, a failed pool refresh inside a backtest no longer
          rotates on a stored pool, so the report matters more. Now the tick counts as
          failed, the run still finishes, its status is `completed_with_errors`, the
          command exits 1 and the error text is in the result. The worker's backtests
          run through this path; its run service already keeps and uploads the result
          of a run that exits 1. Checked by a one-tick backtest test that fails
          without the change. Side effect to know: a failed tick writes no checkpoint,
          so a resumed run restarts from the last clean tick.
    - [x] Checked, no change: the backtest's own first-day pool refresh
          (`platform_backtest_service.py`, the bootstrap block) is separate code from
          the hook and is not a silent fallback. When its screener fails it starts the
          run on the fixture's own symbols, stores that universe with source
          `yaml_bootstrap_fallback` and reason `screener_unavailable`, and adds a
          warning that the run reports.
    - [x] Dry run on B with `--min-bar-coverage 0.70` (2026-11-16 09:35 UTC, through
          `worker_job.sh`, 102 s, exit 0): 37 of 465 eligible, 427 rejected for
          coverage, and the same 20 names as the laptop run. The morning's candidate
          for the same date was in the database and was not the one used, which is
          the case the candidate fix covers. Nothing kept; B now holds two candidate
          rows as audit records.
    - [ ] Box A's rotation turns the check on separately, at a monthly rotation, as
          its own decision (at 70% today it would drop COST, CRM, ADBE, HD, MA).
    - [x] `--enforce` on B once the start date and the coverage question are settled.
          Done 2026-11-16 as the timeline build (see "Built on B" above).
    - [x] Decide where the long dataset is built. User, 2026-11-16: on Box B, with a
          market-data key added to `.env.worker` (read-only use; B never submits
          orders). The generator, the fetch and the research then all run on B: no
          copy between machines and no load on the trading box. Not A (least free
          memory, and it trades), not the laptop (no storage credentials or database
          set up). This ends the rule that B never calls the data provider.
    - [x] Market-data key on B (2026-11-16, on the user's word: "sure thats fine you
          go"). The same paper key pair as Box A, not a separate account: the user's
          point, a paid data plan belongs to the account, so every box using that
          account's key gets it and research reads the feed trading reads. Copied box
          to box through a pipe, never displayed; verified by fingerprint and by one
          price request from a throwaway container on B. `.env.worker` is now
          owner-only (was world-readable); backup `.env.worker.bak-20261116` beside it.
          The laptop's `.env` had two wrong characters in the key ID (the cause of its
          401); corrected the same way. A's `.env` has Windows line endings, which
          Docker tolerates; left as is. If A moves to a live key, B keeps the paper
          key. Unconfirmed: whether a paper key receives a paid feed.
    - [ ] Build the long-history dataset on B: chunked backfill, corporate actions for
          the same symbols and span, a merge into one validated version, the checks in
          the box above. (Status 2026-11-19: the backfill and the merge are done,
          see below. **Open: corporate actions for the 31 names over the span**; a
          backfill does not fill that table, and five of the six price jumps in the
          report are not checked against one.)
          **Done 2026-11-25 ~03:45 UTC on B (the user's go-ahead, found while building
          G9: the table had 0 rows, so every research run on B before had no splits or
          dividends).** `atp ingestion run-corporate-actions --source-raw-bars-dataset-version
          raw_bars_20261118T234501Z_043e50ad --start 2023-10-15 --end 2026-11-16`
          (from 400 days before the selection window, the simulator's warmup reach), after
          a dry run; exit 0, version `corporate_actions_20261125T034534Z_904e9bcb`, log
          `~/rehearsals/corporate_actions_load_20261125.log`. 300 created, none failed: 280
          cash dividends, 4 forward splits (WMT 3 on 2024-02-26, NVDA 10 on 2024-06-10, AVGO
          10 on 2024-07-15, **NFLX 10 on 2025-11-17**), and 16 the platform does not apply,
          flagged for manual review (15 mergers, mostly of companies the 31 bought, and an
          XOM name change). The six price jumps: NFLX's is the split; ORCL 2025-09-10, INTC
          2025-09-18, AMD 2025-10-06, INTC 2026-04-24 and INTC 2026-10-30 have no action,
          so they are market moves (the first three match known news). Runs from now on
          are not comparable with the earlier baselines for a candidate that held NFLX on
          2025-11-17 or held a dividend payer (every one, a little): the next run is the
          first with them.
      - Backfill done on B 2026-11-16 (about 22:05 New York): 26 monthly
        `atp ingestion run-backfill` versions, 2024-10-01 to 2026-11-16, the 31 names
        of the timeline's union, five-minute bars, IEX. Every chunk exit 0, about 100
        to 110 seconds each; every version `validated`; consecutive versions meet
        with no gap and no overlap. The start is 2024-10-01, about 33 sessions before
        the window's first day, for indicator warm-up (my choice, not asked). Logs
        and the list of versions: `~/rehearsals/backfill_20261116/` on B.
      - Merge command written, not yet on B: `atp datasets build-window --start
        --end --symbols | --symbols-file --plan | --enforce`
        (`research_window_dataset_service.py`). It merges the validated backfill
        versions that hold every requested symbol into one version tagged
        `research_window`, which the bench window does not look for. A session with
        no bars for any symbol, or with a number of distinct bar times other than its
        opening hours give, refuses the build and writes nothing. A name missing a
        session, each name's share of the five-minute slots and any close more than
        25% from the previous close are reported. It needs a deploy to B before the
        dataset can be built there.
      - Checked on real bars (laptop, throwaway database, November 2025, NFLX AAPL
        MSFT): 19 sessions, the 2025-11-28 half day accepted at 42 bar times; share
        of slots AAPL 99.8%, MSFT 99.1%, NFLX 94.0%; one jump, **NFLX 1112.11 to
        110.96 at the open of 2025-11-17, its 10-for-1 split, a 90% drop in raw
        prices.** Research reads raw prices, so this is the case the split box below
        is about. For this window it does no harm: in the timeline NFLX is a member
        only from 2026-01-30. Whether another of the 31 names split while it was a
        member is not known until the merged dataset's report is read.
      - First real build on B, 2026-11-16 (PR #189 on A and B, `de8a3bfc2`): `--plan`
        gave 26 sources, 534 sessions, 31 names; `--enforce` was **refused**, as
        meant, in 16 seconds with nothing written. 1,030,543 bars merged. Two faults:
        **2025-03-10 has no bars for any name, and 2024-12-23 has 10 of 78 bar
        times.** Report: `~/rehearsals/backfill_20261116/window_build.out` on B.
        - Cause, checked two ways. A fresh fetch of each day alone on the laptop gives
          the same (nothing; bars from 09:30 to 10:15 New York only). Asked directly,
          the provider returns for AAPL and NVDA on IEX: nothing on 2025-03-10; one-
          minute bars up to 10:22 New York on 2024-12-23; a full day on 2025-03-11.
          On SIP it returns a full day for all three dates. So the holes are in the
          IEX feed's history, not in the fetch.
        - Decided 2026-11-16 (the user, asked with "leave both out by name", "fill
          the two days from SIP" and "keep the partial day, drop the empty one" as
          the choices): **both sessions are left out by name.** The dataset stays on
          one feed, 532 of 534 sessions. Both days are in the selection piece.
        - Built for it: `--exclude-session DATE` (repeatable) on `build-window`.
          The named sessions' bars are dropped and the list is stored with the
          version and in its identity. A date that is not a session in the window is
          an error, and excluding a session that has every bar time is refused, so
          the list cannot drop good data. Checked on real December 2024 bars: the
          faulty 2024-12-23 is accepted as an exclusion, the complete 2024-12-20 is
          refused. Merged as PR #190 (`2e7202ea1`), on A and B since 2026-11-17
          05:03 UTC (both checked on the commit 2026-11-18).
        - **Built on B, 2026-11-18** (23:45 UTC, 38 seconds, exit 0), with both
          dates excluded: version **`raw_bars_20261118T234501Z_043e50ad`**, status
          `created`, 26 sources, 31 names, **532 sessions, none missing and none off
          shape**, 1,030,321 bars (222 fewer than the refused merge: the partial
          2024-12-23). `--plan` run first, clean. Report and plan output:
          `~/rehearsals/window_20261118/` on B. Against the refused report below:
          the same six price jumps; NFLX has 18 sessions with no bars (was 19) and no
          other name has any (each had 2025-03-10); share of slots lowest BA 43.2%,
          CVX 49.8%, JNJ 49.8%, NFLX 53.7%, UNH 54.3%, V 59.0%, highest NVDA 99.8%,
          AAPL 98.3%. These shares are over the whole span; the timeline's lines
          (0.70 / 0.55) are measured over the last 20 sessions at each month end,
          so the two are not the same measure. Each name's share while it is a
          timeline member is not in this report and not measured.
        - The rest of the refused report (it is computed before a refusal). Six closes more
          than 25% from the previous close: NFLX on 2025-11-17 (the split, -90%);
          ORCL +35% on 2025-09-10; AMD +31% on 2025-10-06; INTC +25% on 2025-09-18,
          +27% on 2026-04-24 and -29% on 2026-10-30. The five others are single
          gaps at the open and look like news; not checked against a list of
          corporate actions. Share of five-minute slots over the whole span, lowest:
          BA 43%, CVX 50%, JNJ 50%, NFLX 54%, UNH 54%, V 59%; highest NVDA 99.5%,
          AAPL 97.9%. NFLX has 19 sessions with no bars at all; every other name has
          one (2025-03-10).
        - Seen while diagnosing, not acted on: this account's key returns full SIP
          history for the three dates asked. This is a comparison made to find the
          cause, not D1's planned probe, and the one-feed rule is unchanged.
        - Finding, not measured, not decided: **the two faulty days also sit inside
          the timeline's coverage measure.** Coverage is the share of complete
          five-minute bars over the last 20 sessions, so at the 2024-12-31 step
          every name is short by most of 2024-12-23 and at the 2025-03-31 step by all
          of 2025-03-10, up to five points each. The 2024-12 step is the one where
          fewest names passed the 70% line (25 on B). How much the lists would change
          if those days were left out of the measure is not known; a change would
          mean rebuilding the timeline. **Measured 2026-11-19, next bullet: no list
          changes, and the March half of this finding was wrong.**
        - Measured 2026-11-19 (the user chose "measure the two months first" over
          "accept as built" and "rebuild"). On the laptop, read-only: the same
          one-minute bars the builder fetches, counted per day with the source's own
          method, for every name the two steps checked (425 and 463). The stored
          coverage of all 888 was reproduced exactly before anything was compared.
          **Neither faulty day changes a list, so there is nothing to rebuild.**
          - 2025-03-10 was never in the measure. A day counts as a session only when
            some requested name has a bar on it, and no name has one, so the March
            step measured 20 other sessions (2025-03-03 to 2025-03-31 without the
            10th). The sentence above that says every name is short by that day is
            wrong.
          - 2024-12-23 is in the measure: counted as a full session of 78 bars, where
            no name has more than 10 (198 of 425 have any). Leaving it out raises a
            name's coverage by up to 4.5 points (median 0.5) over the 19 remaining
            sessions, and by up to 4.8 with one earlier session taken in its place.
            Names at or above 0.70 go from 22 to 27 either way; eligible names with
            the held line from 25 to 29. The four that become eligible are C, CMCSA,
            FCX and T (0.68 to 0.69 as built, 0.71 to 0.73 without the day); none was
            held. No held name stops being eligible.
          - The list of 20 is the same with 29 eligible names as with 25, whatever the
            four score: every held name stays eligible, a held name is kept while its
            rank is 30 or better and there are only 29 ranks, and a full list adds
            nobody. This is read from the rotation's rule (`_hysteresis_rebalance`,
            keep to rank 30, add to rank 20, size 20), not from a second run of the
            step. The December step was a no-change month as built, and stays one.
          - Not measured: the same day's daily bar also feeds the dollar-volume
            ranking at the December and January steps (20 daily bars); whether that
            bar is short on IEX, and what it does to ranks, was not looked at.
          - Seen, not acted on: a whole day with no bars is skipped by the measure,
            while a day that stops early is counted in full against every name. On
            Box A, where the coverage check is not yet on and has no lower line for
            held names, a part-day outage could thin every name for one rotation.
      - Still open in this box: corporate actions for the same names and span
        (the five price gaps that are not the NFLX split are unchecked against them).
      - Read from the code 2026-11-16, because B's database now holds universe
        versions and backfill versions it did not hold before: the weekly bench
        re-sim on B takes its window, dataset version and symbols from Box A's API
        (`handle_bench_resim`, `fetch_bench_inputs`) and builds its run from those,
        so neither changes Saturday's re-sim. Not traced inside the simulation
        service itself.
    - [x] Seed a universe version for the window's start outside a replay.
          Covered 2026-11-16 by `atp universe build-timeline`: its first step picks the
          window's first universe from nothing.
    - [ ] Prove split adjustment on the research read path with a test that crosses a
          known split, before any multi-year score is read.
    - [ ] Hook: take the dataset version explicitly; fail loudly when the window is
          shorter than asked; delete the unused `_sim_workers`.
          2026-11-20: built in hook layout piece 3a (the dataset option; a window
          a named dataset cannot hold is a failed step; `_sim_workers` deleted),
          committed `38be9d0c7`. Piece 3b (built 2026-11-20, committed `f0b2befda`) adds
          the same for the 9 / 9 / 6 layout: a dataset the layout cannot be laid
          on is a failed step. Ticked when both are merged.
    - *Decision, 2026-11-16 (user: "yes lets do it your way", after asking whether to
      cache bar reads or enlarge B).* Rehearse on the current box first. Before it:
      a memory ceiling per job and swap on B as safety nets, and a bar cache for
      speed. Choose between a larger instance and a smaller way of holding bars on
      the rehearsal's numbers; if it is tight, resize (t4g.medium to t4g.large,
      roughly twice the instance cost) before re-engineering bars mid-sprint. The
      smaller bar format stays a separate, later item: strategies and the trading
      cycle consume the same bar objects, so it touches research-to-live parity.
    - [x] Memory ceiling per job (2026-11-16, merged PR #185): `worker_job.sh` sets
          `RATP_JOB_MEMORY` to the box's memory minus a 768 MB reserve (about 3055 MB
          on B today; follows a resize) and `docker-compose.worker.yml` applies it to
          the job container. Exit 137 is reported as a memory kill. Checked: the
          script's branches with stand-in commands on the laptop; B's Docker parses
          the file and resolves the limit. Not yet exercised by a real job on B.
    - [x] Swap installer `infra/ops/install_worker_swap.sh` (2026-11-16,
          merged PR #185; 4 GB, swappiness 10, safe to re-run). Written and
          syntax-checked only.
    - [x] Swap installer run on B after the deploy (2026-11-16 08:20 UTC): 4 GB at
          `/swapfile`, in `/etc/fstab`, swappiness 10; a second run did nothing.
    - [x] Bars parsed once per pipeline run (2026-11-16, merged PR #185):
          `SimulationWindowLoader.reuse_bars`, entered by `run_staged_experiment`.
          Keeps one (dataset, version, end date) at a time and drops it before
          reading the next. Keyed below the warmup, because warmups differ per
          strategy (20, 61 and 201 bars in the measured runs) and a whole-window key
          would mostly miss. On the real bars, five 90-day runs, off against on:
          equity curves and trade logs identical; 65.2 s to 52.3 s; bar loading
          19.1 s to 7.7 s (two reads where there were five); peak 720 MB to 698 MB.
          Loading was about 30% of a run. It does not lower a run's peak.
    - [x] Rehearse on B with memory recorded before trusting a run (needs the
          long dataset; sample the job container's memory during the run). Done
          2026-11-23, smoke profile, nine-month windows: exit 0, peak 1,850 MiB
          of 3,055 (61%), swap 35 MB. Hook layout piece 5 has the numbers. The
          box below stays open: the windows are nine months now and fit at nine
          candidates; a 36-candidate run is estimated at 80 to 85% of the
          ceiling and not measured.
    - [ ] If 12-month runs do not fit: stop keeping trade logs for eliminated
          strategies, or hold bars as numeric arrays, or a larger instance. Decide on
          the rehearsal's numbers, not before.
    - [ ] The weekly bench re-sims also repeat one window per strategy and do not
          use the bar cache yet (they call the runner directly). Small; any time.
- Verifying runs as they get longer (noted 2026-11-14, user's question). Rule: a long
  run is never where a code defect is first found. Keep "is the code right" apart from
  "is the conclusion right" and answer each with the cheapest check that can.
  - Already planned: per-stage tests on a real runner and the cross-process checksum
    (R7); before/after on identical bars (ground rules); a rehearsed dry run before the
    timer (this step).
  - [ ] Planted controls in every campaign: a strategy built to have no edge and a
        synthetic one with a strong edge. **The first, controls-only version was pulled
        forward 2026-11-25** (top board, "Planted controls, M1": a noisy oracle on the
        real dataset rather than a synthetic one); what stays here is running them in
        every monthly campaign. A no-edge control that passes more often than
        the gate's design rate means something leaks.
  - [ ] One frozen reference window (medium length, fixed dataset version) for
        before/after comparisons of code changes, so a change is never judged on a full
        campaign.
  - [ ] Step the window up (60 sessions, six months, two years) and check that time and
        memory grow as expected before scheduling the long one.
  - [ ] In-run checks written into the summary: stage counts add up, every failure has a
        reason, nothing passes with a failure attached (checked by hand on 2026-11-14).
  - How the 2026-11-14 window was chosen: it was not. It was the data on B cut by the
    hook's 90-day lookback; the 17 to 60 minute run times followed from that.

**Verify:** one full dry run (`--no-publish`) on B from the timer's unit; the plan's 3.3(b)
box ticks only after the first scheduled run has posted and A has admitted or rejected
every candidate with a recorded reason.

## 4. Later (not scheduled)

- Deeper structure: three-rule composites; regime-conditional branches (one rule set per
  regime bucket from the classifier).
- ML as a **ranker**, not a signal: predict holdout performance from
  `research_feature_vector_builder` output to decide which candidates get the expensive
  stages. Only after Step 2 shows the search finds things the pool cannot.
- Suite `v1` historical windows (`pre-launch-deployment-plan.md` section 5) once D1 has
  answered the SIP question and R6's holdout declaration exists.
- Daily-bar simulation (`resample_to_daily`), switched off 2026-11-22 (R2, "Daily
  resample"). To switch it back on: load daily warm-up bars from before the window (the
  runner sets `warmup_bars = 0` in this mode), pass `bars_per_year=252` to the return and
  risk metrics and to every stage that annualises (Monte Carlo, regime), give the mode
  tests of its own, then delete the two refusals (`refuse_daily_resample`). Only worth
  doing when a daily-bar run is wanted.
- Holdout as a gate (to reassess; user, 2026-11-15: report only for now). The holdout
  score is stored with each candidate and eliminates nobody (R2, "Tasks for the six-stage
  hook"). Reasons it is not a gate today: on about 15 sessions a Sharpe has a standard
  error near 4, so a pass/fail would mostly be chance; and research reruns monthly on
  overlapping days, so a holdout that eliminates is slowly selected on. Look again once
  longer history is loaded and the holdout is its own period: how long it is, how many
  candidates have been scored on it, and whether the reported holdout scores separated
  the strategies that later held up on the bench from the ones that did not.
  Since hook layout piece 4 (2026-11-20) the scores are in each research step's
  summary (`holdout_report`), in the job's result file, not in the database: this
  review reads those files, or builds a table for them first.

## 5. Results log

| Date | Dataset version | Method | Generated / accepted | Survivors (gates) | Clusters | WF best / median | Holdout top-10 Sharpe median | Holdout drawdown median | Off-pool share | Wall-clock |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-23 | `raw_bars_20261118T234501Z_043e50ad`, `feed=iex` | hook, full profile, admission layout (random draws over five families) | 36 drawn / 30 distinct entered | 8 after stage 1, 8 after each of the other five | 4 | no walk-forward score kept; evaluation Sharpe 2.26 / 2.03 | -1.60 (8 survivors, all negative) | -8.8% | not measured | 1 h 45 min, peak 2,493 MiB |
| 2026-11-23, rerun | the same | the same, on `869b21114`, with the gate report | the same | the same; walk-forward's "entered" now reads 8 | 4 | the same | -1.60 (the same eight, the same numbers) | -8.8% | not measured | 1 h 42 min, peak 2,567 MiB |
| 2026-11-24 | the same | the same, on `38a9b2c63`: seven stages (R13's neighbour check), train runs taken from stage 1 (R2) | the same | the same 8 after every stage, the neighbour check's included (report only; 1 finding) | 4 | the same | -1.60 (the same eight, the same numbers) | -8.8% | not measured | 2 h 46 min, peak 2,575 MiB (2.515 GiB), 132 simulations |
| | | grid | | | | | | | 0% | |
| | | random n=50 | | | | | | | 0% | |
| | | evolutionary | | | | | | | | |

### The first baseline (2026-11-23, `feed=iex`)

The hook's full profile on the 24-month dataset, admission layout, the pipeline as it
stood at `e7f4ea8d2`. Run `86de9c27-77b3-4c12-8f44-ef0fc82a0326`, research month
2026-11, timeline `universe_timeline_20261119T220329Z_54a0ff84`. Read 2026-11-23 from
the job's result file, the worker's database and the memory log on B; the research
summary is saved beside the logs as `research_summary.json`. One run of 36 random
draws: a first "before", not the composite grid.

Windows: selection 2024-11-18 to 2025-08-15 (183 sessions); evaluation 2025-08-18 to
2026-05-15 (188 sessions), in three test folds of 63, 63 and 62; holdout 2026-05-18 to
2026-11-16 (127 sessions).

Candidates: 36 drawn (momentum 6, mean reversion 6, moving-average crossover 6, factor
8, composite 10); 30 distinct entered stage 1 (momentum 4, crossover 2, the other
families whole). Why six draws were not distinct was not read. Two factor strategies
never traded. Two of the composites that survived have different ids and the same
numbers in every run, and so do two factor strategies that were dropped.

| Stage | Entered | Passed |
|---|---|---|
| 1 Initial quality filter (selection window) | 30 | 8 |
| 2 Walk-forward (three test folds, and the nine-month record) | 8 | 8 |
| 3 Monte Carlo | 8 | 8 |
| 4 Regime (report-only) | 8 | 8 |
| 5 Stress (costs at 2x and 3x) | 8 | 8 |
| 6 Overfitting (report-only) | 8 | 8 |

The file's own "entered" for walk-forward reads 32: the image predates the fix of
2026-11-22 (R2).

The eight survivors. Sharpe in every column; return and drawdown where named.

| Strategy | Selection | Fold 1 / 2 / 3 | Evaluation (return, drawdown) | Costs 2x / 3x | Holdout (return, drawdown) | Trades, evaluation |
|---|---|---|---|---|---|---|
| composite `93a0` | 1.10 | 2.72 / 1.09 / 2.70 | 2.03 (+18.5%, -8.8%) | 1.77 / 1.50 | -1.60 (-9.0%, -10.9%) | 30,657 |
| composite `ce0a` | 1.10 | 2.72 / 1.09 / 2.70 | 2.03 (+18.5%, -8.8%) | 1.77 / 1.50 | -1.60 (-9.0%, -10.9%) | 30,657 |
| composite `bf32` | 1.02 | 2.62 / 1.22 / 2.61 | 1.98 (+17.8%, -8.7%) | 1.68 / 1.38 | -1.80 (-9.9%, -11.8%) | 52,308 |
| factor `e7d4` | 1.08 | 2.69 / 1.11 / 2.60 | 1.98 (+17.9%, -8.7%) | 1.67 / 1.39 | -1.78 (-9.8%, -11.8%) | 44,391 |
| mean reversion `8ac1` | 0.90 | 3.93 / 1.66 / 1.18 | 2.04 (+3.6%, -1.2%) | 2.01 / 1.98 | -0.94 (-1.0%, -1.7%) | 319 |
| momentum `ab29` | 0.67 | 1.25 / 0.39 / 2.80 | 1.53 (+7.8%, -6.0%) | 0.51 / -0.47 | -1.77 (-5.9%, -6.6%) | 43,974 |
| crossover `0cdb` | 1.16 | 1.27 / 0.00 / 4.88 | 2.14 (+9.5%, -3.8%) | 2.03 / 1.92 | -1.29 (-3.6%, -5.4%) | 788 |
| crossover `bf6d` | 0.91 | 1.73 / -0.78 / 5.38 | 2.26 (+8.7%, -3.7%) | 2.05 / 1.86 | -0.01 (-0.1%, -2.9%) | 1,335 |

Medians over the eight: evaluation Sharpe 2.03; holdout Sharpe -1.60, return -7.5%,
drawdown -8.8%.

What the numbers show, measured and not explained:

- **Every survivor lost money on the holdout.** The same eight have a selection Sharpe
  of 0.67 to 1.16, an evaluation Sharpe of 1.53 to 2.26, and a holdout Sharpe of -0.01
  to -1.80. Nothing here separates what the market did in those months from what the
  strategies do, so this says the pipeline as it stands did not find a strategy that
  held up in the six months it had not seen; it does not say why.
- **Stage 1 did all of the eliminating.** All 22 it dropped are under its 0.5 Sharpe
  floor on the selection window (the best of them 0.45); the 8 it kept are at 0.67 and
  above. No later stage dropped anyone. Two of the five report only. Walk-forward
  passed two strategies with one fold under its floor, as its 2-of-3 rule allows (the
  crossovers' second fold: 0.00 and -0.78). Stress passed momentum, which loses at 3x
  costs, because surviving one of two cost levels is the half it asks for. Monte
  Carlo's pass rates were not read.
- **Four of the eight are one strategy four times.** The three composites and the
  factor strategy sit within 0.1 Sharpe of each other in every window and trade 30,000
  to 52,000 times in nine months. Clustering saw it: 4 clusters, 3 survivors excluded
  as repeats, 5 seeded as deployable in B's own database. Nothing goes to A (Step 3 is
  not built). Top by composite score: factor `e7d4`, 0.99. Regime diversity score 0.0.
- **The holdout stayed a report.** 86 simulation rows, none ending after 2026-05-15;
  the holdout scores are in the result file alone and changed nobody's admission.

Time, 6,289 seconds (1 hour 45 minutes); simulations are 88% of it:

| Piece | Simulations | Minutes |
|---|---|---|
| Stage 1, nine months each | 30 | 36.0 (72 s each) |
| Walk-forward's train run, the 8 survivors again on the selection window | 8 | 10.6 |
| Three test folds | 24 | 12.3 (31 s each) |
| Monte Carlo's base run, nine months | 8 | 11.9, then 3.6 before stress starts |
| Stress at 2x and 3x | 16 | 21.5 |
| After the last recorded run: overfitting, clustering, the holdout scores | not recorded | 8.2 |

Memory (ceiling 3,055 MB): 254 MiB at the start, 1,675 half-way through stage 1,
2,082 at its end, 1,796 after the folds, 2,214 after Monte Carlo's base run, **peak
2,493 (82%) at the end of the stress stage**, 2,348 at exit; 216 MB of swap in use at
the end. The second half of stage 1 added 407 MiB over about 15.5 candidates, about 26
MiB a candidate kept, in line with the rehearsal's 25. So the estimate in Step 1 for
the 652-skeleton grid (about 16 GB) stands, and the full profile itself has about 550
MiB to spare.

Warnings: none at error level. 35 in the log (32 `dataset_pull.no_registry_row`, 3
`trading_cycle.no_approved_strategy_found`), and two in the result file about the
backtest's own universe candidates (`universe_candidate_dataset_version_unresolved`,
`universe_candidate_empty`); the rehearsal's file has the same two. Not looked into.

### The baseline rerun with the gate report (2026-11-23, `feed=iex`)

The same fixture again on B, on `869b21114` (PR #198: the gate report, and the
pipeline's log lines made to reach the log). Started 21:30:15 UTC on the user's
go-ahead, finished 23:12:16, **exit 0**: 6,121 seconds (1 hour 42 minutes), peak
2,567 MiB (84% of the ceiling) at 23:04:02, the end of the stress stage; no line at
error level, the same 35 warnings. Files in
`~/rehearsals/research_admission_baseline_20261123T213015Z/` on B, the research summary
beside them as `research_summary.json` (79 KB with the gate report; 4 KB without).

**It is the same run.** The first run's research summary has 22 fields. 21 are equal
in the rerun's, every holdout number among them. The one that differs is walk-forward's
"entered": 8, where the older image wrote 32 (R2's fix). The rerun adds `gate_report`.
So the block above stands, and what follows is about the same eight survivors.

**The log.** 44 of the job's 1,522 lines come from the pipeline and the hook; the first
run's 1,478 had none. Each stage gives its window and its counts, walk-forward a line
per fold, the gate report a line per survivor.

What each gate said about the eight, read from the gate report. None of it could be
read before.

| Strategy | Folds passed | Monte Carlo paths passing (60% asked) | P(Sharpe > 0) | Path Sharpe p05 / median / p95 | Worst trend regime, Sharpe | Worst volatility regime, Sharpe | Shocks survived, of 7 | Overfitting probability (limit 0.6) | Holdout Sharpe |
|---|---|---|---|---|---|---|---|---|---|
| momentum `ab29` | 3 of 3 | 84.4% | 0.90 | -0.39 / 1.57 / 3.47 | bear, -0.62 | high, -0.71 | 3 | 0.16 | -1.77 |
| mean reversion `8ac1` | 3 of 3 | 93.6% | 0.96 | 0.13 / 2.03 / 3.91 | bear, 0.81 | high, 1.03 | 2 | 0.10 | -0.94 |
| crossover `bf6d` | 2 of 3 | 95.4% | 0.97 | 0.35 / 2.25 / 4.34 | bear, -0.91 | high, 0.72 | 3 | 0.21 | -0.01 |
| crossover `0cdb` | 2 of 3 | 95.1% | 0.97 | 0.32 / 2.15 / 3.95 | bear, -0.30 | high, 0.39 | 3 | 0.18 | -1.29 |
| factor `e7d4` | 3 of 3 | 94.2% | 0.97 | 0.23 / 2.04 / 3.82 | bear, -0.85 | high, -0.32 | 4 | 0.11 | -1.78 |
| composite `ce0a` | 3 of 3 | 93.8% | 0.96 | 0.16 / 2.06 / 3.95 | bear, -0.76 | high, -0.29 | 4 | 0.11 | -1.60 |
| composite `93a0` | 3 of 3 | 94.8% | 0.97 | 0.25 / 2.10 / 3.93 | bear, -0.76 | high, -0.29 | 4 | 0.11 | -1.60 |
| composite `bf32` | 3 of 3 | 93.0% | 0.96 | 0.11 / 2.00 / 3.85 | bear, -0.76 | high, -0.51 | 4 | 0.11 | -1.80 |

What the numbers show, measured and not explained:

- **Monte Carlo passed all eight by a wide margin, and all eight then lost on the
  holdout.** 84% to 95% of 2,000 paths cleared the filter where 60% is asked, and
  P(Sharpe > 0) is 0.90 to 0.97. The median path's Sharpe is within 0.07 of the
  record's own Sharpe for every one of the eight. The paths are the nine-month record's
  own sessions drawn again; no session from outside those nine months is in them. The
  one Monte Carlo was least sure of (momentum, 0.90) has a holdout Sharpe of -1.77; the
  seven at 0.96 and 0.97 run from -0.01 to -1.80. Among these eight the Monte Carlo
  numbers do not put the holdout results in order. Eight strategies and one holdout
  period: an observation, not a measurement of the gate.
- **The regime gate had labels and raised nothing.** 188 labelled days, the whole
  evaluation piece; both dimensions evaluated for all eight, two labels in each (bear
  and bull; high and normal volatility). Seven of the eight have a negative Sharpe on
  bear days, -0.30 to -0.91; mean reversion alone is positive on both (0.81). Five
  (momentum, the factor strategy, the three composites) are negative on high-volatility
  days too. No finding, because the hook's thresholds are a worst-regime Sharpe under
  -1.0 and profit in fewer than half the regimes, and one regime of two is half. Not
  measured: how many of the holdout's 127 sessions are bear days. The labels were
  worked out for the evaluation piece alone, so whether "loses on bear days" is what
  happened on the holdout is not known.
- **The overfitting gate: 0.10 to 0.21 against a limit of 0.6, no finding.** Three
  things in its inputs. `train_test_degradation` is 0.000 for all eight: each did
  better on its test folds than on its train window (selection Sharpe 0.67 to 1.16,
  evaluation 1.53 to 2.26), and the indicator has no reading for that side.
  `narrow_period_alpha` is 0.407 to 0.427 for all eight, a spread of 0.02 over five
  families; why it barely moves was not read. `parameter_fragility` is empty for all
  eight: nothing computes it, which is R13's question. The two crossovers carry the
  one warning (test Sharpe swings from fold to fold, a coefficient of variation of
  1.47 and 1.23).
- **Shocks: no survivor got through more than 4 of 7, and three scenarios failed all
  eight** (`drawdown_amplification`, `trend_reversal`, `liquidity_collapse`; the last
  gives every strategy a Sharpe between -843 and -4,181 and a drawdown of -100%). As
  R11 found on the short window, a scenario everybody fails does not tell strategies
  apart. The cost runs are as recorded for the first run.
- **Stage 1's 22**, by the reasons it gave (a strategy can have several): Sharpe under
  the floor 22, profit factor 11, total return 8, consistency 5, too few trades 2,
  turnover over the cap 2.

Not a measurement, a reading of the layout (2026-11-23): Monte Carlo, the regime gate,
the stress runs and the overfitting gate's inputs all read the same nine months, the
evaluation piece. They can agree with one another about those months without any of
them being tested against other months. The holdout is the only number here from
outside them, and it is a report.

Found while reading it: the gate report listed an overfitting warning twice (the gate
copies the analysis's warnings onto its verdict, and the report listed both). Fixed on
`research/baseline-rerun-results`, with a test; the rerun's file has the repeat.

### The baseline with the neighbour check (2026-11-24, `feed=iex`)

The same fixture on `38a9b2c63` (PRs #200 and #201 in), started 03:00:02 UTC on the
user's go-ahead, exit 0 at 05:46:26, 9,984 s. Dir
`~/rehearsals/research_admission_baseline_20261124T030002Z/` on B, summary saved as
`research_summary.json`. Compared field by field with the 2026-11-23 rerun
(`~/rehearsals/compare_resume.py`): 71 fields equal, every holdout number included; 3
differ, all from the new code: the gate report (a neighbour section), the
`parameter_neighbours` stage (8 in / 8 through), `total_runs` 86 -> 132 (+54 neighbour
runs, -8 train runs taken from stage 1).

Stage times: stage 1 37 min (30 runs), walk-forward 12 min (was 23: "8 train runs taken
from an earlier stage, not simulated"), Monte Carlo + regime 12 min, stress 22 min (16
runs), **neighbours 75 min (54 runs)**, overfitting + holdout + wrap-up 8 min. The
neighbour check is now the longest stage after stage 1.

**The neighbour check, per survivor** (evaluation piece; a neighbour holds when it
trades and its Sharpe is at least max(0, half the own)):

| Survivor | Own Sharpe | Neighbours run / holding | Median / worst neighbour Sharpe | Fragile setting | Not built | Holdout Sharpe |
|---|---|---|---|---|---|---|
| momentum `ab29` | 1.53 | 3 / 2 | 1.51 / 0.20 | `lookback` (60 -> 48: 0.20) | 3 | -1.77 |
| mean reversion `8ac1` | 2.04 | 3 / 3 | 1.80 / 1.43 | none | 3 | -0.94 |
| crossover `bf6d` | 2.26 | 3 / 3 | 2.31 / 2.07 | none | 1 | -0.01 |
| crossover `0cdb` | 2.14 | 2 / 2 | 2.02 / 1.98 | none | 2 | -1.29 |
| factor `e7d4` | 1.98 | 17 / 17 | 1.98 / 1.69 | none | 3 | -1.78 |
| composite `ce0a` | 2.03 | 10 / 10 | 2.03 / 1.95 | none | 0 | -1.60 |
| composite `93a0` | 2.03 | 10 / 10 | 2.03 / 1.95 | none | 0 | -1.60 |
| composite `bf32` | 1.98 | 6 / 6 | 1.99 / 1.97 | none | 4 | -1.80 |

Read: seven of eight are smooth in their settings on the evaluation piece, and all
eight lose on the holdout, so stability in the settings is not what failed here (the
same evaluation months, read by one more gate; G9's market comparison is the reading
that fits). Not built, 16: 12 a setting at the edge of its declared range (the draws'
short value lists sit on the bounds, so half the neighbours fall outside), 4 a zero with
no declared range. `ce0a` and `93a0` are one behaviour (G5) and so have the same
neighbours' numbers.

### The run with Step 1b's rows 1 to 6 and corporate actions (2026-11-25, `feed=iex`)

The same fixture on `1eccf3da9` (PRs #203 and #204 in, B's `corporate_actions` loaded),
started 04:49:18 UTC on the user's go-ahead, exit 0 at 11:21:04, 23,506 s (6 h 32 min; the
2026-11-24 run took 2 h 46 min). Dir
`~/rehearsals/research_admission_baseline_20261125T044918Z/` on B, summary saved as
`research_summary.json`. Peak memory 2.60 of 2.98 GiB (87%, 09:43, in the neighbour
stage; was 1.85). Not compared field by field with 2026-11-24: generation changed (rows 1
to 4), so the candidates are different ones. `total_runs` 342 (was 132).

**Data change against 2026-11-24:** the benchmark and every return now include 1 split and
178 cash dividends from `corporate_actions` (it was empty before).

Generation (random draws per family): momentum 6 of 6 (2 rejected and redrawn), mean
reversion 6 of 6, moving-average crossover **3 of 6, exhausted** (3 rejected, no draws
left), factor 8 of 8 (2 rejected), composite 10 of 10. 33 in all (was 30).

Stage times: stage 1 39 min (33 runs), walk-forward 32 min (24 train runs taken from stage
1), Monte Carlo 32 min, regime 4 s (24 reused runs, 7 report-only findings), stress 61 min
(48 runs), **neighbours 3 h 29 min (165 runs, 51 not built)**, overfitting + holdout +
wrap-up 19 min. The neighbour check is now the longest stage by far.

| Stage | 2026-11-24 | 2026-11-25 |
|---|---|---|
| initial quality filter | 30 -> 8 | 33 -> 24 |
| walk-forward | 8 -> 8 | 24 -> 24 |
| Monte Carlo | 8 -> 8 | 24 -> 24 |
| regime | 8 -> 8 | 24 -> 24 |
| stress | 8 -> 8 | 24 -> 21 |
| parameter neighbours (report only) | 8 -> 8 | 21 -> 21 (2 with findings) |
| overfitting gate | 8 -> 8 | 21 -> 21 |

Stage 1's 9: six lose money (Sharpe -0.25 to -1.52, profit factor below 1), one positive
but weak (Sharpe 0.24), **two mean-reversion draws with zero trades**. Stress's 3: each
survived 0 of 2 cost scenarios (Sharpe about -0.05 at 2x, -1.2 to -1.35 at 3x); they are
the three busiest survivors (daily turnover 2.95 to 3.17, about 1 bp net per dollar
traded). `momentum 09a9` and `factor 6552` have the same numbers on every field read (G5's
"one behaviour", across families this time).

**Against buy-and-hold (G9).** Buy-and-hold of the names in force made +28.2% on selection,
+50.1% on evaluation (Sharpe 2.84) and **-8.8% on the holdout** (Sharpe -0.55). Every one
of the 21 survivors trails it on evaluation, by 27.6 to 47.8 points (best: `composite
0a8d` +22.6%). The three test folds read the same way for the one checked.

**Holdout (2026-05-18 to 2026-11-16, 127 sessions), 21 scored:**

| | Count | Notes |
|---|---|---|
| Made money (more than 0.05%) | 0 | best two about 0.0%: `mean_reversion f369` (Sharpe 0.09, 228 trades), `crossover bf6d` (0.03, 879) |
| Lost less than buy-and-hold | 15 | excess +0.3 to +8.8 points, only because the market fell |
| About equal (within 0.1 point) | 2 | `factor b5c1`, `composite 620a`, both -8.8% |
| Lost more than buy-and-hold | 4 | -10.1% to -11.1%, all with 29,600 to 41,600 trades |

Turnover (G8): survivors' daily turnover 0.03 to 2.39 (0.3% to 24% of the 10x cap). Net
return per dollar traded ranges from 69 bp (`mean_reversion 8ac1`, 0.03 turnover) down to
about 3 bp for the busiest; the busiest are the worst on the holdout.

Read: rows 1 to 4 let many more candidates through (24 of 33 past stage 1, was 8 of 30), and
the later gates pass nearly all of them, but none earns more than buying the names: they
trail by 28 to 48 points in the up market and lose less only when the market falls. This
is G10's decision point as written (nothing beats buy-and-hold) after one run, before any
Step 2 search; it fits the quieter, low-turnover end doing least badly. Costs: the
neighbour stage scales with survivors (3.5 h for 21) and memory is at 87%, so a wider
generation needs the neighbour stage's cost settled first.

### The planted controls (2026-11-26, `feed=iex`)

Run on B 2026-11-26 03:33:49 to 03:41:32 UTC (7 min 43 s, exit 0; peak 1.48 of 2.98 GiB),
commit `6b4d8349f` (PR #207), fixture `research_planted_controls` (the 2026-11-25
baseline's dataset, timeline and dates; the 8 controls as candidates, nothing generated).
Read from `artifacts/platform/backtests/research_planted_controls.json` on B. All 8
controls traded about 1,830 to 1,900 times in the selection window (about 0.74 of the
book a day). None reached governance: 3 held back (`controls_withheld_from_governance`),
0 `planted_oracle` rows in B's `strategy_governance`. The run's two universe warnings
(`universe_candidate_dataset_version_unresolved`, `universe_candidate_empty`) are the
same two the 2026-11-25 baseline logged.

Against the outcomes fixed before the run (C4):

| Control | Stage 1 (selection) | Result | Holdout (127 sessions; buy and hold -8.8%) | Expected | Met |
|---|---|---|---|---|---|
| Oracle 60% | Sharpe 3.28, +14.1%, +9.8 bp per $ traded | passed every stage (folds 3 / 3, Monte Carlo 2000 / 2000) | Sharpe 4.52, +12.1%, excess +20.8 points | passes, beats buy and hold | ✅ |
| Oracle 55% | Sharpe 1.30, +5.3%, +3.9 bp | passed every stage (folds 3 / 3, MC 1959 / 2000) | Sharpe 1.97, +5.1%, excess +13.8 | the same | ✅ |
| Oracle 52% | Sharpe 0.08, +0.2%, +0.15 bp | out at stage 1 (Sharpe below 0.5) | not scored | report only | (floor) |
| Noise, seed 11 | Sharpe -0.41, -1.7% | out at stage 1 | not scored | rejected | ✅ |
| Noise, seed 12 | Sharpe 0.75, +2.8%, +2.1 bp | **passed every stage** (folds 2 / 3, MC 1253 / 2000, stress cost survival 0.5, overfitting probability 0.39, highest of the three, the gate report-only) | Sharpe -0.98, -2.5%, excess **+6.2** | rejected | ❌ |
| Noise, seed 13 | Sharpe 0.41 | out at stage 1 | not scored | rejected | ✅ |
| Noise, seed 14 | Sharpe 0.25 | out at stage 1 | not scored | rejected | ✅ |
| Noise, seed 15 | Sharpe 0.05 | out at stage 1 | not scored | rejected | ✅ |

The two answers: **planted edge found: yes** (60% and 55%); **noise rejected: no**, 1 of
5 noise seeds passed every stage. Noise pass rate by stage: stage 1, 1 of 5; every stage
after it, 1 of 1.

What it says (read 2026-11-26; decisions are the user's):
- **The pipeline sees an edge.** The simulator, the hand-off, the stages and the holdout
  carried a planted edge through to the holdout at 60% and 55%, each far above buy and
  hold. So the 2026-11-25 run's "nothing above buy and hold" is not the pipeline being
  blind to an edge of that size. The detection floor sits between 52% and 55% in this
  layout: 52% earned 0.15 bp per dollar traded in selection, close to nothing after costs.
- **Once noise clears stage 1, nothing after it stops it.** Seed 12 cleared the Sharpe
  0.5 bar by luck (0.75), and the later stages passed it: walk-forward on 2 of 3 folds,
  Monte Carlo on 63% of paths, stress at half the cost levels; regime, neighbours and
  overfitting are report-only. Most of them re-test the same evaluation window
  (2025-08-18 to 2026-05-15), so a lucky stretch there passes them all. One case is a
  small sample (1 of 5 is anywhere from about 0.5% to 72% at 95% confidence); the
  measurement is what to make of it.
- **The holdout caught it, the buy-and-hold comparison did not.** Seed 12 lost on the
  holdout (Sharpe -0.98, -2.5%) but "beat" buy and hold by 6.2 points, because the market
  fell 8.8% and the noise is in the market part of the day only. The pre-run prediction
  was the mirror of this (exposure helps an absolute bar in a rising market); what was
  seen is that the benchmark comparison rewards *less* exposure in a falling one. The
  noise control is exposure-matched to the oracles, so its +6.2 points is the size of
  that effect here: the oracles' +20.8 and +13.8 stand above it, a "beat" of a few points
  would not. This bears on G9 (beating buy and hold as the fitness or a gate) and task 5.
- Noise in selection: mean Sharpe about 0.2 over the five seeds (-0.41, 0.75, 0.41, 0.25,
  0.05) in a window where buy and hold made +28%, so the 0.5 bar sits roughly 0.75 of a
  spread above the noise. The pre-run guess that exposure alone might carry noise past
  stage 1 matched one seed of five.
- Cost: under 8 minutes for 8 controls, so more noise seeds are cheap.

### The noise sample, 40 coin-flippers (2026-11-26, `feed=iex`)

Run on B 2026-11-26 04:56:01 to 05:15:18 UTC (19 min 17 s, exit 0; peak 1.69 of 2.98
GiB), commit `81e2569fa` (PR #208), fixture `research_planted_controls_noise40`: the three
oracles and 40 noise controls (accuracy 0.50, seeds 101 to 140). Read from
`artifacts/platform/backtests/research_planted_controls_noise40.json` on B. None reached
governance (4 held back, 0 `planted_oracle` rows). **The run itself worked:** the
oracles' numbers are the first run's to the last digit (the calls are drawn from seed,
name and session alone), 60% and 55% again through every stage and far above buy and
hold on the holdout.

**Against the bar fixed before the run (at most 2 of 40): 4 of 40 noise controls passed
every stage, 10%, 95% range 2.8% to 23.7%. Over the bar** (`noise_within_bar` false), so
by the user's rule the gates are tightened before G10. With the first run's 1 of 5:
5 of 45, 11%.

Where the noise fell (entered → passed):

| Stage | Noise | Note |
|---|---|---|
| 1 initial quality (Sharpe ≥ 0.5, return ≥ 0) | 40 → 7 | Noise mean Sharpe 0.23, spread 0.39, in a selection window where buy and hold made +28% |
| 2 walk-forward (2 of 3 folds + pooled) | 7 → 5 | Two out on 1 of 3 folds; every pass on exactly 2 of 3 (the oracles 3 of 3) |
| 3 Monte Carlo | 5 → 4 | One out at 780 of 2000 paths; the passes 1263 to 1539 (the oracles 1959 and 2000) |
| 4 regime, 5 stress, 6 neighbours, 7 overfitting | 4 → 4 each | Regime, neighbours, overfitting report-only; the controls' settings are not tunable, so the neighbour stage has nothing to test on them |

The four that passed every stage, against the oracles:

| Control | Stage-1 Sharpe | Folds | MC paths | Overfitting probability (report-only) | Holdout Sharpe | Holdout return | "Excess" over buy and hold |
|---|---|---|---|---|---|---|---|
| Oracle 60% | 3.28 | 3 / 3 | 2000 | 0.08 | 4.52 | +12.1% | +20.8 |
| Oracle 55% | 1.30 | 3 / 3 | 1959 | 0.12 | 1.97 | +5.1% | +13.8 |
| Noise 118 | 0.61 | 2 / 3 | 1539 | 0.31 | -1.68 | -4.1% | +4.7 |
| Noise 129 | 0.71 | 2 / 3 | 1514 | 0.33 | -1.28 | -3.2% | +5.6 |
| Noise 135 | 0.77 | 2 / 3 | 1501 | 0.32 | -1.42 | -3.5% | +5.2 |
| Noise 140 | 1.25 | 2 / 3 | 1263 | 0.43 | -0.98 | -2.4% | +6.3 |
| (first run) Noise 12 | 0.75 | 2 / 3 | 1253 | 0.39 | -0.98 | -2.5% | +6.2 |

What it says (read 2026-11-26; how to tighten is the user's decision):
- **The gates pass about one no-edge strategy in ten** (range about 3% to 24%), against
  a bar of one in twenty. Stage 1 lets through 17.5% of the noise, walk-forward and Monte
  Carlo take off a little, and nothing after Monte Carlo removes any.
- **Every noise pass lost money on the holdout** (Sharpe -0.98 to -1.68) while "beating"
  buy and hold by 4.7 to 6.3 points: the falling holdout (-8.8%) rewards being out of
  the market. An absolute holdout bar would have caught all five; the excess return over
  buy and hold caught none.
- **Three measures already computed separate noise from the oracles in this run**, none
  of them deciding today: walk-forward folds (noise 2 of 3, oracles 3 of 3), Monte Carlo
  paths passed (noise 63% to 77%, oracles 98% to 100%) and the report-only overfitting
  probability (noise 0.31 to 0.43, oracles 0.08 and 0.12). A caution before using them:
  a cut-off read off these 45 controls is fitted to them, so whatever is chosen is
  checked on fresh noise seeds (141 on) before it is trusted.
- Noise in selection has a positive mean Sharpe (0.23) because it holds stocks part of
  the day in a rising window: the pre-run prediction (exposure lifts noise toward the
  stage-1 bar) holds on the larger sample.

**Candidate rules measured on the recorded evidence (2026-11-26, the user's choice:
"measure rules, then pick").** No new run: each rule adds one condition to "passed every
stage", so applying it to what passed is exact. Three sets: the 5 noise controls that
passed (both runs), the 2 oracles that must be found, and the 21 real survivors of the
2026-11-25 run (`research_admission_baseline.json` on B, written 11:21 that day).

| Rule added | Noise kept (of 5) | Oracles kept (of 2) | Real survivors kept (of 21) |
|---|---|---|---|
| Walk-forward: 3 of 3 folds | 0 | 2 | 15 |
| Monte Carlo: at least 80% of paths | 0 | 2 | 20 |
| Monte Carlo: at least 90% of paths | 0 | 2 | 20 |
| Overfitting probability at most 0.25 | 0 | 2 | 21 |
| Overfitting probability at most 0.20 | 0 | 2 | 19 |
| Stage-1 Sharpe at least 1.0 | 1 | 2 | 16 |
| Holdout Sharpe above 0 (the final check, not a gate) | 0 | 2 | 2 |

Gaps: Monte Carlo paths, noise at most 77%, oracles 98% and 100%, real survivors 90% to
98% but one at 75%; overfitting probability, noise 0.31 to 0.43, oracles 0.08 and 0.12,
real survivors 0.08 to 0.21. The real survivors' evidence does not look like the noise
controls': they pass Monte Carlo and the overfitting score cleanly, yet trail buy and hold
by 28 to 48 points. So a rule that stops the noise removes few or no real survivors, and
does not change the 2026-11-25 reading: their failure is not luck but something steady
across the windows, consistent with exposure to a rising market (G9), which the noise
rules do not touch. Whatever cut-off is chosen was read off these controls, so it is
checked on fresh noise seeds (141 on) before it is trusted.

**Decided (user, 2026-11-26): Monte Carlo decides at 90% of paths (0.6 before), in the
admission layout only** (`ADMISSION_MC_MIN_PASS_RATE`; the lookback layout keeps 0.6,
nothing was measured there). The overfitting score stays report-only. It was chosen
first as a second rule ("both"), with the scores left as they are ("gate only, scores
unchanged"), and taken back the same hour: at 0.25 it rejected `small_loss` in
`test_research_hooks_admission_pass_rule.py` (a small loss in one fold of three, gains in
two, the nine months clearing the filter: the record the 2026-11-18 rule admits on
purpose), which scored 0.266, through its fold-instability part (0.69). That sits
between the real survivors (at most 0.21) and the noise (at least 0.31), so the cut
would have overridden the two-of-three rule. Monte Carlo at 90% keeps `small_loss` and
alone rejected all five noise passes (the best reached 77%). With it the research tests
pass unchanged, so the two-of-three rule stands.

**Next, fixed before the run (user, 2026-11-26):** the tightened gate is checked on 40
noise controls no run has used (seeds 141 to 180, option `noise_first_seed`, fixture
`research_planted_controls_check40.yaml`). It holds if at most 2 of the 40 pass every
stage (`noise_within_bar`) and the 60% and 55% oracles again pass every stage and beat
buy and hold on the holdout (`planted_edge_found`).

### The check of the tightened gate, 40 fresh coin-flippers (2026-11-26, `feed=iex`)

Run on B 2026-11-26 06:35:52 to 06:54:38 UTC (18 min 46 s, exit 0; peak 1.68 of 2.98
GiB), commit `3c443b90c` (PR #209: Monte Carlo at 90% of paths in the admission layout),
fixture `research_planted_controls_check40`: the three oracles and 40 noise controls on
seeds 141 to 180, which no earlier run used. Read from
`artifacts/platform/backtests/research_planted_controls_check40.json` on B. None reached
governance (2 held back, 0 `planted_oracle` rows).

**Against the outcome fixed before the run: holds.** 0 of 40 noise controls passed every
stage (95% range 0% to 8.8%; `noise_within_bar` true), and the 60% and 55% oracles again
passed every stage and beat buy and hold on the holdout (`planted_edge_found` true), with
the same numbers as before (60%: Monte Carlo 2000 of 2000; 55%: 1959 of 2000, 97.95%,
clear of the new bar).

| Stage | Noise (entered → passed) |
|---|---|
| 1 initial quality | 40 → 12 |
| 2 walk-forward | 12 → 8 (four out on 1 of 3 folds) |
| 3 Monte Carlo, 90% of paths | **8 → 0** (they reached 61% to 84%) |
| later stages | none entered |

Read 2026-11-26:
- **Monte Carlo at 90% did the work on fresh noise.** All eight noise controls that
  reached it fell there. Under the old bar (60%) all eight were above it (61% to 84%),
  and in the two earlier runs no noise control that passed Monte Carlo was stopped by a
  later stage, so the old gates would likely have let most of these eight through: about
  one in five, against none now.
- **The margin is narrower than the first sample showed.** The best fresh noise control
  reached 84% of paths (seed 146, 1679 of 2000; seed 180 at 1671), where the best of the
  first 45 reached 77%. The 55% oracle sits at 97.95%. The gap holds at this sample size,
  but it is 6 points below the bar, not 13.
- Stage 1 let through more noise this time (12 of 40, 30%; noise mean Sharpe 0.20,
  spread 0.48), so the filtering now rests on Monte Carlo more than on stage 1.
- **M1 met** (strategy-quality roadmap): the pipeline finds a planted edge of 55% and
  more, and with the tightened gate it passed no noise control of 40 it had not seen.
  The detection floor stays between 52% and 55%.

### The 2026-11-25 survivors against buy and hold: alpha, beta, exposure, costs (2026-11-27, read only)

G10's first measurement (user 2026-11-27, unsure what to search first: "measure first,
whatever we can measure"). Nothing simulated again: the 21 survivors of the 2026-11-25 run
above, read from their saved runs on B. Script `Claude outputs/g10_measure/alpha_beta_costs.py`
on the laptop (not committed), run in B's worker container under the job lock, Parquet and
Postgres read only; every number below is in `result.json` beside it.

How it was measured:
- **Buy and hold** rebuilt with the hook's own `_benchmark_inputs` and `benchmark_series`:
  equal to the run's recorded total return, Sharpe, drawdown and session count in all three
  windows, to every digit.
- **The runs**: each survivor's selection run (stage 1), evaluation run (Monte Carlo's base
  run) and holdout run, found by strategy, stage and window role. Total return equal to the
  recorded one within 1e-15, notional traded equal. Trade counts differ by definition only
  (every fill counted here, `total_trades` in the record).
- **Beta and alpha**: least squares of the strategy's daily return on buy and hold's; alpha
  x 252 with its t-statistic. **Exposure**: positions value over equity at every saved
  point, and at each day's close.
- **Costs**: 1 bp x notional traded added back day by day (the half spread; the impact term
  is at most about 0.03 bp at research order sizes). Against each survivor's 2x-cost stress
  run the estimate is between 15% low and 2% high; no reading below changes with it.
- **The 21 together**: one equal-weight portfolio of their daily returns, one regression.
  Their own t-statistics are not independent (most hold the same 20 names), so counting
  them would overstate the evidence.

| Window | Buy and hold | The 21, equal weight | Beta | R² | Alpha a year, net (t) | Before costs (t) |
|---|---|---|---|---|---|---|
| Selection (183 sessions) | +28.2% | +8.1% | 0.29 | 0.80 | +0.2% (+0.05) | +2.6% (+0.53) |
| Evaluation (188) | +50.1% | +13.9% | 0.37 | 0.86 | -2.9% (-0.83) | -0.4% (-0.11) |
| Holdout (127) | -8.8% | -5.9% | 0.29 | 0.82 | -7.4% (-1.46) | -4.8% (-0.96) |

Each survivor on its own: **no alpha reaches t = 2 in any window, before or after costs**
(best before costs +0.97, +1.27, +0.54 on selection, evaluation, holdout; positive before
costs 19, 8 and 5 of 21). Exposure 3% to 65% on average and 3% to 79% at the close (most
hold overnight); beta 0.02 to 0.54, below exposure for every survivor in every window.
Costs 0.0% to 5.5% of equity per window, the busiest momentum, factor and crossover draws
the heaviest.

Read 2026-11-27:
- **No hidden edge.** The survivors behave as a 0.3-beta slice of buy and hold: 80% to 86%
  of their daily movement is the market's, and what is left averages to nothing, on the
  windows they were chosen on as well as the holdout.
- **Costs are not the cause.** Adding them back moves alpha up about 2.5 points a year and
  makes none of it significant.
- **The gates selected beta.** Stage 1's bar is absolute; in windows where buy and hold made
  28% and 50%, a strategy partly invested clears it without any skill. This is the G9
  concern, now measured, and it bears on task 5's open question (beating buy and hold, or
  alpha, as a gate or as the search's fitness).
- The holdout's "lost less than buy and hold" (15 of 21, the run above) is beta 0.3 in a
  falling market, not skill.
- **What this cannot see**: an alpha below about 7% to 10% a year (two standard errors on
  127 to 188 sessions). At beta 0.3 an edge that small would still trail buy and hold in a
  rising market.
- **For G10**: of the three readings set out before the measurement (an edge hidden by low
  exposure: richer intraday composites first; no edge: slower strategies; too noisy to
  tell: leans slower), this is the second. It is evidence against putting richer intraday
  composites first (built from the same rules), and it does not say which horizon; that is
  the horizon signal screen's question (G10's next measurement, design with the user). The
  holdout was read here to choose a direction of research, not a strategy: one more look
  at it, counted under R2's repeated attempts.

### The signal screen, library v1, on the 24-month dataset (2026-11-27, `feed=iex`)

G10's second measurement (top board, "Signal screen, stage 1"). Run on B 2026-11-27,
22:53 to 22:57 UTC, through `worker_job.sh` on the merge commit of PR #211 (`0f6dc4017`):
exit 0, 3 minutes 50 seconds, peak about 584 MiB of the 3,055 MiB ceiling. Library v1
(hash `efede93d515a…`, 80 of 80 rows) with the declared settings (10,000 shuffles, seed
20261127, 10% false discovery rate, 2 bp round trip). Result file
`artifacts/signal_screen/v1_20261127.json` on B, log in
`~/rehearsals/signal_screen_20261127/`. The library and the reading rule were fixed with
the user before the run; nothing below changes either.

What was read: `raw_bars_20261118T234501Z_043e50ad` and
`universe_timeline_20261119T220329Z_54a0ff84`. Decisions from 2024-11-18 to 2026-05-15,
371 sessions (selection 183, to 2025-08-15; evaluation 188, from 2025-08-18), with 34
sessions of bars before them for the indicators; nothing from 2026-05-18 on. 29 names,
about 20 in force a session; 729,077 bars, none refused; 1 split and 136 cash dividends
applied. 518,081 five-minute decisions and 7,418 daily ones. At the 5-minute horizon
34,062 of 510,663 returns (6.7%) end on a price from before the entry, because the name
had not traded since (thin IEX bars); they are counted, as the simulator marks a position.

**Result: 720 of 720 cells tested, 0 pass.** The smallest p-value is 0.0007; passing
alone takes 0.00014 (10% over 720 cells).

| Horizon | Luck reaches (bp) | Above every shuffle (bp) | Largest edge of a row that predicts higher: less the other names / raw (bp) | Reads |
|---|---|---|---|---|
| 5-minute bars, 5 minutes | 0.15 | 0.30 | +0.53 / +0.72 | nothing there |
| 15 minutes | 0.36 | 0.67 | +0.56 / +1.21 | nothing there |
| 1 hour | 1.14 | 2.14 | +1.35 / +1.74 | nothing there |
| to the close | 2.15 | 4.19 | +1.62 / +4.00 | not enough data |
| 1 session | 5.16 | 9.89 | +1.61 / +5.41 | not enough data |
| 5 sessions | 11.64 | 22.88 | +3.12 / +12.22 | not enough data |
| Daily closes, 1 session | 15.63 | 28.52 | +22.26 / +62.99 | not enough data |
| 5 sessions | 59.90 | 111.09 | +81.63 / +144.97 | not enough data |
| 10 sessions | 103.30 | 189.24 | +141.72 / +130.80 | not enough data |

"Luck reaches": the upper end (97.5%) of what the shuffles give, at the horizon's middle
cell; this is what the rule compares with the 2 bp cost. "Above every shuffle": the edge
it takes to pass the control alone. 80 cells at each horizon.

**Read by the rule: no findings.** The outcome that applies is "no findings: stop
searching variations of today's indicators; stage 2 (a long daily history, rows that rank
names) before any generator build".

- **Up to an hour, nothing there.** No row that predicts a higher return has an edge that
  reaches the 2 bp cost at 5 minutes, 15 minutes or an hour, on either return, before
  asking whether it is luck; and luck is small enough there that a tradeable edge would
  have stood out. This agrees with the first measurement (the survivors: no edge before
  or after costs).
- **From the close on, not enough data.** Luck alone reaches 2 to 100 bp, so an edge
  worth trading could sit inside it. The largest edges of the rows that predict higher
  are on daily closes, where luck is as large. Eighteen months of about 20 names cannot
  tell.
- The hour is the least firm of the three "nothing there": luck's range stays under the
  cost (1.14 bp) and the edge that passes alone is just over it (2.14 bp).

Seen in the result and **not findings**: none of it passed the control, and each was
noticed after the run, so each is a question for a later library, not evidence.

- Small p-values are more common than independent noise gives: 79 of 720 under 0.05
  (11.0%), 21 under 0.01 (2.9%). The rows are not independent: most of the smallest are
  near-copies of one condition on the return less the other names (below its 50-bar
  average, the 20-bar rate of change down, the 10 under the 50). What they share: a name
  below its average does a little worse than the other names afterwards, 0.1 bp over 5
  minutes, 0.2 over 15, 0.7 over an hour, 4 to 5 over a session, same sign on both
  pieces, in 59% to 76% of names. Up to an hour that is a twentieth to a third of the
  cost, and it predicts lower: a reason to be out, not a buy.
- Two cells stand above every shuffle they have: `d.sma_20under100` (the 20-day average
  under the 100-day, predicts lower) at 5 and 10 sessions on the return less the other
  names, +47 and +101 bp, same sign on both pieces, in 65% and 70% of 20 names. Their
  p-value, 0.0055, is the floor for a cell with 180 distinct shuffles (blocks of 100
  sessions; 24 cells have that floor). About one cell at that level is expected by luck
  among the 240 daily ones, and these two overlap. Eighteen months cannot say more: the
  case stage 2 is for.
- Rows asked both ways came out as exact mirrors of each other, as built.

**For G10** (the direction is taken with the user): the two measurements agree about
the 5-minute side: no edge in the survivors, and none in the indicators they are built
from at horizons up to an hour. By the rule the next step is stage 2 before any generator
build. What stage 2 has to settle is what this run could not: horizons of a session and
longer, where 18 months of about 20 names are too few.

### The signal screen, library v2, on the daily history (2026-11-30 UTC, `feed=iex`)

G10's third measurement (top board, "Signal screen, stage 2"). On B on 2026-11-30 UTC
(the evening of 2026-11-29 for the user), through `worker_job.sh` on the merge commit of
PR #213 (`72fa8e470`), each step on the user's go-ahead. The library, the engine and the
reading rule were fixed before the pull; nothing below changes any of them.

- **The pull** ("Plan, then pull"): `atp datasets build-daily-history --start 2020-07-27
  --end 2026-05-15`. With `--plan`: 623 tickers, 85 look-up days, the count worked out by
  hand on the board. With `--enforce`: 00:18:11 to 00:19:36 UTC, exit 0, 85 seconds.
  Dataset `daily_history_20261130T001934Z_c0a1069d` (content hash `9f63407acda8…`); its
  report in `artifacts/signal_screen/daily_history_build_20261130T001730Z.json`, the log
  in `~/rehearsals/daily_history_20261130T001730Z/`.
- **The run** ("Run on it as it stands"): `atp research signal-screen --library v2
  --daily-history` that version. 00:30:24 to 00:31:38 UTC, exit 0, 74 seconds, peak about
  584 MiB of the 3,055 MiB ceiling (10 samples). Library v2 (hash `f9097c0d1930…`, 52 of
  52 rows) with the declared settings (10,000 sign flips of 241 blocks of 5 sessions,
  seed 20261127, 10% false discovery rate, 2 bp round trip). Result file
  `artifacts/signal_screen/stage2_v2_20261130T003024Z.json`, the log in
  `~/rehearsals/signal_screen_stage2_20261130T003024Z/`. Copies of both result files, the
  log and the scripts used below are in the laptop's rehearsal folder (`b_pull/`,
  `b_run/`; not tracked).

**What the pull holds.** 863,547 rows for 623 of 623 tickers over 1,459 sessions
(2020-07-27 to 2026-05-15); nothing from the holdout. 862,604 rows have trades; the 943
without are not read (SBNY 509, INFO 335, TPL 74, ERIE 7, BIO 3, fifteen names 1 each).
The fetch as traded and the adjusted one agree on every day. Of 734,790 member-days,
734,035 have a traded bar (99.90%); two names are listed as under-covered (NBL 49 of
54, ETFC 48 of 51: member days after their last trade, both in the first year, which
only warms the indicators up). 47 names' bars end before the window does. The
three named failures agree with the bars (SIVB 2023-03-09, SBNY 2023-03-10, FRC
2023-04-28); of the other 44, the largest fall over the last 21 sessions is 17.6% (DRE),
so none reads as a failure that was not named. No price that stopped moving. 64 sessions
where the price as traded moved a quarter or more and the adjusted one under a tenth
(splits and spin-offs taken out). FISV is the only name with two spells.

**Found by looking past the report** (read-only looks at the file on B, under the job
lock; `look_daily_history_1.py` to `_3.py`). The report's coverage is an average, and
its fewest members with a bar in a session, 154, is what pointed here.

| Found | Size | Does a counted decision read it |
|---|---|---|
| **Two thin sessions.** 2021-10-25: 179 of 505 members have a bar; 2022-03-08: 154 of 505. The sessions either side have 505 of 505, both fetches agree, and the names that are there are spread over the alphabet with a usual day's volume: the feed, not the pull (my reading) | 2 of 1,207 observed sessions | Yes, by the reader's rule: a name without a bar makes no decision that day, the decision of the day before has no entry, and a holding that ends that day is valued at its close of the day before |
| **A session built from a tenth of a day.** 2024-12-23: 496 of 503 members have a bar, and the middle name's volume is 0.10 of its usual (the next lowest session, a half day, is 0.29). It is the IEX hole left out of the 5-minute dataset by name; its close is probably an early price (my reading of the volume). The other hole, 2025-03-10, is a whole day in daily bars (1.70 of usual) | 1 session | Yes: every name's close that day |
| **A ticker used again by another security.** INFO: IHS Markit to 2022-02-25 (107.61), then a fund's bars from 2024-11-08 (20.75). LB: L Brands to 2021-08-02 (78.71), then LandBridge from 2024-06-28 (22.72). Asked as of the last member day, the provider did not keep to the member here as it did for FB | 2 tickers | No: both start after the name left the index, 0 member days after the gap, and a holding open at the end is valued at the last close before it |
| **One company under two tickers**, by design (the bars follow the company through a new ticker): 17 pairs (FB and META, FISV and FI, CTL and LUMN, ...) | 17 pairs | Once: on no session are both tickers of a pair members |
| **An adjusted price that is wrong.** AIV: +51.4% on 2020-11-03 (as traded -16.0%) and +16.3% on 2020-12-15 (as traded -87.5%, its spin-off) | 2 name-days | No: AIV left the index on 2020-12-21 and the first observed session is 2021-07-27 |
| The same, MMM on 2024-04-01 (Solventum split off): adjusted +10.6%; a holder had about +5.0% (94.05 and a quarter of a Solventum share at 69.12, against 106.04; my arithmetic) | 1 name-day | Yes: one member day in the second half, about 5.6 points too high |
| **No bars from before a new ticker.** VTRS, BBWI, WBD, DAY and PSKY start on or just before the day they joined: the provider does not link the company they came from. (Eleven more start late because they are new: spin-offs and listings) | 5 names | Their slow rows fire late; no price is wrong |

My estimate of all of it on a cell: under 0.1 bp, and up to about 0.4 bp at 21 sessions
on a row that fires on one bar in twenty (MMM), against bars of 2 to 42 bp. **Decided by
the user 2026-11-29: "Run on it as it stands"**; the three sessions stay in, by the
reader's rules fixed on 2026-11-27 ("a day the feed has no trade"). Not taken: leaving
them out by name first, which needs an option the daily screen does not have.

**What the screen read.** Decisions from 2021-07-27 to 2026-05-15, 1,207 sessions (first
half 603, to 2023-12-15; second half 604, from 2023-12-18), with 252 sessions of bars
before them for the indicators; nothing from 2026-05-18 on. 623 names, 503 in force in
the middle session. 862,604 bars read. A cell counts 592,113 to 605,029 decisions; its
row fires on 6,795 to 336,131 of them (the middle cell: 119,546), in 366 to 602 names.
(The fewest names counted in a session is 0: the last session, whose decisions have no
next session to enter on. The made-up rehearsal shows the same.)

**Result: 416 of 416 cells tested, 0 pass.** The smallest p-value is 0.0156
(`d.vol20_strong_up`, 21 sessions, raw); passing alone takes 0.00024 (10% over 416
cells).

| Horizon | Luck reaches (bp) | Bar (bp) | Above every draw (bp) | Cells whose own luck stays under the bar | Largest edge of a row that predicts higher: less the other names / raw (bp) | Reads |
|---|---|---|---|---|---|---|
| 1 session | 2.96 | 2 | 5.93 | 24 of 104 | +3.40 / +9.20 | not enough data |
| 5 sessions | 13.47 | 10 | 26.98 | 29 of 104 | +14.39 / +47.47 | not enough data |
| 10 sessions | 23.86 | 20 | 47.06 | 39 of 104 | +24.92 / +62.61 | not enough data |
| 21 sessions | 42.50 | 42 | 81.14 | 51 of 104 | +40.04 / +119.70 | not enough data |

"Luck reaches": the upper end (97.5%) of what the sign flips give, at the horizon's
middle cell; this is what the rule compares with the bar, the 2 bp cost for every
session held. "Above every draw": the edge it takes to pass the control alone. The
largest edges are `r.mom_12_1_top` less the other names and `d.wilder14_low` raw, at
every horizon.

**Read by the rule: no findings, and "not enough data" at every horizon.** The outcome
that applies is "no findings, and luck reaches the cost for every session held: the feed
question is reopened (SIP daily bars, a longer history)".

- **The result looks like the made-up markets with nothing in them.** 20 of 416 p-values
  are under 0.05 (4.8%), 42 under 0.10 (10.1%), none under 0.01; 5 edges stand above
  their own luck range where chance gives about 10.
- **Luck is about three times what the rehearsal's made-up prices gave** (0.9, 4.0, 7.4
  and 13.0 bp there). My reading, not measured: made-up names shared one market move and
  otherwise moved alone; real names move in groups, and a block's sign flips them
  together.
- **It is close at 21 sessions** (42.50 against 42) and furthest at one (2.96 against
  2). The middle cell decides, by the rule. Rows that fire often have less luck: 24 to 51
  of the 104 cells at a horizon have their own luck under the bar, and none of those
  passes either.
- **The amendment of 2026-11-28 did not change this reading.** Against the bare 2 bp
  cost, as first adopted, all four horizons read "not enough data" too.

**What more sessions would buy** (my arithmetic, not a measurement: luck shrinks with the
square root of the sessions, if the added years are no rougher than these). For the
middle cell to come under its bar it takes 2.2 times the observed sessions at one
session, 1.8 at 5, 1.4 at 10 and 1.02 at 21. IEX daily bars start on 2020-07-27, so more
sessions mean another feed. If one reaches back to the start of 2016 (about 2,350
observed sessions, 1.95 times), luck at the middle cell would be near 2.1, 9.6, 17.1 and
30.4 bp: under the bar at 5, 10 and 21 sessions and not quite at one. How far back
another feed's daily bars go has not been checked.

Seen in the result and **not findings**: none of it passed the control, and each was
noticed after the run, so each is a question for a later library, not evidence.

- **The most volatile fifth of the names did better, where the row says worse.**
  `r.vol_60_top` (declared to predict lower) is higher than its own other days by 2.6,
  13.0, 24.5 and 46.3 bp at the four horizons, less the other names; in both halves; in
  63% of names. Its p-values are 0.998 to 1.000: the wrong way, further than all but 1 to
  18 of 10,000 draws of luck. A row is tested one way, the way declared before the run,
  so this is not a pass; declared the other way it would have passed, at 1 and 5
  sessions at least (my arithmetic on the same draws). The calm
  fifth, declared higher, is lower by 0.8 to 14.2 bp (p 0.90 to 0.95). My reading, not
  tested: the names rose 3.7 bp a session on average over these years, the most volatile
  names carry more of the market's move, and "less the other names" takes off the plain
  mean, not each name's share of that move. Asked again, it would be with the market's
  move taken out name by name.
- **Twelve-month winners**: `r.mom_12_1_top` has the largest edge of any row that
  predicts higher, less the other names, at every horizon (+3.4, +14.4, +24.9 and +40.0
  bp; both halves, the second two to four times the first; about half the names). Its
  p-values are 0.025, 0.047, 0.073 and 0.125, and its own luck reaches 3.4 to 67 bp. The
  losers' row has the same sign and half the size (p 0.13 to 0.26).
- **Oversold rows are large raw and nothing less the other names**: `d.wilder14_low`
  +9.2, +47.5, +62.6 and +119.7 bp raw (p 0.019 to 0.118; in 68% to 75% of names),
  against +1.6, -0.1, +1.7 and +5.9. That is when, not which name (my reading: prices
  rose after they had fallen together), and luck there is as large (45 bp at 5
  sessions).
- **Trend rows ran the other way on the raw return**: a name above its 50-day average
  did worse afterwards (-2.0 to -50.1 bp), and one below it better, in a quarter to a
  third of names; p 0.92 to 0.97, inside luck.
- Rows asked both ways came out as exact mirrors of each other, as built.

**A defect found in the result file, fixed, the run not repeated.** `hit_rate_on_other_days`
is wrong in every cell (0.00002 where about 0.5 is right): with the halves given, the
engine read a number left over from the last half in place of the weights of the other
days. It is a description, printed for a cell that passes; the edge, luck, the p-value
and the reading never read it. Checked: the same made-up cell with and without halves
agrees to the last digit in every other number. Fixed in `statistics.py` with a test
that holds every reported number the same with and without groups. The one test that
gave groups and looked at this number asked only that it be well under the hit rate,
which a number near nothing is.

**For G10** (the direction is taken with the user): three measurements now. The
survivors have no edge; library v1 finds nothing in today's indicators up to an hour;
library v2, on almost five years of daily decisions over every index member, passes
nothing, and by the rule's middle cell cannot rule out an edge the size of the bar at
any horizon. By the rule the feed question is reopened. Not decided.

### The SIP check: daily bars on the other feed (2026-11-30 UTC, read-only)

Stage 2 read "not enough data", and the stage 2 board's row 1 reopens SIP daily bars on
that outcome. The user asked whether this is the live-against-backtest problem (research
on one tape, trading on another) and gave the go-ahead for a look first ("Yes, run the
check", 2026-11-29). **A measurement of the other feed: no research and no trading reads
it, and nothing is decided by it.**

On B at 01:05 UTC, in a throw-away worker container under the job lock, through the
project's own daily-bar client with the feed given to that one object
(`AlpacaDailyBarSource(feed=DataFeed.SIP)`). No setting changed, no dataset written,
nothing from 2026-05-18 on asked for, three requests, 24 tickers. Exit 0. The script and
its output are in the laptop's rehearsal folder (`b_sip_check/`; not tracked).

**1. The free plan serves SIP daily history, and it starts on 2016-01-04.** AAPL, asked
from 2015-01-01 to 2026-05-15: 2,607 bars, the first on 2016-01-04, every full year 250
to 253 sessions, none without volume; 1,148 sessions before IEX's first day. Adjusted
prices are served back there too (the first close is 105.35 as traded and 23.67
adjusted). With the same 252 sessions before the first decision, that is **2,355
observed sessions against stage 2's 1,207 (1.95 times)**. Index membership is not the
limit: the file the repo ships reaches back to 1996, and 736 tickers were members at
some time from 2016-01-04 to 2026-05-15 (623 from 2020-07-27; counted on the laptop).

**2. The three damaged sessions, on SIP** (24 tickers: eight large names, the seven
without an IEX bar on 2024-12-23, five without one on each thin session; looked up as
of 2026-05-15 as the pull did).

| Session | With a bar on IEX | With a bar on SIP | SIP volume against the name's usual | IEX close against SIP's where both: middle, largest |
|---|---|---|---|---|
| 2021-10-25 | 8 of 24 | 24 of 24 | 0.15 | 1.3 bp, 4.1 bp (8 names) |
| 2022-03-08 | 5 of 24 | 24 of 24 | 0.13 | 6.5 bp, 9.6 bp (5 names) |
| 2024-12-23 | 17 of 24 | 24 of 24 | 0.85 | 56.8 bp, 131.1 bp (17 names) |

- **2024-12-23 is a whole day on SIP, and IEX's closes that day are wrong**: a middle
  57 bp from SIP's, against 2.7 bp on a usual day. The entry above read it from the
  volume ("probably an early price"); this measures it. It was a counted session in the
  stage 2 run. My estimate of its effect on a cell stays under 0.1 bp: one session of
  1,207, and a return that ends on that day and one that starts on it err in opposite
  directions.
- **The two thin sessions are not whole on SIP either.** Every name has a bar, with about
  a seventh of a usual day's volume. The provider's record of those two days is short on
  both feeds (my reading; the cause is not known). Where both feeds have a bar the closes
  agree as on any day (few names).

**3. How far an IEX close is from a SIP close** (the same ticker and session, as traded;
34,833 name-days. SIP has a bar for every one of the 24 names on every one of the 1,459
sessions; IEX lacks 183, of which 143 are TPL).

| | |
|---|---|
| The same to the cent | 7.8% |
| Within 1 bp / 5 bp / 10 bp / 25 bp | 22.5% / 71.5% / 88.4% / 96.8% |
| Difference, either way: middle / 90% / 99% / largest | 2.7 bp / 11.0 bp / 67 bp / 714 bp (TPL) |
| Mean difference with its sign | +0.15 bp (IEX above) |
| By ticker, middle difference | 1.6 to 2.9 bp for 17 names; 4.0 to 7.9 bp for six (BKNG, CMG, MLM, ZBRA, WST, FICO); TPL 27 bp |
| One-session returns: correlation between the feeds | 0.9938 |
| One-session returns: difference, middle / 95% / 99% | 4.0 bp / 25 bp / 92 bp, where a usual move is 95 bp |

**4. Volume does not carry over.** IEX's volume is a middle 4.1% of SIP's (1.7% for AAPL
to 7.1% for BKNG). Volume against its own 20-session average, which is what a volume row
reads: the correlation between the feeds is 0.73 at the middle ticker (0.59 to 0.81). A
busy day on one feed is often not a busy day on the other.

**What it says about live against backtest** (my reading of the numbers; the one-feed
rule D1 is the user's and stands until the user changes it).

- **A row that reads prices.** The two feeds' closes differ by a few bp either way with
  no lean. The reader enters at the next session's close (fixed 2026-11-27), so an error
  in the close a row decided on is not in the return it is scored on. The difference
  adds a little noise (4 bp where a usual move is 95) and cannot make an edge by
  itself. For most names a result on SIP closes should hold on IEX closes; not for a
  name IEX sees as little of as TPL.
- **A row that reads volume** (9 of the 52, counted from the library: the seven of the
  volume family and the two "on volume" rows) does not carry: on SIP it would be scored
  on something the trading box does not see.
- **Fills.** An order fills at the market's price, not at IEX's last trade. Of the two
  closes, SIP's is the nearer to a fill at the close (my reading; not measured).
- D1's reasons were 5-minute bars (IEX has holes there and SIP does not) and a pool
  ranked on volume. Neither is measured here.

**Not checked.** More than 24 tickers (seven of them chosen because IEX lacked them, so
the sample leans to names IEX sees little of). Names that left the index or stopped
trading between 2016 and 2020: whether SIP has their bars, which a pull's report would
show. 5-minute bars on SIP, which is D1's probe as it is written (a two-day backfill):
not run, D1's box stays open. Whether SIP's close is the official closing price. Why the
two thin sessions are thin.

**For the feed question.** The start the arithmetic above assumed (2016) is now measured.
Its luck figures (about 2.1, 9.6, 17.1 and 30.4 bp at the middle cell, under the bar at
5, 10 and 21 sessions) stay arithmetic, with one more caution: the added years hold
March 2020.

**Decided by the user 2026-11-29: "Yes, for the screen only."** The screen reads the
longer SIP daily history as a written exception to the one-feed rule; the simulations
and Box A stay on IEX. The work is on the top board ("Signal screen, stage 2 on a longer
history"), with why it cannot reach the simulations.

### The SIP pull: daily bars from 2016 (2026-11-30 UTC, `feed=sip`)

On B, through `worker_job.sh`, on the merge commit of PR #215 (`00a8ece92`), on the
user's go-ahead ("Plan, then pull"). `atp datasets build-daily-history --start 2016-01-04
--end 2026-05-15 --feed sip`. With `--plan`: 736 tickers, 171 look-up days. With
`--enforce`: 02:06:26 to 02:09:08 UTC, exit 0, 162 seconds, 342 requests, no warning in
the log. Dataset **`daily_history_20261130T020905Z_42a94959`** (content hash
`db3506835f31…`); its report in
`artifacts/signal_screen/daily_history_build_sip_20261130T020555Z.json`, the log in
`~/rehearsals/daily_history_sip_20261130T020555Z/`. Copies of the report and of the two
read-only looks at the file (`look_sip_history.py`, `look_sip_history_2.py`, with what
they printed) are in the laptop's rehearsal folder, `b_pull_sip/` (not tracked).

**What it holds.** 1,704,287 rows for 734 of 736 tickers over 2,607 sessions; nothing
from the holdout. 1,700,515 rows have trades. The screen observes 2,355 sessions, from
2017-01-03 (252 before it warm the indicators up); the halves meet at 2021-09-03 /
2021-09-07. Of 1,315,030 member days, 1,309,710 have a traded bar (99.60%; the IEX pull
99.90%): 98.1% in 2016, 99.2% in 2017, 99.8% to 99.9% in every year after.

**Better than the IEX pull.** No thin session: the fewest members with a bar in any
session is 492 (154 on IEX), and no observed session is under 499. 2024-12-23, whose
IEX closes are wrong, is a usual day here (the middle name's volume 0.89 of its usual),
and so is 2025-03-10. Two sessions are still built from a sliver of trading, as the SIP
check found: 2021-10-25 and 2022-03-08 (volume 0.14 of usual, trade count 0.001 to
0.002 of usual). The three named failures agree with the bars. Of the 115 names whose
bars end early, none outside the named three falls like a failure while a member: the
largest falls belong to names that had left the index years before (BBBY, MNK, ENDP,
FTR) and to RTN, whose last 21 sessions are March 2020 (-41.9%, to the day before it
merged into UTX).

**Wrong in the new years** (found by the looks, not by the report's averages):

| Found | Size | Does a counted decision read it |
|---|---|---|
| **An adjusted price that is wrong, on a spin-off, a merger or a reverse split.** The seven large ones, the day's move adjusted / as traded: DWDP 2019-06-03 +149.3% / +149.3% (asked as of the day before, the 1-for-3 reverse split is left in); ARNC 2020-04-01 -89.2% / -56.9%; TGNA 2017-06-01 -78.4% / -35.3%; APTV 2017-12-05 -71.6% / -14.9%; UTX 2020-04-03 -71.0% / -41.9%; EQT 2018-11-13 -57.1% / -46.4%; AIV 2020-11-03 +51.3% / -16.1%. In five of them the adjusted move is further from zero than the move as traded, which an adjustment for something handed to the holder cannot be | 7 name-days | Yes: each is inside the return of up to 21 decisions on that name |
| The same, smaller (5 to 12 points off, by my reading of what the holder was handed): AIV 2020-12-15 +16.1% / -87.5%; KDP 2018-07-10 +11.5% / -82.1%; FTI 2021-02-16 +12.0% / -21.5%; MMM 2024-04-01 +10.5% / -11.4%; FTV 2025-06-30 +8.7% / -27.2%; IR 2020-03-02 -11.7% / 0.0% | 6 name-days | Yes |
| **Another company's prices under a member's ticker.** IR from 2017-05-12 to 2020-03-02 is Gardner Denver (21 to 37 as traded), which took the ticker in March 2020; the member then was Ingersoll-Rand (55 to 133; its bars are under TT, a member from 2020-03-03). DD to 2017-08-31 is Dow Chemical's price (49.93, 66.65), not the old DuPont's. ARNC from 2020-04-01 is the new Arconic, three member days | about 705, 167 and 3 observed sessions | Yes: a real company's returns, but not the member's |
| **Member days with no bar**: the provider does not follow these back through a change of ticker. All of AABA's (Yahoo, 367) and WYND's (Wyndham, 606); APTV before 2017-11-17 (474); BHGE before 2017-07-05 (378); IR before 2017-05-12 (342); FTI before 2017-01-17 (261); ARNC before 2016-11-01 (210); XL before 2016-07-25 (140); SNDK's first spell (90); UAA before 2016-04-08. **DOW has no bars at all** (2,211 member days in two spells), though it was asked as of 2026-05-15 like 500 others and the IEX pull holds its bars: not explained. CCEP has none either (the membership file lists the company as CCE too, which has bars) | 5,320 member days, 0.40% | Not read: the universe is one to four names short of about 505, one (DOW) from 2019 on |
| **One company counted twice**: KORS and CPRI are one series and the membership file has both as members until 2018-09-18 | 430 observed sessions | Twice |
| An adjusted series a thousand times the price as traded (PARA) or sixty times (POM), the same through the series | 2 tickers | No return changes; every row of v2 reads ratios |
| 41 spells whose bars start late (new listings and spin-offs for the most part) | | Their slow rows fire late |

**My estimate of it on a cell** (arithmetic, not a measurement): the thirteen name-days
are among 1,187,024 a counted decision can hold, and carry about 1% of all the squared
movement. A row that fires on a fifth of decisions or more: under 1 bp at any horizon.
A row that fires on 1% to 5% of decisions (the crossings, the far z-scores), at 21
sessions, if it fired on one of those names in those weeks: a few bp, against bars of
2, 10, 20 and 42 bp. A horizon's reading rests on the middle cell and does not move. A
pass in a rarely firing row could be one of these days.

**Decided by the user 2026-11-29, before the run: "Run as it stands"**, with one rule
fixed with it: **a cell that passes is not a finding until it also passes with the days
and stretches in the table left out** (decisions on those tickers whose return holds a
listed day; IR, DD and ARNC in their stretches; KORS while CPRI is a member). The rule
can only take findings away. The leave-out is built in code before any later library
reads this history, and at once if a cell passes. Not taken: cleaning first (about half
a day: code, tests, one more PR and deploy). Not done: asking the provider again for DOW
(two requests would say why).

**In code since 2026-11-30** (`history.LEFT_OUT`; "The leave-out of the listed bars",
below): the rule as board decision 4 of library v3 widened it (a name is out until no
look-back reads a listed bar), with five more days the wider rule brought into reach.

### The signal screen, library v2, on the SIP daily history (2026-11-30 UTC, `feed=sip`)

G10's fourth measurement, and by the user's rule of 2026-11-29 the last one for library
v2 (top board, "Signal screen, stage 2 on a longer history"). On B, through
`worker_job.sh`, on the merge commit of PR #215 (`00a8ece92`), on the user's go-ahead
("Run as it stands"): `atp research signal-screen --library v2 --daily-history
daily_history_20261130T020905Z_42a94959`. 02:21:04 to 02:23:15 UTC, exit 0, 131
seconds, peak about 1,057 MiB of the 3,055 MiB ceiling (26 samples). Library v2 (hash
`f9097c0d1930…`, 52 of 52 rows) with the declared settings (10,000 sign flips of 471
blocks of 5 sessions, seed 20261127, 10% false discovery rate, 2 bp round trip). Result
file `artifacts/signal_screen/stage2_v2_sip_20261130T022104Z.json`, the log in
`~/rehearsals/signal_screen_sip_20261130T022104Z/`; copies, and the third look, in the
laptop's rehearsal folder (`b_run_sip/`, `b_pull_sip/`; not tracked). The library, the
engine, the reading rule and the list of days above were fixed before the run.

What was read: 2,355 sessions, 2017-01-03 to 2026-05-15, 734 names, 1,700,515 bars
(3,772 without trades not read); nothing from 2026-05-18 on. A row fires on 12,961 to
708,868 decisions at one session, 1.93 times the IEX run's (the middle row).

**Result: 416 of 416 cells tested, 0 pass.** The smallest p-value is 0.0045; passing
alone takes about 0.00024 (10% over 416 cells). 11 cells are under 0.05 (2.6%) and 2
under 0.01 (0.5%): fewer than independent noise gives.

| Horizon | Luck reaches (bp): this run / the IEX run | Bar (bp) | Above every draw (bp) | Largest edge of a row that predicts higher: less the other names / raw (bp) | Reads |
|---|---|---|---|---|---|
| 1 session | 3.12 / 2.96 | 2 | 5.50 | +2.16 / +1.89 | could not tell |
| 5 sessions | 13.97 / 13.47 | 10 | 23.96 | +7.92 / +15.94 | could not tell |
| 10 sessions | 25.59 / 23.86 | 20 | 44.26 | +7.64 / +18.83 | could not tell |
| 21 sessions | 46.11 / 42.50 | 42 | 82.00 | +20.49 / +80.44 | could not tell |

**Read by the rule: no findings, and "could not tell" at every horizon.** Luck's upper
end reaches the cost for every session held at all four, on the longer history. By the
amendment of 2026-11-29 that is the last word for library v2: it could not tell, which
is not "nothing there"; no more history is pulled for it; the roadmap's other levers are
weighed with the user. No cell passes, so the rule fixed before the run (a pass counts
only if it holds with the listed days left out) has nothing to check. No finding waits
for the feed.

**The longer history did not make the screen sharper, and my arithmetic said it would.**
I wrote (section "The signal screen, library v2, on the daily history", and "The SIP
check") that 1.95 times the sessions would bring luck to about 2.1, 9.6, 17.1 and 30.4
bp, under the bar at 5, 10 and 21 sessions. It reaches 3.1, 14.0, 25.6 and 46.1. The
arithmetic took the added years to be as noisy as the ones already held, with a caution
about March 2020 that it did not put a number on. Measured after the run:

| Each cell's luck, this run over the IEX run (middle of the 52 rows) | 1 session | 5 | 10 | 21 |
|---|---|---|---|---|
| The return less the other names | 0.83 | 0.82 | 0.84 | 0.86 |
| The raw return | 1.10 | 1.11 | 1.19 | 1.09 |

(the square root of the sessions gives 0.72.) And from the bars (`look_sip_history_3.py`,
read-only; "market": the mean of the members' daily returns; "spread": how far apart the
members are on a day; it counts from 2017-01-04, one session fewer than the screen):

| Year | Sessions | The market's day (bp, s.d.) | Share of all squared market moves | The spread on a usual day (bp) | Share of all the spread |
|---|---|---|---|---|---|
| 2017 | 250 | 46 | 1.5% | 137 | 6.2% |
| 2018 | 251 | 99 | 7.3% | 155 | 8.0% |
| 2019 | 252 | 81 | 4.9% | 148 | 7.3% |
| **2020** | 253 | **244** | **44.1%** | **253** | **21.4%** |
| 2021 | 252 | 87 | 5.6% | 163 | 8.9% |
| 2022 | 251 | 147 | 15.9% | 187 | 11.7% |
| 2023 | 250 | 91 | 6.1% | 164 | 8.9% |
| 2024 | 252 | 73 | 3.9% | 167 | 9.4% |
| 2025 | 250 | 110 | 8.8% | 187 | 11.6% |
| 2026 | 93 | 81 | 1.8% | 229 | 6.5% |

The 48 sessions from 2020-02-24 to 2020-04-30, 2.0% of those observed, carry 32.0% of
the squared market moves and 10.3% of the spread; the ten largest market days carry
23.9% (eight of them in March and April 2020). The first half of the observed window
has 1.6 times the second half's market movement a day and the same spread (0.97). So a
raw return is measured against a market that moved far more in the added years, and a
return less the other names gains less than the sessions promise. My reading of the
second: a row picks names that move together, so its return less the others still holds
a share of the market's move. The thirteen name-days with a wrong adjusted price carry
0.56% of the spread: they are not what limits the run.

**Seen in the result and not findings**: none passed the control, and each was noticed
after the run.

- The eleven smallest p-values all belong to rows that predict a lower return after a
  name is stretched high (its 10- or 20-session z-score over 1.5 or 2.0, its RSI high):
  one idea seen through related rows. The largest: z-score of 10 sessions over 2.0, 5.09
  bp less the other names over the next session (p 0.0045), 9.66 bp raw (p 0.0061).
- The rows that rank by momentum show nothing. Twelve-month winners: +6.6 bp less the
  other names over 21 sessions (p 0.41), -25.4 in the first half and +39.4 in the
  second. On the IEX window the same cell read +40.0 (p 0.13).
- The week's losers (bottom fifth by the 5-session return) have the largest edge of a
  row that predicts higher on the return less the other names: +7.9 bp over 5 sessions
  (p 0.11) and +20.5 over 21 (p 0.12), positive in both halves.
- The names with the highest 60-session volatility, declared to do worse, did better
  than the others by 39.9 bp over 21 sessions, in both halves (47.9 and 31.0). The
  declared direction was wrong for these years; a market that rose pays the names that
  move most with it (my reading). A question for a later library, not evidence.

**For G10.**
- Library v2 is finished. Ten years of daily bars for every member of the index, 52
  rules of price and volume, four horizons: no finding, and the screen could not have
  told a tradeable edge from luck at any of them.
- More sessions is not what the screen lacks. A fiftieth of the sessions carries a
  third of the market's movement. A return measured less the market's move scaled by
  the name's own sensitivity to it, or scaled by the name's own volatility, would take
  much of that out; that is a change to the measure, to be declared for a later library
  and tried on noise first, not applied to v2 (mine, not decided, not started).
- **What the screen could have seen, by the year** (worked out after the run, when the
  user asked "maybe we have settings wrong?"; the holding period's bp times the periods
  in a year). At the middle cell luck reaches 7.9%, 7.0%, 6.4% and 5.5% a year (1, 5, 10
  and 21 sessions), the bar is 5.0%, and passing alone takes 13.9%, 12.1%, 11.2% and
  9.8%. On the return less the other names the middle cell's luck is 5.6%, 4.7%, 3.8%
  and 3.2% a year and the sharpest quarter of cells 2.6% to 2.0%; on the raw return the
  middle is 10.5% to 7.3%. Nothing is broken: on made-up prices a planted edge is found
  and noise passes nothing. But as set, the screen sees only a rule that, alone, beats
  the other names by about 10% a year; an edge of 1% to 4% a year, the size usually
  written up for one rule on large names (my reading, not checked here), is under it. I
  did not put it in these terms before the run. Three choices make it so: 416 cells
  under one control, returns that hold the market's move, and each row taken alone.
  None is changed for v2: loosening after the result is how the baseline's survivors
  came about. For a later library, declared first: fewer cells, each with a written
  reason; the sharper measure; and before any run, the smallest planted edge the screen
  finds on the real bars, so its reach is known before it is trusted.
- Before any later library reads this history: the leave-out for the listed days and
  stretches, in code; and why DOW has no bars.
- The candidates of point 9 (stage 2 board): the overnight move, the days around
  earnings, the market's state, ranking inside a sector, weak rows combined.

### The reach on the SIP history: what the screen could see (2026-11-30 UTC)

Library v3's first step (top board, "Signal screen, library v3"), on B through
`worker_job.sh`, on the merge commit of PR #216 (`9554e8878`), on the user's go-ahead
("Run it"): `atp research signal-screen --library v2 --daily-history
daily_history_20261130T020905Z_42a94959 --reach --returns excess,residual,raw
--reach-cells 416,104,40,20 --plants 16`. 04:44:43 to 04:49:29 UTC, exit 0, 286
seconds, peak 1,143 MiB of the 3,055 MiB ceiling (56 samples), no error in the log.
Result file `artifacts/signal_screen/reach_v2_sip_20261130T044443Z.json`, the log in
`~/rehearsals/signal_screen_reach_20261130T044443Z/`; copies and the reader in the
laptop's rehearsal folder (`b_reach_sip/`, not tracked). Declared settings; the same
2,355 sessions and 734 names v2 read; nothing from 2026-05-18 on. **No edge, p-value or
hit rate of any row was read out**, here or in the file.

What it measures: for each of v2's 52 rows at each horizon on each kind of return, the
smallest true edge found four times in five, if the run tested so many cells in all.
624 of 624 cells measured.

**Found four times in five, % a year** (sharpest quarter / middle / bluntest quarter of
the 52 rows; the bar, the cost for every session held, is 5.0%):

| Returns | Held | As one of 416 (v2 as it was set) | Of 104 | Of 40 | Of 20 |
|---|---|---|---|---|---|
| Less the other names | 1 session | 6.1 / 12.5 / 19.3 | 5.4 / 11.2 / 16.8 | 4.9 / 10.3 / 15.3 | 4.6 / 9.7 / 14.3 |
| Residual | 1 session | 5.2 / 11.3 / 17.5 | 4.8 / 10.6 / 15.7 | 4.5 / 9.6 / 14.3 | 4.2 / 9.1 / 13.6 |
| Raw | 1 session | 16.2 / 21.6 / 34.0 | 15.0 / 20.6 / 30.9 | 14.1 / 19.4 / 28.3 | 13.2 / 18.3 / 26.7 |
| Less the other names | 5 sessions | 5.4 / 10.2 / 13.8 | 4.7 / 9.3 / 12.6 | 4.3 / 8.6 / 11.8 | 4.0 / 8.2 / 11.1 |
| Residual | 5 sessions | 4.8 / 9.1 / 12.1 | 4.0 / 7.9 / 11.1 | 3.8 / 7.2 / 10.2 | 3.6 / 6.8 / 9.6 |
| Raw | 5 sessions | 15.5 / 21.3 / 28.0 | 14.5 / 20.1 / 26.0 | 13.6 / 18.4 / 23.7 | 12.7 / 17.5 / 22.5 |
| Less the other names | 10 sessions | 4.8 / 8.7 / 12.0 | 4.5 / 7.8 / 11.4 | 4.1 / 7.2 / 11.0 | 3.8 / 6.8 / 10.6 |
| Residual | 10 sessions | 4.4 / 7.8 / 10.9 | 4.0 / 7.0 / 10.2 | 3.7 / 6.6 / 9.6 | 3.4 / 6.1 / 8.9 |
| Raw | 10 sessions | 14.2 / 19.6 / 24.8 | 13.5 / 18.2 / 22.7 | 12.6 / 16.8 / 20.9 | 11.9 / 16.1 / 19.8 |
| Less the other names | 21 sessions | 4.5 / 7.0 / 9.2 | 4.1 / 6.2 / 8.3 | 3.7 / 5.7 / 7.8 | 3.4 / 5.4 / 7.5 |
| Residual | 21 sessions | 4.0 / 6.0 / 7.9 | 3.6 / 5.6 / 7.2 | 3.3 / 5.2 / 6.9 | 3.1 / 4.9 / 6.6 |
| Raw | 21 sessions | 12.8 / 15.5 / 20.8 | 11.6 / 14.2 / 18.6 | 10.9 / 13.3 / 17.2 | 10.2 / 12.6 / 16.2 |

The first column agrees with the upper bound worked out from v2's result file before
the run (12.9 / 10.7 / 9.2 / 7.4 for the middle row, less the other names).

**What each of the two changes is worth, on the real bars.**

- **Twenty cells for 416: about a fifth** (12.5 to 9.7 at one session, 7.0 to 5.4 at
  21), as the arithmetic and the made-up prices said.
- **The residual return: about a tenth.** Luck's width on it over the width less the
  other names, the middle row: 0.92 at one session (and wider for 7 rows of 52), 0.89,
  0.89 and 0.88 at 5, 10 and 21. On made-up prices with a market in them it was 0.73. So
  the market's move at the name's own sensitivity is a small part of what luck is made
  of here. What the rest is was not measured; my reading: the names a row picks move
  together for reasons other than the market (their sector, their kind), which made-up
  prices do not have. A name's sensitivity is known for 1,180,635 of the 1,184,208
  decisions counted, and runs from 0.33 (the lowest twentieth) to 1.70 (the highest),
  0.98 in the middle.
- **Together: about three tenths.** A usual row needs 9.1 / 6.8 / 6.1 / 4.9% a year; the
  sharpest quarter of rows 4.2 / 3.6 / 3.4 / 3.1%.

**In one number.** "Found four times in five" is 4.23 widths of luck as one of 416
cells, 3.87 of 104, 3.58 of 40 and 3.37 of 20 (the middle cell). A width of luck is the
row's own yearly wobble over the square root of the years, 9.35 of them. So a rule is
found only if its edge a year is about **1.4 times its own yearly wobble as v2 was set,
and 1.1 times as one of 20 cells**, whatever the rule and whatever the kind of return.
One rule tested alone at the same false discovery rate would still need 0.7. Nothing in
the settings moves this much: it is the length of the history. (The usual name for edge
over wobble is the information ratio; a figure of 0.3 to 0.5 is the usual run for one
simple rule on large names: my reading, not checked here.)

**The rows differ far more than the settings do.** The edge a year a row needs is 1.1
times its wobble, and the wobble runs from under 1% to over 20%. At 21 sessions, on the
residual return, as one of 20 cells (the middle row of each kind):

| Rows like | Rows | Needs, % a year | Firings (middle row) |
|---|---|---|---|
| Volume against its 20-session average (reads volume) | 3 | 1.5 | 257 thousand |
| More volatile over 20 sessions than over 100 | 2 | 2.2 | 466 thousand |
| The 10-session change | 3 | 2.6 | 523 thousand |
| Above a moving average | 2 | 2.9 | 667 thousand |
| The 20-session change | 2 | 3.2 | 586 thousand |
| Below a moving average | 2 | 3.8 | 506 thousand |
| Volume rising or spiking (reads volume) | 4 | 4.0 | 277 thousand |
| z-score of 10 sessions stretched | 4 | 4.1 | 82 thousand |
| Simple moving averages crossed or stacked | 6 | 4.7 | 480 thousand |
| Ranked: volatility | 2 | 4.9 | 233 thousand |
| Ranked: stretch | 2 | 5.3 | 234 thousand |
| Exponential averages crossed | 2 | 5.5 | 13 thousand |
| Ranked: reversal | 4 | 6.6 | 234 thousand |
| z-score of 20 sessions stretched | 6 | 7.1 | 66 thousand |
| RSI | 2 | 8.5 | 155 thousand |
| Ranked: momentum | 4 | 10.0 | 233 thousand |
| Wilder's RSI | 2 | 16.0 | 80 thousand |

The rows that rank by momentum fire on a fifth of the names every day and still need
10% a year: the names they pick rise and fall together, so 233 thousand firings are far
fewer bets than that. The rows that fire after a name has fallen hard fire in the
storms, where luck is widest. The sharpest rows fire often on names that have little
else in common.

**The sharpest line is not one the platform could build on today.** Nine of the 52 rows
read volume by the library's own mark (`reads_volume`): the seven of the two lines
marked, and two that read it as a second condition (`d.z20_low_15_on_volume`,
`d.roc10_up_on_volume`). A finding on them waits for the feed (decision of 2026-11-29:
the platform's feed does not carry this volume). Without them, 43 rows, on the residual
return as one of 20 cells (sharpest quarter / middle / bluntest quarter, % a year):
4.2 / 9.3 / 13.4 at one session, 3.9 / 7.7 / 9.5 at 5, 3.8 / 6.2 / 8.8 at 10 and
3.6 / 5.1 / 7.1 at 21. At 21 sessions 21 of the 43 could see an edge at the bar and 4 at
half the bar (`d.roc10_up`, the two rows on volatility, `d.above_sma20`); at one
session 14 and none.

**How many of the 52 rows could see an edge at the bar** (5.04% a year, found four
times in five), and at half the bar:

| Returns | Held | At the bar: of 416 / of 20 | At 2.5%: of 416 / of 20 |
|---|---|---|---|
| Less the other names | 1 session | 8 / 16 | 0 / 2 |
| Less the other names | 21 sessions | 16 / 23 | 5 / 8 |
| Residual | 1 session | 10 / 19 | 0 / 2 |
| Residual | 5 sessions | 15 / 20 | 2 / 3 |
| Residual | 10 sessions | 18 / 22 | 3 / 7 |
| Residual | 21 sessions | 20 / 27 | 5 / 9 |
| Raw | any | 0 / 0 or 1 | 0 / 0 |

So v2's "could not tell" was not even: 8 to 16 of its 52 rows (one session to 21) could have shown an
edge at the bar and showed none, and for the rest, the momentum and reversal rows
among them, the run could not have told.

**The planted check, on the real bars** (16 rows' placebos at four horizons: 64 on each
kind of return; as one of 416 cells):

| Drift planted, times the placebo's own "found four times in five" | Less the other names: passes alone / expected | Residual: passes alone / expected | Of those, a finding by the whole rule |
|---|---|---|---|
| 0.5 | 9 / 5.9 | 8 / 5.8 | all |
| 1.0 | 50 / 51.2 | 53 / 51.2 | all |
| 1.5 | 64 / 63.9 | 64 / 63.9 | all |

A drift of the reported size is found in 78% and 83% of placebos where the number is
defined as 80%. No placebo passed the control and failed the halves or the names: on
this history those two tests cost a true edge nothing once it passes. The reach is to
be trusted on these bars.

**For G10.**

- The three changes the user said yes to are done or measured. The planted check works.
  Fewer cells and the residual return are worth having and are not enough: a library v3
  of twenty single rules, chosen as v2's were, would most likely read "could not tell"
  again for an edge of the usual size.
- What moves the reach is the row, not the setting. A rule can be judged on this history
  when its wobble is small against the edge hoped for: many firings on names with little
  in common. A rule that picks names that move together (momentum, last month's losers)
  cannot be confirmed or ruled out by nine years, by this screen or any other.
- The reach can now be worked out for any row before it is admitted, with no result
  read. So "each test with a written reason" can also be "each test able to see the
  edge its reason hopes for": the choice is the user's (board decision 3).
- Not measured, and each a question the same tool answers before a run: returns with
  the name's sector taken off as well as the market; rows of point 9 (the overnight
  move needs opening prices, which the history does not hold: a new pull); weak rows
  combined into one score and tested once.

### The reach of library v3: what the one score could see (2026-11-30 UTC)

Board row 5b, on B through `worker_job.sh`, on the merge commit of PR #217
(`ea89d5ec3`), on the user's go-ahead ("Run it now"): `atp research signal-screen
--library v3 --daily-history daily_history_20261130T020905Z_42a94959 --reach --plants
1`. 21:27:44 to 21:28:14 UTC, exit 0, 30 seconds, peak 951 MiB of the 3,055 MiB ceiling
(9 samples), no error in the log. Result file
`artifacts/signal_screen/reach_v3_sip_20261130T212744Z.json`, the log in
`~/rehearsals/signal_screen_reach_v3_20261130T212744Z/`; copies and two readers in the
laptop's rehearsal folder (`b_reach_v3_sip/`, not tracked). Declared settings; the same
2,355 sessions and 734 names v2 read; nothing from 2026-05-18 on. **No edge, p-value or
hit rate of the row was read out**, here or in the file; a run of v3 is still refused in
code.

What it measures: for the one row (`s.v2_ideas_top`, the top fifth by the score of v2's
four ranking ideas) on the residual return, the smallest true edge found four times in
five, as one of the 4 cells the library would test. 4 of 4 cells measured, about 233
thousand firings each.

| Held | Luck's width, bp a holding | Passes alone, % a year | **Found four times in five, % a year** | The bar |
|---|---|---|---|---|
| 1 session | 0.90 | 4.5 | **6.4** | 5.0 |
| 5 sessions | 3.88 | 3.9 | **5.5** | 5.0 |
| 10 sessions | 6.96 | 3.4 | **4.9** | 5.0 |
| 21 sessions | 12.36 | 3.0 | **4.2** | 5.0 |

**At 10 and 21 sessions the score could show an edge the size of the bar; at 1 and 5
sessions not quite.** It is the first design on this plan whose reach was known before
its run, and the first with a cell at or under the bar by measurement.

**In one number.** "Found four times in five" as one of 4 cells is 2.8 widths of luck
(2.79 to 2.85), which is 0.92 times the score's own yearly wobble; the estimate before
the run was 0.9. The score's yearly wobble on the residual return is 6.9 / 6.0 / 5.4 /
4.5% (1 / 5 / 10 / 21 sessions). So an edge the size of the bar would be 1.1 times the
score's yearly wobble at 21 sessions and 0.7 times at one session. Against the usual run
of 0.3 to 0.5 for one simple rule (my reading, not checked, as in the entry above), an
edge of the usual size would be 1.4 to 2.3% a year at 21 sessions: under the bar, and
under the reach. So this run can say whether the blend earns enough to pay its costs. It
cannot say whether it has an edge of the usual size.

**What blending bought, measured** (`compare_with_v2_rows.py`: luck's width from the two
reach files, v2's rows put on the score's footing, as one of 4 cells; % a year, 1 and 21
sessions):

| Row or rows | 1 session | 21 sessions |
|---|---|---|
| The score (library v3) | 6.4 | 4.2 |
| v2's ranking rows on momentum (4) | 8.1 to 9.2 | 7.7 to 8.8 |
| On reversal (4) | 8.5 to 9.5 | 4.5 to 7.0 |
| On stretch (2) | 6.8 to 7.7 | 4.4 to 4.6 |
| On volatility (2) | 3.2 to 5.7 | 3.1 to 5.0 |
| The middle row of v2's 52, residual (5.7 and 5.0 at 5 and 10 sessions, the score 5.5 and 4.9) | 7.6 | 4.1 |

- The score's luck is **0.72 to 0.73 of the middle ranking row's**, the same at every
  horizon. Four votes with nothing in common and equal widths would give 0.5 (my
  arithmetic, a rough yardstick: the widths are not equal). So the ideas' wobbles cancel
  by about a quarter, not by half: they share much of their movement.
- One ranking row alone is sharper than the score at every horizon: the calmest names
  (`r.vol_60_bottom`, 3.1 to 3.2% a year). Of v2's 52 rows on the residual return, 24 to
  27 have narrower luck than the score.
- **So the score is about as sharp as a usual v2 row** (a sixth sharper at one session,
  the same from five sessions on). **Most of the step from v2's figures to these comes
  from testing 4 cells in place of 20 or 416, not from the blend.** What
  the blend may add is edge, which only the run shows. Said before it ran (board
  decision 2): the wobbles' cancelling was reasoning, not measured. It is measured now,
  and it is smaller than that reasoning hoped.

**Where the score's luck comes from** (`placebo_vs_row.py`; a placebo is the row's
firings handed to other names: the same days and runs, on names with nothing in
common). The placebo's own "found four times in five" is 3.1 / 2.6 / 2.2 / 1.9% a year:
**0.44 to 0.48 of the score's**. The same contrast in the v2 reach file, as one of 416
cells on the residual return, all 16 rows planted there: 0.29 to 0.37 for six ranking
rows on momentum and reversal, 0.56 to 0.63 for the calmest names, 0.32 to 0.49 for four
rows on moving averages, 0.75 to 1.14 for two rows that read volume (above its average,
rising), and 0.40 to 0.77 for the other three (a volume spike, high realized volatility,
a stretched z-score). My
reading: over half of the score's luck is its names moving together after the market is
taken off, and for a row that ranks by momentum or reversal about two thirds. It is the
measured form of the entry above's guess ("the names a row picks move together for
reasons other than the market"). Two limits: a placebo also holds different names, with
their own wobble, so the split is not exact; and the placebo's figure is a floor that no
adjustment reaches, not a forecast. **It says where a gain of two times or more could
sit: in taking off what the picked names share (their sector, their kind), not in the
count of cells.** Not measured: any such return. The reach measures one blind, before it
is designed to (the daily history holds no sector labels: new work).

**The planted check: one placebo, too few to say anything.** A drift of half the
placebo's reach passed at 0 of 4 horizons (1.2 expected), of the reach at 1 of 4 (3.2),
of half as much again at 4 of 4 (4.0); every pass a finding. The four are one placebo's
four horizons, on the same firings and overlapping returns, so they are nearer one draw
than four, and one draw cannot check a four-in-five figure. The rehearsal at size gave 0
/ 3 / 4. The check that counts is the entry above's: 64 placebos on these bars and this
kind of return, 53 found for 51.2. Why only one here: `--plants` takes at most one
placebo a row (`min(plants, len(rows))`), and v3 has one row. **Proposed, the user's
call:** several placebos drawn from one row, so a one-row library has a check of its own
(a few lines and tests; it could ride with row 6's change). Built on the laptop with
row 6 on 2026-11-30, while the user was away and on my call (board row 6a); kept by
the user the same day ("Keep it").

**For decision 3** (what a design has to be able to see, and what "nothing there" then
says). The facts it is taken on: the reach is 6.4 / 5.5 / 4.9 / 4.2% a year against a
bar of 5.0; two of the four horizons are at or under the bar; with 2 cells in place of 4
the two would be about 4.4 and 3.7 (my arithmetic from luck's width, not measured);
each of the four ideas (six readings) was already seen alone on this history (board
decision 2), and my expectation stays that the score does not pass.

### The leave-out of the listed bars: built, and what it takes (2026-11-30, on the laptop)

Board row 6, by decision 4 ("Bench until clear"). Built while the user was away, on
their word of 2026-11-30 to carry on with my recommended option at each choice.
Nothing was committed, pushed or run on B when this section was written; **since then
it is merged as PR #218 (`cc4692046`) and on A and B, and B's measurement is the next
section.** Two things in it were my call: five days
added to the list, and a change to the planted check (both marked below). **The user
kept both on their return, 2026-11-30, asked one at a time ("Keep all five"; "Keep
it").**

A plain picture: a reading taken while someone leaned on the scale. Throwing that one
reading away is not enough, because every average that took it in is off too. So the
name sits out until every average has rolled past it.

**What was built.**

- **The list, in code** (`research/signal_screen/history.py`, `LEFT_OUT`, beside the
  named failures): 18 days and 4 stretches, each with its ticker, its dates and the
  measured reason. A test repeats every entry, so a changed date fails loudly.
- **One table says who is counted.** A name is counted on a session when it is an index
  member and not left out (`left_out_sessions`). The decisions, the market's move of a
  day (which each name's sensitivity is fitted against), the market's return over a
  holding, and the names a rank or the score is taken among all read that one table.
  The bars themselves are read as they are.
- **From when to when.** Out from 21 sessions before a listed bar (the longest
  holding). Back in after the later of two: the session after the name's 252nd bar past
  it (the slowest row's look-back, counted in the name's own bars, so days without a
  trade stretch it), and 253 sessions past it (the year a sensitivity is fitted on).
- **No switch.** Every run and every reach on a long daily history reads it this way.
  The result file says what was left out (`source.left_out`: the margins, the decisions
  not counted in all and by name, every entry with the dates its name is out), and the
  printed report has a line for it. v2's saved results stay as the record of what was
  read then.
- **A slip in the list stops the run**: an entry inside the history that names no
  session is refused, not skipped.

**Five days added to the list (my call; kept by the user 2026-11-30, "Keep all
five").** The thirteen
days were found on 2026-11-29 by asking which false moves a counted *return* holds.
"Bench until clear" keeps the *look-backs* clear as well, so the same question was asked
of them (`look_sip_history_4.py`), with the line the thirteen were listed by: the
adjusted close moves 8% or more, and stands 10 points or more from the move as traded.
Nineteen name-days are on it. Twelve are listed already (DWDP, the thirteenth, is listed
for a reverse split left in). Two are true splits, right as they are, and stay (ODFL
2020-03-25, 3 for 2; TSLA 2020-08-31, 5 for 1). Five are new:

| Ticker | Day | Adjusted / as traded | Why no counted return holds it | Decisions it takes |
|---|---|---|---|---|
| WRK | 2016-05-16 | -84.5% / -6.9% | in the year that warms up; look-backs read it to May 2017 | 93 |
| XRX | 2017-01-03 | +19.8% / -21.1% | the first session observed: nothing counted trades before it | 253 |
| DD | 2019-06-03 | +17.8% / +149.3% | its first day as a member again | 254 |
| TT | 2020-03-02 | -11.4% / -22.1% | the day before it is a member | 253 |
| RTX | 2020-04-03 | -71.0% / -41.9% | one series with UTX, which is listed; its first day as a member | 254 |

Together 1,107 decisions (0.09%). Without them each of the five names would be counted
for a year with a false move inside its momentum and its sensitivity. Striking them is
five lines of the list and one test.

**What the list takes, counted on the real bars** (`check_left_out_real.py`, the
laptop's copy of the SIP file): **3,642 of 1,184,208 decisions, 0.31%** (my bound
before the build: about 0.4%). The seventeen entries agreed on 2026-11-29 take 2,535
(0.21%). By name: IR 957, KORS 430, DD 421, MMM 275, APTV 264, RTX 254, TT 253, XRX
253, FTV 243, WRK 93, AIV 54, ARNC 24, TGNA 22, DWDP 21, EQT 21, UTX 21, FTI 20, KDP
16. FTV is out from 2025-05-29 to the last session (its year runs past the end of the
history). The old Ingersoll-Rand, a member as IR until March 2020 whose bars are under
TT, is not counted at all, as under the rule of 2026-11-29.

**Checked.**

- **On made-up prices, in the suite.** One history is read twice: as it is, and with
  the bars of five names made wrong in the provider's ways (a false move on one day; a
  stretch of another company's prices; one wrong close in a name with four weeks
  without a bar after it; wrong from the first session; wrong to the last). With the
  list, everything counted is the same: all 52 rows of v2, the score of v3, each
  sensitivity, and the three kinds of return over the four horizons. With nothing left
  out, nearly all of it differs, so the test can tell.
- **No margin is longer than it has to be.** Each one a step shorter lets a wrong bar
  through and the test fails: 20 sessions before in place of 21 (a 21-session return is
  valued on the bar), 251 bars after in place of 252 (a year's momentum starts on it),
  252 sessions after in place of 253 (a sensitivity reads the move out of it). One
  session of the "after" margin is spare for a single false move; it is kept so one
  rule does for a day and for a stretch.
- **The same test on the real bars**: 16,670 listed bars made wrong in yet another
  way. With the list, none of 67 things compared changes. With nothing left out, 59 of
  67 change (the other 8: who is counted, and 7 rows that read volume alone).
- **Found by the test, and not a leak.** A sensitivity is the same to rounding, not to
  the last bit: a sum over a year is taken as the difference of two running sums, and a
  running sum that passed a wrong bar years before keeps dust from it (6e-14 at most on
  the made-up history, where one wrong bar read moves a sensitivity by a hundredth or
  more; both tests allow 1e-9). The rows and
  the raw and excess returns are the same to the bit. The engine is left as it is.
- 311 tests of the screen pass; the hooks are clean. The full suite: see board row 6.

**Seen by the same look and not listed** (each right as it is, by my reading; none
checked against a second source). Six name-days where the two moves stand 3 to 10 points
apart, each by about 4% of the price: a dividend large against a fallen price (WMB
2016-03-10; M, KSS, GPS and HP in March to May 2020) and GE's hand-out of Wabtec shares
(2019-02-25). The largest moves where the two agree, or differ by a dividend, are true
ones (SIVB, FRC, PCG, APA and OXY on 2020-03-09, GL, AMD, SATS). No move of 20% or more
sits across five or more sessions without a bar. Pairs that are both members, as the
index has them: UA and UAA (two share classes, both counted), IR and TT from March 2020
(two companies, both counted), DOW and DWDP (42 sessions in 2019; DOW has no bars in
this pull, so one is counted).

**The planted check for a library of one row (my call; kept by the user 2026-11-30,
"Keep it").** The entry above proposed it. `--plants` now makes that many placebos in all:
one of each of that many rows as before, and several a row when more are asked for than
the library has rows, each another handing-round of the row's firings. A reach asked
for with no more placebos than rows draws exactly the ones it drew before (a test), so
v2's 16 of 52 can be made again. Each record says which of its row's placebos it is.
One limit, written where the number is explained: the placebos of one row share its
days, so they are fewer separate checks than their number.

**What this does to the numbers on the board.** v3's reach (6.4 / 5.5 / 4.9 / 4.2% a
year) was measured before the list. Decision 3's sentences quote the reach "measured
again if the bars change", and they have: 0.31% of the decisions, and the largest false
moves in the history, are gone. **The figures of record come from B** after the merge
and the deploy (a go-ahead, board row 6b), and row 7 quotes those.

**A rehearsal of that measurement, on the laptop** (`rehearse_reach_v3_left_out.py`; the
laptop's copy of the file has the registered content hash `db3506835f31…`; the reach
reads no result of the row). First a control: with nothing left out and one placebo, as
B ran it, every cell and the placebo are the same as in B's file, so the laptop measures
what B measures, and the placebo change left the old draws where they were. Then with
the list and 20 placebos (126 seconds, peak 1,122 MiB for both reaches in one process):

| Held | Firings, before / with the list | Luck's width, bp | Passes alone, % a year | Found four times in five, % a year |
|---|---|---|---|---|
| 1 session | 234,313 / 233,812 | 0.898 / 0.905 | 4.50 / 4.52 | 6.38 / **6.42** |
| 5 sessions | 233,913 / 233,416 | 3.878 / 3.888 | 3.88 / 3.86 | 5.50 / **5.48** |
| 10 sessions | 233,413 / 232,921 | 6.958 / 6.977 | 3.40 / 3.41 | 4.89 / **4.88** |
| 21 sessions | 232,313 / 231,832 | 12.355 / 12.313 | 2.99 / 2.96 | 4.23 / **4.19** |

- **The reach does not move**: 6.4 / 5.5 / 4.9 / 4.2% a year still, the second decimal
  at most. Decision 3's four sentences keep their numbers, if B says the same. The
  wrong bars were too few to carry the luck of a row that holds a hundred names a day
  (they could still have carried a pass, which is what the rule of 2026-11-29 was for).
- **The planted check can now say something, and holds.** 20 placebos at four horizons
  are 80. A drift of the reach passed in **67 of 80 (64.0 expected)**, every one a
  finding; of half the reach in 30 (23.3 expected), 28 of them findings; of half as
  much again in 79 (79.0). So "found four times in five" is about right for the score
  on these bars (84% found). The 80 are fewer separate checks than their number: one
  row's placebos share its days, and a placebo's four horizons share its firings.

**Not done.** DOW's missing bars are as they were (two requests would say why; a
go-ahead). No sector labels. (The commit, the push, the merge and B's run came after:
the next section.)

### The reach of library v3 with the listed bars left out: on B (2026-12-01 UTC)

Board row 6b. The user merged row 6 as **PR #218 (`cc4692046`)** at 18:48 New York on
2026-11-30, after the market-hours freeze, so both deploys ran. Checked 00:08 UTC
2026-12-01 before anything was run: A's checkout, app and scheduler on the commit
(started 23:54 UTC, the app healthy, `NO_LIVE_TRADING` true, a line in A's deploy log);
B's checkout and image on it (built 23:53 UTC), the list of 22 entries inside the
image, v3's hash `8375e615c935…` as it was and still measured only, the lock free.

**The run**, on the user's go-ahead ("Run it now"): `infra/ops/worker_job.sh research
signal-screen --library v3 --daily-history daily_history_20261130T020905Z_42a94959
--reach --plants 20`, started 00:09:45 UTC, **exit 0, 136 seconds, peak 1,187 MiB** of
3,055. Result file on B: `artifacts/signal_screen/reach_v3_left_out_20261201T000945Z.json`;
log and memory samples in `~/rehearsals/signal_screen_reach_v3_left_out_20261201T000945Z/`;
copies on the laptop in the rehearsal folder, `b_reach_v3_left_out/`. The reach reads no
edge, no p-value and no return after a firing of the row; nothing from the holdout.

| Held | Found four times in five, % a year: before the list / with it | Against the bar of 5.0 |
|---|---|---|
| 1 session | 6.38 / **6.42** | above it |
| 5 sessions | 5.50 / **5.48** | above it |
| 10 sessions | 4.89 / **4.88** | at it |
| 21 sessions | 4.23 / **4.19** | under it |

- **The reach is 6.4 / 5.5 / 4.9 / 4.2% a year, as it was.** These are the figures of
  record. Decision 3's four sentences stand as written: at 10 and 21 sessions a cell
  that does not pass reads "no edge large enough to pay its costs"; at 1 and 5 sessions
  it reads "no edge above 6.4% (5.5%) a year; a smaller one could not be told".
- **B says what the laptop said.** Every cell, every one of the 80 placebo records, the
  sensitivities and the count of what is left out (3,642 decisions, 0.31%, 18 names)
  are the same in B's file and in the rehearsal's (`compare_b_with_laptop.py`). The
  only field apart is the content hash: B's file holds the registered one, the
  laptop's says "not checked here" (its script checks the hash itself, and it was the
  registered one).
- **The planted check holds, on 80.** A drift of the reach, planted after the firings of
  20 placebos at four horizons, passes in **67 of 80 (64.0 expected)**, every one a
  finding by the whole rule. By horizon: 16 / 15 / 16 / 20 of 20. Half the reach: 30
  (23.3 expected), 28 of them findings. Half as much again: 79 (79.0). So "found four
  times in five" is about right for a row like this on these bars. The 80 are fewer
  separate checks than their number (one row's placebos share its days, a placebo's
  four horizons share its firings), and half the reach is found a little more often
  than the arithmetic says (30 for 23.3): not looked into.

**Found on the way: the wrong bars had widened some placebos' luck, and not the row's.**
The one placebo of 2026-11-30 had a reach of its own of 3.06% a year at one session;
today's first placebo, 2.85%. Two things had changed at once (the list, and 20 placebos
for one), so the piece in between was run on the laptop
(`placebos_without_the_list.py`: 20 placebos, nothing left out, 144 seconds; its row
cells are B's of 2026-11-30, so it measures what B measured then). The placebos are the
same hand-outs of the firings in both: with nothing left out the first one reads 3.06
again. Placebo by placebo, what the list does to its own reach:

| Held | A placebo's own reach, % a year, lowest / middle / highest of 20: nothing left out | With the list | Change, placebo by placebo: largest fall / middle |
|---|---|---|---|
| 1 session | 2.55 / 2.89 / 3.36 | 2.56 / 2.82 / 2.97 | -20.1% / -0.9% |
| 5 sessions | 2.25 / 2.37 / 2.91 | 2.17 / 2.33 / 2.53 | -25.5% / -0.3% |
| 10 sessions | 1.95 / 2.14 / 2.38 | 1.95 / 2.07 / 2.37 | -18.1% / -0.3% |
| 21 sessions | 1.67 / 1.84 / 1.97 | 1.66 / 1.78 / 2.02 | -10.6% / -0.7% |

- **8 of the 20 placebos move by more than 5% at some horizon, every such move a fall;
  the other 12 by 4.1% at most, either way.** Six lose 7 to 20% at one session; one
  loses 11 to 25% at every horizon. A hand-out of firings that happened to hold a name over a listed bar
  had a wider luck for it, by up to a quarter. That is the size of thing the list was
  for, seen in the bars and not argued: a row that held such a name could have been
  made blunter by it, or handed a pass.
- **The row's own luck does not move** (0.898 to 0.905 bp at one session). My reading,
  not measured: the row's luck is over twice a placebo's, most of it its names moving
  together, so the same wrong bars are a small part of it; had the row carried what a
  usual placebo carried, I work out a fall of about 1%, which the change in the sample
  could hide.
- **The one placebo of 2026-11-30 was one of the eight.** Row 5b's "the same firings on
  unrelated names would need 3.1 / 2.6 / 2.2 / 1.9%" was that one, with the wrong bars
  in it. On 20 with the list the middle is **2.8 / 2.3 / 2.1 / 1.8% a year** (from 2.6
  to 3.0 at one session, 1.7 to 2.0 at 21): a placebo's reach is 0.40 to 0.49 of the
  row's, middle 0.42 to 0.44. The reading it carried stands, a little stronger: over
  half of the score's luck is its names moving together after the market is taken off
  (my reading; no such return is measured).
- **The planted check does not depend on the list**: with nothing left out, 64 of 80 at
  the reach (64.0 expected), 29 at half (23.4), 79 at half as much again (79.0).
- **What it says of library v2** (my reading, nothing run): v2 was read before the list
  was in code, so a row of it whose firings fell on a listed bar was read with a wider
  luck than it would have now. None of its 416 cells passed, so no finding rests on a
  wrong bar. Its "could not tell" is the last word by the user's decision of
  2026-11-29, and v2 is not run again.

**Next: board row 7**, library v3 declared and run. New in it: the reading rule for the
residual return, with decision 3's four sentences and the numbers above; the hash
confirmed by the user; `MEASURED_ONLY` lifted in the same change; a rehearsal; the run
on B on a go-ahead. It is the first time a result of the score is read. My expectation
stays that it does not pass (each of its four ideas was seen alone on this history).

**Not done.** DOW's missing bars are as they were. No sector labels. (This write-up is
committed with row 7's, on branch `research/signal-screen-v3-left-out-results` from main
`cc4692046`.)

### Library v3 declared: the rule its run is read by (2026-11-30, built on the laptop)

Board row 7. Already on the board, not new work: what is new in it is said below. **No
result of the score has been read**: not on B, and not on the laptop, where the real
bars are (a rehearsal of the run on them would be the run).

A plain picture. Until now the score was a sealed envelope with the size of the
magnifying glass written on the outside (the reach). This step writes down, before the
envelope is opened, exactly what each thing found inside will be called. Then it is
opened once.

**Adopted by the user on 2026-11-30 ("Adopt as written"), and the row confirmed the same
day ("Confirm"): hash `8375e615c9353479ad4821dc4127b446f551939291cc2babed94007771bfd3ab`**,
the one on B, in the working tree and pinned by a test, unchanged since PR #217. Asked
one at a time, after decision 5 (below).

**The rule** (`research/signal_screen/reading_score.py`; its text is the module's
docstring). Carried over from the rule of the long daily history, unchanged:

- A finding is a cell that passes the false discovery control over the run's cells (4),
  has its edge in the predicted direction on each half of the sessions, and shows it in
  at least half of the names.
- A finding is tradeable as is when its edge is above the round-trip cost (2 bp).
- A finding is a candidate, not a result: G10 builds what it names (a daily ranking
  family on the score), and nothing is benched until that clears the pipeline's gates,
  the holdout included. The screen does not read the holdout.

Its own:

- **A horizon with no finding is read against the run's own reach** (decision 3). The
  reach at or under the bar: "no edge large enough to pay its costs". Above it: "no edge
  above X% a year; a smaller one could not be told". With the numbers of record, the
  first at 10 and 21 sessions and the second at 1 and 5 (6.4% and 5.5%).
- **A cell that passes the control and is not a finding** reads "passes the control,
  not a finding": not a candidate, and not "no edge". **My addition, found while
  writing the rule**: without it such a horizon would have read "no edge large enough
  to pay its costs" although the run had seen one. Shown to the user as my addition and
  adopted with the rule.
- **The edge is on the residual return.** The platform only buys and does not hedge, so
  a book of the picked names carries the market as well. A finding says the picks add
  to that, not that the book stands still when the market falls. Said in the rule so a
  finding is not read as more than it is.
- **One run.** The score is read once on this history at the declared settings. Other
  ideas, weights or groups are another library, declared before it is read and counted
  as another look.
- **Nothing waits for a feed**: no reading of the score is volume. A row that reads
  volume is refused by this rule.

**How the run gets its numbers.** The service works out the reach first (the same
function as `--reach`, with the same bars, settings and seed, so the same draws of
luck), hands it to the rule, and only then reads the row's result. Each cell in the
result file carries its own reach, and a test holds that the run passes a cell alone
when, and only when, its edge is above that number. The engine (`run_screen`) is not
changed: it already took the rule and the kinds of return as arguments.

**The lock.** `MEASURED_ONLY` is empty; the refusal it gives is still held by two tests
(a library put back under it is not run). `READ_AGAINST_REACH` names the libraries read
by this rule: v3.

**Untouched.** Library v2, its rule and its saved results (a test holds that v2's run
has no reach in it and reads its own two kinds of return); the 5-minute screen; the
pipeline, the gates, the bench, Box A, the feeds, the holdout.

**Rehearsed at the real size, on made-up prices only** (`rehearse_v3_run.py`; 2,607
sessions of 736 names, a market with a stormy stretch in it; declared settings):

- Nothing in the prices: **15 seconds, peak 821 MiB** of B's 3,055. No cell passes, and
  every horizon reads "no edge large enough to pay its costs". The reach there is 1.1
  to 1.7% a year, far under the real 4.2 to 6.4%: made-up names do not move together
  once the market is taken off, the real ones do. The reach beside each cell is the one
  the reach's own rehearsal saved for the same prices.
- A small reversal planted (4 bp a deviation): all four cells pass, each a tradeable
  finding in both halves and in 57 to 73% of the names, and the report says "a
  candidate, not a result" beside them.

**How often the rule reads a finding where there is none: 2 of 40** (`rehearse_v3_run.py
markets 100 40`: 40 made-up markets with nothing in them, seeds 100 to 139, the real
size, declared settings, 12 to 16 seconds each, peak 839 MiB). v2's rule read 1 of 40.

- The two that did (seeds 130 and 131) each read three findings, at 5, 10 and 21
  sessions, two of the three above the cost. **No cell in any of the 40 markets passes
  alone**: of 160 cells none has a p-value at or under 0.025. In both markets three
  cells pass together, with p-values of 0.027 to 0.059: the control passes the three
  smallest when the third is at or under three quarters of a tenth.
- Why three at once: the horizons hold the same picks over stretches that overlap, so
  luck that lifts one lifts the others. The four cells are closer to one test seen four
  ways than to four tests.
- The control does what it says. It promises that where nothing is there, a finding is
  read at most about one time in ten; here one in twenty. The reach's numbers are for
  passing alone, so they understate a little what the run can find, and the two
  sentences of decision 3 are on the careful side.
- **What it means for the reading**: a finding from this run is a candidate that still
  has to clear the pipeline's gates and the holdout, and one that rests on three
  horizons each a little under 0.06 is the kind luck makes one time in twenty. The
  number is in the rule's own words, beside any finding it prints.
- **Decided 2026-11-30 (user: "Keep it as declared"), before any result was read: the
  control stays** (Benjamini-Hochberg at 10% over the run's 4 cells, the screen's from
  library v1 on and what decision 3 kept). Cells may pass together. Not taken: a cell
  has to pass alone (it would have read none of the 40, and the reach's numbers would
  then describe the test exactly; a real edge a little under the line at several
  horizons would read as no finding). Board decision 5.

**v2 is as it was.** Its rehearsal at the real size (`rehearse_longer.py 10000
20261127`, declared settings), run again on the changed code: every one of the 416
cells, the rows, the summary and the reading are the report saved on 2026-11-29 (154
seconds, peak 677 MiB). The one difference is the block that says what was left out,
which row 6 added and which is empty on made-up names.

**Suite and hooks.** The whole suite, one folder at a time on the laptop (`suite_row7/`,
25 folders): **6,778 passed, 0 failed** (5 skipped, 1 unexpected pass and 42 deselected,
as before; 6,760 at the last count plus 18 new: 12 on the rule, 5 on the run, 1 on the
command). The hooks (ruff, ruff format, mypy) pass on every changed file.

**Done since.** Committed and pushed on the user's word ("Commit and push"), merged as
PR #219 (`8c14f1449`), on A and B. The run itself, once, on B:
`infra/ops/worker_job.sh research signal-screen --library v3 --daily-history
daily_history_20261130T020905Z_42a94959` (no `--reach`), in the next section. My
expectation, said before it was read, was that the score does not pass.

### Library v3's one run: the result (2026-12-01 UTC)

Board row 7's last step (top board, "Signal screen, library v3"). **No findings.**

**How it was run.** On B through `worker_job.sh`, on the merge commit of PR #219
(`8c14f1449`), on the user's word ("merged and deployed lets do the test to see findings
/ next steps"). 01:23:07 to 01:23:34 UTC, exit 0, 27 seconds, peak 987 MiB of 3,055.
Result: `artifacts/signal_screen/v3_sip_20261201T012307Z.json` on B (sha256
`2f0e06b5…`), a copy with the log on the laptop (`b_v3_run/`). Checked a minute before:
A and B on `8c14f1449` (A: app healthy, scheduler up, `NO_LIVE_TRADING=true`; B: idle,
the job lock free); inside B's image the row's hash `8375e615…`, `MEASURED_ONLY` empty,
v3 read against its reach, the rule's text as adopted, 22 entries left out. The launch
script refuses to start where a run of v3 was started before: one run.

**The four cells** (one row, the residual return; edge in bp over what the same firings
find on other days; about 232,000 firings each):

| Held | Edge (bp) | Edge (% a year) | p-value | Passes alone at (bp) | Found 4 in 5 at (% a year) | Bar (% a year) | Reads, by the rule |
|---|---|---|---|---|---|---|---|
| 1 session | +1.24 | 3.1 | 0.086 | 1.79 | 6.4 | 5.0 | no edge above 6.4% a year; a smaller one could not be told |
| 5 sessions | +5.40 | 2.7 | 0.086 | 7.67 | 5.5 | 5.0 | no edge above 5.5% a year; a smaller one could not be told |
| 10 sessions | +8.98 | 2.3 | 0.103 | 13.53 | 4.9 | 5.0 | no edge large enough to pay its costs |
| 21 sessions | +20.45 | 2.5 | 0.050 | 24.68 | 4.2 | 5.0 | no edge large enough to pay its costs |

**The reading, by the rule.** 0 of 4 cells pass the control; 0 findings, 0 tradeable.
Two outcomes apply, each with its horizons: "no findings, where the run could have seen
an edge the size of its costs" (10 and 21 sessions) and "no findings, where the run
could not have seen an edge the size of its costs" (1 session, 6.4% a year; 5 sessions,
5.5%). **No ranking family is built on the score.** The reach the run worked out for
itself is row 6b's in every cell, to the last digit (2.55 / 10.87 / 19.36 / 34.92 bp;
same firings, same 471 blocks of sessions). My expectation, said before, held.

**What the numbers look like, said beside the reading and not in its place.**

- The edge is positive at all four horizons, 2.3 to 3.1% a year before costs, and each
  is two thirds to five sixths of what it needed to pass alone (69, 70, 66 and 83%).
- The control: the p-values in order are 0.050, 0.086, 0.086 and 0.103, against lines
  of 0.025, 0.05, 0.075 and 0.10. None is under its line. The largest missed its line
  by 0.003; at or under 0.10 the four would have passed together, the way decision 5
  kept open.
- Against the 40 made-up markets with nothing in them (decision 5's count): the rate at
  which a market's first cell would pass is 0.103 for this run; 0.070 and 0.075 for the
  two markets that read findings; 0.218 for the next, and higher for the other 37. So
  about one market in twenty with nothing in it comes as close as this run did (40
  markets: a rough number).
- The four cells are not four confirmations: they hold the same picks over stretches
  that overlap.
- **A near miss is a miss.** The rule was fixed before the result so that it stays one.
  Not done, and not to be done on this result: the score again with other ideas, other
  weights, other names, another adjustment of the return or a looser control. Each is
  another library, declared before it is read and counted as another look.

**What the bar is, in plain words.** The bar of 5.0% a year is the round-trip cost for
every session held (amended 2026-11-28): the size of edge the reading asks for. It is
not what a trade held 21 sessions costs, which is 2 bp a trade, about a quarter of a
percent a year. So "no edge large enough to pay its costs" at 10 and 21 sessions says:
an edge of about 5% a year would have been found four times in five, and was not. It
does not say an edge of 2 or 3% a year is absent, at any horizon: this run cannot tell
one from luck. I had told the user on 2026-11-30 that "trading costs eat about 5% a
year"; that was too loose, and is corrected to them with the result.

**What it closes, and what it leaves.** Library v3 is read; it is not run again. With
v1 and v2: ranking ideas that read only the daily price (momentum, reversal,
volatility, stretch), alone and as one score, show no edge of 5% a year or more on this
history. Left open, and not answerable by this screen on nine years: an edge of 2 to 3%
a year.

**Next.** What comes after, weighed with the user (the outcome's own direction: "the
roadmap's other levers are weighed with the user"). **The board for it is its own short
page, `direction.md` (started 2026-11-30)**: this plan stays the results log. On the table from stage 2's board
point 9 and from the user's reading notes (2026-11-30): inputs beside the price
(earnings dates first; the platform reads no fundamental data today), a reason written
first and tested once, and a risk model beyond the market (sector, or a statistical
one) designed into the next test before it is read, not added to this one after.

### The five-minute SIP look (2026-12-01 UTC, read-only)

Stage 2 board point 8 and `direction.md` N1: the user's question of 2026-11-29 ("could
everything still be failing because we are using IEX overall?"), on their go-ahead
("Yes, run it"). **A measurement: no research and no trading reads SIP because of it,
and nothing is decided by it.**

On B at 02:04 UTC, 32 seconds, exit 0, in a throw-away worker container under the job
lock, through the project's own market-data client with the feed given to each request.
One-minute bars, which are what ingestion builds five-minute bars from; 22 names (Box
A's backfill recipe in the pre-launch plan: a snapshot from the docs, not read from A);
20 sessions, 2026-04-20 to 2026-05-15; 12 requests. No setting changed, no dataset
written, nothing from 2026-05-18 on asked for. The script (with a self-test on made-up
bars) and its output are in the laptop's rehearsal folder (`b_sip_5min/`; not tracked).

1. **The free plan serves SIP one-minute history.** 313,611 bars at all hours; 171,541
   in the regular session of 171,600 possible.
2. **The feed costs bars.** The platform keeps a five-minute bar only when all five of
   its minutes have a bar. Of every slot IEX keeps 80.2% and SIP 99.8%. By name on IEX:
   13 of 22 keep 91% or more; three keep 73 to 84% (CRM, UNH, AMD); three 56 to 67%
   (ADBE, HD, MA); three under 40% (COST 15%, DIA 17%, TLT 39%). It is the rule that
   does it: the middle name has 98.4% of its minutes on IEX (the lowest 54%), and with
   any minute counted every name would keep 91% or more.
3. **Prices are close where both keep the bar.** 27,531 bars: IEX's close is a middle
   0.62 bp from SIP's (90%: 3.2 bp; 99%: 9.7 bp), with no lean (-0.04 bp), against a
   usual five-minute move of 7.1 bp.
4. **Returns.** On IEX 8.0% of the returns from one kept bar to the next run over
   missing bars (SIP: 0.2%); at COST, DIA and TLT 43 to 60%. True five-minute returns
   on both feeds (24,918): correlation 0.984, a middle 1.1 bp apart, the same direction
   in 94.3%.
5. **Volume.** IEX sees a middle 4.1% of SIP's (1.5 to 8.8% by name).

**What it says.**

- The feed is part of the five-minute picture through missing bars at some names, not
  through wrong prices. A strategy on COST, DIA or TLT reads look-backs that mostly
  span gaps, in research and live alike.
- It is not a hidden edge by itself (my reading). At the 13 whole names the feeds
  differ by about 1 bp a return, and the largest edges stage 1 saw were 0.5 to 1.7 bp
  against a 2 bp cost. The difference has no lean, so it blurs a small edge; it does
  not make or remove one on average.
- What the paid plan would buy: whole five-minute bars at every name, and the market's
  volume. Research can read SIP history without it; trading on SIP live cannot.
- The direct test, in point 8's words: stage 1 again on SIP five-minute bars. On
  `direction.md` as F1, the user's decision.

**Not checked.** Which names A's pool holds today (the pool's coverage lines, 0.70 to
enter and 0.55 to stay, exist to keep thin names out; the 22 are a docs snapshot). Other
months. Stage 1's result name by name. Whether a looser rule for keeping a bar would be
safe.

### The dividend dates in the daily history (2026-12-01 UTC, read-only)

`direction.md` P1, the event test's first use (idea 2, the dividend month), on the user's
go-ahead ("Yes, run the check"). **A measurement of the data: no return after a date was
read, and nothing is decided by it.**

The store holds few dividends (B: 280 for 24 names from October 2023; A: 18), and none
has its announcement date. The daily history holds each close twice, as traded and
restated by the provider, and the ratio of the two steps on an ex-date. On B at 05:48
UTC, 13 seconds, exit 0, in a throw-away worker container under the job lock:
`daily_history_20261130T020905Z_42a94959` (734 names, 2016-01-05 to 2026-05-15) against
the 230 stored dividends before the holdout that fall on 23 of its names. No provider
call, nothing written. The script (with a self-test on made-up prices) and its output are
in the laptop's rehearsal folder (`b_dividend_dates/`; not tracked).

1. **The dates are there, on the day.** Counting steps from 0.005% of the price, a step
   marks 229 of the 230 stored dividends on the stored ex-date, none a session early or
   late, and the amount read back from the step is right to a cent or 2% in 226. The
   four stored splits are found on their dates.
2. **The restated closes are rounded to cents (98% of them), and that is noise the size
   of a small dividend.** Between events the ratio still moves, by up to 0.04% of the
   price on 99% of such sessions and 0.07% on 99.9%. Counting from 0.005% finds 1,406
   steps that no stored dividend explains (23 names, two and a half years). Counting
   from 0.05% finds none, and then 12 of the 230 are missed (NVDA's eight, each under
   0.01% of the price, among them).
3. **The whole history, counting from 0.05%:** 24,381 dividend-like steps on 603 of 734
   names, 2,100 to 2,600 a year, and 73% of name-years have exactly four. But 8% of
   name-years have more than six (up to 37) and hold 5,900 of the steps, and 4,447 steps
   go the other way, which only rounding makes. My reading, from the two counts agreeing:
   about 4,300 of the 24,381 are rounding, mostly where the restated price is low, and
   about 20,000 are dividends.

**What it says.** The route works, and a plain threshold is not clean enough to declare a
test on: about one step in six is rounding, and small dividends are lost. Two ways on. A
step that must last (a dividend moves the ratio for good; rounding does not). Or the
provider's own dividend records, with the step as the check that a record belongs to
this price series, which also answers a ticker two companies have used. Whether the free
plan serves those records back to 2016 was not checked here: the next section does.

**Not checked.** Whether the provider rounds as assumed (checked in the next section: it
does). The names with a low restated price, one by one. MRVL (stored, and not in the
history).

### The provider's dividend records against the price steps (2026-12-01 UTC, read-only)

The second check for `direction.md` P1, on the user's go-ahead ("Ask the provider"). **A
measurement of the data: no return after a date was read, and nothing is decided by it.**

On B at 05:57 UTC, 2 seconds, exit 0, in a throw-away worker container under the job
lock. Through the project's own client, two requests: KO alone, then a sample of 60 names
of the daily history (12 by name, 48 drawn with a fixed seed), 2016-01-01 to 2026-05-17,
every kind of record. Nothing stored. Script (with a self-test on made-up prices and
records) and output are in the laptop's rehearsal folder (`b_dividend_dates/`).

1. **The free plan serves the records from 2016, in one request.** 1,624 cash dividends
   for 49 of the 60 names, 146 to 172 a year with no thinning toward 2016. 372 of 443
   name-years (84%) have exactly four, none more than five. The 11 names without a
   record pay no dividend (AMZN, ILMN, EW and the like; my reading).
2. **A record has no declaration date.** Always there: the ex-date, the amount, a process
   date, and the special and foreign flags. The record date, the payable date and the
   cusip are there in 62%. So idea 2 predicts a name's dividend month from its own past
   payments, as the published work does. The cusip is not an identity to lean on: 38 of
   the 49 names show more than one value (AAPL among them); why is not checked.
3. **Records and prices agree where a ticker has had one owner.** Of 1,613 record-days on
   a session of the name's history, 1,524 show a step of the record's amount on the day
   (within rounding and 2%), 64 agree and are too small to tell from rounding (NVDA 41,
   IR 18, HWM 5), and 25 disagree: all in IR, DD and FI, all before 2020. From 2020 on,
   none of 1,008 disagrees.
4. **Rounding is the whole of the noise.** With the allowance set date by date (half a
   cent over each of the two restated closes), of 141,685 sessions without a record
   99.9% stay under 0.99 of it, and the only 118 past it are steps of a dividend's size
   (117 past twice the allowance). So the provider rounds to the nearest cent, as
   assumed, and an allowance by date makes no false date. The plain 0.05% threshold on
   the same names makes 559, with 416 the other way, and misses 66 records.
5. **The provider files a record under the ticker of its day; the prices are a company's
   whole history under one name.** The 118 steps without a record sit in names that
   changed ticker: RVTY 31 (PKI before), JEC 26 (J after), RTX 17 (UTX before), TT 16 (IR
   before), DD 14, WRK 8, and one each in C, CHD, HWM and IR. My reading, from the names
   and the sizes, not checked one by one: real dividends, filed under the other ticker.
   The other way round, the 25 records that disagree are another company's under the
   same letters. FI's seven of 2016 and 2017 ($0.15, then $0.075) fit the company that
   held the ticker then, on a price near $15 and later $7; and the restated closes of
   FI carry exactly those seven steps, so the provider's own adjustment took another
   company's dividends in. FI is not on the leave-out list (`history.LEFT_OUT`); IR and
   DD are. Four split-like steps have no record under the name either (FI 2018-03-20,
   DD 2019-04-02, RTX 2020-04-03, JEC 2024-09-30).

**What it says.** Neither source is enough alone, and together they are. The price step,
with the allowance for rounding, follows a company through a change of ticker. The record
names the amount, catches a dividend too small to see, and shows where a price series has
another company's dividends in it. So a date falls in one of three cases: both agree (in
the sample, 1,524 and the 64 too small to see); a step with no record (118, about 7% of
the dividends: kept, labelled); a record whose step disagrees (25: the price series is
wrong there, and the span is left out).

**Not checked.** The 118 one by one. Which of a record's dates the request's window is
matched on (C 2026-05-04 and CHD 2026-05-15 have a step and no record in a window that
ends 2026-05-17; my reading is the process date, which can fall after the ex-date). The
674 names outside the sample. **Proposed, not done:** FI's seven days added to the
leave-out list. (Withdrawn after the build: the next section, point 7.)

### The dividend dates table, built on B (2026-12-01 UTC)

On the user's go-ahead ("Plan, then build"), once PR #221 was on A and B (`68e66ec93`,
checked 06:56 UTC). The plan read as expected (planned, 734 tickers, 15 batches), so the
build followed: 07:00:23 to 07:00:42 UTC, exit 0, `dividend_dates_20261201T070040Z_a9b6ea54`,
20,143 rows, registered. Read back the same hour through the repository and the registry:
the same counts, no ticker-day twice. Then set against the index membership the screen
counts by. All read-only; the scripts and what they printed are in
`Claude outputs/signal_screen_stage2_rehearsal/b_dividend_dates/`.

| | Whole table | On a day the ticker is an index member |
|---|---|---|
| Confirmed | 18,593 | 16,340 |
| Price only | 1,190 | 124 |
| Too small | 261 | 213 |
| Disagrees (never an event) | 99 | 25 |

1. **What a test will use: 16,677 dates on 578 tickers**, 1,550 to 1,670 a year (562 in
   2026, to mid May), 98.0% of them confirmed by both sources.
2. **Against the sample of 60.** Of the record-days judged, 98.1% confirmed (sample
   94.5%), 1.4% too small (4.0%), 0.5% disagree (1.5%); price only 5.9% of dividends
   (about 7%). The whole is cleaner than the sample, which held twelve names picked for
   their troubles.
3. **The control holds.** Of 1,703,553 sessions read, no step the other way passes the
   allowance (split-sized ones apart). Rounding goes both ways and a dividend one, so
   rounding makes no false date.
4. **A ticker with a dot is served**: BF.B, 43 confirmed.
5. **Price-only dates are nearly all outside membership.** A company's bars sit under
   every ticker it has had, and its records under the ticker of the day; a test counts a
   ticker on its member days. There 124 are left: 77 from 2026-04-06 on (point 6) and 47
   before, mostly on six tickers the membership file names by a later ticker than the
   records (WELL, JEF, KDP, DD, TPR, ANDV). None is 3% of the price or more.
6. **The window's last weeks come back without records.** Among companies whose records
   otherwise come back, the last two weeks hold 8 confirmed dates and 69 price only
   (weeks ending 05-08: 7 and 21; 05-15: 1 and 48); the four weeks before, 55 and 10;
   September to March, 1 price only in seven months. That fits a window matched on a
   later date of the record than its ex-date (which date: not checked). The dates are
   right; the amount and the special flag are missing.
7. **Disagreeing: 99 on 20 tickers.** 84 are on seven tickers whose restated closes
   carry the dividends of another company that used the ticker (DOC 33, COR 21, IR 11,
   DD 7, FI 7, FB 3, BBT 2): the step is a dividend as a share of some other price (my
   reading, from the sizes). On member days 25 are left, and 19 of them are already on
   the screen's leave-out list (IR 11, DD 7, AIV 1). The other six are dividends whose
   step is 3 to 17% off the record's amount (DELL, HUM, ORCL and VZ in March and April
   2026, KIM 2020-04-01, TDG 2025-09-02): lost as events, cause not known. **FI's seven
   days are six years before FI is a member (2023-06-07), so nothing reads them: the
   proposal to list them is withdrawn.** One to keep in mind: DOC's last four false
   steps (2023-04-03 to 2024-01-02, about 7 points of return in all) are in the year
   before DOC becomes a member (2024-03-04), so a one-year look-back from its first
   months reads them. Each is far under the leave-out list's line (8% on a day).
8. **For the test.** Six usable dates sit on days the leave-out list names (DD), so the
   event test applies that list as the screen does. A spin-off under a tenth of the
   price reads as a price-only date: one is in the table (2016-11-01, under two tickers
   that were not members then).

**Not checked.** The 31 records not read, by kind. The 135 record-days on a day the name
has no bar. Why the six near-misses are off. Which date the provider matches a window on.

### The dividend month test: built, and rehearsed on made-up prices (2026-12-01 UTC, on the laptop)

Piece 2 of the event test (top board). **No real bar and no real dividend date was read:
every number here is from made-up prices**, shaped like the real job: 734 tickers, the
exchange's 2,607 sessions from 2016-01-04 to 2026-05-15, about 640 members at a time
(more than the index's 500, so its baskets are larger than the real ones will be),
eleven sectors that move together, 48 sessions four times as wild as the rest, and
payers on quarterly (70%), monthly (2%) and half-yearly (3%) schedules, one payment in
twenty slipping a month either way. The script and what it wrote are in
`Claude outputs/signal_screen_stage2_rehearsal/laptop_month_reach/`.

What the command printed for one made-up market, with a drift planted on 40 placebos
(13 seconds): 111 months held (March 2017 to May 2026), 2,316 sessions counted; 196
names a month with a dividend predicted (138 to 234) against 274 other payers (217 to
332); 555 names held in all. Of 52,088 payer-months on a member day, 57 were not held,
all for the three made-up wrong bars; none for a missing bar or sensitivity.

| | Found | Expected by the reach's arithmetic |
|---|---|---|
| Placebos, nothing planted (of 40) | 3 pass | 4.0 |
| Placebos, a drift of half the reach (of 40) | 14 | 16.5 |
| Placebos, a drift of the reach (of 40) | 30 | 32.0 |
| Placebos, a drift of one and a half times the reach (of 40) | 38 | 38.9 |
| Whole made-up markets, a drift of the reach in the predicted months (of 20) | 15 pass | 16 |
| Whole made-up markets, nothing planted (of 20) | 2 pass | 2 |

1. **A planted edge is found as often as the arithmetic says**, on placebos and in
   whole markets read once as a run would read them (its own baskets, its own luck, the
   same control). Each count is within what twenty or forty draws wander by.
2. **The size is read back right.** With 0.85 bp a session planted, the twenty markets
   measure 0.89 on average; with none, -0.03.
3. **The made-up reach: found four times in five at 2.2% a year** (0.18% a month), and a
   pass alone above 1.3%. **This is not the real reach.** The made-up names share a
   market and a sector and nothing else. Library v3 measured that over half of its luck
   was its names moving together; a basket of real payers of one month may do the same.
   The real number comes from B.
4. **The placebos of one market are not forty separate checks**: they share its days.
   The twenty whole markets are separate.

**Not checked.** Anything on real bars. Whether the real predicted baskets lean to
sectors. Months cut short by a holiday week. The paper's own rule against the
summaries'.

### What a run of the dividend month could see, on B's real bars (2026-12-01 UTC)

Piece 2's finish line (top board), run on B on the user's go-ahead ("Run it now") once
PR #222 was on B. **No result of the idea was read: no edge and no p-value.** The
command works out how wide luck is for the gap between the two baskets, and stops.

One job through `infra/ops/worker_job.sh`:
`atp research event-test --idea dividend_month --daily-history daily_history_20261130T020905Z_42a94959 --dividend-dates dividend_dates_20261201T070040Z_a9b6ea54 --reach --plants 40`.
Started 19:04:03 UTC, exit 0, 26 seconds, 556 MiB at the highest of six samples. Before
a bar was read the script checked that B's checkout was the merged commit (`1b0bc56ab`)
and that the card B printed carries the fingerprint the laptop prints (`5570627e3939…`).
Read: the SIP daily history (734 names, 2,607 sessions, 2016-01-04 to 2026-05-15,
nothing from the holdout) and the dividend dates table built from it, each checked
against its content hash. The result file on B is
`artifacts/event_test/month_reach_20261201T190356Z.json` (sha256 `ded006d70068d5ac…`);
a copy, the script and the logs are in
`Claude outputs/signal_screen_stage2_rehearsal/b_month_reach/`.

| | B's real bars | Made-up prices (the laptop, above) |
|---|---|---|
| Months held | 111 (March 2017 to May 2026) | 111 |
| Sessions counted | 2,316, every session held | 2,316 |
| Names a month with a dividend predicted | 193 (83 to 220) | 196 (138 to 234) |
| Names a month, the other payers | 214 (181 to 329) | 274 (217 to 332) |
| Names held in all | 559 | 555 |
| A pass alone needs | 1.13% a year (0.093% a month) | 1.29% a year |
| **Found four times in five at** | **1.88% a year (0.156% a month, 0.75 bp a session)** | 2.15% a year |
| Luck, one standard deviation | 0.88% a year | 1.02% a year |

| Placebos on B's real bars (of 40) | Found | Expected by the reach's arithmetic |
|---|---|---|
| Nothing planted | 4 pass | 4.0 |
| A drift of half the placebo's own reach | 13 | 16.5 |
| A drift of the placebo's own reach | 31 | 32.0 |
| A drift of one and a half times it | 38 | 38.9 |

1. **A run could see an edge of about 1.9% a year.** The score of library v3 needed 4.2
   to 6.4% a year on the same history, so this test is two to three times sharper. My
   reading, not measured: each basket holds about 200 names, and both baskets are
   dividend payers, so much of what moves payers together cancels in the gap.
2. **The planted check holds on real bars.** Every count is within what forty draws
   wander by. The furthest is 13 against 16.5, a little over one standard deviation if
   the forty were separate draws (my arithmetic); they share one market's days, so they
   are not quite separate.
3. **Against the published size.** Summaries of the paper give about 0.4% a month for
   the predicted month against the other payers (37 bp in one summary of an early
   draft; "40 to 50" from an author in an interview; the paper itself is read in full
   for the card, row 3). The run finds 0.16% a month four times in five: about two
   fifths of that. **So the test is sharp enough to see the idea if two fifths of its
   published size is left.** How much is left is not known. The paper's sample is all
   US stocks from 1927 to 2009; ours is index members from 2017 to 2026, after
   publication, and a published effect is as a rule smaller afterwards (McLean and
   Pontiff 2016).
4. **The reach is before costs.** Both baskets change from month to month. The costs
   of that are not worked out here, and how much they change is not in the result
   file; the rule a result is read by has to carry them (row 3).
5. **Found: names are predicted in more months than a clean schedule gives.** A payer
   on a clean quarterly schedule is predicted one month in three; here about two fifths
   of the holdings are predicted. I first read "nearly half" off this table, from the
   middle month of each basket (193 and 214). The two middles belong to different
   months and do not add; the totals of the count below give two fifths. A name
   predicted in a month it does not pay in thins the first basket. How many do was
   counted next, with only counts of dates read out: the section after this one.
6. **The made-up reach was no guide, as written, and it erred the other way.** I
   expected real payers moving together to blunt the test. The real reach is a little
   sharper than the made-up one (1.88 against 2.15). The made-up market's wildness was a
   guess, so the two numbers measure nothing between them.
7. **What was held.** The first fourteen months (January 2016 to February 2017) are not
   held: a prediction reads a year of dates, the last of them two months back. Of 45,172
   payer-months on a member day 44,984 are held; 130 are out for the listed wrong bars,
   56 for no known sensitivity, 2 for no bar to trade at. No session was dropped for a
   thin basket: the fewest names predicted in a month is 83, against a floor of 20.

**Not checked.** Whether the predicted baskets lean to sectors. How much of the luck is
names moving together. Costs, and how much the baskets change a month. The paper's own
rule and size against the summaries'.

### How often a predicted dividend month holds a dividend (2026-12-01 UTC, read-only on B)

Piece 3's first step, on the user's go-ahead ("Count hits, then the paper"). Read-only,
under the job lock: started 19:23:04 UTC, 15 seconds, exit 0. **What is read out is
counts of dates**: the months a name went ex-dividend in, against the months the rule
predicted for it. The bars are loaded for one reason, to rebuild who was held each
month exactly as the reach did (`_lay_out`, `month_books`). No return of a holding is
worked out, no gap and no edge. The check that it counted on the reach's own baskets:
its first line prints 111 months held, 44,984 holdings, and 193 and 214 in the middle
month, which are the reach file's numbers. Counted over 110 months: May 2026 is left
out, because the history ends on the 15th and a dividend later in that month is not in
the dates. The script, its self-test and the output are in
`Claude outputs/signal_screen_stage2_rehearsal/b_month_hits/`; on B,
`~/rehearsals/month_hits_20261201T192304Z`.

Checked before it ran, on made-up payers with known answers: a clean quarterly name is
right every time, one paying twice a year half the time, one paying once a year a
quarter of it. Every count of the declared rule was also worked out a second time in
plain loops, name by name and month by month, a payer with wandering dates among them,
and the totals agree.

| The prediction, on the same holdings | Predicted a month | Others | Of the predicted, a dividend came | Of the others, one came anyway | Of the dividend months, predicted | First less second |
|---|---|---|---|---|---|---|
| **Declared: paid 3, 6, 9 or 12 months before** | 193 | 214 | **78.8%** | 1.1% | 98.0% | 77.7 points |
| Paid 12 months before | 150 | 253 | 92.1% | 4.0% | 91.6% | 88.1 |
| At least two of the four lags | 158 | 248 | 88.6% | 3.5% | 93.0% | 85.2 |
| Lags by the year's payments (3 or more: all four; 2: 6 and 12; 1: 12) | 189 | 219 | 79.8% | 1.3% | 97.5% | 78.5 |

The basket sizes are the middle month's. The last row is my stand-in for a rule that
reads how often a name pays; the paper's own rule was not read when this was counted
(it is in the next section: for a dividend of unknown frequency, as ours are, it is the
declared rule).

| Declared rule: how many of the four lags say so | Predicted name-months | A dividend came |
|---|---|---|
| 1 | 2,811 | 25.8% |
| 2 | 1,644 | 50.6% |
| 3 | 2,430 | 73.7% |
| 4 | 11,174 | 97.5% |

1. **About four predicted months in five hold a dividend**: 78.8%, and between 75 and
   81% in every year from 2017 to 2026. Nearly every dividend month is predicted
   (98.0%), and hardly any sits in the other basket (1.1%).
2. **The misses are wandering dates.** Of 3,820 predicted name-months with no dividend,
   86.8% had it the month before (46.6%) or the month after (41.0%). An ex-date early
   in a month one year and late in the month before it the next is enough.
3. **Names paying once or twice a year are not the cause.** 91.3% of the holdings paid
   in exactly four of their twelve months; names with one or two are 3.9%. The rule
   that reads the year's payments moves the count by under one point. My reading before
   the count gave them more weight than they have.
4. **What it does to the test.** If the effect sits in the true dividend months, and a
   predicted month without one carries nothing, the gap a run measures is 0.777 of the
   effect (78.8% less 1.1%). The reach of 0.156% a month then stands for 0.20% a month
   in the true dividend months: about half of the size the summaries give. Not known:
   what a month next to the dividend carries. The summaries speak of a rise before the
   ex-day and a fall after it, so a month after a dividend may count against, and a
   month before one for.
5. **A stricter prediction is purer and smaller.** "Paid 12 months before" is right
   92.1% of the time with 150 names a month in place of 193. My arithmetic, as if names
   moved apart from each other (they do not): about a tenth sharper for an effect in
   the true months (1.13 in the gap, 1.04 in the luck of a smaller basket). Its reach
   is not measured.
6. **Choosing among these by the counts is choosing a calendar, not a result**: no
   return was read out. The user's decision stands ("The published rule"). Whether the
   paper's own rule differs from the summaries' is read next.
7. **The share predicted is two fifths**: 18,059 predicted name-months, of about 44,500
   counted.

**Not checked.** The reach of any other prediction. What a month next to a dividend
carries (read from the paper in the next section). Costs (what trading the baskets
costs is counted two sections on).

### The paper, read in full (2026-12-01)

Hartzmark and Solomon, "The dividend month premium", Journal of Financial Economics 109
(2013) 640-660. The user downloaded the journal's version, and it was read in full from
the file (`Claude outputs/papers/`, not tracked). Page and table numbers are the
journal's. Numbers are per month unless said.

**The rule (p. 644).** "a company has a predicted dividend in month t if it paid a
quarterly dividend in months t-3, t-6, t-9, or t-12, a semi-annual dividend in months
t-6 or t-12, an annual dividend in months t-12, or a dividend of unknown frequency in
months t-3, t-6, t-9, or t-12." The month is the month of the ex-date. How often a
company pays is the data provider's code on each dividend (CRSP). Left out: special,
year-end or final, interim and non-recurring dividends; companies that paid a monthly
dividend in the last twelve months; shares under $5; and, by taking common shares of US
companies only, funds, REITs, depositary receipts and companies incorporated abroad.

| | The paper | Ours |
|---|---|---|
| Lags | by how often the company pays; unknown: 3, 6, 9, 12 | 3, 6, 9, 12 for every payer. Our records carry no code for how often, so every dividend of ours is "of unknown frequency": **the declared rule is the paper's rule for that case** |
| The month | of the ex-date | the same |
| Dividends left out | special, year-end, interim, non-recurring | special (the record's flag); the other kinds cannot be told |
| Monthly payers | out | in, and predicted every month (0.3% of the holdings) |
| The other basket | payers of the last 12 months, none predicted | payers of 12 months ending two back, none predicted: the month before is not over when we decide |
| Which stocks | US common shares over $5, 1927 to 2011, no REITs, none incorporated abroad | S&P 500 members, 2017 to 2026, REITs and members incorporated abroad among them |
| What is measured | a monthly long-short portfolio's alpha on four factors, with every stock the same weight and weighted by size | the daily gap of returns net of the market, every name the same weight |
| A predicted month holds a dividend | 87.6% for a quarterly payer (p. 655); 83.5 to 88.1% by lag (Table 2) | 78.8% |

**The size (Table 3, alpha on four factors).**

| Long the predicted, short | Every stock the same weight | Weighted by size |
|---|---|---|
| all other companies | 0.528% | 0.313% |
| **all other payers (our comparison)** | **0.366%** | **0.280%** |
| payers one month after a dividend | 0.448% | 0.409% |
| nothing (the predicted alone) | 0.406% | 0.234% |

Against the other payers by period (Table 10; the table's last row is headed 1985 to
2009, the text says 1986 to 2011):

| | Same weight | By size |
|---|---|---|
| 1926 to 1945 | 0.790% | 0.520% |
| 1946 to 1965 | 0.214% | 0.046%, not told from nothing |
| 1966 to 1985 | 0.604% | 0.468% |
| 1986 to 2011 | 0.472% | 0.268% |

1. **What our reach stands for.** Our baskets weigh each index member the same, and
   index members are large companies, so the paper's figure for them lies between the
   size-weighted 0.27 to 0.28% and the same-weight 0.37 to 0.47%. A run finds 0.156%
   four times in five: 56 to 58% of the size-weighted figure, a third to two fifths of
   the same-weight one. A pass alone needs 0.093%. A run that finds nothing says "no
   edge above 0.16% a month", which is under what the paper reports for large companies
   up to 2011. It would not say why: gone since publication, or never in these names.
2. **The paper's baskets are not pure either.** A predicted month held a dividend 87.6%
   of the time for a quarterly payer, against our 78.8%. Ours is the weaker prediction
   by nine points; why is not known (ex-dates may wander more now, or more in index
   names).
3. **Around the ex-day (Table 4, quarterly payers, returns net of similar companies).**
   The announcement day +0.116%; the days between +0.166%; the ex-day +0.262%; from the
   announcement to the ex-day +0.536%; the 40 days after the ex-day -0.719%. Ten days
   pass from the announcement to the ex-day in the middle case. "This effect is large
   enough to offset the gains during the dividend month" (p. 641): the edge is in when
   a share is held, not in holding on.
4. **The months next to a dividend (Table 6, quarterly payers against non-payers).**
   The predicted months, 3, 6, 9 and 12 months after a payment: +0.48 to +0.64%. The
   month after one: -0.06 to -0.16%. The month before one: +0.07 to +0.19%. So of our
   misses, a predicted month whose dividend came the month before is a "month after",
   slightly under; one whose dividend comes the month after is a "month before",
   slightly over. They come about equally often (46.6% and 41.0% of the misses), so the
   misses carry about what the other basket carries, and the arithmetic of the section
   above (the gap measured is 0.777 of the effect) stands as an approximation.
5. **Twice-a-year payers show the largest effect**: 1.146% six months after a payment
   and 0.837% twelve months after, and none at three or nine (Table 6). Under our rule
   they are predicted in two months too many. They are few: names with one or two
   payment months are 3.9% of the holdings.
6. **It is the dividend, not something that comes with it.** Present in months with
   earnings (0.309%) and without (0.450%) (Table 7). Present after a dividend was
   raised, held or cut, and absent when it was omitted (Table 8). Positive in every
   calendar month (Table 10). A prediction a year old still works (0.329% same weight,
   0.245% by size), fading over twenty years (Table 9).
7. **Larger where shares are harder to trade**: for less liquid shares, in recessions
   and when markets are volatile (Tables 4 and 5). Ours are the most liquid names, so
   the smaller end is to be expected.
8. **Costs are not worked out.** The paper says only that the short side costs more to
   carry out and that most of the abnormal return is on the long side (p. 642).

**Corrected against the summaries.** The sample ends in 2011, not 2009. The figures
0.37% and 0.53% are the published ones, with every stock the same weight; the summaries
gave no size-weighted figure, and that is the one nearer our names. The rule does read
how often a company pays, which the summaries' short form left out.

**Not in the paper.** Anything after 2011. Index members alone. Costs.

### How much the two baskets change from month to month (2026-12-01 UTC, read-only on B)

**Why.** The rule a result is read by needs a cost, and the paper works none out. The
cost of holding a basket follows from how much of it is sold and bought at each month's
turn.

**What ran.** A read-only count on B (23:34 UTC, on the user's go-ahead "Run it now";
B on `d7fdaa476`; exit 0, 14 seconds; the job lock free after). It lays the baskets out
with the merged code, as the reach and the count of hits did, and counts who is held.
The bars are loaded for that one reason: no return of a holding, no gap and no edge is
worked out, and only counts are printed. Its first line is the reach's own: 111 months
held, 44,984 holdings, 193 and 214 names in the middle month. Before it ran, a
self-test on made-up payers: clean quarterly payers give the known answers (the
predicted basket replaced whole, half of the other kept), and on mixed payers a second
count in plain loops agrees over 57 turns. Script and log:
`Claude outputs/signal_screen_stage2_rehearsal/b_month_turnover/` (not tracked); on B,
`~/rehearsals/month_turnover_20261201T233408Z`.

**How it is counted.** A basket holds its names at the same weight. At a month's turn
the part traded is the sum over names of how far each weight moves: 2.0 is a basket
sold whole and bought whole, 1.0 one that keeps half of its names. The cost of a turn
is the part traded times the cost of a trade one way.

Over the 110 turns between months next to each other:

| | The predicted basket | The other payers |
|---|---|---|
| The part traded at a turn, mean (2.0 = replaced whole) | 1.705 | 1.262 |
| The same, middle turn, and from least to most | 1.796; 1.340 to 1.896 | 1.218; 1.064 to 1.502 |
| Of a month's names, the share held the month before | 18.6% (6.5 to 34.5%) | 44.7% (24.9 to 66.4%) |
| The cost at 1 bp a trade one way, a month | 1.71 bp | 1.26 bp |
| The same, a year | 0.205% | 0.151% |

Both together, as the gap holds them (long the one, short the other): **2.97 bp a
month, 0.356% a year**. Of the predicted, 80.9% are in the other basket a month later.
By year the part traded moves between 1.67 and 1.77 for the predicted and between 1.21
and 1.29 for the others: it is steady.

1. **Counted now, where it was assumed before.** "The first basket changes almost
   wholly every month" was said earlier without a count, and taken out. The count: four
   fifths of it changes. A fifth stays, which a clean quarterly payer never would (my
   reading, not counted: names whose ex-date moved across a month's end, and the few
   monthly payers).
2. **At the pipeline's cost the trading is small against what a run can see.** 2.97 bp
   a month against 15.6: a fifth. Against the paper's size-weighted 28 bp: a tenth.
3. **It grows with the cost of a trade, bp for bp.** Every 1 bp a trade one way takes
   2.97 bp a month (0.36% a year) from the gap held both ways, and 1.71 bp a month
   (0.21% a year) from the predicted basket held alone. At 5.3 bp a trade the cost is
   the size of what a run can find; at 9.4 bp it is the paper's size-weighted figure
   (my arithmetic: 15.6 and 28 over 2.97).
4. **The platform only buys.** The gap is a measure, not a book: what could be built on
   a finding is the predicted basket held for its month, which carries the market with
   it. Its trading costs 0.21% a year at 1 bp a trade.

**Not in it.** What borrowing shares to sell short costs. A spread wider than the cost
of a trade, or the price moved by the trade itself. Weights that drift inside a month
(the baskets are counted at the same weight at each turn). The 1 bp is the research
pipeline's own number, not a measured one.

### The code for the one run (2026-12-01, on the laptop)

**What it is.** The last piece of the event test: the run of a confirmed idea, and its
reading by the rule adopted before it. No result of the dividend month had been read
when this was built: everything below is on a made-up market.

| File | What it holds |
|---|---|
| `research/event_test/reading.py` | The adopted rule as plain functions: a finding, "passes the control, not a finding", "no edge above" what the run could see; the cost; the paper's size beside every reading |
| `research/event_test/month_run.py` | The run: the gap and its p-value, the two halves, each basket's own return, the cost, the reading. Refuses a card that is not the one confirmed, and settings that are not the card's own |
| `research/event_test/gap.py` | Added: the part of each basket traded at a month's turn (`traded_at_turns`), and the one placebo a run is rehearsed on |
| `research/event_test/ideas.py` | The card marked as confirmed: its hash as the user confirmed it, and why a card may not be run. No field of the card is changed: the hash is the one the reach was worked out for |
| `research/event_test/month_reach.py` | What was held and counted, moved into parts the reach and the run both say. The reach's report is the same to the letter (its tests did not change) |
| `application/services/event_test_service.py`, `cli/commands/research.py` | `atp research event-test --run`, and `--run --placebo` |

1. **One run means one card at one setting.** The edge of a gap does not hang on the
   draws of luck or their seed. So a "rehearsal" of the real run with fewer draws would
   read the idea's result. The code refuses it, at the command, in the service and in
   the run itself.
2. **A rehearsal is a placebo.** Every payer's predicted months go to another payer:
   the same bars, the same sizes of basket, and what is read is luck. On the made-up
   market, which pays 5 bp a session in the dividend month, the placebo reads under
   half of that and the run reads it whole.
3. **The cost is the run's own.** The part of each basket traded at a turn is counted
   on the baskets the run holds, and not written in from the count on B. On B it has to
   come to that count: 1.705 and 1.262, 2.97 bp a month.
4. **The run reads the luck the reach was read from.** On the same months and returns,
   what the run says it could see is what the reach said, to the last figure (a test
   holds the two together). On B that is 1.88% a year.
5. **Each basket's own return is beside the gap**: what the predicted basket and the
   other payers each earned net of the market. Their difference is the gap. The first
   is what a book that only buys would be made of.

**On the made-up market** (90 quarterly payers, 26 months held, 565 sessions): with 5 bp
planted the run reads "a finding", above zero on both halves; with nothing planted, "no
edge above 4.82% a year; a smaller one could not be told"; with 16 bp in the first half
and 6 the other way in the second, "passes the control, not a finding: not above zero
on the second half"; with 5 bp the other way, it does not pass.

**Checked.** 152 tests of the event test, and the command's tests, pass on the laptop.
`ruff` is clean. `mypy` on the laptop names four lines, none of them changed here (two
for stubs of `pandas` that this laptop lacks).

**Not checked here.** The run on real bars. That came on 2026-12-02 UTC, after the
merge: the next section.

### The dividend month's one run: the result (2026-12-02 UTC)

The event test's row 3 (top board). **No finding.** By the adopted rule: "no edge above
1.88% a year (0.156% a month) in the declared direction; a smaller one could not be
told".

**How it was run.** On B through `worker_job.sh`, on the merge commit of PR #224
(`27b07360b`). Checked on both boxes first (A: app healthy, `NO_LIVE_TRADING=true`; B:
the job lock free). Two jobs, each on the user's word:

1. **The rehearsal on a placebo** ("you have my approval"), 04:50 UTC, exit 0, 19
   seconds. Every payer's predicted months were handed to another payer. It held the
   months, the sessions and the names to the letter (111, 2,316 and 559) and read luck:
   0.21% a year, p = 0.41, "no edge above 2.06% a year". Its baskets are its own (160
   and 243 names a month), so its reach and its cost are near the measured ones and not
   equal.
2. **The one run** ("Run it now"), 04:52 UTC, exit 0, 18 seconds, peak 562 MiB. The
   launcher first worked the reach out again, with no result read: 111 months, 2,316
   sessions, 193 and 214 names a month, found four times in five at 1.88% a year, as
   on 2026-12-01. Only then the run, which said the cost again: 2.97 bp a month.
   Result: `artifacts/event_test/month_run_20261202T045203Z.json` on B (sha256
   `6853a4a3…`), a copy with the logs on the laptop (`b_month_run/`). The launcher left
   a mark on B and refuses a second run.

**The result** (net of the market, before costs; 44,984 holdings):

| | % a year | % a month | bp a session |
|---|---|---|---|
| **The gap: the predicted basket less the other payers** | **0.99** | **0.082** | **0.40** |
| The predicted basket alone | 0.85 | 0.070 | 0.34 |
| The other payers alone | -0.15 | -0.012 | -0.06 |
| The gap, first half (2017-03-01 to 2021-10-04) | 1.77 | 0.146 | 0.70 |
| The gap, second half (2021-10-05 to 2026-05-15) | 0.22 | 0.018 | 0.09 |
| A pass alone needs more than | 1.13 | 0.093 | 0.45 |
| Found four times in five at | 1.88 | 0.156 | 0.75 |
| Luck, one standard deviation | 0.88 | 0.073 | 0.35 |

**The reading, by the rule.** p = 0.1309 against a level of 0.10: no pass, so no
finding, and the halves do not enter. **Nothing is built on the idea as declared.** A
smaller edge could not be told, which is not "nothing there". The paper's size beside
it: 0.280% a month weighted by size, 0.366% with every stock the same weight. What the
run could see is 56% of the first.

**What the numbers look like, said beside the reading and not in its place.** My
arithmetic, worked out after the result, with luck taken as a bell curve.

- The gap points the declared way and is 1.1 times luck's spread: about one run in
  eight with nothing in it shows as much. It is 88% of what a pass needed.
- **It is 29% of the paper's size-weighted figure.** Were the paper's 0.28% a month
  still there in these names, a gap this small would come up about 3 times in 1,000
  (about 1 in 100 once our weaker prediction of the month is allowed for). So the
  published size is very unlikely to be there in index members from 2017 to 2026.
  The comparison is not exact: the paper's figure is for all US shares to 2011. What
  the result leaves room for is between nothing and about 0.2% a month.
- Both halves are above zero and nearly all of the gap is in the first. The halves
  differ by less than one spread of such a difference (0.87), so "it faded" is not
  shown either.
- Less the cost of trading both baskets (2.97 bp a month) the measured gap is 5.2 bp a
  month, and it is gone at 2.8 bp a trade one way. This is on a gap not told from
  luck: it says what a real one of this size would be worth, and no more.
- **A near miss is a miss.** The rule was fixed before the result so that it stays
  one. Not done, and not to be done on this result: other lags, the days around the
  date, another comparison basket, another level. Each is another card, declared
  before it is read and counted as another look.

**What it closes, and what it leaves.** The dividend month as declared is read once and
is not run again. Counted: one idea run on the event test, no finding. The event test
itself is proved on real bars from end to end (the dates table, the reach, the planted
edge, the placebo, the one run, the reading), and the earnings ideas (direction page,
ideas 5 and 6) use it. What they need that is not built: their dates, and a rule for
who is held on which days after an event (today's baskets are by calendar month).

### The earnings dates: what the SEC holds for our tickers (2026-12-02 UTC)

The earnings month's row 1 (top board). Read-only, no return of any stock read.

**How it was looked at.** From the laptop, the SEC's public files for the daily
history's 734 tickers: its list of tickers and 583 company filing lists with 611 older
parts, under five requests a second, none refused, 266 MB kept outside the repo. On B,
one read-only job of 14 seconds: which tickers the list lacks share a price series with
one it holds. Then the build's own code was run on the downloaded files, with no request
and no price. The numbers below are that code's.

| | |
|---|---|
| On the SEC's list of today | 587 of 734 tickers (583 companies), 86.2% of the bars |
| Not on it | 147 tickers, 11.6% of member days. 26 are the old tickers of companies renamed since (FB, ANTM, UTX: 2.4%); 121 share a price series with no listed ticker (9.2%) |
| Given by the list to a later company, left out | 9: ADT, APC, LB, NAVI, POM, SE, STI, TE, XOM |
| Matched | 578 tickers, 574 companies; 1,125 requests for the build |
| Announcements, one a ticker a session | 24,314, about 2,200 to 2,400 a year; 129 further filings fall on a session already counted |
| Accepted | before the open 50.9%, in the session 4.5%, after the close 44.6% |
| A ticker's whole years, by announcements | four: 81.0%; five: 11.1%; six: 2.1%; seven or more: 2.0%; one to three: 1.8%; none: 1.9% |

**The rule on these dates** (the dates and the index's membership alone):

- 111 months are laid out. Regular announcers are 70.3% of the members at the entries.
- Of 13,089 expected name-months, 89.2% had an announcement in the month (the paper: 93%
  for companies with four announcements in the year before). Of 26,184 not expected,
  7.9% had one all the same.
- 533 expectations are taken away by an announcement already seen in the month before.
- Names expected, the middle month of each calendar month, January to December: 122,
  226, 28, 194, 137, 19, 202, 119, 18, 214, 115, 24. Not expected: 261, 167, 312, 172,
  231, 277, 150, 236, 313, 147, 251, 308. Thirteen of the 111 months have fewer than 20
  expected names at the entry, all in June, September and December.

**The paper, read from the file itself** (Lamont and Frazzini 2007, NBER working paper
13090; the file is not in the repo). The rule (Table II): the expected month is the
month of last year's announcement, unless the company announced in the calendar month
just before. Long the expected announcers and short the rest, weighted by size, US
shares 1973 to 2004: 0.613% a month (Tables III and IV), and 0.621% in the largest
tenth of companies (Table V). No same-weight figure is given.

**What it does not say.** Nothing about returns: no gap and no reach is measured here.
The reach on B's real bars is in the next part.

### The earnings month: what a run could see on B (2026-12-02 UTC)

The earnings month's rows 1 and 2 (top board), inside the chunk the user approved
("usual email, go"). No edge and no p-value of the idea was read.

**The table on B.** `atp datasets build-earnings-dates`: the plan first (734 tickers,
nothing asked), then the build. 1,125 requests to the SEC, none refused, 317 seconds,
617 MiB at most. Version `earnings_dates_20261202T220635Z_84479d70`. Its report says
what the laptop's dry run said, to the number: 578 tickers matched (574 companies), 147
not on the list, 9 given to a later company, 24,314 announcements, 129 further filings
on a session already counted; accepted before the open 50.9%, in the session 4.5%,
after the close 44.6%; a ticker's whole years with exactly four announcements, 81.0%.

**The reach** (`atp research event-test --idea earnings_month --reach --plants 40`, 23
seconds, 624 MiB at most; card `fe43123ced6a`, the laptop's, checked before any bar was
read):

| | |
|---|---|
| Months held | 111 (2017-03 to 2026-05) |
| Sessions counted | 2,048 of the 2,316 held. 268 are not counted: a basket under 20 names |
| Names a month | results expected 122 (14 to 256); the other regular announcers 240 (110 to 385); 558 names held in all |
| Luck, one standard deviation | 2.07% a year (0.82 bp a session) |
| Passes alone above | 2.64% a year (1.05 bp a session) |
| Found four times in five at | 4.42% a year (1.75 bp a session) |
| Planted on 40 placebos | nothing planted: 4 pass (4.0 expected). Half the reach: found on 17 (16.6). The reach: 32 (32.0). One and a half times: 40 (38.9) |

**Beside the dividend month.** That run could see 1.88% a year, this one 4.42%: luck is
2.4 times as wide here. My reading, not measured apart: the expected basket is smaller
(122 names against 193), and its names are held in the month they announce, when a
stock moves most.

**Beside the paper.** 0.613% a month over companies of every size, 0.621% in the
largest tenth. A held month has 20.86 sessions, so the reach is 0.366% in a month that
is counted: 59% of the largest tenth's figure, and a pass alone needs 35% of it. For
the dividend month the same share was 56 to 58%: the two tests are about as sharp
against their papers. My arithmetic, luck as a bell curve: with the published size
still there the run passes 99 times in 100; with half of it, 7 times in 10; with a
third, about half the time.

**The report's figure "a month" read low here** (top board, "Found at the finish
line"): 0.324% as that report printed it, 0.366% in a month that is counted. The table
above gives the figures a session and a year, which were not touched. Repaired with the
card's confirmation: a size a month is of the 20.86 sessions a held month has.

**The card, confirmed by the user with this in hand** ("Confirm, go", 2026-12-02): the
floor of 20 names and the level of 10% as they were, read by the dividend month's rule.

**What it does not say.** Whether the idea holds. That was the one run, after a
rehearsal on a placebo: the next part.

### The earnings month's one run: the result (2026-12-02 UTC)

The earnings month's row 3 (top board). **No finding.** By the adopted rule: "no edge
above 4.42% a year (0.366% a month) in the declared direction; a smaller one could not
be told".

**How it was run.** On B through `worker_job.sh`, on the merge commit of PR #227
(`e200004ad`). Checked on both boxes first (A: app healthy, `NO_LIVE_TRADING=true`; B:
the job lock free). Two jobs, both inside the user's word given with the card
("Confirm, go"). Each stood behind the same gates, before any result was worked out:
the merged commit, the card's confirmed fingerprint, and the reach worked out again,
which had to say five of its lines to the letter (111 months, 2,048 sessions counted,
268 held and not counted, 122 and 240 names a month, found four times in five at 4.42%
a year).

1. **The rehearsal on a placebo**, 23:46 UTC, exit 0, 19 seconds. Every regular
   announcer's expected months were handed to another. It held the months and the names
   held to the letter (111 and 558) and read luck: 0.57% a year, p = 0.32, "no edge
   above 2.67% a year". Its baskets are its own, and with them which thin months are
   counted (1,898 sessions, where the idea's baskets count 2,048).
2. **The one run**, 23:48 UTC, exit 0, 18 seconds, peak 559 MiB. It said the reach's
   five lines again. Result:
   `artifacts/event_test/earnings_month_run_20261202T234753Z.json` on B (sha256
   `3f7ed19d…`), a copy with the logs on the laptop (`b_earnings_dates/`). The launcher
   left a mark on B and refuses a second run.

**The result** (net of the market, before costs; 39,196 holdings; a size a month is of
the 20.86 sessions a held month has):

| | % a year | % a month | bp a session |
|---|---|---|---|
| **The gap: the expected basket less the other regular announcers** | **1.78** | **0.147** | **0.71** |
| The expected basket alone | 2.11 | 0.175 | 0.84 |
| The other regular announcers alone | 0.33 | 0.027 | 0.13 |
| The gap, first half (2017-03-01 to 2022-02-14) | -0.19 | -0.015 | -0.07 |
| The gap, second half (2022-02-15 to 2026-05-15) | 3.75 | 0.310 | 1.49 |
| A pass alone needs more than | 2.64 | 0.218 | 1.05 |
| Found four times in five at | 4.42 | 0.366 | 1.75 |
| Luck, one standard deviation | 2.07 | 0.171 | 0.82 |

**What trading the baskets costs, as the run counted it** (1 bp a trade one way, 110
turns of the month). The expected basket is replaced whole every month: a company
expected this month is not expected the next. Both baskets: 3.26 bp a month (0.39% a
year). The expected basket alone, as a book that only buys would hold it: 2.00 bp a
month (0.24% a year). Not in it: what borrowing shares to sell short costs, and a spread
wider than the cost of a trade.

**The reading, by the rule.** p = 0.1907 against a level of 0.10: no pass, so no
finding, and the halves do not enter. **Nothing is built on the idea as declared.** A
smaller edge could not be told, which is not "nothing there". The paper's size beside
it: 0.613% a month over companies of every size, 0.621% in the largest tenth. What the
run could see is 59% of the second.

**What the numbers look like, said beside the reading and not in its place.** My
arithmetic, worked out after the result, with luck taken as a bell curve.

- The gap points the declared way and is 0.86 of luck's spread: about one run in five
  with nothing in it shows as much. It is 67% of what a pass needed.
- **It is 24% of the paper's figure.** Were the paper's 0.62% a month still there in
  these names, a gap this small would come up about 3 times in 1,000. So the published
  size is very unlikely to be there in index members from 2017 to 2026. Half of it is
  not ruled out (a gap this small about one time in six), nor a third (one in three).
  The comparison is not exact: the paper weights by size, over all US shares, 1973 to
  2004. What the result leaves room for is between nothing and about 0.43% a month.
- All of the gap is in the second half, and the first half is a little under zero. Had
  the run passed, the rule's second condition (above zero in each half) would not have
  held. The halves differ by less than one spread of such a difference (0.95), so "it
  appeared after 2022" is not shown either.
- Less the cost of trading both baskets (3.26 bp a month) the measured gap is 11.5 bp a
  month, and it is gone at 4.5 bp a trade one way. This is on a gap not told from luck:
  it says what a real one of this size would be worth, and no more.
- **The placebo's luck is narrower than the idea's**: 1.25% a year against 2.07%, with
  baskets of the same size (123 and 236 names a month). One placebo, so a pointer and
  not a measurement: it fits the reading given with the reach, that luck is wide here
  because the expected basket holds each stock in the month it announces, when a stock
  moves most.
- **Two looks, and neither passed.** Two ideas run on the event test at 10% each make
  it 19% that one passes by luck alone. That is a caution for reading a pass, and there
  was none.
- **A near miss is a miss**, and this one is less near than the dividend month's. Not
  done, and not to be done on this result: another floor, the thin months left out, the
  days around the announcement, weights by size, the second half alone, another level.
  Each is another card, declared before it is read and counted as another look.

**Beside the dividend month.** Two ideas from published research, each run once: 0.99%
a year (p = 0.13) and 1.78% a year (p = 0.19). Both point the declared way, neither is
told from luck, and each measured gap is a quarter to a third of its paper's size (29%
and 24%). That fits what is known of published effects (smaller once public, and
smaller in large companies), and it fits nothing being there as well: at this size,
nine years of index members cannot tell the two apart.

**What it closes, and what it leaves.** The earnings month as declared is read once and
is not run again. Counted by hand (P3 is not built): two ideas run on the event test,
no finding in either. Of the earnings pair (direction page, ideas 5 and 6) one is read.
Earnings drift (idea 5) is not tested. It would read the same dates table, and needs
what is not built: a rule for who is held on which days after an event (today's baskets
are by calendar month), and a measure of the surprise (the day's jump in price can
stand in). What comes next is the user's.

### The wider bench: where the names of dead companies come from (2026-12-02 and 03 UTC, read-only)

The wider bench's look (top board). The question: a list of companies by date has to
include the ones that died, or every result on it is flattered. A company's dates can be
read from its bars (the first and the last). Its name has to come from somewhere.

**1. The data plan's own list** (`look_asset_list.py` on B, 8 seconds, in the worker's
image under the job lock; two list requests and a few for bars).

| | |
|---|---|
| Active records | 14,466; plain tickers on our exchanges 12,738 (by name: about 4,400 shares, 7,400 funds) |
| Inactive records | 19,137, of which 16,244 over the counter; plain tickers on our exchanges 2,104 |
| A record's fields | No date, no kind of security, no identifier beyond the ticker and a name |
| The answer key: tickers of our history whose bars stop early | 111 of 734 |
| ... named as inactive | 31 |
| ... in use today by another security | 15 |
| ... **not named** | **65** (by the year of the last bar: 25 in 2016 to 2018, 3 in 2019 to 2021, 37 from 2022) |
| 80 inactive names drawn by lot, bars asked plainly | 79 have bars, 73 a year or more; their last bars fall in 2018 to 2022 (75 of 79) |

**2. Bars for dead companies outside the S&P 500** (the same run). 16 well-known
companies that stopped trading (Pier 1, Dean Foods, Windstream, Fitbit and others): all
16 came back whole, from 2016-01-04 to the last day, the six the list does not name
too. Two tickers are used again today (SHLD, ULTI): asked plainly they return another
security's bars to 2026; asked as of a day the company traded, the company's own.

**3. An index fund's holdings by date.** The fund company's site offers today's
holdings; the address a public project used for past dates returns the fund's page to a
plain request (that project went through a proxy service). The site's terms: for
personal use, not to be copied or passed on. Closed, and not worked around.

**4. The SEC's quarterly files** (one file, the first quarter of 2018; one request with
the contact the user gave for the SEC; 93 MB, of which the list of filings is 1.8 MB).

| | |
|---|---|
| Filings, companies | 5,984 and 5,470 (10-K 3,943, 10-Q 1,333, 20-F 193, 40-F 96) |
| A data file named by 1 to 6 letters, then a dash | 5,720 of 5,984 filings |
| Size class | large accelerated 2,086, accelerated 1,340, smaller 1,939, not accelerated 541 |
| S&P 500 members on 2018-02-15 named by ticker | **471 of 504 (93.5%)**, from this one quarter |
| Not named | 33: companies whose year ends off the calendar and file a month later (BBY, LOW, KR, TJX), and share classes named by another ticker (GOOGL, FOXA, NWSA, UAA) |
| The 65 dead tickers the plan's list leaves out, members that day | 32, of which **30 are named**, each with its company number |

**What it says.** The names can come from the SEC, free, and the bars from the data
plan; a name is kept when bars come back for it as of a day it filed. The file also
gives each company's number (the earnings dates build had none for 156 tickers), its
size class and its industry.

**What it does not say.** How many names are left once bars are asked for: a data
file's first letters are the ticker by custom, not by rule, and a wrong one has to be
caught (piece 2). What a run could see on the wider set: smaller companies are noisier
one by one, so four times the names is less than four times the data (piece 4).

### The wider bench, piece 1: the company list on B and its grade (2026-12-03 UTC)

**How it was built.** PR #228 merged as `de471e38c` at 20:36 New York on 2026-12-02,
outside the freeze, so both boxes took it (B 01:40:38Z, A 01:41:05Z; A's app healthy,
`NO_LIVE_TRADING=true`). On B, inside the user's go for the wider bench:
`atp datasets build-listed-companies --first-quarter 2015q1 --last-quarter 2026q2`, the
plan first (46 quarters, nothing asked), then the build under the job lock, behind a
check that a job's container holds a contact for the SEC (a count of its words; the
value is not read out). 46 requests, none refused, 67 seconds, 481 MiB at the highest.

| | |
|---|---|
| Table | `listed_companies_20261203T015730Z_4bb4a6bf` |
| Content hash | `f32e900466a5ae29ffce938390175185c9fb17d17833d5dd35be809b33e0daef` |
| Result file on B | `artifacts/listed_companies/build_20261203T015617Z.json` (sha256 `b4827a6147519e01`) |
| Copies on the laptop | `Claude outputs/signal_screen_stage2_rehearsal/b_wider_universe/build_20261203T015617Z/` (the result, the launch log, the memory samples) |

**The table.**

| | |
|---|---|
| Filings in the 46 lists | 315,417 |
| Of them, annual and quarterly reports | 298,187 |
| Of those, with a data file named by a ticker | 245,904 (82%) |
| Of those, filed before the holdout: what the table is made of | 245,443 (461 left out) |
| Rows: a ticker and a company | 15,996 |
| Tickers | 14,360 |
| Companies | 12,277 |
| Reports filed from, to | 2015-01-02, 2026-05-15 |
| Tickers that two companies or more use | 991 |
| Companies with two tickers or more | 2,852 |
| Companies by the size class of their last report | large accelerated 3,306; accelerated 1,845; non-accelerated 5,557; smaller reporting 1,402; smaller reporting and accelerated 5; not given 162 |

**The custom of naming a data file by the ticker, year by year.** It held at 96% to
2018, fell when reports began to be filed with the data inside the page itself (2019 on,
the largest companies first), and has stood near 70% since 2022. This is why a row holds
its company's own first and last day beside those of the reports under the ticker.

| Year | Reports | Named by a ticker | Share |
|---|---|---|---|
| 2015 | 28,928 | 27,717 | 96% |
| 2016 | 26,170 | 25,136 | 96% |
| 2017 | 25,719 | 24,643 | 96% |
| 2018 | 25,393 | 24,254 | 96% |
| 2019 | 24,587 | 21,308 | 87% |
| 2020 | 23,867 | 20,198 | 85% |
| 2021 | 27,233 | 22,164 | 81% |
| 2022 | 28,406 | 19,368 | 68% |
| 2023 | 26,600 | 18,592 | 70% |
| 2024 | 24,898 | 17,479 | 70% |
| 2025 | 24,007 | 16,691 | 70% |
| 2026 | 12,379 | 8,354 | 67% |

**The grade against the S&P 500's members.** The one place the list can be checked
against an answer. A member is named when the list holds its ticker in a row whose
company filed reports, under any file name, in a span that reaches into the year.

| Year | Day the members are taken on | Members with a plain ticker | Named | Share | Of them, by a report of that year under the ticker | Not named |
|---|---|---|---|---|---|---|
| 2015 | 2015-06-30 | 497 | 488 | 98.2% | 476 | AABA DISCK DXC FOXA GOOGL NLSN NWSA UAA XL |
| 2016 | 2016-06-30 | 503 | 495 | 98.4% | 483 | AABA DISCK FOXA GOOGL NLSN NWSA UAA XL |
| 2017 | 2017-06-30 | 504 | 497 | 98.6% | 488 | DISCK FOXA GOOGL NLSN NWSA UAA XL |
| 2018 | 2018-06-30 | 504 | 497 | 98.6% | 492 | DISCK FOXA GOOGL NLSN NWSA UAA XL |
| 2019 | 2019-06-30 | 503 | 495 | 98.4% | 491 | DISCK FOXA FRC GOOGL LHX NLSN NWSA UAA |
| 2020 | 2020-06-30 | 503 | 494 | 98.2% | 487 | DISCK FOXA FRC GOOGL J LHX NLSN NWSA UAA |
| 2021 | 2021-06-30 | 503 | 494 | 98.2% | 484 | DISCK FOXA FRC GOOGL J LHX NLSN NWSA UAA |
| 2022 | 2022-06-30 | 501 | 493 | 98.4% | 479 | FOXA FRC GOOGL J LHX NLSN NWSA SBNY |
| 2023 | 2023-06-30 | 501 | 495 | 98.8% | 481 | FOXA GOOGL J LHX NWSA RVTY |
| 2024 | 2024-06-30 | 501 | 494 | 98.6% | 484 | FOXA GOOGL J LHX NWSA RVTY VST |
| 2025 | 2025-06-30 | 501 | 492 | 98.2% | 483 | DOC FOXA GOOGL J LHX NWSA RVTY SW VST |
| 2026 | 2026-05-15 | 501 | 491 | 98.0% | 482 | COHR DOC FOXA GOOGL J LHX NWSA RVTY SW VST |

Who is not named, and why (my reading of the names; not checked one by one):

- **A second class of a company's shares:** GOOGL, FOXA, NWSA, DISCK, UAA. The company
  names its files by one ticker, and that one is in the list.
- **A ticker newer than the company's file names:** LHX, J, RVTY, VST, DOC, SW, COHR,
  DXC. The files carry an older ticker or a filing agent's letters. All of these trade
  today, so the data plan's list of active names holds them.
- **AABA:** Yahoo's ticker from 2017, when what was left of it became an investment
  fund; a fund files no annual or quarterly report of these forms. Its years as Yahoo
  are in the list under YHOO.
- **FRC and SBNY:** two banks with no holding company above them. My reading: such a
  bank files its reports with its bank regulator and not with the SEC, so no list built
  from the SEC's files can hold it.
- **NLSN and XL:** files not named by the ticker in any quarter read.

**The dead: does the list name them?** A read-only look on B (`look_company_list.py`,
sha256 `54c5e3d935cccec2`, 3 seconds; it reads the list and, of the daily history, each
ticker's first and last session, and no price). A ticker is dead when its bars stop more
than 45 days before the history's end; it is named when a company of that ticker filed a
report no later than its last bar and no more than 200 days before its first.

| The history's tickers | How many | The list holds the ticker | Named while it traded | Not named |
|---|---|---|---|---|
| All | 734 | 718 | 717 | AABA BF.B BRK.B DISCK FOXA FRC GOOGL J LHX NLSN NWSA RVTY SBNY SW UAA VST XL |
| The dead | 111 | 106 | 105 | AABA DISCK FRC NLSN SBNY XL |
| The dead the data plan's list does not name | 65 | 63 | 63 | FRC NLSN |
| The dead the data plan's list calls inactive | 31 | 29 | 28 | AABA DISCK XL |
| The dead whose ticker another security uses now | 15 | 14 | 14 | SBNY |

The two lists together miss 3 of the 111: FRC, NLSN and SBNY. (BF.B and BRK.B are
share-class tickers: no data file is named by one.)

**How far a report is from a bar.** What piece 2 needs to set its margins.

| | Tickers | Middle | Nine in ten within | The longest |
|---|---|---|---|---|
| The dead: from the company's last report to the last bar | 105 | 22 days | 77 days | 105 days |
| Tickers that start after the history does: from the first bar to the company's first report | 55 | 24 days | 86 days | 1,127 days (one ticker) |

**Noise.** 13,369 tickers have one company, 861 have two, 95 have three and 35 have
four or more. At the top are a filing agent's letters, not tickers: TMB (246 companies),
NONE (118), FIL (52), FORM (40; FORM is also a real company's ticker), then ARCT (16) and
WFX (11). 1,535 rows rest on a single report.

**The pool: tickers with a company filing in the year.** The size class is that of the
last report: it describes the pool and is not to choose names by.

| Year | Tickers | Companies | Tickers in the two larger size classes | Companies in them |
|---|---|---|---|---|
| 2016 | 9,054 | 7,144 | 3,944 | 3,591 |
| 2017 | 8,872 | 6,871 | 3,884 | 3,505 |
| 2018 | 9,181 | 7,112 | 4,129 | 3,727 |
| 2019 | 9,111 | 6,993 | 4,074 | 3,676 |
| 2020 | 9,093 | 6,936 | 4,059 | 3,656 |
| 2021 | 9,779 | 7,615 | 4,156 | 3,774 |
| 2022 | 9,674 | 7,554 | 4,114 | 3,743 |
| 2023 | 9,051 | 7,076 | 3,993 | 3,638 |
| 2024 | 8,212 | 6,508 | 3,847 | 3,512 |
| 2025 | 7,624 | 6,121 | 3,699 | 3,368 |
| 2026 (to 15 May) | 6,826 | 5,536 | 3,445 | 3,139 |

**What it says.** The list does what it was built for. Sources that know nothing of the
S&P 500 name 98% of its members in every year and all but 3 of its 111 dead tickers, so
there is reason to expect it names the dead outside the index about as well. It also
gives the company's number for each, which the earnings dates need.

**What it does not say.** That bars come back for these names, or how many of them
trade enough to be held (piece 2). Outside the index nothing can be graded: a company
that died and never named a file by its ticker is missed, and the miss cannot be
counted from here. And nothing about any idea: no return was read.

### The wider bench, piece 2: what asking for the listed tickers' bars returns, and the design (2026-12-03 UTC, read-only)

**What was asked.** Three read-only looks on B, on the merged commit `de471e38c`, under
the job lock, inside the user's go for the wider bench. Each reads the company list
(`listed_companies_20261203T015730Z_4bb4a6bf`) and asks the data provider for daily bars
as traded (feed sip, 2016-01-04 to 2026-05-15, nothing from the holdout) of **the same
seeded sample of 300 of the list's 15,996 rows** (seed 20261203). Of a bar the looks
count that it is there, whether its volume is zero, whether two lookups agree on it, and
the day's trading in dollars (close times volume). No return was computed and no idea's
result was read. The third look also asked the SEC, once, for its list of tickers of
today, through the repository's own client.

| Look | Script (sha256) | Ran (UTC) | What it printed, on the laptop (sha256) |
|---|---|---|---|
| 1 | `look_wider_bars.py` (`20c9dd119f891f96`) | 02:09:30 to 02:13:13, 223 s | `wider_bars_look_out.txt` (`834957c1d51faba9`) |
| 2 | `look_wider_bars_2.py` (`4b60af7924f5fe29`) | 02:16:08 to 02:17:56, 108 s | `wider_bars_look_2_out.txt` (`f486dbdf9b9f17ad`) |
| 3 | `look_wider_bars_3.py` (`a0035133db0e63ab`) | 02:22:55 to 02:25:57, 182 s | `wider_bars_look_3_out.txt` (`ba58b634f3e7b7a0`) |

All in `Claude outputs/signal_screen_stage2_rehearsal/b_wider_universe/` (not tracked).
Each script checks its own arithmetic on made-up bars first (`--self-test`).

**1. Asking is cheap.** 705 lookups went in 434 requests: none failed, none was refused.
A request took 0.13 seconds at the middle (nine in ten within 0.22). 831,848 bars came
back in 67 seconds of asking (the run's other 152 seconds were a pause of 0.35 seconds a
request, mine). A made-up ticker beside a real one does not spoil a request: the real
one is answered.

**2. Two thirds of the rows have bars.** The third without are the smallest companies,
whose shares trade off the exchanges and have no bars on this feed.

| Size class of the company's last report | Rows asked | With bars |
|---|---|---|
| Large accelerated | 71 | 68 (96%) |
| Accelerated | 38 | 36 (95%) |
| Non-accelerated | 122 | 80 (66%) |
| Smaller reporting | 64 | 11 (17%) |
| Not given | 5 | 4 |
| All | 300 | 199 (66%) |

A row with bars has 1,676 of them at the middle; a quarter have 1,021 or fewer and a
quarter have all 2,607.

**3. How much a day trades.** For each year, the sample's rows with at least 60 bars
in it, by the middle day's close times volume, scaled to the list (times 15,996 over
300). Rough: a count of 30 in the sample is good to about a fifth either way, and a
security under two tickers is counted twice.

| Year | Rows with bars that year | $1M a day or more | $5M or more | $25M or more | $100M or more |
|---|---|---|---|---|---|
| 2016 | 6,240 | 3,730 | 2,880 | 1,440 | 910 |
| 2017 | 6,560 | 4,270 | 2,990 | 1,650 | 800 |
| 2018 | 6,290 | 4,210 | 3,040 | 1,710 | 850 |
| 2019 | 6,400 | 4,000 | 2,990 | 1,600 | 1,010 |
| 2020 | 6,720 | 4,640 | 3,150 | 1,760 | 1,120 |
| 2021 | 8,000 | 5,550 | 3,890 | 2,080 | 1,330 |
| 2022 | 8,210 | 4,910 | 3,470 | 2,080 | 1,070 |
| 2023 | 7,730 | 4,160 | 3,200 | 1,920 | 850 |
| 2024 | 7,460 | 4,160 | 3,410 | 2,080 | 960 |
| 2025 | 7,090 | 4,480 | 3,630 | 2,290 | 1,010 |
| 2026 | 6,820 | 4,640 | 3,520 | 2,450 | 1,170 |

So the 1,500 most traded reach down to about $25M a day, and the 3,000 most traded to
about $5M a day.

**4. The provider's answer cannot be taken as it comes.** Four things, each seen in the
bars.

- **It joins unrelated companies under one ticker and fills the days between.** PAY
  looked up as of 2018-06-08, the last report of a company whose shares stop trading that August
  (VeriFone), came back with a bar on all 2,607 sessions to 2026. From August 2018 to
  May 2021, 696 of them have no volume and a close that does not move; from May 2021
  they are another company's (Paymentus, listed that month). SDRL as of 2018 is the
  same: 584 bars of no volume from 2020 to October 2022, then the shares listed again.
  In the sample 3.0% of all bars have no volume, and between two bars there is almost
  never a gap (one row in 199 has one over 60 days): the days are filled, so a gap does
  not mark where a security ends, and a run of no volume does.
- **A file's letters are often not the company's ticker.** A fund that does not trade
  (RREEF Property Trust) names its files `rpt`, and gets the bars of the two companies
  that have traded as RPT. A subsidiary names its files by its parent's ticker (Level 3
  under `ctl`, BBVA USA under `bbva`). A small company's letters match a later listing
  or, in one case, what I read as an exchange-traded note (AMJ; not checked). Of the 199
  rows with bars, 25 have a bar on under half of the company's own days, and 14 have
  bars to the window's end though the company's reports stopped over 300 days before.
- **One row can hold two securities.** Hertz reports from 2016 to 2026 under HTZ.
  Looked up as of its last report, HTZ is the 1,133 bars from November 2021, the shares
  listed after its bankruptcy. Looked up as of its first, the 1,216 bars to October 2020
  come too.
- **A company in trouble stops filing before it stops trading.** GTT Communications:
  last report 2020-05-08, last bar 2021-07-01, 419 days on. A tight margin after the
  last report would cut off the worst endings, which is the bias this piece exists to
  remove.

**5. The first day beside the last.** Each row was asked as of the first and of the
last day a report was filed under its ticker.

| | Rows |
|---|---|
| Bars as of either day | 200 of 300 |
| The two answers are one series | 197 |
| Two series (RPT, above) | 1 |
| Bars on different days | 1 |
| Bars as of the first day only | 1 |

Where the two are one series they agree exactly: on 327,872 days both have, the close
and the volume are the same on all 327,872. In 7 of the 197 the first day adds traded
bars the last day lacks, 5,681 in all. My reading of the seven: it follows a company through a later change of
ticker (ETE, +1,902; CTL, +1,421; OCN, +485; CDXC, +292; NRCG, +257; REN, +108) or
reaches the shares of before a bankruptcy (HTZ, +1,216).

**6. Runs of bars with no volume.** Over every lookup with bars:

| Bars running with no volume | Runs |
|---|---|
| 1 | 3,067 |
| 2 to 4 | 1,316 |
| 5 to 9 | 279 |
| 10 to 20 | 83 |
| 21 to 59 | 26 |
| 60 or more | 22 |

In all 131 runs of 10 or more the close does not move. Short runs are thin shares that
did not trade for a few days; the filler between two companies runs to hundreds. The
rule is set at 21, about a month: 10 would cut thin shares in two (9 rows of the sample
came out as two stretches at 10, and 7 of them look like one thinly traded security).

**7. The rule, tried on the sample** (cut at 10 running; a stretch kept with 20 traded
bars between 120 days before the company's first report and a margin after its last).

| Margin after the last report | Rows kept, of 200 with bars | Stretches kept | Stretches left out |
|---|---|---|---|
| 200 days | 194 | 203 | 60 |
| 400 days | 195 | 204 | 59 |
| 550 days | 195 | 204 | 59 |

The five rows left out are all wrong matches: a small company whose reports stopped by
2018 and bars that begin years later (VHUB, STTK, BEST, BLCK, LNGG). The stretches left
out are the other company's side of a join (ARP: 132 bars to July 2016 kept, 815 later
ones left out). The margin hardly matters, so it is set wide, at 400 days. The trial cut at 10 bars running; the build's 21 has not been tried on the sample.

**8. One security under two rows.** Among the 204 stretches kept, 5 pairs share the
first traded bar of three months or more. Four are one security whole: Level 3's row
and Lumen's own (2,607 days, all the same), and three companies whose files carry the
letters TMB (321 days, all the same). The fifth is the case the rule must not merge:
two rows under HTZ agree on 125 days and differ on 1,091. My reading, not checked: the
company that was HTZ until mid-2016 split in two, and the new one took the ticker, so
the provider's bars under HTZ are the old company's to June 2016 and the new one's
after. So agreeing on some days does not make one security; agreeing on 99% of the days
both have does. Where two stretches agree only on a block, the block goes to the company
that was filing reports then, and the pair is listed in the build's report.

**9. The living with no row.** The SEC's list of today has 10,348 tickers.

| | Tickers |
|---|---|
| Whose company is in the company list (it files reports) | 6,666 |
| Of them: a row of the list under that ticker and company | 4,666 |
| A row under the ticker, for another company only | 60 |
| No row under the ticker | 1,940 (1,552 of letters only) |
| Whose company files no report of these forms | 3,682 |

Many of the 1,940 are not ordinary shares (preferred shares, warrants, units, shares
that trade off the exchanges); some are companies listed since the custom faded. They
are added as candidates and the bars decide.

**The design.** On the top board, "The design of piece 2": the pull (2a), the securities
(2b), the ranks and the history (2c). The settings are stored with what is built: two
lookup days a row; a security ends at 21 bars running with no volume; a stretch is a
company's with 20 traded bars from 120 days before its first report to 400 days after
its last; one security at 99% agreement; ranks on a month's first session by the middle
day's trading over three months, kept to 3,000.

**What it costs, estimated from the sample.** About 33,000 lookups (two a row, less the
1,535 rows of one report, plus about 2,000 tickers of today and 750 of the index), two
thirds with bars at about 1,700 each: **about 37 million bars as traded**, in about
4,800 requests and their further pages. At the sample's 12,400 bars a second that is 50
minutes; the SIP pull of 2026-11-30 ran about twice as fast. Then the adjusted prices for the
securities ever ranked in, a fraction of that. On disk, my estimate: under 1 GiB of the 13 free.
Memory stays flat because each answer is written to its own file; the present build
holds every bar at once and would not fit in B's 3,055 MiB.

**What it says.** A wider history can be built from the list at no cost in money and
about an hour of asking, and there are enough companies that trade: about 3,000 at $5M a
day or more. The provider's answer needs three checks, and on the sample they keep what
is right and drop what is wrong.

**What it does not say.** How many securities are left after the checks on the whole
list, or how many distinct ones: the sample is 300 rows, and its rates carry that
margin. That every wrong match is caught: a company whose letters match a security that
no company in the list owns, and that was trading while the company filed, is kept (the
note above), and how many there are is to be counted in step 2b. Nothing about any idea.

### The wider bench, step 2a: the pull, built and rehearsed on the laptop (2026-12-03 UTC)

**Where this stands.** The goal is a first strategy that survives an honest test; two
ideas read "no finding" because 500 names over nine years cannot see an edge of 1% to
2% a year, so the bench is being widened (direction board, P5). Piece 1, the company
list, is on B. Piece 2, the wider daily history, is three steps; this is the first:
getting the bars. Nothing here is a result about any idea.

**What was built.** One command:
`atp datasets build-bar-lookups --listed-companies <the list's version id> --start <day> --end <day> [--feed sip] (--plan | --enforce)`.

- **What is asked** (`universe/services/bar_lookups.py`, arithmetic on tables already
  read). A **lookup** is a ticker and the day it is looked up on: the provider is asked
  what the ticker meant that day. Each row of the company list gives two, on the first
  and on the last day a report was filed under its ticker. Each of the SEC's tickers of
  today whose company the list holds gives one, on the pull's last day (`BRK-B` is asked
  as `BRK.B`; a preferred share, written with two letters after the dash, is not asked).
  Each ticker of the S&P 500 file gives one, on its last member day, as the present
  daily history asks it. Two lookups of one ticker on one day are one lookup, which
  keeps where both came from and which company numbers named it.
- **How it is asked** (`application/services/bar_lookups_service.py`). The tickers of
  one day in one request, 25 at most, with a pause of 0.1 seconds before each. Prices as
  traded. One feed, named, and the feed asked is the feed stored with the version.
- **How it is kept** (`storage/parquet/staged.py`, new). A file a request, written
  under another name and renamed, so a file under its own name is whole. The plan (every
  lookup, where it came from, which file holds it) is written beside the files before
  the first request. The version is registered only when every file is there. Until
  then it is unfinished: nothing reads it, and the same command finds it and asks for
  the missing files only. The SEC's list of today is inside the plan, so a build that
  goes on does not ask the SEC again and its lookups cannot change between two runs.
- **What stops it.** A window that reaches the holdout is refused before anything is
  asked. An answer that holds a bar dated outside the window is not written, and the
  build stops. A request that fails is asked again one ticker at a time; a ticker that
  fails alone leaves its file missing (status `incomplete`, exit code 1, nothing
  registered). Five files in a row that fail stop the asking, so a provider that is
  down, or that refuses the key, is not asked for the other thousands.
- **The content hash** is made of one digest a lookup (its bars in day order), taken
  over the lookups in ticker then day order. Two builds that hold the same answers have
  the same hash however the lookups were shared out between requests. A lookup that
  returned nothing has a digest too: that nothing came back is part of what is held.
- A built version survives a worker reset (`BUILT_RESEARCH_LIFECYCLES`), as the company
  list does.

**Tests.** 101 new: 46 of the service, 20 of the staged storage, 28 of the lookups
arithmetic, 6 of the command, 1 of the schema-version rule. The tests around the files
touched (storage, contracts, the commands, the universe, the related services: about
1,280) pass; lint and the type check are clean.

**The rehearsal** (laptop; a stand-in for the provider and a made-up company list of the
real one's size, 15,996 rows; two lookups in three given bars, 800 to 2,705 each. No
request left the laptop, and the bars are not the provider's):

| | |
|---|---|
| Lookups; lookup days; requests | 35,877; 2,763; 3,042 |
| Bars | 41.7 million |
| Run 1, one day's request made to fail | 139 seconds; `incomplete`; 3,041 of 3,042 files on disk; nothing registered |
| Run 2, the same command again | went on from the same version; 1 request; reading back 36 seconds, sealing and registering 4.5; `created` |
| Peak memory of the process | 296 MiB (198 MiB before the build began) |
| On disk | 3,044 files, 259 MiB (the plan 3.4 MiB) |

**What it says.** The build's own work is small beside the asking: about three minutes
of the laptop's processor for the whole pull. Memory is flat: the build added about
100 MiB to what the process already held, against B's ceiling of about 3,055 MiB. A
build that stops loses the request it was in and no more.

**What it does not say.** Anything about the provider's answers: the stand-in's bars
are made up, so its counts (lookups with bars, bars with no volume) are not findings.
How long the pull takes on B: by the look's rate (about 12,400 bars a second) some 50
minutes, and the pauses add five. How many requests the real list makes: the plan on B
says (the real list's days are bunched in reporting seasons; the made-up one's are
spread evenly).

**Found on the way.** (1) Reading one file with `pq.read_table`, under a folder named
`dataset_version=<id>`, adds a column of that name taken from the folder. A part is
read as a file (`pq.ParquetFile`), and the repository says why. (2) The rehearsal at a
fiftieth of the size showed reading back slower than writing. Matching rows to tickers
as numbers and not as strings took a fifth off; the rest is the first read of a file
just written, 10 ms on the laptop against 2 ms for a second read (my reading: the
laptop's virus scanner; not checked, and not expected on B).

**Next (as written then; done since).** The commit and the PR on the user's word: PR
#229. After the merge, on B, the plan and then the pull with `--feed sip`, 2016-01-04
to 2026-05-15, under the job lock and detached: the next entry. Then step 2b reads the
files: the entry after it.

### The wider bench, step 2a: the pull on B (2026-12-03 UTC)

**Where this stands.** The goal is a first strategy that survives an honest test. Two
ideas read "no finding" because 500 names over nine years cannot see an edge of 1% to
2% a year, so the bench is being widened (direction board, P5). This entry is the bars
for every candidate name, fetched once. Nothing here is a result about any idea.

**What was run.** On the user's word ("okay we are merged and deployed"): PR #229,
merged as `f588b4a2a`, on A and B (both checkouts read). On B, under the job lock and
detached, `atp datasets build-bar-lookups --listed-companies
listed_companies_20261203T015730Z_4bb4a6bf --start 2016-01-04 --end 2026-05-15 --feed
sip`, first with `--plan`, then with `--enforce`.

| | |
|---|---|
| Lookups; lookup days; requests | 36,465; 2,631; 3,441 |
| Where the lookups came from (a lookup can have two) | the company list 30,052; the SEC's tickers of today 6,304; the index file 736 |
| Lookups that returned bars | 25,374 (10,138 of the 15,943 tickers) |
| Bars; of them with no volume | 43,254,993; 1,118,267 (2.6%) |
| Requests that failed; tickers asked again one at a time | 0; 0 |
| Time | 2,309 seconds (38 and a half minutes) |
| Peak memory of the job | 382 MiB (ceiling 3,055 MiB) |
| On disk | 3,443 files, 658 MiB (the plan 3.4 MiB) |
| Version | `bar_lookups_20261203T215643Z_5a0c5208`, content hash `7d427817...80c62c` |

**What it says.** The asking is done and need not be done again: every later step
reads these files. The rehearsal's sizes were right within a few percent (35,877
lookups and 41.7 million bars rehearsed; 36,465 and 43.3 million real), and the pull
was faster than the look's rate said (38 minutes, not 50). Three lookups in ten
returned nothing: file letters that are no one's ticker, and tickers the provider holds
no bars for.

**What it does not say.** Whose the bars are. An answer is what the provider holds
under some letters as of a day, and the design look showed that is not always one
company. Sorting that out is step 2b.

### The wider bench, step 2b: the securities, built and tried on the whole pull (2026-12-03 UTC)

**Where this stands.** Same goal, same bench. The pull (step 2a) is on B. This step
turns its answers into **securities**: one unbroken stretch of one share's trading
each, with who owned it. The tests cannot read the answers as they are, because one
answer can hold two companies. Built on the laptop and tried on B's real answers with
nothing written; the build itself on B followed the merge (the next entry). Nothing here is a result
about any idea: no price was printed and no return computed.

**What was built.** One command:
`atp datasets build-securities --bar-lookups <the pull's version id> (--plan | --enforce)`.
It asks nothing of anyone: it reads what the pull kept.

- **The arithmetic** (`universe/services/securities.py`, on arrays, reads no file):
  the cut, the count of traded bars in a window, a bar as one number (its day, close
  and volume mixed into 64 bits, so two bars are compared as two numbers), each
  piece's first traded bar of every month (pieces that share one are the pairs worth
  comparing, found in one sort and not by comparing all with all), and the grouping.
- **The build** (`application/services/securities_service.py`). It reads every answer
  once and holds of each kept piece only its days and one number a bar (13 bytes a
  bar), then reads again the answers it writes from. What is written: Parquet files of
  whole securities in number order, each row with the lookup it came from, and beside
  them a manifest: every security, the lookups that give it bars, its owners with
  their report days, the blocks two securities shared and what settled each, and the
  settings. Written whole or not at all (a build that fails removes its own folder);
  every file is read back and counted against the manifest before the version is
  registered. The content hash is of each security's bars and does not depend on how
  they are shared out between files.
- A built version survives a worker reset (`BUILT_RESEARCH_LIFECYCLES`).

**Two words.** The provider gives two kinds of answer, and the rules lean on telling
them apart. Asked about a ticker on a day it was in use, it returns one security's
whole life, through its changes of ticker: here a **line**. Asked on a day the ticker
was no one's, it returns every bar ever recorded under those letters, which can be two
companies end to end: here a **tape**. A lookup lands on such a day when a company's
last file under its old letters was filed after the ticker changed, or when the day is
before the provider's own record of names begins. A piece is counted a line when it
holds a traded bar on its own lookup day.

**The rules, as they now stand** (the settings are stored with what is built:
`cut_run` 21, `hole_days` 30, `inside` 20, `lead_days` 120, `slack_days` 400,
`agreement` 0.99):

1. *The cut.* An answer is cut where 21 bars running have no volume, and where 30
   calendar days running hold no bar. What lies between two cuts is a piece.
2. *The keeping.* A piece is a company's when 20 of its traded bars lie between 120
   days before the first report the company filed under that ticker and 400 days after
   the last. A ticker the SEC's list of today names for a company is that company's on
   the SEC's word: all its reports count. For a ticker of the index file, each stay in
   the index stands in for the reports.
3. *The making one.* Kept pieces that hold the same bar on 99% of the days both have
   are one security. Where two securities share only a block of days, the block stays
   with one, is taken out of the other, and the pair is listed with what settled it.
   Asked in this order: the security a line gives the days to, when only one side has
   such a line; the one whose company was filing reports on more of the days; the one
   that holds more bars; the lower number. A security left with too few bars for any
   owner is not made.

**Tests.** 53 new: 16 of the arithmetic, 30 of the build, 5 of the command, 1 of the
schema-version rule, 1 of the staged storage. Two made-up worlds hold each fault a rule
is for: the same shares under four lookups, a filler between two companies, letters
that are not a ticker, a company that took another's ticker, a ticker only the index
names; and, from the real answers, a tape that runs through another security's days,
two companies joined over days with no bar, a company that left a ticker another took.
The tests around the files touched (1,294) pass; lint and the type check are clean.

**How the rules were tried on B.** The build is not merged, so it could not be run
there as a job. The branch's source was copied to a folder of its own on B and laid
over the image's code, read-only, for one run at a time under the job lock: the
deployed checkout was not touched, nothing was written and nothing registered. Each run
read all 43.3 million bars and worked the securities out in memory in 51 to 55
seconds, at most 1,624 MiB (about 1,000 MiB before the check against the present
history). Four runs: two with the rules as first built, two with the rules as changed.

**What the first try showed, and what was changed.** (The data holds letters and company
numbers; the company names below are my reading of them.)

| Fault in the real answers | Seen | The change |
|---|---|---|
| Two companies of one ticker joined with no bar at all between them. The cut read only bars with no volume | 105 kept pieces held a hole of 30 days or more (90 of them a year or more), in 54 securities. `APC` asked today returns a company that ended in 2019 and one listed in 2026 | The cut is also made where 30 days running hold no bar |
| A company kept whoever took a ticker it had left, because any of its reports counted, under any ticker | L Brands, now `BBWI`, owned the `LB` bars of 2024 to 2026, another company's | The keeping reads the reports filed under the ticker looked up |
| A block two securities shared went, on a tie, to the lower number. A tape sits with the older company and so is numbered lower, and it took years out of living securities | 28 of 53 blocks were ties. The living Gannett lost 2019-11 to 2025-11 to a tape of `GCI` | A line's days stay with the line; then the reports; then the longer one |

**With the changed rules** (the third run; the fourth printed some tickers' answers
piece by piece, to check them):

| | |
|---|---|
| Lookups read; with bars; bars | 36,465; 25,374; 43,254,993 |
| Pieces; kept; left out | 27,166; 24,847; 2,319 |
| Securities | 9,198 (8,119 of them returned by more than one lookup) |
| Their bars; of them traded | 14,098,892; 13,846,321 |
| Trading in the pull's last week; ended before | 5,277; 3,921 |
| Of the 5,277, named by the SEC's list of today | 4,967 (4,965 by one company) |
| Returned by a line; by none | 8,340; 858 (778 of them ended) |
| Owned by one company; by several; by the index alone | 8,538; 655; 5 |
| Blocks two securities shared | 38 (53 before): 11 settled by a line, 17 by the reports, 10 by the bars held, none by the number. 12 are of 100 days or more; the other 26 are of 16 days or fewer |
| Bars taken out; left with too few to be a security | 11,830 (21,125 before); 1 group, 8 bars |
| Kept pieces with a hole the cut should have made | 0 (105 before) |

**The finish line: the present history's 734 tickers, found with the same bars.**

| | |
|---|---|
| Every traded bar found, in one security | 718 |
| Every traded bar found, in two securities | 7: `CHK` and `EXE` (one company under two tickers), `DO`, `ESV`, `MNK`, `SMCI`, `LB`. The shares stopped trading for months (a bankruptcy, a delisting) and each side is a security; `LB`'s two sides are two companies |
| One bar differs | 6 (`KO`, `MDT`, `NEM`, `PCG`, `PFE`, `PLTR`), all on 2022-03-08: the close is the same and the volume is not. The pull's three answers for `KO` agree with each other |
| The securities are right and the present history is not | `INFO`: from 2024-10-10 the history holds 396 bars of another company that took the ticker (after `INFO` left the index). The securities leave them out |
| Not found | `BRCM`, `PCP`: 19 bars each (both ended in January 2016), one short of the 20 the keeping asks |
| Traded bars of the history found | 1,700,075 of 1,700,515 (99.974%) |

So 725 of 734 with every bar, 6 with one bar's volume changed at the provider, 1 where
the old history is the one at fault, and 2 too short to keep.

**What it does not say.**

- *Whose a security is* is settled where the SEC's list of today names it: 4,967. For
  the 3,921 that ended and the 310 living ones not named, the owner is the company
  whose files carried those letters while it traded. That is a guess the manifest
  marks and does not prove: 537 of them (401 ended, 136 living) have a year or more of
  traded bars outside every owner's reports. Two kinds were seen, and which is which
  is my reading of the tickers, not checked against a source. A company that went on
  trading after it stopped filing with the SEC (true: `OZRK`, a bank). And letters
  that are another security's ticker (false: `CHI` and `EEM` are funds' tickers, kept
  here for companies that filed under those letters for a few months of 2015). Who
  counts on the bench is step 2c's choice, and these marks are what it has to choose
  with.
- A company whose reports under a ticker ended in 2015, before the bars begin, can
  still keep whoever traded under those letters in early 2016, through the 400 days
  (seen: the first Gannett's number on the later Gannett's `GCI`).
- Two companies joined with no gap inside one line cannot be seen: no rule reads a
  price. A block is found only if it holds a month's first traded bar of both.
- One company can be two securities, where its shares stopped trading for a month or
  more. No return is worked out across the stop, by design.
- Of the 26 short blocks nearly all are chance: two blank-cheque companies' units
  with the same close and volume on a day here and there. (One is real: 11 days
  running before a spin-off took its parent's ticker `DLPH`.) About 110 bars in all
  are taken out of one security of each pair.
- Nothing about any idea.

**Decided, mine.** The hole at 30 days (about the 21 sessions of the run). `BRCM` and
`PCP` stay out: the 20 bars are not lowered to pass a finish line by 38 bars. The
short chance blocks are left as they are: a rule to spare 110 bars is not worth a
rule.

**Found on the way.** (1) The line and the tape, above: the provider's answer depends
on whether the ticker was in use on the day asked, and file letters lag a change of
ticker, so the pull holds both kinds. (2) The filler of no-volume bars is not always
there; sometimes the days are simply missing. (3) The present history holds another
company's bars under `INFO` from 2024-10. They lie after its member days. (4) The
provider's volume for 2022-03-08 is not what the present history holds, for 6 of 734
tickers. (5) Reading every file back before sealing caught a real fault while the
build was written (a second call overwrote which bars a piece gives); the type check
caught another in the second pass (a new argument named like a local).

**Next (as written then; done since).** The commit and the PR on the user's word: PR
#230. After the merge, on B: the plan, then the build, and the finish line counted
again on the written version: the next entry. Then step 2c (the ranks to 3,000 and
the adjusted history).

### The wider bench, step 2b: the securities on B (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench. Step 2b is merged (PR #230, merge `9aa3fd09e`, on A and B since 00:29 UTC) and
its build ran on B. The bench now has its securities as a stored, registered table, not
only as a count worked out in memory. Nothing here is a result about any idea: no price
was printed and no return computed.

**What ran.** `run_securities_build.sh 9aa3fd09e bar_lookups_20261203T215643Z_5a0c5208`,
detached, under the job lock: the plan (everything worked out and counted, nothing
written; 47 seconds, status planned), then the build (81 seconds, exit 0, status
created). It asked nothing of anyone.

| | |
|---|---|
| Version | `securities_20261204T022552Z_5cc69d52`, content hash `7139eb3f0c2746b9...ab310d552` |
| Made of | the pull `bar_lookups_20261203T215643Z_5a0c5208`, the company list `listed_companies_20261203T015730Z_4bb4a6bf`, the index file `sp500` |
| Settings, stored with it | `cut_run` 21, `hole_days` 30, `inside` 20, `lead_days` 120, `slack_days` 400, `agreement` 0.99 |
| Pieces | 27,166; kept 24,847; left out 2,319 |
| Securities | 9,198 (8,119 of several lookups; 655 of several companies; 5 the index's alone) |
| Bars | 14,098,892, of them traded 13,846,321; 2016-01-04 to 2026-05-15 |
| Shared blocks | 38: a line settled 11, the reports 17, the bars held 10, the number 0. 11,830 bars taken out; 1 group left out (8 bars) |
| Trading in the pull's last week | 5,277, of them named by the SEC's list of today 4,967 |
| With a line | 8,340 |
| On disk | 38 files (36 of bars, the manifest, the seal), 161 MiB |
| Memory | the highest of 18 samples was 976 MiB, of a ceiling of 3,055. The samples are five seconds apart and can miss the peak: the read-only tries measured 1,624 MiB at theirs |
| Result file | `artifacts/securities/build_20261204T022417Z.json`, sha256 `80da990332092fa7...`; run folder `~/rehearsals/securities_build_20261204T022417Z` |

Every count equals the third read-only try's (the entry above): the merged code made
what the branch's code made.

**The stored version, read again.** A sixth look (`look_securities_written.py`, the
deployed code, read-only, 15 seconds, 1,146 MiB at its peak) works nothing out again. It
reads the version's row, its manifest and its 36 files, and holds them against each
other:

- The manifest on disk has the sha256 the version's row records.
- The files hold 14,098,892 rows of 9,198 securities. Each security's rows lie
  together and in day order, in one file. Its bars, its traded bars, its first and its
  last day are the manifest's.
- The manifest says which lookup gives each security which bars (9,231 such givings).
  The files say the same, giving by giving.
- The content hash, worked out again from the files by a new process, is the
  registered one.
- No fault of any kind.

**The finish line on the written version: the same.** The present history's 734
tickers (`daily_history_20261130T020905Z_42a94959`), each traded bar looked for by its
day, close and volume:

| | |
|---|---|
| Every traded bar found, in one security | 718 |
| Every traded bar found, in two securities | 7 (`CHK`, `EXE`, `DO`, `ESV`, `MNK`, `SMCI`, `LB`) |
| One bar differs, 2022-03-08 | 6 (`KO`, `MDT`, `NEM`, `PCG`, `PFE`, `PLTR`) |
| The present history is the one at fault | `INFO` (396 bars of another company from 2024-10-10) |
| Not found | `BRCM`, `PCP` (19 bars each) |
| Traded bars found | 1,700,075 of 1,700,515 (99.974%) |

The reasons are in the entry above; nothing moved. One count more: 25 securities each
hold two of the history's tickers whole. The look does not list them. A share that
changed its ticker would read so, since the present history keeps it under both; that
is my reading, not checked name by name.

**What it does not say.** What the entry above lists still holds, first of all whose a
security is where the SEC's list of today does not name it (4,231 of 9,198, of them
537 marked doubtful). And one thing more: these bars are as traded. A split is still a
fall in the close here. The adjusted history the tests read is step 2c's.

**Next.** Step 2c: who is in on a date (each security's rank by a day's trading, month
by month) and prices adjusted for splits and dividends. It opens with a design look:
the next entry.

### The wider bench, step 2c: the design look (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench. The securities are on B (the entry above). Step 2c gives them the two things a
test needs: who is in on a date, and prices adjusted for splits and dividends. Before
any of it is built, two read-only looks on B tried the outline on the stored
securities. Nothing was written or registered. No price was printed and no return
computed: a day's move was only held against a threshold and counted, as the daily
history's own report does.

**The first look: what the ranks would hold** (`look_ranks.py`; 22 seconds, 1,883 MiB;
it asked nothing of anyone). The rank is the design's: on each month's first session,
every security by its middle day's trading in dollars (close times volume, as traded)
over the three calendar months before.

*Rank days.* 122, from 2016-04-01 to 2026-05-01. A window holds 59 to 65 sessions.

*How many have a rank, and what they trade on their middle day.*

| Rank day | With a rank | $1M or more | $5M or more | $25M or more | $100M or more |
|---|---|---|---|---|---|
| 2016-04-01 | 4,941 | 3,164 | 2,246 | 1,201 | 470 |
| 2019-01-02 | 5,013 | 3,314 | 2,419 | 1,330 | 562 |
| 2022-01-03 | 6,167 | 4,098 | 2,915 | 1,561 | 650 |
| 2024-01-02 | 5,661 | 3,288 | 2,426 | 1,371 | 574 |
| 2026-05-01 | 5,278 | 3,624 | 2,837 | 1,874 | 950 |

On each of the twelve days looked at (these five and seven more Januaries) rank 3,000
trades between $1M and $5M on its middle day, and rank 1,000 between $25M and $100M.

*The index agrees.* The S&P 500's members on a rank day, each found by the bar the
present history holds for it the session before:

| | On the twelve days |
|---|---|
| Members found | 493 to 505 |
| Of them in the top 1,000 | 490 to 503 |
| Of them not in the top 1,500 | 0 to 2: `NWS`, a second class of shares, on eleven of the days, and `APTV` on one |
| Of them with no rank | 0, but for one member on 2018-01-02 |
| Of them in the top 500 | 343 to 397 |

The members not found are the present history's own gaps (below, "Found on the way").
The last row says the 500 most traded are not the S&P 500: a quarter of the index and
more trades less than the 500th most traded security.

*Ever ranked in.* The top 500: 1,214 securities. The top 1,000: 2,293. The top 1,500:
3,326. The top 2,000: 4,209. The top 3,000: 6,024.

*In and out.* In a middle month 31 securities come into the top 1,000 and 31 go out
(most: 57), and a name has 2.11 stays. With a margin (in at 1,000, out only below
1,200) a name has 1.33 stays and 1,102 are in on a middle day. For the top 3,000: 54 a
month, 1.66 stays; with the margin 1.15 stays and 3,298 in.

*Two ways to take the middle.* Over every session of the window (a day with no bar is
a day of nothing traded), or over the security's own bars. On four days looked at, 13
to 82 of the top 3,000 are in by their own bars and not by every session, and 11 to 78
of those have bars on half the window or less: new listings.

*A ticker is not a name.* Among the 6,024 ever in the top 3,000, 125 tickers name two
securities or more (`ADT`, `BBBY`, `BTU`, `CZR`, `DD` among them).

**What the marks mean, seen on the names.** The top 3,000 on 2026-05-01. Which company
is behind a ticker is my reading, not checked against a source.

| Mark | In the top 3,000 | Who they are |
|---|---|---|
| Several companies | 301 (115 of them in the top 1,000) | Mostly a large company and a forerunner or a subsidiary that filed under the same letters: `META`, `AVGO`, `GOOG`, `GS`, `WFC`, `HD`, `DIS`, `NEE`. The security is right; the dates need one of the numbers chosen (piece 3) |
| A year or more of traded bars outside every owner's reports | 254 | Mostly foreign companies, whose reports in the SEC's data begin late: `TSM`, `NVO`, `SAP`, `BP`, `AZN`, `NVS`. And a few funds whose letters a company's files once carried: `EEM`, `EWT`, `PSLV` |
| Not named by the SEC's list of today | 143 | The next paragraph |
| No line | 6 | |
| Industry code 6770, a blank cheque | 19 | Companies that merged into one and kept the code (`RGTI`, `CLSK`, `ACHR`), not shells |
| Industry code 6221, commodity contracts | 44 (16 in the top 1,000) | The design expected these: a trust that holds gold files reports too. Their tickers were not printed |

**The SEC's list of today cannot say who is in.** Of the 5,277 securities trading in
the pull's last week, 310 are not named by it. For 308 of them the pull took none of
their tickers from today's list: the list of December 2026 has no such ticker for a
company of ours. 176 of the 308 have 2,000 traded bars or more (`AVB`, `BK`, `EA`,
`EQR` among them). The pull ends 2026-05-15 and the list is seven months younger: a
company bought, merged or renamed since then is not on it (my reading; not checked
name by name). So the mark is knowledge from after the window. Asked who is in, it
would answer with those that lasted until December: survivors only. It stays what it
was made for, the SEC's word on *which company* a living security is. It is never
asked whether a security *counts*.

**The second look: how adjusted prices come back** (`look_adjusted_sample.py`; 87
seconds, 818 MiB). One seeded sample (seed 20261204) of 360 securities of 250 bars or
more: 100 that hold a ticker of the present history, 120 living with a line, 80 ended
with a line, and 60 with no line (known from a tape only). Asked of the provider: the
adjusted bars of the 360 lookups that give them their bars, 2016-01-04 to 2026-05-15.
The **factor** below is the adjusted close over the close as traded: flat, with a step
on a split, a dividend or a spin-off.

| | |
|---|---|
| The asking | 130 requests, none failed; 657,665 bars in 77 seconds; none dated in the holdout |
| Stored bars with no adjusted bar the same day | 0 of 629,475 |
| Against the present history (100 securities, 243,745 days) | The close as traded is the same on every day. The adjusted close is the same on every day for 93, the same but for one factor over all days for 7, different for none |
| Steps of the factor of a quarter or more in a day | 101. In 58 the adjusted price moves under a tenth (a split, taken out). In 42 both prices move. In 1 the price as traded stands still: `APRE`, 2023-02-13, not looked into |
| The 60 known from a tape only | No day missing; no step with the price as traded standing still |
| Securities whose factor is not one on their last day | 129 of 360 |

*What the last row means.* The provider restates for every action it knows of on the
day it is asked, those after the window's end included: a dividend paid in the autumn
of 2026 lowers every adjusted close before it by one factor. No return changes. But
the level then depends on the day of asking, and it carries a number from after the
window. That is my reading of why 7 of the 100 differ from the present history by one
factor: it was asked three days earlier.

**Decided, mine (the design of step 2c; the settings are stored with what is built).**

1. *The rank*, as tried: each month's first session, the three calendar months before,
   the middle over every session. A new listing gets a rank once it has traded on more
   than half of a window (*at the build: on half, when the window holds an even number
   of sessions*). Stored for every security that has a rank, not only to 3,000,
   with the middle itself and the bars the window held. Any N, a margin to go out and
   who is counted can then be read off the stored ranks.
2. *An owner then.* Beside each rank: whether a company was filing reports around that
   day (the keeping's own window: 120 days before its first report under the ticker to
   400 after its last). It reads that day's neighbourhood only, so it can be asked who
   is in where the list of today cannot. A fund kept for letters a company used in 2015
   has no owner from 2017 on. *Not built (2026-12-04, at the build): the entry "the
   ranks, built" says why.*
3. *Adjusted bars for every security*, not only for those ever ranked in: 9,029 lookups
   on 1,325 lookup days, about a quarter of an hour by the sample's rate (my estimate).
   No rank then decides whom to ask.
4. *Restated to the security's own last day.* The adjusted close and the adjusted
   volume are divided through so that on a security's last day they equal the ones as
   traded. Nothing dated after the window is then in the table, and asking on another
   day gives the same table. Every return is the provider's. The present history keeps
   the provider's level; this one will not.
5. *A name of its own* for each security.
6. *Step 2c is split in two.* 2c: the ranks and the adjusted bars, for every security.
   2d: a bench the tests read: for a rule, a daily history of the kind they read and
   its members by date. A history of all 14 million bars in one table would not fit a
   test's memory on B; the top 1,000 is 2,293 securities. Who counts is chosen there,
   with the user, and not in what 2c stores.

**What it does not say.** The second look is a sample: 360 of 9,198 securities. The 32
securities made of two lookups end to end were not looked for in it: how their two
factors join is the build's to show. The companies behind the tickers are my reading.
Nothing about any idea.

**Found on the way.** The present history has no row for two of the index's tickers
(`CCEP`, `DOW`) and holds `SNDK` only from 2025-02-13. Eight index tickers have two
member stays in the window, and each was looked up once, on its last member day. The
securities hold a `DOW` that ranks 237th on the last rank day.

**Next.** Step 2c is built in two parts. First the asking: the pull of adjusted bars
(the next entry). Then the making, tried on the real answers before it is committed:
the ranks, and the adjusted pair laid beside the bars as traded.

### The wider bench, step 2c: the pull of adjusted bars, built (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench. The design look (the entry above) settled step 2c. It is built in two parts, as
steps 2a and 2b were: first the asking, then the making. This is the asking: the
adjusted bars of the lookups the securities are made of. Built and tested on the
laptop. It ran on B after the merge (PR #231): the entry after this one. Nothing here
is a result about any idea.

**What was built.** A second mode of the pull's command, not a new command:
`atp datasets build-bar-lookups --adjusted-for <securities version id> --feed sip (--plan | --enforce)`.

- *What it asks.* The lookups that give the securities their bars (each a ticker and
  the day it was looked up on), with prices adjusted for splits, dividends and
  spin-offs, over the securities' own window. It asks nothing of the SEC.
- *How.* As step 2a asks: a plan written before the first request, one file a request,
  a build that stopped goes on where it stopped, a request that fails is asked again
  one ticker at a time, five failed in a row stop the asking, every file is read back
  before the version is registered, and nothing from the holdout is asked.
- *What it does not do.* It keeps each answer as it came and judges nothing. Laying the
  answers beside the bars as traded, and restating them to each security's last day, is
  the next build.

| File | What changed |
|---|---|
| `application/services/securities_loader.py` (new) | Reads a registered securities version: its manifest, checked against the fingerprint it was registered with |
| `application/services/bar_lookups_service.py` | `build_adjusted`. What both pulls do after their plan is one function. Each pull says which unfinished plan on disk is its own |
| `contracts/runtime/bar_lookups.py` | A plan says how its prices are restated and of which securities. A plan written before has neither, and reads as bars as traded: the pull on B loads as it did |
| `universe/services/bar_lookups.py` | `securities_lookups`: the list asked |
| `application/services/securities_service.py` | Refuses bar lookups that hold restated prices |
| `cli/commands/datasets.py` | `--adjusted-for` |

**Three guards, each with a test.**

1. *Neither pull goes on from the other's parts.* A build goes on from an unfinished
   plan it finds on disk. A plan of adjusted bars is never taken for one of bars as
   traded with the same list, window and feed, nor the other way round.
2. *The feed is the securities' own.* Asked from another feed than the bars as traded
   came from, the build is refused and nothing is asked: a close differs between feeds,
   and laid beside the other it would show steps no split made.
3. *Securities are not made of adjusted bars.* The securities build refuses a pull of
   restated prices: two lookups of one security agree bar for bar only as traded.

**Tests.** 17 new: 13 on the pull of adjusted bars and on the loader, 2 on the command,
1 on the list asked, 1 on the pull as traded saying what it is. The tests around the
files touched pass (2,531). ruff, format and mypy are clean.

**The plan, counted on B** (2026-12-04 03:02 UTC; read-only, the branch's code laid
over the image's, 6 seconds; a plan asks no one and writes nothing):

| What | Count |
|---|---|
| Lookups that give a security bars (the manifest's) | 9,231 |
| Each once: the lookups asked | 9,029, of 8,833 tickers |
| Lookup days | 1,325 (621 of one lookup; the last day, 2026-05-15, holds 5,092) |
| Requests | 1,533 |
| Asked that the first pull did not ask | 0 |
| The first pull's lookups not asked again | 27,436 of 36,465 |

The build's own plan says the same three counts, the window 2016-01-04 to 2026-05-15,
the index and the company list of the securities. Asked with feed `iex` it is refused.
The registered pull reads under the new contract as bars as traded, and a plan of bars
as traded finds no unfinished version to go on from. After the look: one bar lookups
version registered and one on disk, as before.

*How long the pull will take* (my estimate): about a quarter of an hour. The first
pull made 3,441 requests for 43.3 million bars in 2,309 seconds; at its pace a request
that is 17 minutes, at its pace a bar 13.

**What it does not say.** This code has asked the provider nothing yet: the plan was
counted on the real securities, the asking was not rehearsed at the real size. The
asking is step 2a's, which was rehearsed and then ran on B with no request failed;
what is new is the list asked and one word of the request, and both are tested.

**Next.** On the user's word: the commit and the PR. After the merge, on B: the plan,
then the pull. Then the second build of step 2c, tried on the real answers before it
is committed: the ranks, and the bars as traded with the adjusted pair beside them,
restated to each security's last day.

*Since (2026-12-04 UTC).* Committed, merged as PR #231 (`eb010e1d1`) and run on B with no
request failed: the next entry.

### The wider bench, step 2c: the adjusted bars on B, and what they hold (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench: more names in the same years, so that a test can see an edge of one or two
percent a year. The pull of adjusted bars (the entry above) was merged as PR #231
(`eb010e1d1`), on B at 03:49 UTC and on A at 03:50, and then ran on B. This entry is the
run, the reading back of what it wrote, and what the answers hold. Nothing here is a
result about any idea: no return was computed and no price printed.

**The run** (under the job lock; `run_adjusted_bars_build.sh`; the pull's own record is
`artifacts/bar_lookups/adjusted_build_20261204T035203Z.json`, sha256 `e759f5544b50eeb2`):

| What | Count |
|---|---|
| The plan | 9 seconds: 9,029 lookups on 1,325 lookup days, 1,533 requests, as the read-only try counted |
| The pull | 782 seconds (03:52:12 to 04:05:14 UTC): 1,533 requests, none failed, none asked one ticker at a time |
| What came back | Bars for 9,029 of 9,029 lookups (8,833 tickers): 14,487,907 bars, 586,551 of them with no volume |
| Version | `bar_lookups_20261204T035219Z_7961e7ed`: price basis adjusted, of `securities_20261204T022552Z_5cc69d52`, feed sip, 2016-01-04 to 2026-05-15, content hash `e8433ad9...5ec1fa` |
| Memory and disk | The job's memory peaked at 407 MiB; disk free 12,522 MiB before, 12,305 after |

My estimate was a quarter of an hour; it took 13 minutes.

**Read back** (`look_adjusted_written.py`, sha256 `8d19f22611ac8ed4`; the deployed code;
22 seconds, 1,702 MiB; on B `~/rehearsals/adjusted_written_look_20261204T040603Z`):

1. *The version is whole.* The plan on disk is the registered one. 1,533 files,
   14,487,907 rows: the registered count. The content hash worked out again from the
   files is the registered one. No row dated in the holdout; no ticker, lookup day and
   day held twice; no close of zero or less; no lookup without a bar.
2. *Every bar of the securities has its adjusted bar*: none missing of 14,098,892, in
   9,198 securities.
3. *The factor* (the adjusted close over the close as traded) is one on a security's
   last day for 6,468 securities and one on every day for 4,000; 4,266 have no step. Of
   2,852 big steps (the factor moves by a quarter or more), on 1,575 the adjusted close
   moves by under a tenth (a split taken out), on 78, in 64 securities, the close as
   traded moves by under a tenth (suspect: a step no price shows), and on the rest both
   move by a tenth or more (not sorted).
4. *The adjusted volume loses days.* 92,489 traded bars have an adjusted volume of zero
   (my reading: a count restated for a split and rounded to whole shares). The screens
   read the adjusted volume (`history_screen_service.py`), and to them such a day is a
   day not traded. The wider history cannot carry this column as it came.
5. *Securities given their bars by two lookups: 33.* The two lookups' factors meet at
   the join for 9 and do not for 24. All 33 have a day both lookups answered for; on it
   the two adjusted closes are the same for 14.
6. *Against the present history* (734 tickers; `BRCM` and `PCP` are in no security, as
   before): 1,700,075 of 1,700,515 traded bars found, each with an adjusted bar. The
   adjusted close is the same on every day for 675 tickers, the same but for one factor
   for 41, and **not the same for 16**. The design look's sample of 100 held none of
   the 16.

**Why the 16 differ** (four more looks, read-only, the deployed code, 7 to 22 seconds
each: `look_adjusted_renamed.py` `72bd588b65479f2a`, `look_factor_steps.py`
`b84a8bdcdf1c1e2e`, `look_shared_letters.py` `cda20621f83f0260`,
`look_two_loose_ends.py` `49376ac8053a6c1f`). All 16 are tickers of companies that
changed ticker. The present history asked such a company under the ticker of its member
days. The securities asked it once, under the lookup that gives it its bars, mostly
today's ticker. So the same shares were asked under two tickers, and the two answers
can be laid side by side.

**Asked under a ticker, the provider restates the prices for the dividends and splits
filed under those letters, whichever company held them on the day.** This is the fault
the dividend dates met on 2026-12-01 ("The dividend dates table, built on B", point 7:
DOC 33, COR 21, IR 11, DD 7, FI 7, FB 3, BBT 2). Here both companies of a pair are
securities, and it shows exactly. A step is a day the factor changes.

| Asked as | The shares | Steps | Of them, the steps of the other security under those letters |
|---|---|---|---|
| `VAL` as of 2026-05-15 (security #3150, which ends 2020-08-14) | the history's `ESV` | 19 | 5 of the 6 steps of #8611 (`VAL` as of 2017-05-31); the sixth falls on a step of its own (2016-03-03) |
| `ESV` as of 2016-03-29 (the history) | the same | 14 | none: these are the other 14 of the 19 |
| `COR` as of 2026-05-15 (#39) | the history's `ABC` | 66 | 24, 2016-03-29 to 2021-12-01: those of #2172 (`COR`, which ends 2021-12-27) |
| `ABC` as of 2023-08-29 (the history) | the same | 42 | none |
| `DOC` as of 2026-05-15 (#2716) | the history's `HCP` and `PEAK` | 84 | 33, 2016-01-13 to 2024-01-02: those of #2715 (`DOC`, which ends 2024-02-29) |
| `HCP` as of 2019-11-04, `PEAK` as of 2024-03-03 (the history) | the same | 51 each | none |
| `DD` as of 2026-05-15 (#2561) | the history's `DWDP` | 51 | 7, 2016-02-10 to 2017-07-27: those of #2560 (`DD`, which ends 2017-08-31), one of them on a step of its own |
| `DWDP` as of 2019-06-02 (the history) | the same | 44 | none |

So the fault is in the answer under the letters two companies used, and the answer
under the other ticker is free of it. It runs both ways in time. The four above took in
an earlier holder's steps. In the history, three old tickers took in steps their
company's answer under another ticker lacks: `FI` seven (2016-03-03 to 2017-08-29, the
dividend dates entry's seven), `BBT` two (2025-11-10, 2026-05-15) and one of another
size (2026-02-13), `FB` three (2025-09-24, 2025-12-24, 2026-03-25). For these three the
other holder was not looked for among the securities: that the steps are another
company's is my reading (for `BBT` and `FB`, letters taken up again after the renaming).

The 16, by what differs:

| What differs | Tickers of the history | Which answer has the fault |
|---|---|---|
| The securities' answer carries the steps of an earlier holder of today's letters | ABC, HCP, PEAK, DWDP, ESV (four securities: #39, #2716, #2561, #3150) | The securities' |
| The history's answer carries steps under its own letters that the company's answer under another ticker lacks | FI, BBT, FB | The history's (my reading) |
| The history's answer lacks one or two steps in the year before the renaming that the answer under the new ticker has | ANTM (2022-06-09), CTL (2020-08-28), WLTW (2021-12-30), RE (2023-03-15), COG (2021-05-12, 2021-08-11), ADS (2022-02-10), FBHS (2022-11-23) | The history's (my reading: for the five whose days were listed, the missing step sits on the company's own quarterly days) |
| No step: the two answers lie apart by under a thousandth on every day, as two roundings of one series do | CAM (62 days) | Neither |

Three smaller things, not looked into: `DWDP` lacks a big step on 2019-06-03, the day
of its renaming, that `DD` has; `HCP` and `PEAK` have two steps of different sizes
(2019-08-02, 2019-11-01); `COG` has one step (2016-08-08) that `CTRA` lacks. The second
look's own measure named 14 of the 16: it laid `ESV` beside the later of the two
securities its bars are in (which has no step), and `CAM` has no step.

**The same count on the whole pull** (`look_shared_letters.py`). Of 8,833 tickers that
give bars, 344 give them to two securities or more. 56 pairs of securities have bars
under the same letters on the same days (51 of them for 90 days or more): 112
securities, 10 in the index file, 76 of 1,000 traded bars or more. In 28 of the 56
pairs both factors step on the same day: 349 such days, 9 of them a step of a twentieth
or more; 56 securities, 5 in the index file, 40 of 1,000 traded bars or more. The pairs
with most such days: `B` 35, `CWBC` 33, `DOC` 33, `HR` 30, `RPT` 29, `COR` 24, `DCOM`
20, `ACT` 17, `BBBY` 16, `WES` 13, `SPB` 10. In each of the four pairs looked at
closely the later holder's series carries the earlier holder's steps, and the earlier
holder's has only its own. All the factor's steps: 92,524, in 4,903 securities.

What that count cannot see: a holder of the letters that is not one of the securities
(a fund, a company outside the list), and letters taken up after a security's last
lookup. A pair with one or two such days may be chance: two companies do pay on the
same day (`VAL`, 2016-03-03).

**What it means for the wider history.**

1. *The adjusted pair cannot be the provider's answer laid beside the bars as traded
   and restated.* On the bench of 500 the member days and the leave-out list kept these
   steps out of the tests. On a bench cut by rank a security is in whenever it trades
   enough: `COR`'s 24 false steps, one a quarter for six years, would all be read.
2. *It can be told with what is stored.* Where both holders of the letters are
   securities, the false steps of one are the own steps of the other, on known days. A
   big step can be held against the price as traded. Where a second lookup of the same
   shares exists under letters no one else held, its answer is a second opinion.
3. *The adjusted volume is not carried as it came* (point 4 above).
4. *The finish line of step 2c is read with it.* "The same adjusted closes as the
   present history" holds for 716 of 732 tickers. For the 16 the question is which of
   two answers is right: for 5 the fault is in the securities' answer, for 10 in the
   history's (my reading), and one is rounding.

**Decided, mine.** The making of step 2c is built in two parts and not one. The ranks
first: they read bars as traded only, and nothing above touches them (the next entry).
Then the adjusted pair, whose design is a look of its own on these answers: how a
security's own steps are told from another's, what is done with a step that cannot be
told, how the two lookups of a joined security are joined, and how volume is carried.
Whether a security with a step that cannot be judged counts on a bench is part of who
counts (step 2d, the user's).

**What it does not say.** How the provider keeps its records: the rule in bold is read
off these pairs and fits every case seen; the provider was not asked. Which companies
the other holders are, beyond their being other securities. How many securities carry
false steps in all: the 28 pairs are those the stored answers can show. Nothing about
the 24 joins that do not meet. Nothing about any idea: the two ideas already run read
the present history by its member days and with its leave-out list, and nothing here
reopens them.

**Found on the way.** The present history's `ESV` (asked as of 2016-03-29) holds bars to
2026-05-15: the shares that stopped trading on 2020-08-14 and the ones listed on
2021-05-03, under one name. The securities hold them as two (#3150, #8612).

**Next.** The ranks (the next entry). Then the design look of the adjusted pair.

### The wider bench, step 2c: the ranks, built and worked out on the real securities (2026-12-04 UTC)

**Where this stands.** Same goal, same bench. A bench is "the N most traded securities
on each date". This build makes the table that sentence is read off: every security's
rank on every month's first session. Built and tested on the laptop, on
`research/wider-bench-security-ranks`, and worked out on B's securities by a read-only
try. Written on B after the merge (PR #232): the next entry. Nothing here is a result
about any idea.

**What was built.**
`atp datasets build-security-ranks --securities <securities version id> (--plan | --enforce)`.

- *The rule*, the design look's: on the first session of each calendar month, every
  security is ranked by its middle day's trading in dollars (the median of close times
  volume, as traded) over the sessions of the three calendar months before. The rank
  day's own bar is not read. A session with no bar counts as nothing traded. Rank 1 is
  the largest; of two equal, the lower security id comes first.
- *What is stored.* One row for each security that has a rank on a rank day: the day,
  the security, the rank, the middle itself, the window's sessions, and how many of
  them hold a bar of the security, and a bar with volume. Every rank, not the first few
  thousand.
- *How.* Nothing is asked of anyone. The bars are held against the securities' manifest
  before a rank is worked out: the count, each bar of a security the manifest names, no
  security with two bars of one day. The table is written whole, read back from disk
  with its content hash, and then registered. A second build of the same securities
  writes nothing. Securities that end in the holdout are refused.

| File | What it holds |
|---|---|
| `universe/services/security_ranks.py` (new) | The arithmetic alone: the rank days and their windows, the middles, the ranks |
| `application/services/security_ranks_service.py` (new) | Reads the securities, works the ranks out, writes, reads back, registers |
| `contracts/runtime/security_ranks.py` (new) | The build's result and its counts |
| `storage/parquet/schemas.py`, `storage/parquet/datasets.py`, `storage/parquet/repositories/parquet_security_ranks_repository.py` (new) | The table's columns, its place on disk, its reader |
| `contracts/validators/dataset_version.py`, `application/services/worker_state_reset_service.py` | The registry's check and the worker's reset know the dataset |
| `cli/commands/datasets.py` | The command |

**Changed from the design look, mine.**

1. *No mark of an owner beside a rank.* The design said: beside each rank, whether a
   company was filing reports around that day. It is not built. It can be worked out
   from the securities' manifest (the owners and their report days) when a bench is
   cut, so nothing is lost. What it should mean is part of who counts, which is step
   2d's and the user's. And as designed it had two leans a rank should not carry: it
   counted a company from 120 days before its first report, so a day's row would have
   read a report not yet filed; and some owners are known only from the SEC's list of
   today.
2. *"More than half" is "half" in an even window.* The middle of an even number of days
   is the mean of the two middle ones, so a security that traded on just half of a
   window's sessions has a rank: 426 of 653,096 rows on B, none on fewer than half; 54
   of the 122 windows are even. Such a row sits at the bottom of the ranks, where no
   bench is cut. Kept as the plain median, said so in the code and held by a test.

**Tests.** 31 new: 8 on the arithmetic; 16 on the build (a small world's ranks worked
out again by hand, ties, bars without volume, two files, broken inputs, the content
hash, a second build that writes nothing); 6 on the command; 1 on the registry's check.
The tests around the files touched pass (2,562). ruff, format and mypy are clean.

**Worked out on B** (`look_ranks_plan.py`, sha256 `73568f7ca56d635c`; read-only, the
branch's code laid over the image's; 10 seconds, 1,092 MiB; on B
`~/rehearsals/ranks_plan_look_20261204T042201Z`). The build was asked for its plan: it
works every rank out and writes nothing.

| What | Count |
|---|---|
| Securities; bars read | 9,198; 14,098,892, the manifest's count |
| Sessions | 2,607, 2016-01-04 to 2026-05-15 |
| Rank days | 122, 2016-04-01 to 2026-05-01, one in each month |
| Sessions in a window | 59 to 65 |
| Ranks | 653,096; 4,859 to 6,209 on a day |
| Securities with a rank on some day; on none | 9,037; 161 |
| Rows with a bar on every session of the window | 642,560 (10,536 with fewer) |
| Content hash | `29af2197...acb0b938`, the same when worked out a second time |

*By another road.* Three rank days (2016-04-01, 2020-05-01, 2026-05-01) were worked out
again with a pandas table and the window taken by the calendar: the same securities in
the same order (4,941, 5,031 and 5,278 of them), the same middles to the last digit.
The design look's counts on the days it showed are the build's on those days.

*Who is at the top* (tickers only). 2016-04-01: AAPL, META, AMZN, EEM, MSFT, GOOGL.
2026-05-01: NVDA, TSLA, MU, MSFT, SNDK, AMZN. Of the first 500 on the three days 429,
400 and 355 are in the index file, and 96, 47 and 1 ended before the last day. `EEM` is
a fund: who counts is step 2d's.

**What it does not say.** Who counts on a bench (funds, foreign companies, shares with
no owner known): every security with a rank is in the table. Nothing about the adjusted
prices: the ranks read bars as traded. Nothing about any idea.

**Next.** On the user's word: the commit and the PR. After the merge, on B: the plan,
then the build, then a look that reads what was written. Then the design look of the
adjusted pair (the entry above). (Done: PR #232, and the two entries below.)

### The wider bench, step 2c: the ranks on B, and the order a file holds (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench. The ranks are on Box B: the table that "the N most traded securities on each
date" is read off. A look read it back and found one thing wrong, not in what the table
holds but in the order its file holds it. The reader is mended on
`research/wider-bench-ranks-on-b`, and the version on B stands as it is. Nothing here
is a result about any idea.

**The merge and the build.** PR #232 merged as `33fcaecf0` and deployed 2026-12-04
05:07 UTC (just after midnight in New York, outside the freeze; both boxes read back on
that commit). On B, `run_security_ranks_build.sh` (sha256 `8fb1789e52163680`) asked for
the plan, held its count of rank days against 122, and then built.

| What | Count |
|---|---|
| Version | `security_ranks_20261204T051200Z_26b51208` |
| Of the securities | `securities_20261204T022552Z_5cc69d52`: 9,198 securities, 14,098,892 bars |
| Rank days | 122, 2016-04-01 to 2026-05-01; windows of 59 to 65 sessions |
| Ranks | 653,096; 4,859 to 6,209 on a day; 9,037 securities ranked on some day, 161 on none |
| Content hash | `29af2197...acb0b938`, the read-only try's before the merge |
| Time; memory; disk | the plan 13 seconds, the build 12 (05:11:50 to 05:12:02 UTC); 773 MiB at the most; 8 MiB written |
| On B | `~/rehearsals/security_ranks_build_20261204T051137Z`; `artifacts/security_ranks/build_20261204T051137Z.json` |

**Read back** (`look_ranks_written.py`, sha256 `a672a720147c04fe`; the deployed code,
read-only; 9 seconds; on B `~/rehearsals/ranks_written_look_20261204T051303Z`).

- *The registry and the file.* One version, validated. The file's checksum, the row
  count and the content hash worked out again are the registered ones.
- *The table's shape.* 122 rank days, one in each month, none in the holdout. No empty
  cell; no security twice on a day; no middle of zero or less; none traded on fewer
  than half of its window's sessions; no row of a security the manifest lacks; none
  ranked before its first bar or more than 100 days after its last.
- *Worked out again* from the securities by the deployed code: the same rows, the same
  content hash, the same report. Two rank days by another road (pandas, the window by
  the calendar; 2022-04-01 with 6,209 ranks and 2017-05-01 with 4,859): the same
  securities in the same order, the same middles to the last digit.
- *A second build* would find these ranks stored and write nothing.

**What was wrong: the order of the rows in the file.** Two checks failed: "every day's
ranks run 1, 2, 3 ..." and "the same table cell for cell". A second look
(`look_ranks_order.py`, sha256 `111fdee55b1e6d03`; on B
`~/rehearsals/ranks_order_look_20261204T051420Z`) found why. The file holds 20 row
groups (19 of 32,768 rows and one of 30,504). Read from its first row to its last, the
order breaks once, at row 554,792: the last 98,304 rows (three row groups) are the rank
days 2016-10-03 to 2018-06-01, written after 2026-05-01. Put in rank day then rank
order, the stored rows are the worked-out rows cell for cell. Every row is there, some
in the wrong place.

*Why.* The shared writer (`storage/parquet/writer.py::write_table`) hands the table to
pyarrow's dataset writer (pyarrow 23.0.1 on B and on the laptop), which cuts a large
table into batches and writes them on several threads without keeping their order. A
table of one batch comes out in order, which is why no test saw it: the tests' tables
were small. The build's own check after writing could not see it either: it holds the
count and the content hash, and the content hash sorts the rows first on purpose. My
error: the build's code said the dataset stores the rank days one after another, and
nothing held that.

*Who else reads a file in its order.* Nothing reads the ranks yet (step 2d will). The
readers of the daily history, written by the same writer, were read through: each
sorts its rows or places them by search (`research/signal_screen/history.py`,
`research/event_test/dividend_dates.py`, the earnings dates' reader). None leans on
the file's order.

**The mend** (mine; new work, small: one reader, one docstring, two tests).
`ParquetSecurityRanksRepository.read_table` now returns the rows in rank day then rank
order, whatever order the file holds them in. A day's ranks run 1, 2, 3 with none
twice, so that order is one order. The other way was to make the shared writer keep
order (pyarrow has a setting for it). Not taken: eight builds write through it, the
live bars' ingestion on Box A among them, and a change there is not one to make for a
research table. The mend also makes the version on B read right as it stands: no
rebuild.

| File | What changed |
|---|---|
| `storage/parquet/repositories/parquet_security_ranks_repository.py` | The reader sorts; its docstring says why |
| `application/services/security_ranks_service.py` | One docstring: the order is the table's in memory, not the file's |
| `tests/application/services/test_security_ranks_service.py` | 2 new tests: a file whose rows lie out of order reads back in order; a table of 200,000 rows (several batches) reads back as it was worked out |

The two ranks test files pass (26). ruff, format and mypy are clean on the files
touched. *On B, read-only:* the same read-back look with the branch's code laid over
the image's (`~/rehearsals/ranks_written_fixed_look_20261204T051802Z`): both checks now
hold, every other line as before.

**What it does not say.** Nothing about who counts on a bench, nothing about adjusted
prices, nothing about any idea. The shared writer is as it was: a new table whose
reader leans on the file's order has to sort on reading, as this one does now.

**Afterwards (2026-12-04).** The mend merged as PR #233 (`fd2069a79`, 18:43 UTC), with
a cap on OpenTelemetry that CI needed through no change of ours (direction page, log).
The merge fell inside the deploy freeze: Box B took it (18:48 UTC); Box A stays on
`33fcaecf0` until the next deploy outside the freeze, and nothing of the PR is needed
there. The scratch copy of the code on B was removed and the look run again with the
deployed code alone (`~/rehearsals/ranks_written_deployed_look_20261204T185026Z`, 11
seconds, `ranks_written_deployed_look_out.txt`): every check true. The ranks are
closed. The design look of the adjusted pair is the next entry.

### The wider bench, step 2c: the design look of the adjusted pair (2026-12-04 UTC)

**Where this stands.** Same goal, same bench. The third part of step 2c lays a
security's adjusted prices beside its prices as traded, so that a test can read a
return that counts dividends and splits. The adjusted bars are on B, and they carry a
known fault: asked under a ticker, the provider restates prices for every dividend
filed under those letters, whichever company held them. This look asks what the build
has to do about it. Read-only: nothing asked of anyone, nothing written. Nothing here
is a result about any idea.

**Words.** The *factor* of a bar is its adjusted close over its close as traded. A
*step* is a day the factor changes by more than rounding allows. A step's *ratio* is
what it leaves of the price of the day before (just under one for a dividend); its
*amount* is what it takes off, in dollars. *The paying security* is the one whose
company paid; *the other* carries the step falsely.

**The look.** `look_adjusted_pair_design.py` (sha256 `ae8c700eda55cb9f`; the deployed
code; 30 seconds, 2.7 GiB; on B
`~/rehearsals/adjusted_pair_design_look_20261204T053238Z`). It was run four times as
its rule was tried and amended; the earlier outputs are kept beside the last. It prints
counts, tickers and days: no price, no return.

**1. A false step is the paying security's ratio.** 56 pairs of securities have bars
under the same letters on the same days; 28 of them step on a same day, on 349 days.
On 319 of the 349 the step is the same ratio in both; on 72 the same amount. So the
provider multiplies whatever it is asked for by the paying company's own ratio (its
dividend over its own price). The first try took the step out by its amount and was
wrong: 67 steps came out whole, 232 left something behind.

*Whose the letters are on a day.* The rule that fits: the letters are the security's
that was looked up earlier, up to its lookup day and on to its last bar when it
stopped trading before the other's lookup day; after that, the other's. With the
lookup day alone as the edge (the second try) one step stayed against the second
opinion below: COR on 2021-12-01, the earlier holder's last dividend, between its
lookup day (2021-10-29) and its last bar (2021-12-27). The last bar settles 26 of the
28 pairs. In the other two (ACT, GRI) the earlier security trades on; in both, the
shared days begin with the later security's first bar.

| By the rule | Steps |
|---|---|
| The paying security's steps on the shared days | 356 |
| Taken out of the other whole | 321 |
| Taken out, a step of the other's own left on that day | 28 |
| The other has no step that day | 7 |

**2. The repair against a second opinion.** The present history asked four of these
securities under another ticker, where the answer is free of the fault. The days the
two adjusted closes part, before the repair and after:

| Security | Against | As asked | Repaired |
|---|---|---|---|
| #39 COR | ABC | 24 | none |
| #2716 DOC | HCP | 33 | none |
| #2716 DOC | PEAK | 35 | 2: 2019-08-02, 2019-11-01 |
| #2561 DD | DWDP | 8 | 1: 2019-06-03 |
| #3150 VAL | ESV | 6 | none |

All 70 false steps are gone (24, 33, 7 and 6). The three days left are differences
already written down ("the adjusted bars on B, and what they hold", above): the
history's own two answers for one company part on the first two, and its DWDP answer
lacks the third. They are not this fault. VAL's 2016-03-03 is a day both securities
stepped: after the repair VAL agrees with ESV on it too.

**3. What the pairs cannot see.** A pair is two securities our data holds under the
same letters. A company that used the letters and was looked up only under a later
ticker is in no pair, and the security now asked under those letters carries its steps
all the same. A search for them (two securities with the same ratio on a same day, six
days or more, sharing no letters) does not answer: it names 2,946 pairs, and nearly
all are companies that go ex-dividend on the same days with like yields (banks,
property trusts, preferred shares of one issuer). It also finds only 9 of the 16 known
pairs with six such days (its filter for steps clear of rounding drops the others, my
reading). Read by eye, two in its list are the fault (my reading, from the names, held
against no record): all 21 steps of #7037 RBC lie on #7036 RRX's days at RRX's ratio
(RRX's company used the letters RBC until 2021), and #1048 BBT has 17 days at #1047
TFC's ratio (TFC's company was BBT until 2019). So 349 days is a floor. How far above
it the truth lies cannot be counted from the bars.

**4. The other three questions.**

- *Big steps no price shows* (the factor moves by a quarter or more, the close as
  traded by under a tenth): 75 in 61 securities (the earlier look's 78 in 64 counted
  joins of two lookups as steps). 12 are a real step on the wrong day (the price moves
  by it within five sessions: AIFU, AIRT, APRE, BHAT, GPUS, HK, IRCP, IX, THMO, LVO,
  MYSZ, SWI). 6 are on a step day of the other security under the letters (OSG, CIVI,
  GRI four times). 4 are CBIO's. 53 are none of these and not looked into.
- *Securities given their bars by two lookups*: 33. On the days both lookups answered,
  27 are a fixed ratio apart on every day, so one answer is the other times a number
  and the join is a rescaling. 6 are not (#963, #1668, #1704, #2742, #4978, #5184: the
  two answers part on 31 to 1,011 days). Not looked into.
- *The volume.* The provider restates volume for splits and not for dividends: across
  75,288 steps under 15% the volume is restated on 45; across 2,670 of 15% or more it
  is restated by the step, the other way, on 2,326 and not at all on 279. Its adjusted
  volume is zero on 92,489 bars that traded (whole shares after a large reverse split,
  my reading). The screens read adjusted volume, so the pair has to carry a volume that
  is never zero on a traded day.

**What this means for the build** (proposed, not built).

1. *Take a false step out by the paying security's ratio.* Shown right on every step
   that could be checked.
2. *Whose a step is cannot be read off the bars.* The pairs give a floor. What tells is
   the dividend record: its cash over the security's own close of the day before is the
   step's size when the dividend is the security's own, the test the dividend dates
   already use on the 500 (`research/event_test/dividend_dates.py`). A step that fits
   no record at the security's own price is not its own.
3. *So the records come first.* The dividend records of the wider bench are piece 3's
   pull, and piece 3 has the same question to answer for itself (whose date is this).
   Pulled first, one sorting of records to securities gives both the adjusted pair and
   the dates. **This moves a part of piece 3 before the third part of step 2c. The
   user chose it on 2026-12-04 ("Dividend records first").** The other way, not
   taken: build the pair now from the 28 pairs our data sees and leave the unseen
   ones in (RBC and BBT at the least) until the records come.
4. *Volume*: beside the volume as traded, a volume restated for the splits kept,
   worked out here and not rounded to whole shares.
5. *Joins*: rescale by the fixed ratio where there is one. The 6 without are for the
   build's own look, with the 12 steps on a wrong day and the 53 not looked into.

**What it does not say.** How many false steps there are beyond the 349 days. What the
53 big steps are. Nothing about any idea: on the 500 the member days and the leave-out
list kept this fault out of the tests already read, and nothing here reopens them. No
price was printed and no return worked out.

**Next.** The records first, by the user's choice: the design look of the pull of
dividend records for the wider bench (what the provider gives for a ticker's letters,
how many requests), then its build, as its own piece with its own design questions.
Then the adjusted pair and the dates from one sorting. Step 2d (a bench the tests
read; who counts is the user's) needs the ranks, which are done, and the adjusted
pair for its prices.

### The wider bench, the dividend records: the design look (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench. The design look of the adjusted pair ended on this: the bars cannot say whose a
step is, the dividend records can, and the user moved their pull up from piece 3
("Dividend records first"). This look asks two things: how to pull the records of some
nine thousand securities, and whether a record can do the job. Read-only: four looks on
B, about 80 requests of the provider (my count, at a thousand records to a request),
nothing written. Nothing here is a result about any idea.

**Words.** A *record* is one event the provider files under a ticker: a cash dividend,
a split, a merger, a change of name. Its *ex-date* is the first day the share trades
without the dividend; its *process date* is the day the provider processed it. The
*letters* are a ticker as a label: one company after another uses the same ones.

**The looks.** Each prints counts, tickers, days and field names: no price, no cash
amount, no return.

| Look | Script (sha256) | Code | Time, memory | On B |
|---|---|---|---|---|
| 19 | `look_dividend_records.py` (`9cf4fd2c76bbec4d`) | deployed (`fd2069a79`) | 11 s, 303 MiB | `~/rehearsals/dividend_records_look_20261204T185811Z` |
| 20 | `look_record_dates.py` (`18e46dd7ba141f5a`) | deployed | 4 s, 45 MiB | `~/rehearsals/record_dates_look_20261204T190456Z` |
| 21 | `look_record_end_hole.py` (`1c4c52d6844a11e3`) | deployed | 7 s, 243 MiB | `~/rehearsals/record_end_hole_look_20261204T190736Z` |
| 22 | `look_records_pull_dry.py` (`3aafc34f19f13bc4`) | the branch's, laid over read-only | 4 s, 238 MiB | `~/rehearsals/records_pull_dry_look_20261204T201823Z` |

Look 21 was run twice: the first stopped on a slip of its own (it read a row of the
registry after its session had closed) before anything was asked.

**1. Asked by date, with no ticker named, the provider returns every record.** March
2019: 3,054 records in one second and 4 requests (3,030 cash dividends under 3,027
tickers, 18 reverse splits, 4 forward splits, 2 stock dividends). The records of 13
tickers in that month are the same asked by date and asked by ticker (3 and 3). The
window of the securities is 125 months (2016-01-04 to 2026-05-15).

Asked by ticker, as the build for the 500 does (50 to a request), it would be 177
requests for the 8,833 tickers that give a security its bars and 304 for the 15,170
our data names at all, and it would still miss a company's dividends under any ticker
our data does not name. Asked by date nothing has to be known. The price: records of
tickers outside the bench come too. Of that month's 3,027 tickers 911 give a security
its bars, 56 are in the company list only and 2,060 are in neither (funds and other
paper, my reading; not checked). They are a few megabytes and are stored.

**2. The provider's changes of name cannot be the rule.** Asked for the whole window
with no ticker named: 3,422 records, but by year 2017: 2, 2018: 2, 2019: 53, 2020:
304, 2021: 576, 2022: 399, 2023: 500, 2024: 700, 2025: 670, 2026: 216. Thin before
2020. For the 13 tickers they say HCP > PEAK (2019-11-06), BBT > TFC (2019-12-09), RBC
> RRX (2021-10-05), ROLL > RBC (2022-09-26), ABC > COR (2023-08-30), PEAK > DOC
(2024-03-04) and BHLB > BBT (2025-09-02). That agrees with what the last look read by
eye (RBC, BBT), and it does not hold ESV > VAL or DWDP > DD. A help, not a rule.

**3. The rule that tells whose a dividend is.** A cash dividend's amount over a
security's own close of the day before equals that security's step on the ex-date when
the dividend is its own (the test the dividend dates of the 500 already use). Held
against the 14 securities that have bars under the 13 tickers, with an allowance for
the rounding of the adjusted closes:

| Letters | Records | The paying security | Carried falsely |
|---|---|---|---|
| RBC | 21 (2016-03 to 2021-03) | #7036 RRX: fits 21 of 21 | #7037 RBC: 21 steps, none fits |
| RRX | 21 (2021-07 on) | #7036 RRX: fits 20, 1 of another size (not looked into) | |
| BBT | 19 | #1047 TFC: fits 16 (to 2019-11), 1 of another size, 1 too small; #1048 BBT: fits 2 (from 2025-11) | #1048 BBT: 16 of another size, 1 too small |
| TFC | 25 | #1047 TFC: fits 25 of 25 | |
| COR | 34 | #2172 COR: fits 24 of 24 (to 2021-12-01); #39 COR: its own after | #39 COR: 21 of another size |
| ABC | 31 | #39 COR: fits 31 of 31 | |
| DOC | 50 | #2715 DOC: fits 33 of 33 (to 2024-01); #2716 DOC: fits 17 (from 2024-05) | #2716 DOC: 33 of another size |
| HCP | 16 | #2716 DOC: fits 16 of 16 | |
| PEAK | 19 | #2716 DOC: fits 19 of 19 | |
| DD | 34 | #2560 DD: fits 7 of 7 (to 2017-07); #2561 DD: fits 27 (from 2019-07) | #2561 DD: 7 of another size |
| DWDP | 7 | #2561 DD: fits 7 of 7 | |
| VAL | 6 | #8611 VAL: fits 6 of 6 | #3150 VAL: 6 of another size |
| ESV | 13 | #3150 VAL: all 13 too small to tell | |

So it sorts every known case, the two the pairs could not see among them: all 21
steps #7037 RBC has on those days are another company's, and 16 of #1048 BBT's.
Three limits, each seen here:

- *A record can fit two securities.* #39 COR fits 13 of the 34 records under COR, and
  only 10 of them are after the earlier holder's last bar: at least 3 of the earlier
  holder's dividends are, by chance, the same share of the later holder's price.
- *A record can fit a security that never had the letters.* Unrelated securities with
  the same ex-date fit 1 to 4 records here and there (#1047 TFC fits 3 of COR's).
- *A small dividend tells nothing.* ESV's 13 are a cent a share.

So the sorting is by stretches of the letters, not record by record, and only among
the securities that were looked up under that ticker: one security owns the letters
from a day to a day, and the many records of a stretch outvote a chance fit. That is
the next piece's design, with its own look.

One loose end closes: the two days the adjusted pair's repair left for #2716 against
PEAK (2019-08-02, 2019-11-01) are dividends filed under both HCP and PEAK (HCP's
records run to 2019-11-01, PEAK's start on 2019-08-02).

**4. The provider matches a window by the day it processed a record.** In four
windows asked with no ticker named, every record's process date is inside the window.
The ex-dates are not:

| Window asked | Cash dividends | Ex-date before the window | Processed on the ex-date |
|---|---|---|---|
| 2016-01-04 to 2016-01-31 | 1,062 | 0 | 1,062 |
| 2019-03 | 3,030 | 8 | 2,798 |
| 2023-06 | 4,434 | 1,431 | 3 |
| 2026-05-01 to 2026-05-15 | 1,997 | 788 | 21 |

Old records were processed on their ex-date; since about 2020 the process date trails
it. For tickers that give a security its bars, the share of a month's dividends
processed within so many days of the ex-date:

| Ex-date in | Records | 5 days | 10 | 20 | 30 | 45 | 60 | Longest |
|---|---|---|---|---|---|---|---|---|
| 2025-10 | 482 | 7% | 20% | 78% | 93% | 99% | 99% | 222 days |
| 2025-11 | 879 | 5% | 22% | 77% | 93% | 99% | 100% | 161 |
| 2025-12 | 1,130 | 11% | 23% | 79% | 93% | 98% | 98% | 133 |
| 2026-01 | 420 | 8% | 25% | 78% | 94% | 99% | 100% | 56 |
| 2026-02 | 789 | 8% | 24% | 80% | 93% | 99% | 100% | 63 |

(Over every ticker, funds among them, about half are processed within 5 days.) Now
and then a record is processed a day before its day: 0 to 2 of a month's here.

Inside the window that costs nothing: a later month's request returns the record, and
it is kept by its own day. At the window's end it does. With the later months in hand,
what a pull that stops on a last day would have missed (tickers of a security):

| Ex-date, days before the last day | Last day 2025-12-31: records | Processed after it | Last day 2026-02-13: records | Processed after it |
|---|---|---|---|---|
| 0 to 6 | 298 | 272 | 240 | 231 |
| 7 to 13 | 155 | 58 | 136 | 79 |
| 14 to 29 | 537 | 133 | 254 | 56 |
| 30 to 59 | 1,019 | 21 | 686 | 18 |
| All | 2,009 | 484 | 1,316 | 384 |
| Back by asking 30 days on | | 454 | | 366 |
| 60 days on | | 467 | | 380 |
| 90 days on | | 478 | | 384 |

**This is the loose end of 2026-12-01, with its cause.** The dividend dates of the 500
came back without records in the window's last weeks ("a window matched on a later
date of the record than its ex-date (which date: not checked)"). The date is the
process date. The stored table (`dividend_dates_20261201T070040Z_a9b6ea54`, 20,143
rows) shows it by month, confirmed and price only: 2026-03: 214 and 12; 2026-04: 67
and 14; 2026-05: 13 and 82; the nine months before, 6 to 17 price only. Those dates
are right and were kept (a price-only step counts as a dividend date); what they lack
is the amount and the special mark. Nothing of the dividend month is reopened.

For the 500 the price caught what the records missed. On the wider bench the adjusted
price is the thing in doubt, so the records of the last weeks matter more there. The
remedy proposed on 2026-12-01 stands: ask for records processed after the window's
last day and keep a record by its ex-date. It asks for what the provider filed in the
holdout's weeks, and whatever has a day in the holdout is dropped before anything is
stored. **Whether the pull does so, and how far (60 days brings back 380 of 384 and
467 of 484; 90 days 384 and 478), is the user's choice**, as it was on 2026-12-01.
**The user chose 90 days (2026-12-04, "90 days further").**

**5. What a record holds.** A kind and an id name one record: no id came twice in a
window, within a kind or across kinds, and none was missing.

| Kind | Its day | Its ticker | Other fields |
|---|---|---|---|
| `cash_dividends` | `ex_date` | `symbol` | `rate` (dollars a share), `special`, `foreign`, `process_date`; `payable_date`, `record_date`, `cusip` on newer records |
| `forward_splits`, `reverse_splits` | `ex_date` | `symbol` | `old_rate`, `new_rate` |
| `stock_dividends` | `ex_date` | `symbol` | `rate` (shares, not dollars) |
| `spin_offs` | `ex_date` | `source_symbol` | `new_symbol`, `source_rate`, `new_rate` |
| `cash_mergers`, `stock_mergers`, `stock_and_cash_mergers` | `effective_date` | `acquiree_symbol` | `acquirer_symbol`, rates |
| `unit_splits` | `effective_date` | `old_symbol` | `new_symbol`, `alternate_symbol`, rates |
| `name_changes` | `process_date` (it has no other) | `old_symbol` | `new_symbol`, the two cusips |
| `redemptions`, `rights_distributions`, `partial_calls`, `reorganizations`, `worthless_removals` | an ex-date where they have one, else the process date | `symbol` on a redemption; the others' fields were not listed | a few a month; stored whole |

**6. The new code on the real records** (look 22, the branch's code, nothing
written). The plan for `securities_20261204T022552Z_5cc69d52`: 125 months; with 90
days after, 128 months through 2026-08-13. A dry ask of 2023-05 to 2023-07: 10,291
records, none unreadable, none twice, every one with a ticker, each kind's day read
from the field in the table above; 3,733 of them came back in a later month than
their day's. Four of their twelve kinds have no name in the platform's own parser
(`redemptions`, `rights_distributions`, `stock_and_cash_mergers`, `unit_splits`) and
are stored all the same. Four seconds for three months: the whole pull is two to
three minutes and some 400,000 records (my arithmetic).

**What it does not say.** Whose any record is beyond the 13 tickers: the sorting is
not designed in detail and not built. Why one of RRX's own 21 dividends does not fit.
What the 2,060 tickers outside our data are. Whether the provider amends old records
(a second pull would show it). Nothing about any idea.

**Next.** The pull's build is the next entry. Then the merge, which is the user's, and
the pull on B.

### The wider bench, the dividend records: the pull, built (2026-12-04 UTC)

**Where this stands.** The first part of piece 3, moved up by the user: every
corporate-action record of the bench's window, on disk as a versioned dataset, so
that the adjusted pair and the dividend dates can both be made from one sorting.
Built and tested on the laptop, on `research/wider-bench-dividend-records`. Nothing
is pulled on B yet: a write there waits for merged, deployed code.

**New, existing, untouched.**

- *New:* the command `atp datasets build-corporate-action-records`; the dataset
  `corporate_action_records` (one file a version, 12 columns, schema 1.0.0); its
  service, its reader, its contract, and a small module that turns one of the
  provider's items into one row.
- *Existing, used as it is:* the platform's client for the provider's records, the
  shared writer, the registry of dataset versions, the securities' loader.
- *Untouched:* the dividend dates of the 500 and their build; the `corporate_actions`
  dataset of the actions the platform applies to what it trades (another key, another
  folder); the client itself; everything Box A runs.
- *Size:* four new source files (about 700 lines), five files that list datasets
  touched by a few lines each, 51 tests.

**What it does**, each choice in a line, with the road not taken:

1. *Asks by date, with no ticker named, a calendar month at a time, every kind.* Not
   by ticker: that needs a whole list of tickers, and none we have is whole (the look,
   1).
2. *Keeps a record by its own day*: its ex-date; a merger's effective date; a change
   of name has only its process date. The column `day_field` says which. A record
   whose day is outside the window is dropped and counted. Not by the month it came
   back in: a third of the newer records come back in a later month (the look, 4).
3. *Stores every record once* (a kind and an id name it) *and as it came*: the whole
   item as text, its keys in order, beside the few values read out of it (ticker, day,
   process date, cash, the two rates of a split, the special mark, the second ticker).
   Not parsed through the platform's `CorporateAction`: that drops the kinds it has
   no name for and the fields it does not read.
4. *`--days-after N`* also asks for what the provider processed up to N days after the
   window's last day; whatever comes back with a day after the last is dropped before
   anything is stored, and only counted. The default is 0. For the pull on B the user
   chose 90 (2026-12-04, "90 days further"; the look, 4).
5. *All or nothing.* A request not answered is made again after 5, 20 and 60 seconds
   (the waits grow so that a limit on requests a minute has passed); still not
   answered, the result is `failed`, names the month, and nothing is written. Not
   saved part-way: the pull is two to three minutes.
6. *Written whole, read back from disk, then registered*, as the ranks are. The
   reader returns the rows in day, kind, then id order whatever order the file holds
   (the lesson of the ranks). The registry's row names the securities version, the
   window, the days after, and the counts.
7. *The same records are not written twice*: a second pull whose content hash is the
   newest version's writes nothing (`up_to_date`). A record the provider amended
   makes a new version, and what was made from the old one still names it by id.
8. *A worker reset keeps a version*: hundreds of requests, and a record can be
   amended.
9. *It decides nothing about whose a record is.* That is the sorting.

**How it is tested.** 51 new tests: 18 on reading one item (each kind, an item with no
id or no day, a value that is not a number), 24 on the pull (what is stored and what
is left out and counted, the days after, the holdout, a plan, a second pull, an
amended record, a request answered on a later try, a month never answered, the
registry's row, a failed read-back, the order a file holds, a table of 150,000 rows),
8 on the command, 1 on the registry's rule. The stand-in for the provider answers as
the provider does: by the day a record was processed. Twelve deliberate breaks of the
code, each made in memory with the repo's files untouched, each turn a test red. The
neighbouring suites pass (517 tests). On B, read-only: the look, 6.

**What it does not do.** No pull on B yet. No sorting of records to securities. The
client holds one month's pages in memory at a time (some thousands of records).

**Next.** Committed and pushed on the user's word (2026-12-04, "Commit and push"); the
merge is the user's. After it, on B: the plan, then the pull with `--days-after 90`,
then a look that reads it back. Then the design look of the sorting.
### The wider bench, the dividend records: on B (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench. Every corporate-action record of the bench's window is on Box B as a versioned
dataset, read back with no fault. It is what the next piece sorts to securities, to
give both the adjusted pair and the dividend dates. Nothing here is a result about any
idea.

**The merge and the pull.** PR #234 merged as `3cbe12ee1` (2026-12-04 21:08 UTC),
inside the deploy freeze: Box B took it (21:14 UTC); Box A stays on `33fcaecf0` and
needs nothing of it. On the user's word ("just merged and deployed"), with the
deployed code and under the job lock (`run_corporate_action_records_pull.sh`, sha256
`f101a7af72b5ebf6`): the plan (7 seconds: 128 months, asked through 2026-08-13), then
the pull.

| | |
|---|---|
| Version | `corporate_action_records_20261204T212355Z_f3c95dc5` |
| Of | `securities_20261204T022552Z_5cc69d52`, window 2016-01-04 to 2026-05-15 |
| Asked | 128 months (90 days past the window's last day), no request made twice |
| Time, memory, disk | 110 seconds; 923 MiB at the highest; one file of 39 MiB |
| Returned | 375,383 records, none unreadable, none twice |
| Dropped | 13,220 with a day after the window's last (not stored, only counted); none before its first |
| Stored | 362,163 records under 26,400 tickers |
| Content hash | `e3f018ff7c033a85…d501b994` |

On B: `~/rehearsals/corporate_action_records_pull_20261204T212210Z`, and the result
file `artifacts/corporate_action_records/pull_20261204T212210Z.json`.

*The runner was rehearsed first, in a mode that stops after the plan* (21:18 UTC), and
the rehearsal found a fault of the runner's own: fed to the box over the connection,
one of its commands had no input of its own and swallowed the rest of the script, so
the runner ended after the plan with no error. In pull mode it would have pulled
nothing and said nothing. Mended and rehearsed again before the pull.

**Read back** (look 23, `look_records_written.py`, sha256 `3c8259a02ec16489`; the
deployed code; 31 seconds, 713 MiB; `~/rehearsals/records_written_look_20261204T212421Z`).
Counts, kinds, tickers and days: no cash amount, no price.

- *The registry and the file.* One version, validated. The file's checksum is the
  registered one; 362,163 rows, the registered count; the content hash is the
  registered one.
- *The shape.* Read in day, kind, then id order; no kind and id twice; every day in
  the window; none in the holdout. The file itself holds its 12 row groups out of that
  order, as the ranks' file did; the reader sorts.
- *Every row read again from its own whole item*: the same values in all 362,163.

**What it holds.**

| Kind | Records | Reaches back to |
|---|---|---|
| `cash_dividends` | 346,122 | 2016 (24,122 that year; 46,008 in 2025) |
| `reverse_splits` | 5,083 | 2016 |
| `name_changes` | 3,422 | 2020 in number (2 in 2017, 53 in 2019) |
| `stock_mergers` | 3,145 | 2020 (36 in 2019) |
| `cash_mergers` | 1,788 | 2020 |
| `forward_splits` | 875 | 2016 |
| `unit_splits` | 499 | 2020 |
| `worthless_removals` | 359 | 2023 |
| `stock_dividends` | 294 | 2018 |
| `stock_and_cash_mergers` | 226 | 2020 |
| `spin_offs` | 211 | 2020 (1 in 2017, 1 in 2019) |
| `rights_distributions` | 106 | 2020 |
| `redemptions`, `reorganizations`, `partial_calls` | 16, 11, 6 | |

Dividends and splits reach back to the window's start. **Mergers, spin-offs and
changes of name do not: the provider has almost none before 2020.** A step such an
event left in the adjusted prices of 2016 to 2019 has no record here, which the
sorting has to live with. Seven kinds have no name in the platform's own parser and
are stored whole all the same. A day is read from the ex-date for dividends, splits,
spin-offs and rights; from the effective date for mergers, unit splits and
reorganizations; from the process date for changes of name, redemptions, partial
calls and removals.

The records are under 26,400 tickers. Of the 8,833 tickers that give a security its
bars, 5,814 have a record; 3,019 have none (companies that paid nothing and split
nothing, my reading; not checked).

**The window's end has its records.** 1,369 cash dividends were processed after the
window's last day (469 of them under a security's ticker; the latest on 2026-08-12),
and 20 records of other kinds. Without the 90 days they would not be here. By the week
of the ex-date, for tickers of a security:

| Ex-date in the week to | Dividends | Processed after the last day |
|---|---|---|
| 2026-03-20 | 215 | 0 |
| 2026-03-27 | 125 | 1 |
| 2026-04-03 | 287 | 9 |
| 2026-04-10 | 88 | 2 |
| 2026-04-17 | 135 | 4 |
| 2026-04-24 | 101 | 19 |
| 2026-05-01 | 139 | 23 |
| 2026-05-08 | 156 | 98 |
| 2026-05-15 | 300 | 291 |

**The loose end of 2026-12-01 closes.** Of the price-only days of the 500's dividend
dates, a record is here now for 74 of the 82 of May 2026 and 8 of the 14 of April;
for none of the 35 of December to March, which have another cause (a record under
another ticker, or none). The table of the 500 itself is as it was.

**The 13 tickers of the design look.** None has fewer dividends here than when it was
asked by ticker; four have one more (BBT, TFC, COR, DD): a dividend of the last weeks,
processed after the last day.

**What it does not say.** Whose any record is: nothing is sorted. Why 3,019 tickers
have no record. Whether the provider amends old records (a second pull on another day
would show it; none was made). Nothing about any idea.

**Next.** The design look of the sorting of records to securities: by stretches of the
letters, among the securities looked up under a ticker.
### The wider bench, the sorting of records to securities: the design look (2026-12-04 UTC)

**Where this stands.** Same goal (a first strategy that survives an honest test), same
bench. The records are on B; this look asks how to tell whose each dividend record
is, since a ticker's letters pass from company to company. The answer feeds two
things at once: the dividend dates of every security, and the repair of the adjusted
prices (taking out another company's dividends). Read-only: nothing asked of anyone,
nothing written. Nothing here is a result about any idea.

**Words.** A *ticker-day* is all the cash dividends under one ticker on one ex-date.
A dividend *fits* a security when its cash over that security's own close of the day
before is the size of the security's step on the ex-date. The letters a security was
*looked up under* are the tickers its bars were asked under. A *stretch* is a run of
a ticker's days owned by one security.

**The look.** `look_record_sorting.py` (look 24, sha256 `f02429d9c27ed217`; the
deployed code; 30 seconds, 2.0 GiB; on B
`~/rehearsals/record_sorting_look_20261204T215154Z`). Run four times: the rule was
amended twice on what the first two runs showed, and the fourth only prints more. The
first two outputs are kept beside the last. It prints counts, tickers and days: no
cash amount, no price, no return.

**What is read.** 346,122 cash dividends make 342,145 ticker-days under 16,957
tickers. 14,098,892 bars of 9,198 securities hold 92,001 steps in 4,903 securities;
89,077 of them are up by under 15%, as a dividend leaves. (The adjusted pair's look
named 77,958 steps: it counted only steps with 20,000 shares traded on both days.)

**1. It cannot go record by record.** Of the 89,662 steps up, 77,947 fit two or more
ticker-days of their day (one fits 177); 8,041 fit exactly one. Of the 89,677
ticker-days under a ticker a security was looked up under, 67,562 fit two or more
securities. Many companies go ex-dividend on a day, and a like amount over a like
price is common. 562,562 pairs of a security and a ticker it was not looked up under
share at least one fit, 2,153 of them twenty or more.

**2. The rule, and the two things the first runs taught.** For one ticker, each
ticker-day gives a security a point when it fits, takes one off when the security
has a bar that day and no step of that size, and says nothing when it cannot tell
(too small against rounding, or no bar). The owner over time is the path with the
most points, a change of owner costing two points; a stretch runs from its first fit
to its last; a security looked up under the letters is ahead by a hair on a tie.

- *First run, every pair offered every ticker-day:* 10,513 stretches, 7,141 of them
  under letters the owner was not looked up under. Funds and preferred shares that
  pay like amounts on the same days owned each other's tickers (GBAB went to #1381
  BPOPM with 124 fits; by the names, a fund and a preferred share).
- *Second run, a dividend a security has in a stretch of its own letters not offered
  elsewhere:* 1,371 such stretches, and the known cases came out short (#7037 RBC 15
  false steps of 21, #2561 DD 2 of 7). A false step is another company's dividend, so
  it fits nothing under its own letters and found a home under an unrelated ticker
  (five of #39 COR's under a preferred share, HCN.PRI).
- *The rule as it stands adds two things.* A step on a day the security's own
  looked-up letters have a dividend is explained by that record, as its own or as
  another company's carried under the letters, and is not offered to other letters.
  And a security has one ticker at a time: its stretches are taken strongest first
  (letters it was looked up under; then a change of name on record; then the most
  fits), and one with more than two of its fit days inside a stretch already taken is
  left out (541 were).

**3. What the rule gives.** 3,679 stretches: 3,387 where the owner was looked up
under the letters, 292 where it was not.

| | |
|---|---|
| Tickers a security was looked up under that have a cash dividend | 3,601 |
| Of them with a stretch of a security looked up under them | 3,322 |
| Tickers with one owner over the window; two; three or more | 3,541; 51; 9 |
| Ticker-days inside a stretch | 83,779 |
| ... the size fits | 81,555 |
| ... too small to tell | 2,181 |
| ... a step of another size, or no step | 29 |
| ... the owner has no bar that day, or the day is its own letters' | 14 |
| Stretches with no miss | 3,652 of 3,679 |

Outside every stretch are 258,366 ticker-days. 249,036 are under tickers no
security was looked up under (my reading: funds, preferred shares and others the
bench never asked for, and old letters not found). 9,330 are under a looked-up ticker: 7,151
where the looked-up security's dividend is too small to tell, 2,045 where it has no
bar that day, 113 where it has a bar and no step of that size, 21 where it fits and
the stretch does not pay for itself. 279 looked-up tickers with a dividend have no
stretch of their own security at all (3,918 ticker-days: 2,508 too small to tell,
1,186 no bar, 184 owned by another security, 40 a bar and no step of that size).

**4. The control: every known case, to the count.** The 13 tickers of the earlier
looks come out as they were sorted by hand: RBC to #7036 RRX (21 of 21, to 2021-03);
BBT to #1047 TFC to 2019-11 and to #1048 BBT from 2025-11; COR to #2172 to 2021-12-01
and to #39 from 2023-11; ABC to #39 (31 of 31); DOC to #2715 to 2024-01 and to #2716
from 2024-05; HCP and PEAK to #2716; DD to #2560 to 2017-07 and to #2561 from
2019-07; DWDP to #2561; VAL to #8611; ESV to no one (a cent a share, too small to
tell, as before). And the false steps of the six securities known to carry them
come out at the counts the earlier looks found by other roads:

| Security | False steps here | Found before |
|---|---|---|
| #7037 RBC | 21 | 21 (by eye, then by the records) |
| #1048 BBT | 16 | 16 |
| #39 COR | 24 | 24 (the second opinion) |
| #2716 DOC | 33 | 33 |
| #2561 DD | 7 | 7 |
| #3150 VAL | 6 | 6 |

**5. Letters the owner was not looked up under: 292 stretches of 233 securities.**
These are a company's dividends under a ticker it had before or after the one it was
looked up under. 144 have a change of name on record from those letters to the
owner's (NHF to NXDT, MMC to MRSH, BHLB to BBT). 148 have none; by fits: one 1, two
52, three or four 18, five to nine 39, ten or more 38. The record of names is thin
before 2020, so "none on record" is no evidence against.

Read by eye (my reading of the names, held against no outside source): of the 57
with three to nine fits and no change of name on record, 50 are changes of ticker I
recognise (BBCN to HOPE, COH to TPR, HCN to WELL, STO to EQNR, TSO to ANDV, DOW then
DWDP to #2561 DD), 3 are chance (a preferred share and two funds paying a like
amount: EPR.PRE to UNIT, ETW and EVG to NXDT), 4 I cannot tell. Of the 52 with two
fits, the nine printed read mostly as chance (preferred shares and tickers of
foreign listings) and one as true (BIN to WCN); the other 43 were not read. A
chance stretch does little harm: the step is in the security's own adjusted prices
on a day its own letters have no record, so it is very likely its own dividend
under letters the file does not hold; the date is right and the letters named are
wrong.

**6. What the sorting says of every step.**

| Steps up by under 15% (89,077) | |
|---|---|
| Its own dividend, the size fits | 81,289 |
| Its own by the stretch, too small to tell | 1,664 |
| Its own by the stretch, a step of another size | 22 |
| A dividend under its letters, in no stretch, too small to tell | 5,353 |
| A dividend under its letters, in no stretch, a step of another size | 86 |
| A dividend under its letters, in no stretch, the size fits | 20 |
| **Another security's dividend under its letters** | **411** |
| Fits a dividend under letters not its own | 121 |
| No record under its letters that day | 75 |
| A record of another kind, or a split | 36 |

Of the 2,924 other steps (15% or more, or down), 2,196 are a split or stock dividend
on record under the security's letters, 456 fit a split under letters not its own
(old letters again, my reading: only dividends were sorted here), 181 are large dividends of
its own.

**Another security's dividend, carried falsely: 413 steps in 32 securities** (411
and 2 large). The pairs of the adjusted pair's look gave a floor of 349 days in 28
pairs and could not see RBC or BBT; this sees both. The most: #67 B 35, #2716 DOC
33, #4306 HR 30, #366 RPT 28, #39 COR 24, #527 GOLD 23, #7037 RBC 21.

**7. How firm it is.**

- *The price of a change.* At 1, 3 and 4 points in place of 2, the ticker-days with
  another answer are 507, 84 and 143 of 83,779, and the ones owned by different
  securities are 2, 1 and 1. Nearly all the movement is short stretches that appear
  or go.
- *The 500's dividend dates as a second opinion on days.* Of its 18,593 confirmed
  dates, 18,133 are in a stretch here with the size fitting the owner; 118 are in a
  stretch with the size not told or not fitting; 305 are under the looked-up ticker and too
  small to tell here; 33 are under a ticker no security was looked up under; 4 are
  other. With rule 6 of the build below, 18,556 of the 18,593 have a home here and 37
  do not. Of its 1,190 price-only days, 80 now
  have a record that fits (the records processed after the window's end); 1,108
  still have none.
- *The look's test is stricter than the platform's.* It allows half as much again
  for rounding and calls a dividend too small under three allowances; the tested
  code (`research/event_test/dividend_dates.py`) says two. The build uses the
  tested code, so fewer will be too small to tell than here.

**What this means for the build** (proposed, not built).

1. *One test of a dividend against a security*: the platform's own (`price_steps`
   and its allowance), per security in place of per ticker.
2. *The stretch rule per ticker*, a change costing two; the looked-up security ahead
   on a tie.
3. *Own letters first*: a step on a day the security's looked-up letters have a
   dividend is not offered to other letters.
4. *One ticker at a time* for a security, strongest first.
5. *Other letters need evidence*: a change of name on record, or three fits. (With
   two fits and no record they are left out: 52 here.)
6. *One table*: a row per security and ex-date, with the letters, the records and a
   verdict in the 500's words (confirmed; too small; disagrees), and a second kind of
   row for a step that is another security's dividend, naming the owner. A dividend
   under a security's own looked-up letters that is too small to tell and that no
   other security owns is its own (too small): the 500's dates keep the same kind.
7. *The adjusted pair takes out only what is shown false*: the 413 steps here, by
   the paying security's ratio. A step of another size in no stretch (96 here) is
   named in the report and left in.

**What it does not say.** That the rule is right beyond the 13 tickers, the six
counts and the 500's days: no outside list of ticker changes was held against it.
How many of the other-letters stretches are chance (3 of 57 read by eye). Whose the
96 steps of another size are (an earlier holder's not in our data, my reading; not
looked into), or the 2,045 ticker-days where the looked-up security has no bar. It
sorts dividends only: splits and mergers under old letters are not sorted, and
mergers have almost no record before 2020. A dividend too small to tell under old
letters stays unsorted (ESV). The securities hold funds and preferred shares beside
ordinary shares, as the company list does; the rule sorts them like the rest, and
whether they count in the bench is step 2d's question, the user's. Nothing about any
idea: no return was worked out and no price printed.

**Next.** The build of the sorting, as its own piece: the service, its table and
tests on the laptop, then tried on the whole of B's data read-only before any merge.
Then the adjusted pair (step 2c, third part) and the dividend dates read from it.

### The wider bench, the sorting of records to securities: built (2026-12-04 UTC)

**The goal and where this is.** The goal is a first strategy that survives an honest
test. The wider bench (direction page, P5) gives the two ideas read so far names they
were never read on. Before either can be read there, each dividend has to be given to
the security that paid it, and the steps the provider put into a security's adjusted
prices for another company's dividends have to be named. The design look above
proposed the rule. This entry is the build of it: planned work, nothing new in scope.

**What is built**, on `research/wider-bench-sorting`.

- *The command.* `atp datasets build-security-dividends --records <version>
  --adjusted <version> --plan|--enforce`. The securities are the ones the adjusted
  bars were pulled for. Plan mode works everything out and writes nothing.
- *The rule*, with no reading or writing in it:
  `research/event_test/security_dividends.py`. Points 1 to 5 of the design entry as
  written: the platform's one test; the stretch rule per ticker, a change of owner
  costing two; own letters first; one ticker at a time; other letters need a change
  of name on record or three fits.
- *One test, shared.* The arithmetic of a dividend against a step was taken out of
  the 500's `price_steps` into four functions in
  `research/event_test/dividend_dates.py` (`readable`, `step_and_allowance`,
  `agrees`, `tells`), and both the 500's dates and this build call them. The 500's
  60 tests pass unchanged.
- *The table*, dataset `security_dividends`, schema 1.0.0. A row per security and
  day: `security_id`, `session`, `verdict`, `symbol` (the letters the record is
  under), `by_stretch`, `owner_id` (for another security's dividend), `part` (the
  step), `allowance`, `close_before`, `cash`, `records`, `special`.
- *The verdicts.* `confirmed`, `too_small`, `disagrees` (the 500's words);
  `price_only` (a step of a dividend's size with no record of any kind under the
  security's letters); `another_security` (a step up on a day a record under the
  security's letters is owned by another security, which is named).
- *How the letters are held.* `by_stretch` true: the day is inside a stretch the
  security owns. False: the record is under letters the security was looked up
  under, and no security owns the day.
- *The safeguards*, as in the other builds of the bench. It refuses adjusted bars
  that are not a registered pull with every adjustment, records not pulled for the
  same securities, and securities that reach the holdout. It stops if a stored file
  does not match its registration (records, adjusted bars, the count of bars). It
  writes whole, reads the file back, hashes it again, and only then registers; a
  second build of the same content is `up_to_date`.

**Where the build goes beyond point 6 of the design entry** (said plainly; small).

1. *Price-only rows.* The design named three verdicts and the false-step row. The
   build also writes `price_only`, as the 500's table does, so a dividend with no
   record keeps its date.
2. *A record under looked-up letters that no security owns* is judged by the test
   alone (confirmed, too small or disagrees, `by_stretch` false), and only when one
   looked-up security has a bar that day. The design gave this for the too-small
   case only. On B no such day has two holders.
3. *The points are the platform's verdicts.* A record with a bar that neither fits
   nor is too small to tell takes a point off. The look scored a small one that did
   not agree as nothing.
4. *`cash` is the amount the step agrees with*: the day's records added, or the
   largest one when that is what fits (a record filed twice).

**Tests.** 42 new: 18 of the rule, 17 of the service on the small world of 2019 with
a stand-in provider that restates each lookup at the payer's ratio, 6 of the command,
1 of the registration. 31 faults were put into the rule and the service on purpose,
one at a time, in memory (the repository's files not written): the first run let 4
of 29 pass, which were holes in the tests, closed with four tests; all 31 are now
caught. The research, contracts, command, universe, storage and services folders
pass on the laptop (5,051 passed, 3 skipped); the whole suite is CI's on the push.

**Tried on the whole of B's data, read-only** (four runs of one look,
`look_security_dividends_build.py`, the branch's code laid over the deployed
`3cbe12ee1` by a read-only mount, under the job lock). The look runs the service's
reading and sorting and never its writing: nothing was stored or registered, and the
overlay is removed. Read: records `corporate_action_records_20261204T212355Z_f3c95dc5`,
adjusted bars `bar_lookups_20261204T035219Z_7961e7ed`, securities
`securities_20261204T022552Z_5cc69d52`, 2016-01-04 to 2026-05-15.

| What | Count |
|---|---|
| Bars of the 9,198 securities (268 not readable; none without an adjusted bar) | 14,098,892 |
| Steps beyond what rounding allows | 92,751 |
| Ticker-days of cash dividends, under 16,957 tickers | 342,145 |
| Stretches (3,472 under looked-up letters; 165 by a change of name on record; 86 by three fits or more) | 3,723 |
| Stretches left out: inside a stronger one 392; too few fits under other letters 33 | 425 |
| Ticker-days owned | 88,637 |
| **Rows of the table** | **91,692** |
| Securities with a row; with a dividend (confirmed, price only or too small) | 3,625; 3,610 |

| Verdict | Rows | In a stretch | Under looked-up letters alone |
|---|---|---|---|
| confirmed | 87,622 | 87,601 | 21 |
| too_small | 3,373 | 987 | 2,386 |
| disagrees | 162 | 39 | 123 |
| price_only | 125 | | |
| another_security | 410 | | |

The 92,751 steps are read as: a confirmed dividend 87,622; a split or stock dividend
on record 2,208; too small 1,650; of a split's size with no record 473; another
security's dividend 410; disagreeing 145; price only 125; a record of another kind
75; a record under its letters that is not sorted 42; a step down of a dividend's
size 1. They add up to the 92,751. The other 1,723 too-small rows and 17 disagreeing
rows are records on a day with a bar and no step beyond rounding.

**Held against the design look.**

- *The 13 tickers.* Twelve come out as sorted by hand: RBC to #7036 RRX (21 of 21,
  to 2021-03); BBT to #1047 TFC to 2019-11 and #1048 from 2025-11; COR to #2172 to
  2021-12-01 and #39 from 2023-11; ABC to #39 (31); DOC to #2715 to 2024-01 and
  #2716 from 2024-05; HCP and PEAK to #2716; DD to #2560 to 2017-07 and #2561 from
  2019-07; DWDP to #2561; VAL to #8611; RRX and TFC to themselves. The thirteenth,
  ESV, the look left unsorted as too small to tell. Here its 12 dividends go to
  #3150 VAL, the company that had those letters: the platform's test tells a
  smaller dividend than the look's did, as the design entry said it would.
- *The six known counts are equal*: #7037 RBC 21, #1048 BBT 16, #39 COR 24, #2716
  DOC 33, #2561 DD 7, #3150 VAL 6.
- *Another security's dividend: 410 steps in 30 securities*, against the look's 413
  in 32. The look was run again with every security listed, and the two lists laid
  side by side. The same count in 26 securities (346 steps). More here in three:
  #2415 CWBC 29 (17), #527 GOLD 24 (23), #711 ARIS 8 (7). Here only: #810 GHI, 3
  steps of early 2016, the distributions of an earlier fund under the letters GHI
  (#3793), carried by today's GHI. In the look only: #6237 NXDT 11, #3190 EVG 7,
  #2008 DBRG 2. Here NXDT's and EVG's steps are their own dividends, confirmed inside
  their own stretches (95 and 126 rows), and DBRG's days are records under its own
  letters that disagree (4) or are too small (15).
- *386 of the 410 are the size of the owner's own step that day.* The other 24 were
  not looked into.
- *By year* the false steps fall: 71, 73, 72, 51, 32, 30, 28, 26, 18, 8, 1 from 2016
  to 2026. A false step lies before the day the letters passed on, so the early
  years carry the most.

**Cost.** The first run peaked at 2,635 MiB under a ceiling of 3,055 MiB, too near.
The reading of the bars was changed to hold each column once (arrays of the
manifest's size filled a part at a time; put in order only when the stored order is
not security then day; the arithmetic done a slice at a time). After it: 27 to 34
seconds and 1.8 GiB, with the same content hash (`9c614b67178aead9`) and not a line
of the look's output changed. Three tests cover the new reading (another stored
order; a wrong count of bars; a day held twice).

**What it does not say.**

- The second opinion is my own design look, by a stricter test. No outside list of
  ticker changes was held against either.
- Why the look named NXDT, EVG and DBRG is my reading, not shown: its stricter test
  left some of their own small dividends not fitting, and a chance stretch of
  another fund took those days. What is shown is what the build makes of them.
- *A false step on the day of the security's own dividend.* #2415 (CVCY, today's
  CWBC) has 4 of its own records disagreeing inside its stretch, and 29 + 4 is the
  33 dividends of the earlier CWBC (#2448). My reading: both went ex-dividend on
  those four days and the step is the two together. Not checked day by day. A
  disagreeing row is not a dividend date, as on the 500, so these four dates are
  missing until the false steps are taken out. 39 rows disagree inside a stretch in
  all.
- #2008 DBRG: 4 records under its own letters in 2019 and 2020 disagree. Not looked
  into (my guess: amounts restated for its later reverse split).
- 42 of the 125 price-only days are in 2016; 110 of the 125 fit a dividend under
  letters not the security's own. Not looked into.
- The 42 steps on a record that is not sorted are left in, named in the report.
- It sorts cash dividends only, as designed. The funds and preferred shares among
  the securities are sorted like the rest; whether they count is step 2d's question,
  the user's.
- Nothing was stored on B by this entry's work: the build ran there after the merge
  (the next entry).
- Nothing about any idea: no return was worked out, and no price or amount printed.

**Next.** The merge and the deploy are the user's. Then on B, with the deployed code
and under the job lock: the plan, the build, and a look that reads the stored table
back (done 2026-12-05 UTC: the next entry). Then the adjusted pair (step 2c, third
part), which takes out the 410 steps by the paying security's ratio, and the dividend
dates read from this table.

### The wider bench, the sorting of records to securities: on B (2026-12-05 UTC)

**The goal and where this is.** The goal is a first strategy that survives an honest
test. The wider bench (direction page, P5) gives the two ideas read so far names they
were never read on. The entry above built the table that gives each dividend to the
security that paid it. This entry is that table stored on B: the last step of the
sorting, planned work, nothing new in scope.

**The merge and the deploy** (the user's). PR #235 merged as `b1a94f2fd`; the deploy
log of both boxes shows it at 23:50 UTC on 2026-12-04 (after the New York close, so
the freeze skipped neither), and both checkouts are on it.

**The build**, with the deployed code and under the job lock
(`run_security_dividends_build.sh`: it runs nothing unless the checkout is the merged
commit, and writes nothing unless the plan gives the rows and the content hash it is
told to expect). Read: records `corporate_action_records_20261204T212355Z_f3c95dc5`,
adjusted bars `bar_lookups_20261204T035219Z_7961e7ed`, securities
`securities_20261204T022552Z_5cc69d52`.

| Step | Result |
|---|---|
| The plan alone, as a rehearsal of the runner | 34 seconds; planned; 91,692 rows; the content hash the read-only try's (`9c614b67178aead9`); every count of the report equal to the try's; no dataset folder on disk; nothing written |
| The plan again, then the build | 38 and 36 seconds; created: **`security_dividends_20261205T003132Z_0ca961de`**; the same rows and content hash |
| Memory of the job's container, sampled every three seconds | 1.6 GiB at the highest sample (the process's own count in the read-only try: 1.8 GiB), under a ceiling of 3,055 MiB |
| On disk | two files, one of them parquet, 2.4 MiB together |

**Read back** (look 26, `look_security_dividends_written.py`, read-only, the deployed
code, 6 seconds). It opens the stored version by itself and holds it against the
registry and against the read-only try.

| Check | Result |
|---|---|
| The file's checksum is the registered one | yes |
| Rows through the reader; the content hash is the registered one and the try's | 91,692; yes; yes |
| Read in security then day order; a security and a day twice | yes; 0 |
| Days before the window's first, after its last, in the holdout (from 2026-05-18) | 0; 0; 0 |
| Securities with a row; not one of the 9,198 securities | 3,625; 0 |
| An owner is named on the 410 rows of another security's dividend only; an owner that is not a security, or the security itself | yes; 0; 0 |
| By verdict (87,622 confirmed, 3,373 too small, 162 disagreeing, 125 price only, 410 another security's) and by how the letters are held | as the try, and as the report stored with the version |
| The six known counts (21, 16, 24, 33, 7, 6); by year | as before; as the report |

**A second opinion: the 500's dividend dates**
(`dividend_dates_20261201T070040Z_a9b6ea54`, made on 2026-12-01 by another road: one
ticker's records against one ticker's prices). Of its 18,593 confirmed dates, **18,589
have a confirmed row here under the same letters on the same day** (the design look's
rule gave 18,556). On 35 of those days the same letters also hold a row of another
security's dividend.

**What it does not say.**

- The 4 confirmed dates of the 500 with no confirmed row here were not looked into.
- The 35 days are, by my reading, the carrying security's false step on the paying
  security's day. Which tickers they are was not listed, and they were not checked
  one by one.
- Of the 500's 1,190 price-only days, 82 have a row here under the same letters. Why
  the others have none was not looked into (my guess: here a dividend is filed under
  the letters of its day, which are often not the letters the 500's history names the
  company by).
- The open points of the entry above stand: CWBC's four days, DBRG's four records,
  the 42 price-only days of 2016, the 24 false steps not of the owner's size.
- Box A has the code and none of this data. Nothing ran there.
- Nothing about any idea: no return was worked out, and no price or amount printed.

**Next.** The adjusted pair (step 2c, third part; built 2026-12-05 UTC and on B
2026-12-06 UTC, the next two entries):
each security's adjusted bars with
the 410 false steps taken out by the paying security's ratio, laid beside its bars as
traded. The dividend dates of the wider history, read from this table. Then the
earnings dates on the wider history, a bench the tests read (step 2d: who counts is
the user's), and what a run of each idea could see on the names never read (piece 4).

### The wider bench, step 2c: the adjusted pair, built (2026-12-05 UTC)

**The goal and where this is.** The goal is a first strategy that survives an honest
test. The wider bench (direction page, P5) gives the two ideas read so far names they
were never read on. A test reads returns that count dividends and splits, so every
security needs an adjusted close beside its close as traded. The provider's adjusted
closes carry other companies' dividends where two companies used the same letters, and
the sorting above names those steps. This entry is the build that takes them out:
planned work (step 2c, third part), nothing new in scope. It is built on the laptop
and tried on the whole of B's data read-only. Nothing was stored on B by this entry's
work: that followed the merge (done 2026-12-06 UTC: the next entry).

**What is built**, on `research/wider-bench-adjusted-pair`.

- *The command.* `atp datasets build-security-adjusted-bars --dividends <version>
  --plan|--enforce`. One version is named, the security dividends. The adjusted bars
  and the securities are the ones that table was sorted on, read from its
  registration, so the three cannot be mixed. Plan mode works everything out and
  writes nothing.
- *The rule*, with no reading or writing in it:
  `research/event_test/adjusted_pair.py` (the next heading).
- *The table*, dataset `security_adjusted_bars`, schema 1.0.0. A row per security and
  session: `security_id`, `session`, the bar as traded as the securities hold it
  (`close`, `volume`, `trade_count`), then `adjusted_close` and `adjusted_volume`. It
  is written in the securities' own parts, 36 on B.
- *One reader of the adjusted bars.* The sorting's reading of the adjusted bars by
  lookup moved into `application/services/adjusted_by_lookup.py`, and both builds call
  it. The sorting's 35 tests pass unchanged, and on B the sorting worked out through
  the shared reader gives the stored table's content hash.
- *The safeguards*, as in the other builds of the bench. It refuses a version that is
  not registered and validated security dividends, one whose adjusted bars or
  securities are no longer the ones registered, and securities that reach the holdout.
  It stops if a stored file does not match its registration (the dividends, the
  adjusted bars, the securities), and if a step the table names is not the step read
  on the bars. It is worked out twice, a part at a time: once for the counts and the
  content hash, once to write. Each part is read back before the version is sealed and
  registered; a second build of the same content is `up_to_date`.
- *The worker's reset keeps it*, like the other tables built on B.

**The rule** (decided, mine; the settings are stored with the version).

1. *Every adjusted close is the provider's times a number.* The number is one where
   nothing is taken out, so a security with nothing wrong keeps the provider's closes
   to the last digit.
2. *A false step is taken out by the paying security's ratio*: every earlier close of
   the security is divided by it. Where the security's step that day is the owner's
   own step within rounding, the security's step itself is what is taken out, and the
   day is left exactly level. Where it is larger, the owner's ratio is taken out and
   the rest stays (by my reading the security's own dividend of the same day).
3. *Two lookups, one footing.* Some securities are given their bars by two lookups,
   each restated on its own. At the join the earlier bars are rescaled by a day both
   lookups answered: the bar before the join as the later lookup gives it, else the
   join's bar as the earlier lookup gives it, else nothing (level).
4. *A bar whose closes cannot be read* (an adjusted close of half a cent or less)
   takes the factor of the security's readable bar before it, or after it for a
   security's first bars. A security with no readable bar is left as traded.
5. *The volume* is the volume as traded, restated across the kept steps of a split's
   size (a tenth of the price or more either way, past rounding) on a day the security
   dividends have no row for. It is not rounded to whole shares, so a day that traded
   never has none.
6. *Left in and counted*: a step of a quarter or more that the close as traded does
   not show (it moves by under a tenth). No record says whose it is. The securities
   that have one are listed in the report.

**Against the design entry's five points** (said plainly).

- Point 1 as proposed. A look before the build settled how much of a step is taken
  out (below).
- Point 4, the volume: a split is told by its size and by the day having no dividend
  row. So a stock dividend under a tenth is not restated, and a step of a split's size
  that is not a split is.
- Point 5, the joins: the design proposed a rescaling where the two lookups are a
  fixed ratio apart, and left the 6 securities where they are not to this build's
  look. The build rescales every join by one day, those 6 like the others. Which
  lookup is right on the days the two part was not looked into.
- Not in the design: six days where a false step sits on a security's own dividend
  and the sorting's row is not "another security's" (below). They are left as the
  provider gave them.

**A look before the build** (`look_adjusted_pair_rule.py`, sha256 `5bf7bf70040684ca`;
the deployed code `b1a94f2fd`; 16 seconds, 1.8 GiB; read-only; on B
`~/rehearsals/adjusted_pair_rule_look_20261205T004453Z`).

- On all 410 false steps the owner has a confirmed row that day.
- 386 are the owner's own step of that day within rounding.
- 24 are larger, 1.26 to 2.52 times the owner's: #473 AM 6 (2017-10-31 to
  2019-01-31), #8867 WES 13 (2016-01-28 to 2019-01-31), #4306 HR 3 (2022-01-03 to
  2022-07-05), #2561 DD 1 (2017-07-27), #3150 VAL 1 (2016-03-03). These are the 24
  the entry above left open. DD's and VAL's were known as days both companies stepped.
- On six days more a security has a step, its letters hold a dividend owned by
  another security, and its row is its own record, disagreeing: the record does not
  fit as it is and fits once the owner's ratio is out. #1048 BBT 2016-11-08; #2415
  CWBC 2020-11-12, 2022-02-10, 2023-02-09, and 2017-02-08 (the owner's step there too
  small to tell); #366 RPT 2022-03-17. CWBC's are the four days of the entry above.

**Tests.** 54 new: 24 of the rule, 23 of the service on the sorting's small world of
2019, 6 of the command, 1 of the registration. 13 faults were put into the rule on
purpose, one at a time, in memory (the repository's files not written). The first run
found a hole in the tests (nothing checked that a bar is never filled from the next
security's factor), closed with two tests; all 13 are now caught. The service was not
given faults: its tests cover tampered files, a moved close, a missing bar and a
failed read-back. The whole unit suite passes on the laptop, a folder at a time:
7,483 passed, none failed (5 skipped, 1 unexpected pass, 42 deselected as integration
or external); CI runs it again on the push.

**Tried on the whole of B's data, read-only** (`look_adjusted_pair_build.py`, sha256
`5b624fd6b973a6b4`; the branch's code laid over the deployed `b1a94f2fd` by a
read-only mount, under the job lock; on B
`~/rehearsals/adjusted_pair_build_look_20261205T013328Z`). The look runs the service's
plan and never its writing: nothing was stored or registered, and the overlay is
removed. It was run four times as questions came up (the earlier outputs are kept
beside the last); the plan's counts and its content hash (`3fb15b6756d44064`) were the
same each time. One start between them was refused by the job lock, held by B's
nightly pull of datasets (01:30 UTC); it ran after. Read: security dividends
`security_dividends_20261205T003132Z_0ca961de`, and through it adjusted bars
`bar_lookups_20261204T035219Z_7961e7ed` and securities
`securities_20261204T022552Z_5cc69d52`, 2016-01-04 to 2026-05-15.

| What | Count |
|---|---|
| Securities; bars (a row each) | 9,198; 14,098,892 |
| Bars with no adjusted bar; not readable; of those, given a neighbour's factor; left as traded | 0; 268; 268; 0 |
| False steps taken out, in 30 securities | 410 |
| Of them: the day left exactly level; the rest of the step kept | 386; 24 |
| Joins of two lookups, in 33 securities | 33 |
| Rescaled by the later lookup's bar of the day before; by the earlier lookup's bar of the day; not at all | 6; 27; 0 |
| **Readable bars whose adjusted close is changed, in 49 securities** | **36,014** |
| Kept steps of a split's size; bars whose volume is restated | 2,743; 2,132,406 |
| Traded bars with no adjusted volume (the provider's is zero on 92,489) | 0 |
| Big steps no price shows, in 61 securities | 73 |

Every other bar is the provider's number to the last digit, but three: filled bars of
#1812 CETXP. The other 265 filled bars come out as the provider's number.

*Where the rule acted.* On the 410 days: 386 have no step beyond rounding left, and
24 keep a step under a tenth, the 24 named above. At the 33 joins: 13 are level; 20
keep a step, and on all 20 the close as traded moves by a tenth or more that day (19
with the earlier prices restated up, as a reverse split does; one the other way, #203
ALQA>ADYX on 2019-05-06). Where both lookups answered both days, the two rescalings
agree.

**Held against the present history** (the 500's daily history: 732 of its 734 tickers
are found among the securities by their bars as traded, as 739 stays of a ticker in
one security). Two measures. *By level*: each day's ratio of the two adjusted closes
against the ticker's middle ratio, to two cents (an *allowance*). *By step*: the days
that ratio changes by more than rounding.

| | As the provider gave them | The pair |
|---|---|---|
| Tickers the same on every day | 675 | 671 |
| The same but for one factor over every day | 41 | 41 |
| Not the same | 16 | 20 |
| Days the two part, by step | 127 | 99 |

103 days part no more, and 75 days part that did not. All 178 are days a false step
was taken out.

- *The 103* are in the history's tickers asked under letters no one else held. The
  design entry's table holds, now by the build: #39 against ABC 24 days to none;
  #2716 against HCP 33 to none, and against PEAK 35 to 2 (2019-08-02, 2019-11-01);
  #2561 against DWDP 8 to 1 (2019-06-03); #3150 against ESV 6 to none. The three days
  left are the ones written down before, and not this fault.
- *The 75* are in four of the history's tickers asked under today's letters, the same
  lookup as the security's: COR 24, DOC 33, DD 7, IR 11. There the history's own
  answer carries the false steps and the pair no longer does. On every other day the
  two are equal: the level moves on the false-step days alone. These four are the
  four more "not the same". This is the known fault in the history's answer, counted
  in the dividend dates' entry (point 7: DOC 33, IR 11, DD 7, and COR 21 by records
  that disagree; the three between 21 and 24 were not looked into).
- *ABC, HCP and ESV* stay "not the same" by level, with no day parting: at the
  furthest 2.2, 6.7 and 3.0 allowances from the middle (as the provider gave them:
  1,334, 381 and 121). Summed by kind of day, the level moves on the false-step days
  by -1.9 (ABC, 24 days), -1.6 (HCP, 33 days) and +0.2 (ESV, 6 days), no day by more
  than 0.9. The rest is spread over the companies' own dividend days and the other
  days (HCP: -3.6 over 50 and -1.1 over 2,523). So taking the steps out leaves no
  lean of its own; what is left is of rounding's size (my reading).
- *The other 11* of the 16 (ADS, ANTM, BBT, CAM, COG, CTL, FB, FBHS, FI, RE, WLTW)
  are as they were. The pair changes nothing in them; what differs is the history's
  ("the adjusted bars on B, and what they hold", above).

So the finish line of step 2c reads: 712 of 732 tickers the same or the same but for
one factor, and each of the other 20 accounted for (4 where the history carries the
fault the pair took out; ABC, HCP and ESV within rounding; PEAK's two days and DWDP's
one, known; 11 the history's).

**The two ideas already run are not reopened.** By the dividend dates' entry (point
7): none of COR's or DOC's false steps is on a member day (COR's end on 2021-12-01,
DOC's on 2024-01-02, and DOC is a member from 2024-03-04), and IR's 11 and DD's 7 are
on the leave-out list. That entry's one thing to keep in mind, DOC's last four, stands.
None of it was counted again here.

**Cost.** The plan alone: 20 seconds, peak 1,175 MiB under a ceiling of 3,055 MiB.
(The look as a whole: 114 seconds, 2.1 GiB, most of it the sorting worked out again
and the comparisons.) The writing was not timed: nothing was written.

**What it does not say.**

- *Nothing was stored on B by this entry's work.* The build ran there after the
  merge, the plan first (done 2026-12-06 UTC: the next entry). The runner
  (`run_security_adjusted_bars_build.sh`) writes nothing unless the checkout is the
  merged commit and the plan gives 14,098,892 rows and the content hash above.
- *The six days of a false step on a security's own dividend* (BBT 1, CWBC 4, RPT 1)
  are left as the provider gave them: the false step stays in the price there. The
  right place for them is the sorting (a verdict for a day that is both), which is
  not built.
- *The 24 days where the rest of a step is kept.* The security dividends hold one row
  for the security that day, the false step. If the rest is its own dividend, that
  date is not in the table. For the dividend dates (next).
- *IR's 11* have no second opinion: the history holds no answer for that company
  under other letters. They rest on the sorting.
- *The 73 big steps no price shows* are left in. What they are was not looked into
  here (the design look placed 22 of its 75). Whether such a security counts on a
  bench is step 2d's question, the user's.
- *The joins.* That the price shows a step is a move of a tenth or more that day; the
  step's size was not held against the move's. The 6 securities whose two lookups
  part on many days are joined like the rest.
- *The volume.* On 448,974 of the 13,533,952 bars compared (3.3%, in 442 securities)
  the volume here is not the provider's adjusted volume within 2%: larger on 401,553,
  smaller on 47,421. Not sorted by cause. Of what is read today only the signal
  screen's history reads an adjusted volume; the two event tests read none.
- No outside source was held against any of it: each second opinion is the
  provider's own answer under other letters.
- Box A has the code after the merge and none of this data. Nothing ran there.
- Nothing about any idea: no return was worked out, and no price or amount printed.
  The look prints counts, tickers, days, security ids, and gaps in allowances.

**Next.** The merge and the deploy are the user's. Then on B, with the deployed code
and under the job lock: the plan, the build, and a look that reads the stored table
back (done 2026-12-06 UTC: the next entry). Then the dividend dates of the wider
history, read from the sorting's table; a bench the tests read (step 2d: who counts is
the user's); the earnings dates on the wider history; and what a run of each idea
could see on the names never read (piece 4).

### The wider bench, step 2c: the adjusted pair on B (2026-12-06 UTC)

**The goal and where this is.** The goal is a first strategy that survives an honest
test. The wider bench (direction page, P5) gives the two ideas read so far names they
were never read on. The entry above built the table that lays each security's adjusted
close and volume beside its bar as traded, with other companies' dividends taken out.
This entry is that table stored on B: the last part of step 2c, planned work, nothing
new in scope.

**The merge and the deploy** (the user's). PR #236 merged as `e524674c1`; the deploy
log of both boxes shows it at 06:22 UTC on 2026-12-06 (a Sunday, so no freeze), and
both checkouts are on it.

**The build**, with the deployed code and under the job lock
(`run_security_adjusted_bars_build.sh`, sha256 `a845db9cfc984e4d`: it runs nothing
unless the checkout is the merged commit, and writes nothing unless the plan gives the
rows and the content hash it is told to expect). Read: security dividends
`security_dividends_20261205T003132Z_0ca961de`, and through it adjusted bars
`bar_lookups_20261204T035219Z_7961e7ed` and securities
`securities_20261204T022552Z_5cc69d52`. On B:
`~/rehearsals/security_adjusted_bars_plan_20261206T062601Z` and
`~/rehearsals/security_adjusted_bars_build_20261206T062643Z`.

| Step | Result |
|---|---|
| The plan alone, as a rehearsal of the runner | 25 seconds; planned; 14,098,892 rows; the content hash the read-only try's (`3fb15b6756d44064`); every count of the report equal to the try's; no dataset folder on disk; nothing written |
| The plan again, then the build | 22 and 38 seconds; created: **`security_adjusted_bars_20261206T062729Z_34e31a33`**; the same rows and content hash |
| Memory of the job's container, sampled every three seconds | 1.05 GiB at the highest sample (the process's own count for the plan in the read-only try: 1,175 MiB), under a ceiling of 3,055 MiB |
| On disk | 38 files, 36 of them parts, 271 MiB together |

**Read back** (look 29, `look_security_adjusted_bars_written.py`, sha256
`d4c0fd138d03995e`, read-only, the deployed code, 20 seconds, 1.2 GiB; on B
`~/rehearsals/security_adjusted_bars_written_look_20261206T062808Z`). It opens the
stored version by itself and holds it against the registry and the read-only try.
Then it works the whole build out again from the same three versions and holds every
stored column against it.

| Check | Result |
|---|---|
| Versions registered; the three versions it names are the ones registered now | 1, validated; yes |
| The parts' checksum is the registered one | yes |
| Rows and parts through the reader; the content hash is the registered one and the try's | 14,098,892 in 36; yes; yes |
| Rows out of security then day order, or a security and a day twice; securities in two parts | 0; 0 |
| Days before the window's first, after its last, in the holdout (from 2026-05-18) | 0; 0; 0 |
| Securities with a row; rows of a security that is not one of the 9,198 | 9,198; 0 |
| Rows with no adjusted close; traded rows with no adjusted volume; an adjusted volume that is not a number, or under zero | 0; 0; 0 |
| Parts whose bar as traded (close, volume, trade count) is the securities' own | 36 of 36 |
| Parts the same in every column as the build worked out again | 36 of 36 |
| The report stored with the version gives the try's 27 counts | yes |
| Bars whose adjusted close is not the provider's: readable, in how many securities; filled | 36,014 in 49; 3 (#1812 CETXP): as the try |

**What it does not say.**

- The comparison with the 500's history (712 of 732 tickers the same or one factor
  apart) was made on the read-only try and not run again on the stored table. The
  stored table has the try's content hash, so by my reading it holds for it.
- The look works the build out again with the code that wrote it. That shows the files
  hold what the build makes. It is no second opinion on the rule: those are the entry
  above's.
- The registry's row gives the price basis as `raw`. The version marks that column as
  a stand-in (`registry_stand_ins`): the table holds both the bar as traded and the
  adjusted pair, and the column can say only one.
- The open points of the entry above stand: the six days of a false step on a
  security's own dividend, the 24 days where the rest of a step is kept, the 73 big
  steps no price shows, the joins, the volume that is not the provider's on 3.3% of
  the bars compared, IR's 11.
- Nothing reads this table yet: no test or screen is pointed at it. That is the bench
  the tests read (step 2d).
- Box A has the code and none of this data. Nothing ran there.
- Nothing about any idea: no return was worked out, and no price or amount printed.

**Next.** The dividend dates of the wider history, read from the sorting's table. To
mind there: on the 24 days where the rest of a step is kept, the table holds one row
for the security, the false step. (Done 2026-12-06 UTC: the next entry. The 24 days
are read as dates.) Then a bench the tests read (step 2d: who counts is the user's),
the earnings dates on the wider history, and what a run of each idea could see on the
names never read (piece 4).

### The wider bench, the dividend dates of the wider history: the design look and the rule (2026-12-06 UTC)

**The goal and where this is.** The goal is a first strategy that survives an honest
test. The wider bench (direction page, P5) gives the two ideas read so far names they
were never read on. The dividend month reads dividend dates, and on the wider history
they were to be "read from the sorting's table" (row 3). This entry is the look that
says what that takes, and the small rule it led to: planned work, nothing new in
scope. It came out smaller than planned: no table of its own, and no build on B.

**The merge and the deploy** (the user's). PR #237 (the pages of the entry above)
merged as `fc68e5b40`; the deploy logs show it on A at 06:48 UTC and on B at 06:47 UTC
on 2026-12-06 (a Sunday, so no freeze), and both checkouts are on it.

**The look** (`look_wider_dividend_dates.py`, a thirtieth read-only look, sha256
`0a9bfa074a5b21d1`, the deployed code `fc68e5b40`, under the job lock, 20 seconds,
1.1 GiB; on B `~/rehearsals/wider_dividend_dates_look_20261206T070320Z`. A first run
without two of its listings, `..._070125Z`, gave the same numbers). Read: security
dividends `security_dividends_20261205T003132Z_0ca961de`, its records and securities,
the adjusted pair `security_adjusted_bars_20261206T062729Z_34e31a33`, ranks
`security_ranks_20261204T051200Z_26b51208`, and the 500's dividend dates
`dividend_dates_20261201T070040Z_a9b6ea54` with their daily history
`daily_history_20261130T020905Z_42a94959`.

**1. The table already holds the dates.**

| | Rows |
|---|---|
| A dividend of the security: confirmed, price only or too small | 91,120 |
| Special among them (a test does not read a special) | 1,033 |
| Read by a test | 90,087, in 3,551 securities: confirmed 86,599 (96%), too small 3,363, price only 125 |
| Not a date | 162 that disagree; 410 that are another security's dividend |

A year holds 8,746 to 8,961 of them, but for 2020 (7,985) and 2021 (8,269); 2026 has
3,082 to its 15th of May. By rank: 73,781 of the dates are of the 2,711 securities
ever in the top 3,000; 36,899 of the 1,250 ever in the top 1,000; 23,059 of the 722
ever in the top 500.

**2. On the 24 days where the rest of a step is kept, the rest is the security's own
dividend** (a record under its own or its earlier letters fits it on 22 of them).
On these days the table holds one row for the security: another security's dividend.
The step is larger than the payer's own, and the adjusted pair takes out the payer's
ratio and keeps the rest. The look held the rest against every cash dividend on
record that day, by the platform's one test, the cash over the security's own close
before.

| Security (best rank) | Days | The step, in the payer's | A record fits the rest | Its other dates |
|---|---|---|---|---|
| #8867 WES (1,048) | 13, 2016-01-28 to 2019-01-31 | 1.55 to 1.93 | under WGP on 13 of 13 (no other letters on more than 5) | 29, none before 2019-04-30 |
| #473 AM (784) | 6, 2017-10-31 to 2019-01-31 | 1.26 to 1.62 | under AMGP on 4 of 6, and under one other set of letters as often (FELE): the rest is small here, 1.4 to 4.6 allowances, and 4 to 75 letters fit on a day, so this row shows less than the others | 29, none before 2019-04-25 |
| #4306 HR (516) | 3, 2022-01-03 to 2022-07-05 | 1.91 to 2.00 | under HTA on 3 of 3, letters it holds by a stretch | 39 |
| #2561 DD (51) | 1, 2017-07-27 | 2.52 | under DOW, letters it holds by a stretch | 41 |
| #3150 VAL (415) | 1, 2016-03-03 | 1.28 | under ESV, letters it holds by a stretch | 12 |

My reading: WGP and AMGP are the letters the two securities traded under before they
took WES and AM. The sorting gave them no stretch there because every dividend day
they had under those letters was also a dividend day of the letters they were looked
up under, and such a step is not offered to other letters (its rule 2). So without
these days WES has no dividend date before April 2019 and AM none either: three years
and a year and a half of dividends a test would not see. AM's two days with no fit
under AMGP were not looked into.

**3. Six days more, left out.** On six days a security's own record disagrees while
another security has a confirmed dividend that day under letters the security has
rows under: the six of the adjusted pair's entry. With the other's step out the record
fits on all six (five can be told; on CWBC's 2017-02-08 it is too small to tell).
They are in #366 RPT (best rank 2,646; its record under AJX), #1048 BBT (1,825; under
BHLB) and #2415 CWBC (2,967; under CVCY, four days). They stay no dates: six days in
three securities never in the top 1,800, and the adjusted pair leaves the false step
in the price on those days too, so the price and the dates say the same. The right
place for them is the sorting (a verdict for a day that is both), which is not built.

**4. On the 500's names a test reads the same months.** The 500's tickers were matched
to securities bar by bar (the day, the close and the volume as traded): 1,700,075 of
1,700,515 traded bars are found in a security, for 732 of the 734 tickers (not BRCM
and PCP); 7 tickers have their bars in two securities or more. First the days:

| The 500's row | What the security holding that bar has that day |
|---|---|
| A date, confirmed (18,533) | a date 18,526; another's step 3; a step left 1; no row 1; the bar is in no security 2 |
| A date, price only (1,190) | a date 1,180; no row 8; a step left 1; a special 1 |
| A date, too small (260) | a date 255; no row 5 |
| A special (61) | a special 61 |
| Disagrees (99) | another's step 71; disagrees 12; no row 12; a date 3; a step left 1 |

The other way, this table has a date on 19,974 bars of a 500's ticker: on 19,961 the
500's table has one too, on 10 it has no row, on 3 a record that disagrees. The 35
days one table reads as a dividend and the other does not are all listed in the
look's output. What can be said of them:

- *COG's five* (2016-01-27 to 2017-01-24, too small to tell in the 500's table; four
  of them price only under CTRA, the same security). Here #2141 has no row: the
  records are under letters it holds by a stretch alone, and a stretch runs from its
  owner's first fit to its last, so a dividend too small to fit, dated before the
  first fit, belongs to no one. A limit of the sorting, written down below.
- *COR's three* (2016-12-28, 2017-03-29, 2021-03-30) are confirmed in the 500's table
  and another security's step here. The 500's dividend dates count 21 rows that
  disagree under COR (their point 7) and the wider table 24 false steps of #39: these
  three are the difference, false steps the 500's test read as fitting a record. They
  change no month the table below counts.
- *ESV 2016-03-03 and DWDP 2017-07-27* are two of the 24 days of point 2.
- *DOC and PEAK on 2016-11-01* (price only in the 500's table, no row here), AABA
  2019-09-24, JEC 2025-05-16, BBT's two days, PEAK's two of 2019 (a record that
  disagrees there, a date here), EXE's special, INFO's two bars in no security, and
  the ten days the 500's table has no row for (ADS, ANTM, CTL, FBHS, KDP, AMG, and two
  days of #3756 under GEN, NLOK and SYMC) were not looked into one by one. The months
  below say what they come to for a test.

Then the months, which is what the dividend month reads: the deployed
`predicted_months` with the published lags, on the 500's own table and on this table
laid under the 500's tickers; counted on the 56,074 ticker-months of a member in a
known month (111 of the 125 months).

| | In both | The 500's only | This table only |
|---|---|---|---|
| A month with a dividend, the table as it is | 14,782 | 0 | 4 |
| A payer | 45,251 | 4 | 0 |
| Held (predicted and a payer), the table as it is | 18,346 | 9 (COG 5, DWDP 4) | 0 |
| **Held, with the 24 days read as dates** | **18,350** | **5 (COG)** | **0** |

So with the 24 days a test reads from the wider table 18,350 of the 18,355
ticker-months it held on the 500, and none that it did not hold.

**5. What has no date**, from the report stored with the version: 8 owned ticker-days
whose owner has no bar that day, and 42 steps under a record that was not sorted. No
cash dividend went unread, and no day without an owner has two holders.

**6. Payers by rank, rough.** Nobody is left out here (who counts is step 2d's, the
user's), so funds, preferred shares and the like are in the ranks. Counted on each of
111 rank days: a *payer* has a dividend date in the 12 months that end two months
before the rank day's month, and is *held* when one of them is 3, 6, 9 or 12 months
before. The middle of the 111 days, each column on its own:

| The top | Members of the 500 among them | Payers | Payers that are not a member | Held | Held, not a member |
|---|---|---|---|---|---|
| 500 | 368 | 339 | 45 | 158 | 22 |
| 1,000 | 497 | 645 | 245 | 310 | 116 |
| 1,500 | 501 | 917 | 513 | 447 | 251 |
| 2,000 | 502 | 1,149 | 746 | 565 | 371 |
| 3,000 | 502 | 1,576 | 1,173 | 781 | 585 |
| The 500, as its own table reads it | 505 | 407 | | 193 | |

The names never read are the payers that are not a member: from the top 1,500 on
there are more of them than the 500 gave payers. This is a count of mine on one day a
month, not the test's own, and not what a run could see (piece 4).

**What it means for the build** (decided, mine).

- *No table of its own, and no build on B.* The security dividends are the dates, and
  a small rule reads them.
- *The dates a test reads are written with a bench.* The event test takes a dates
  table only if it names the daily history the test prices on, by its content hash,
  and it reads the dates by that history's tickers (`event_test_service.py`). A
  security has a name of its own only on a bench. So the bench (step 2d) writes its
  dividend dates beside its history and its members, as a dividend dates version of
  the kind the test already loads. Nothing in the test changes.
- *The 24 days are dates; the six are not*, as points 2 and 3 say.

**The rule, built** on `research/wider-bench-dividend-dates`.

- `research/event_test/security_dividend_dates.py`: `security_dividend_dates(rows)`
  gives every security's dates from the security dividends' rows, with the dividend
  dates' own columns (the security in the ticker's place) and a mark, `step_left`. A
  day read as the security's dividend is a date as it stands. Another security's step
  that leaves a step is a date read as price only: its part is the rest of the step,
  its allowance the two allowances added, and it carries no cash, no record and no
  mark of a special (the record of that day is the payer's). A rest of a split's size
  is no date. Nothing else is a date.
- *One test, shared.* Whether a step is left (`leaves_a_step`), the payer's own step
  of the day (`owner_steps`) and the rest (`rest_of_a_step`) are now three functions
  in `research/event_test/security_dividends.py`. The adjusted pair's rule and its
  service call them, and so do the dates: a price and a date cannot part. The
  arithmetic is the one that built the stored pair, moved and not changed.
- *Tests.* 23 new: 22 of the rule, among them one that holds the dates against the
  adjusted pair on the same made-up bars and one that reads them through
  `predicted_months` under a bench's names; and 1 of the service, that each false
  step is handed to the rule with its payer's own step (nothing tested that before).
  35 faults were put into the rule, the shared functions, the pair's rule and the
  service on purpose, one at a time, in memory (no file of the repository written):
  34 are caught, and the one that is not changes nothing that can be seen (a row that
  is another security's is kept only where a step is left). The unit suite, run a
  folder at a time on the laptop: 7,506 passed, none failed. The hooks (ruff, format,
  mypy) pass.

**Tried on the whole of B's data, read-only** (`look_wider_dividend_dates_rule.py`, a
thirty-first look, sha256 `4c5b5fffeb8d0456`; the branch's code laid over the deployed
`fc68e5b40` by a read-only mount, under the job lock; 30 seconds, 1.2 GiB; on B
`~/rehearsals/wider_dividend_dates_rule_look_20261206T071714Z`). Nothing was stored or
registered, the overlay is removed, and B's checkout is clean on `fc68e5b40`.

| Check | Result |
|---|---|
| The four changed modules are the overlay's; the pair's rule and the dates hold the same `leaves_a_step` | yes; yes |
| The adjusted pair planned with the branch's code: its content hash is the stored version's and look 29's (`3fb15b6756d44064`) | planned, nothing written; yes; yes |
| Its false steps: 410, of them level 386, leaving a step 24; counts of its report that are not the stored version's | as before; none |
| The dates the rule reads | 91,144 of 91,692 rows: confirmed 87,622, too small 3,373, price only 149 (the 24 among them); 1,033 special; 3,610 securities |
| Read by a test | 90,111, in 3,551 securities |
| The dates that are a step left | 24, in the five securities of point 2, all price only with no cash, no record and no mark |
| Every other date (91,120) is its own row of the table in every column | yes |
| On the 500's names, held ticker-months: in both; the 500's only; this table only | 18,350; 5 (COG); 0: as the design look |

**What it does not say.**

- *Nothing reads the rule yet.* No bench is cut and no dates table of a bench is
  written: that is step 2d.
- *That WGP and AMGP are the earlier letters of WES and AM* is my reading and not
  shown from our data. What is shown is that a record under those letters fits the
  rest on 13 of 13 and 4 of 6 days. For AM that is thin (other letters fit as often),
  and its six days are read as dates on the size of the step alone, as the adjusted
  pair reads them.
- *The six days of point 3* are no dates, and the false step stays in their price.
- *A dividend too small to tell, dated outside its security's stretch, has no row.*
  Seen in one of the 500's 732 tickers (COG, five days); how many such days the wider
  table lacks was not counted.
- *3.7% of the dates are too small to tell* (1.3% on the 500): the step neither shows
  nor contradicts the record. Of the table's 3,373 such rows 2,386 are under looked-up
  letters alone, outside any stretch (the sorting's entry).
- *The days of point 4 that were not looked into* stand as listed there.
- *The payers by rank* are rough: nobody is left out, and the count is not the test's.
- The earnings dates on the wider history are not touched.
- No outside source was held against any of it: the second opinion is the 500's own
  table, made from the same provider's answers.
- Box A has none of this data, and nothing ran there.
- Nothing about any idea: no return was worked out, and no price or amount printed.
  The looks print counts, tickers, days, security ids, ranks, and steps as multiples
  of another step or of the allowance.

**Next.** A bench the tests read (step 2d): its design look first, read-only, then who
counts, which is the user's. The bench writes its daily history, its members by date
and its dividend dates. After it the earnings dates on the wider history, and what a
run of each idea could see on the names never read (piece 4).
