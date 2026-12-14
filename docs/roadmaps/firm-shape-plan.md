# The firm shape: the closest realistic recreation of a quant firm, at a tiny scale

Started 2026-12-14 with the user, after three published ideas read on the event test with
no finding. **The user's direction:** think like a quant firm and build the closest
realistic recreation of what one does, wherever the obstacle is design or thinking rather
than money or headcount. The current work goes on first (Lane 1, direction page); this
page is the long-term shape that work fits into. It is a plan, not a record of results:
nothing here has been run.

| For | Read |
|---|---|
| Where the project stands, and the board of current work | `direction.md` |
| The levers this page orders, with their concepts and costs | `strategy-quality-roadmap.md`, section 5 |
| Lane 1's rule, written down before it is tested | `strategy-quality-roadmap.md`, section 3a |
| What research ran and what it found | `research-generation-plan.md` |

## 1. Why a firm finds what we did not

A firm runs five models (Narang, *Inside the Black Box*): the **alpha model** (what to
expect), the **risk model** (what can go wrong), the **transaction cost model** (what
trading costs), the **portfolio construction model** (from expectations to weights), and
the **execution model** (how the orders are worked). Most of our effort so far went into
the alpha model, with parts of risk (the safety layer) and execution (the loop on Box A).

The key difference is how small edges are used. Grinold's fundamental law of active
management: **IR ≈ IC × √breadth**, skill per bet times the square root of independent
bets. A firm's single signal is typically tiny (right 51% of the time, not 50%). Alone it
is what our event test calls "a smaller edge could not be told". The firm never needs to
tell it alone: it combines hundreds of such signals over thousands of names, hedges the
market out, and sizes with leverage, so many small, unreliable edges add up to a steady
one. Our test so far asked a stricter question: does one simple idea, alone, buy-only,
show an edge big enough to see in nine years? That question guards against fooling
ourselves, and by design it rejects the small edges firms live on.

Alpha classes (the book's six): tested here are trend and reversion (price only) and
events (dividend and earnings dates). **Never tested: value, growth and quality**; they
need company fundamentals, which the platform does not read today.

## 2. Each part of a firm: what a tiny version can copy

| Firm part | Copyable? | At our scale |
|---|---|---|
| Fundamentals data | Yes, free | The SEC's structured financials (XBRL, about 2009 on), point-in-time through each fact's filing date. Also free: insider trades (Form 4), fund holdings (13F), short interest (FINRA), macro (FRED) |
| Longer, survivorship-free history | Yes, at a cost or through a university | CRSP and Compustat through WRDS if the user's university subscribes (to be asked); paid retail sets such as Norgate or Sharadar (prices and fundamentals from about 1998; a few hundred dollars a year, check current pricing) |
| Alternative data (cards, satellites, web) | No | Paid and expensive: left out |
| Many signals, combined (alpha model) | Yes | A library of pre-declared signals, each standardised across names and combined into one score, tested once (library v3 did this for price signals only) |
| Long and short, market-neutral | Mostly | The event test already measures baskets net of the market, the hedged view. Live, a short SPY position hedges the market cheaply; shorting single names adds borrow cost |
| Leverage | Possible, not advised | Only after something has proven itself, and never to make a small edge look big |
| Risk model | Yes | Exposures to the market, size and sectors; a volatility target |
| Transaction cost model | Roughly | Costs from spreads and volume by name; monthly, low-turnover strategies keep them small |
| Portfolio construction | Yes | An optimiser (for example cvxpy) from scores to weights within risk and turnover limits |
| Execution | Partly | Monthly trades at the close suit our size; speed and routing are out of reach and do not matter for slow strategies |
| Breadth | Already | The top-3,000 bench, dead companies included |
| People and decades | Replaced by process | Cards, automatic attempt counting (P3), one command per idea (P4), a monthly research job on B |

**What stays out of reach:** paid alternative data, speed, and decades of history unless
bought or borrowed. **Crowding:** published signals are traded by everyone, so their
prices move before the edge can be collected; published patterns earn about half as much
after publication (McLean and Pontiff, 2016). Our own readings fit it: the dividend month
measured about a third of its paper's size, the earnings month about a quarter.

## 3. The order: five steps

1. **Lane 1** (now; direction page, L1.4 to L1.6). A published multi-asset trend rule on
   Box A. It also builds the pieces every later step needs: a strategy that sees all its
   names at once, decides monthly, and is sized over its own names; a test that reads ten
   years of daily bars for a monthly rule.
2. **A fundamentals pipeline.** The SEC's structured financials as a versioned,
   point-in-time dataset on the bench's names (the filing date as the day a number is
   known). Opens value, growth and quality.
3. **A combined alpha score.** Several signals, each from published research and declared
   before any is read, combined into one score over the bench; one card, one look,
   measured buy-only and hedged. This changes lever 3's order: weak signals are combined
   before any works alone, rather than after several work.
4. **A risk model and portfolio construction.** From scores to a risk-controlled
   portfolio; an SPY hedge as an option for a market-neutral sleeve.
5. **The research process automated.** Attempt counting by the system (P3), one command
   per idea (P4), a monthly research job on B.

Beside them, when it is worth the money or the asking: **longer history** (WRDS through
the university first, then a paid set), which narrows how small an edge a test can see
(strategy roadmap, lever 2: a Sharpe of 0.5 is known to about ±0.34 on 10 years, ±0.25 on
about 18).

## 4. How it maps to the strategy roadmap's levers

| Firm part | Lever (strategy roadmap, section 5) |
|---|---|
| Horizon and style: daily, cross-sectional | Lever 1 |
| Longer, survivorship-free history | Lever 2 |
| Combining weak signals | Lever 3 (here: combined before any works alone) |
| Costs and execution | Lever 4 |
| Fundamentals and other inputs | Lever 5 |
| Evaluation rigour | Lever 6 (built) |
| Search | Lever 7 |
| Risk model | Not a lever yet: step 4 here |
| Portfolio construction | Not a lever yet: step 4 here |
| A hedged sleeve, live | Not a lever yet: step 4 here |
| The research process | Direction board P3 and P4: step 5 here |

## 5. What to expect

At best, a small, honest, diversified edge: a few percent a year over the market, or a
smoother ride with smaller falls (Lane 1's aim), not a firm's returns. For one person that
can matter: 2% a year over the market for 20 years is about half as much money again at
the end. A small edge is uncertain and lumpy, and can trail the market for years before it
shows; that is why every step keeps the card discipline (declared first, its reach
measured, one look). The machinery built and tested this way is worth having even where
it says no.

## 6. Log

| Date | Entry |
|---|---|
| 2026-12-14 | Started with the user: the five models, the fundamental law, what a tiny version can copy, the five steps, and how they map to the levers. Current work goes on first (Lane 1). Nothing here is decided beyond the direction and the order; each step's design comes with its own decisions |
