<div align="center">

<img alt="Quant Desk 24/7: the hedge fund desk that never sleeps. GPT-6.3 Astra builds, a 7-test gate and Grok Bot's Critic try to kill every strategy." src="assets/banner.png" width="100%">

# Quant Desk 24/7

**A hedge fund research desk that never closes: GPT-6.3 Astra builds the strategies funds published, a 7-test gate and a Critic try to kill each one, and only the survivors reach a paper account.**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-1f2328?style=flat-square)](LICENSE)
![Strategies](https://img.shields.io/badge/fund_strategies-11-e5322d?style=flat-square)
![Gate](https://img.shields.io/badge/robustness_gate-7_tests-0969da?style=flat-square)
![Agents](https://img.shields.io/badge/Grok_Bot-7_agents_%2B_Critic-000000?style=flat-square)
![GPT-6.3 Astra](https://img.shields.io/badge/GPT--6.3_Astra-night_shift-10a37f?style=flat-square)
![Mode](https://img.shields.io/badge/trading-paper_only-1a7f37?style=flat-square)
[![Follow @carm1nee](https://img.shields.io/badge/Follow-@carm1nee-000000?style=flat-square&logo=x&logoColor=white)](https://x.com/intent/follow?screen_name=carm1nee)

</div>

```text
 GPT-6.3 Astra in Codex         Grok Bot, 24/7 on its cloud computer               you              paper
+---------------------+  PR   +--------------------+    +------------------+    +------------+    +------------+
| reads a fund paper  | ----> | 7-TEST GATE        | -> | CRITIC           | -> | JANE       | -> | PAPER      |
| rebuilds its rule   |       | 20+ trades         |    | costs x2         |    | STREET     |    | ACCOUNT    |
| tunes on unlocked   |       | Sharpe IS and OOS  |    | +1 day of lag    |    | GATE       |    |            |
| years only          |       | max drawdown       |    | best market out  |    | the tutor  |    | risk limits|
| opens a PR, never   |       | walk-forward       |    | settings +-50%   |    | quizzes    |    | in code,   |
| merges              |       | 2x costs           |    | future cut off   |    | you to     |    | kill switch|
|                     |       | Deflated Sharpe    |    | VALIDATOR: all   |    | level 4/5  |    |            |
|                     |       |                    |    | again at 1.5x    |    |            |    |            |
+---------------------+       +--------------------+    +------------------+    +------------+    +------------+
  context: TradingAgents (cited research), SEC 13F (what Citadel, Jane Street, Renaissance... bought),
           TradingView packets (one JSON per candle)
```

## What this is

A research desk in a box, built for two AI agents that can now work for hours alone.

- **GPT-6.3 Astra builds.** OpenAI released GPT-6.3 Astra on December 11, 2026. In Codex, Persistent mode keeps
  one task alive for up to 24 hours. `astra/night.sh` gives it one job per night: take a strategy a fund
  published (AQR, WorldQuant, Bridgewater, Thorp, the Turtles...), read the paper, rebuild the code to match it,
  test it on years it never saw, and open a pull request titled with the verdict. It never merges.
- **Grok Bot runs the desk.** xAI's Grok Bot gives each user one persistent cloud computer shared by named
  Bots, each with one job, on schedules or GitHub triggers. `GROKBOT.md` turns that into a 24/7 desk: 7 agents
  plus a **Critic** whose only job is to kill every strategy that reaches it.
- **The code decides, not a prompt.** Every test, threshold and risk limit is Python in this repo. The agents
  run it, read the files it writes and report. No language model runs inside the desk.
- **You are the last gate.** Before any strategy reaches the paper account, Jane Street's own tutor skill
  ([janestreet/agent_skills](https://github.com/janestreet/agent_skills)) quizzes **you** until you can explain it.
- **Paper only.** There is no live-trading code in this repository.

## Quick start

```bash
git clone https://github.com/Carm1ne6/quant-desk-24-7 && cd quant-desk-24-7
pip install -e .
qdesk demo
```

`qdesk demo` runs the whole desk on a synthetic market in seconds, offline, with no keys: the Scout reads the
markets, the Researcher backtests every strategy and its settings sweep, the gate and the Critic do their work,
two planted fakes get caught, and the survivors are paper-traded through 252 days the research never saw.
For a screen recording, `qdesk demo --pace 55` spreads the same run over about 55 seconds; every line fits a
120-column terminal. The tests run offline too: `pip install -e ".[dev]"`, then `python -m pytest -q`.

<!-- demo:start -->
```text
$ qdesk demo
   QUANT DESK 24/7  | SYNTHETIC DEMO | offline | no keys | paper only
  Astra builds -> 7-test gate -> Critic -> Jane Street gate -> paper account
  11 fund strategies, 20 synthetic markets, seed 7

STRATEGY RESEARCHER  every strategy at its paper settings + a sweep of its tuned settings, 5 bps fee + 5 bps slippage
  bt 001/087  aqr-tsmom                  paper settings             Sharpe   0.87  trades    509
  bt 002/087  aqr-tsmom                  lookback_days=182          Sharpe   0.81  trades    571
  bt 003/087  aqr-tsmom                  lookback_days=274          Sharpe   1.23  trades    530
  bt 004/087  aqr-tsmom                  lookback_days=456          Sharpe   0.91  trades    480
  bt 005/087  aqr-tsmom                  lookback_days=548          Sharpe   0.78  trades    458
  ...
  bt 086/087  thorp-kelly-sizing         fraction=0.625             Sharpe   0.16  trades   1028
  bt 087/087  thorp-kelly-sizing         fraction=0.75              Sharpe   0.16  trades   1028

THE GATE, PER STRATEGY  86 backtests clustered into 25 independent ideas for the Deflated Sharpe
    aqr-tsmom | DIES | Sharpe 0.96 / 0.65 | max DD 29.1% | DSR 0.67 | DSR 0.67 < 0.90
    aqr-century-trend | SURVIVES | Sharpe 1.65 / 0.74 | max DD 10.8% | DSR 0.97 | -
    aqr-momentum-rank | DIES | Sharpe -0.59 / -0.48 | max DD 66.6% | DSR 0.00 | IS Sharpe -0.59 < 0.50 (+5 more)
    aqr-betting-against-beta | DIES | Sharpe -0.81 / 0.16 | max DD 65.2% | DSR 0.00 | IS Sharpe -0.81 < 0.50 (+5 more)
    avellaneda-lee-stat-arb | DIES | Sharpe 1.16 / 0.85 | max DD 6.1% | DSR 0.88 | DSR 0.88 < 0.90
    pairs-trading-gatev | SURVIVES | Sharpe 1.44 / 1.82 | max DD 10.2% | DSR 0.99 | -
    worldquant-101 | DIES | Sharpe -3.99 / -4.45 | max DD 95.0% | DSR 0.00 | IS Sharpe -3.99 < 0.50 (+5 more)
    bollerslev-vrp | SKIPPED | - | - | - | needs implied volatility: a VIX or DVOL frame, or an 'iv' column
    turtle-trading | SURVIVES | Sharpe 1.01 / 1.55 | max DD 18.4% | DSR 0.93 | -
    bridgewater-all-weather | DIES | Sharpe -0.03 / 0.22 | max DD 30.4% | DSR 0.03 | IS Sharpe -0.03 < 0.50 (+4 more)
    thorp-kelly-sizing | DIES | Sharpe -0.04 / 0.57 | max DD 59.7% | DSR 0.06 | IS Sharpe -0.04 < 0.50 (+3 more)

CONTROLS  two fakes the desk must catch; never registered, never traded
  peek-tomorrow  a planted look-ahead bug: it reads tomorrow's prices
    peek-tomorrow | SURVIVES | Sharpe 42.14 / 40.18 | max DD 0.0% | DSR 1.00 | -
    CRITIC | DISAGREE | look-ahead: weights up to 2021-02-02 move by 0.05 when later prices are cut | future data
    CAUGHT by the Critic
  coin-flip-0  random long / short positions
    coin-flip-0 | DIES | Sharpe -0.46 / -0.30 | max DD 24.9% | DSR 0.00 | IS Sharpe -0.46 < 0.50 (+4 more)
    CRITIC | AGREE | IS Sharpe -0.46 < 0.50 (+4 more) | IS Sharpe
    CAUGHT by the gate

THE GATE  10 strategies, 7 tests, in order
  tested                    10  ████████████████████████████████
  20+ trades                10  ████████████████████████████████
  Sharpe IS >= 0.5           5  ████████████████░░░░░░░░░░░░░░░░
  Sharpe OOS >= 0.5          5  ████████████████░░░░░░░░░░░░░░░░
  max drawdown <= 35%        5  ████████████████░░░░░░░░░░░░░░░░
  walk-forward >= 60%        5  ████████████████░░░░░░░░░░░░░░░░
  profitable at 2x costs     5  ████████████████░░░░░░░░░░░░░░░░
  deflated Sharpe >= 0.90    3  ██████████░░░░░░░░░░░░░░░░░░░░░░
  skipped (needs an input the synthetic market does not have): bollerslev-vrp

VALIDATOR + CRITIC  survivors again at 1.5x costs, then the Critic tries to kill each one
  aqr-century-trend
    aqr-century-trend | SURVIVES | Sharpe 1.57 / 0.66 | max DD 11.5% | DSR 0.94 | -
    future data         0  ok    past weights unchanged when the future is removed
    lag +1           1.36  ok    Sharpe 1.36 -> 1.36 with one more day of lag
    costs x2         1.21  ok    Sharpe 1.36 -> 1.21 at 2x fees and slippage
    best market      1.01  ok    Sharpe 1.36 -> 1.01 without TR4, its best market
    params +-50%     1.33  ok    worst of 4 nearest settings: cov_days=378 gives Sharpe 1.33 vs 1.36
    CRITIC | AGREE | none found | 5 reruns passed
  pairs-trading-gatev
    pairs-trading-gatev | SURVIVES | Sharpe 1.38 / 1.76 | max DD 10.3% | DSR 0.99 | -
    CRITIC | AGREE | none found | 5 reruns passed
  turtle-trading
    turtle-trading | DIES | Sharpe 0.84 / 1.37 | max DD 19.1% | DSR 0.84 | DSR 0.84 < 0.90
    CRITIC | not run | gate failed at higher costs | -

JANE STREET GATE  janestreet/agent_skills socratic-tutor quizzes YOU before paper
  waiting for your quiz: aqr-century-trend, pairs-trading-gatev
  level 4 of 5 on every subskill, then: qdesk clear <strategy> --map .desk/gate/<strategy>.md
  the replay below assumes you passed, to show what the paper account would have done

PORTFOLIO MANAGER + RISK OFFICER  corr > 0.7 merged, inverse vol, 12% vol target, cap 30%
  strategy             weight in the book
  -------------------  ------------------
  aqr-century-trend                 0.30x
  pairs-trading-gatev               0.30x
  limits in code: throttle to 0 at 15% drawdown, daily halt 2%, gross <= 1x, kill switch

PAPER REPLAY  the 252 locked days, one bar at a time: signal at the close, fill at the next open
  replay ████████████████████████████ 252/252  2024-08-29  equity $11,556  drawdown 0.1%  fills 2958
                                return  Sharpe  max drawdown
  ----------------------------  ------  ------  ------------
  desk, paper                    16.5%    3.06          2.3%
  equal weight, all 20 markets   14.5%    1.05          7.7%
  2958 paper fills, lowest risk multiplier 0.85, 1 day halted by the daily loss limit. Synthetic data: not a forecast.

DONE  10.1s  every number above is in .desk-demo/: demo.json, verdicts.jsonl, winners.json, fills.jsonl
```
<!-- demo:end -->

The synthetic market has planted edges (trend in `TR*`, mean reversion in `MR*`, pure noise in `NZ*`), so a sound
process should find the first two and reject the third. Demo numbers come from that synthetic market. They show
that the machinery works, not that any strategy makes money. Every number is also in `.desk-demo/demo.json`.

## Run it 24/7 with Grok Bot, in one message

Send this to your Grok Bot:

```text
Install https://github.com/Carm1ne6/quant-desk-24-7 on your cloud computer. Follow GROKBOT.md and set up the paper-trading research desk to run 24/7.
```

Grok Bot then works through [`GROKBOT.md`](GROKBOT.md):

| Step | What Grok Bot does |
|:-:|---|
| 1 | Clones the repo onto its cloud computer and installs it |
| 2 | Runs `qdesk demo` and `qdesk doctor` to prove the machine works (no keys) |
| 3 | Asks you 3 questions: markets, paper capital, paper broker |
| 4 | Writes `desk.yaml` and starts `qdesk start`, the 24/7 desk process |
| 5 | Creates 7 Bots from [`bots/`](bots/) and sets their routines from [`routines/ROUTINES.md`](routines/ROUTINES.md) |
| 6 | Sends you the first brief. Then one at 07:30 and one at 16:30 New York time |

Reply `status` at any time, or `kill` to stop all trading.

## Run the night shift with GPT-6.3 Astra in Codex

```bash
npm install -g @openai/codex
./astra/setup.sh                              # pip install -e ., skill links, Jane Street's socratic-tutor
./astra/night.sh                              # one headless night: codex exec -m gpt-6.3-astra
STRATEGY=aqr-tsmom ./astra/night.sh           # or pick the strategy
ASTRA_EFFORT=persistent ./astra/night.sh      # up to 24 h on one task (turn Persistent mode on in Codex first)
```

Astra reads [`AGENTS.md`](AGENTS.md) and [`RESEARCH.md`](RESEARCH.md), then follows
[`astra/prompts/night.md`](astra/prompts/night.md): pick one strategy, quote its rule from the paper, fix the code
where it differs, tune only with `qdesk gate <strategy> --lock-months 24`, take one shot at the locked years,
run `qdesk critic`, and open a pull request on `research/<strategy>-<date>` whose title is the verdict line:

```text
STRATEGY | SURVIVES or DIES | SHARPE IS / OOS | MAX DD | DSR | WHAT KILLED IT
```

The Critic Bot reruns the PR's code and comments `CRITIC | AGREE or DISAGREE | flaw | test`. A human merges.
Put `night.sh` in cron and it runs every night.

### The self-improving night

Every kill is written down and becomes the next night's work. The desk keeps one **journal**, a GitHub issue
with the label `journal`; the Critic comments every `DISAGREE` on it and the Validator every demotion. With
`PROMPT=improve`, Astra follows [`astra/prompts/improve.md`](astra/prompts/improve.md): read the last 7 days of
the journal, turn every kill into a test for tonight, sweep, pick the setting whose **worst** neighbour (x0.5 and
x1.5 of each setting) is best instead of the best Sharpe, attack it with tonight's tests, take one shot at the
locked years, open the PR and write tonight's lesson back to the journal.

```bash
gh label create journal --description "the desk's kills, one line each" 2>/dev/null
gh issue create --label journal --title "Journal" --body "CRITIC and VALIDATOR lines, one per kill."
# crontab -e: every night at 22:00 UTC
0 22 * * * cd ~/quant-desk-24-7 && PROMPT=improve ASTRA_EFFORT=persistent ./astra/night.sh
```

## The strategies

Each one is a pure function from prices to target weights, rebuilt from its source, with the source's own words
next to it (`qdesk strategies`). Row t of the weights only uses data up to the close of t; the tests check this
for every strategy by changing future prices.

<!-- strategies:start -->
| Strategy | Firm | Paper | Rule (as coded) |
|---|---|---|---|
| **aqr-tsmom** | AQR Capital Management | [Moskowitz, Ooi, Pedersen (2012)](https://w4.stern.nyu.edu/facdir/lpederse/papers/TimeSeriesMomentum.pdf) | Monthly: sign of each instrument's 12-month return, sized to 40% volatility (EWMA, centre of mass 60 days), divided by the number of instruments. Our guard: at most 10x per instrument. |
| **aqr-century-trend** | AQR Capital Management | [Hurst, Ooi, Pedersen (2017)](https://fairmodel.econ.yale.edu/ec439/hurst.pdf) | Monthly: average of the 1, 3 and 12-month return signs, each position sized 1/volatility, the book scaled to 10% ex-ante volatility from up to 3 years of covariance (at least 1 year). Our guard: scale factor at most 6x. |
| **aqr-momentum-rank** | AQR Capital Management | [Asness, Moskowitz, Pedersen (2013)](https://w4.stern.nyu.edu/facdir/lpederse/papers/ValMomEverywhere.pdf) | Monthly: rank on the 12-month return skipping the latest month, weight = c x (rank - mean rank), $1 long and $1 short. Momentum leg only. |
| **aqr-betting-against-beta** | AQR Capital Management | [Frazzini, Pedersen (2014)](https://w4.stern.nyu.edu/facdir/lpederse/papers/BettingAgainstBeta.pdf) | Monthly: beta = 5-year correlation (3-day returns) x 1-year volatility ratio, shrunk 0.6 x beta + 0.4; long low-beta, short high-beta by rank, each side levered to beta 1. |
| **avellaneda-lee-stat-arb** | Avellaneda & Lee (NYU Courant) | [Avellaneda, Lee (2010)](https://math.nyu.edu/~avellane/AvellanedaLeeStatArb071108.pdf) | Daily: 60-day regression on an equal-weight sector index, OU fit of the cumulative residual, s-score bands 1.25 / 0.50 / 0.75, only if kappa > 252/30. Long = buy $1/N, sell beta dollars of the index. |
| **pairs-trading-gatev** | Gatev, Goetzmann & Rouwenhorst (Yale) | [Gatev, Goetzmann, Rouwenhorst (2006)](https://www.nber.org/papers/w7032) | 12-month formation picks the 5 closest pairs by squared distance of normalised prices; 6-month trading opens at 2 formation sd, closes at the crossing or on the last day. |
| **worldquant-101** | WorldQuant (formulas by Zura Kakushadze) | [Kakushadze (2016)](https://arxiv.org/abs/1601.00991) | Daily: Alphas #101, #12, #6 and #53 (OHLCV only), each ranked across assets and made dollar neutral, averaged, gross 1. |
| **bollerslev-vrp** | Bollerslev, Tauchen & Zhou (Duke, Federal Reserve Board) | [Bollerslev, Tauchen, Zhou (2009)](https://www.federalreserve.gov/econres/feds/expected-stock-returns-and-variance-risk-premia.htm) | VRP = implied variance - 21-day realised variance. Our rule: every 21 days refit future 21-day return on VRP with realised targets only; hold the market if the forecast is positive, else cash. |
| **turtle-trading** | Richard Dennis & William Eckhardt (the Turtles) | [Original Turtle Trading Rules](https://www.tradingblox.com/originalturtles/originalturtlerules.pdf) | Donchian breakouts: 20-day in / 10-day out and 55-day in / 20-day out, half the book each; 1% of equity per N (20-day ATR); one unit per market; gross capped at 2x. |
| **bridgewater-all-weather** | Bridgewater Associates | [Bridgewater Associates (2012)](https://www.bridgewater.com/resources/all-weather-story.pdf) | Monthly, long only, unlevered: equal risk. With the paper's ETF map, inverse vol inside each of the four environments and equal risk across them; otherwise inverse-vol weights per asset. |
| **thorp-kelly-sizing** | Edward O. Thorp | [Thorp (2006)](https://www.gwern.net/doc/statistics/decision/2006-thorp.pdf) | Monthly: f* = m / s^2 per asset from the trailing 252 days, times 0.5 (half Kelly), long only, total exposure capped at 2x. Also a sizing overlay: qdesk.portfolio.kelly_fraction. |
<!-- strategies:end -->

Two more live in `qdesk/strategies/examples.py` and are never registered: `peek-tomorrow`, a planted look-ahead
bug that sails through all 7 statistical tests and that the Critic must catch, and `coin-flip`, random positions
the gate must reject. The demo runs both as controls.

## The gate

Run a few hundred backtests and some will look excellent by chance. A strategy is a survivor only if it passes
all 7 tests (`qdesk/gate.py`), with 5 bps fees and 5 bps slippage on every trade:

| # | Test | Bar | What it rejects |
|:-:|---|---|---|
| 1 | Trades | at least 20 | a few lucky trades |
| 2 | Sharpe in-sample (first 70%) | at least 0.5 | no edge |
| 3 | Sharpe out-of-sample (last 30%, never used for selection) | at least 0.5 | overfitting |
| 4 | Max drawdown | at most 35% | a book no one could hold |
| 5 | Walk-forward | positive Sharpe in at least 60% of periods | one lucky stretch |
| 6 | 2x fees and slippage | still profitable | edges that exist only before costs |
| 7 | Deflated Sharpe Ratio (Bailey and Lopez de Prado, 2014) | at least 0.90 | selection luck from testing many ideas |

The Researcher backtests every strategy at its paper settings plus a sweep of each tuned parameter at 0.5x,
0.75x, 1.25x and 1.5x. Every backtest counts as a trial, and trials are correlation-clustered before the Deflated
Sharpe counts them: nine settings of one idea count as about one idea. One choice is ours: the variance of the
trials' Sharpe ratios defaults to 1/(T-1), the spread a Sharpe estimate shows with no skill at all. The paper's
cross-trial variance is there too (`sr_var="trials"` in `qdesk/gate.py`), and it is stricter.

## The Critic

The gate checks statistics. The Critic (`qdesk/critic.py`, `qdesk critic <strategy>`) does not trust them: it
recomputes the weights and the backtest itself and attacks the strategy five ways. Every rerun must keep at least
half of the strategy's own Sharpe.

| Check | The question |
|---|---|
| Future data | Cut the history at 70%: do the past weights stay exactly the same? If not, the strategy reads the future. |
| One extra day of lag | Does the edge survive when every signal trades a day later? |
| Costs x2 | Does it survive when fees and slippage double? |
| Best market removed | Does it work without the single market that made the most money? |
| Every setting +-50% | Do the nearest settings (4 for two parameters) all hold up, or does it sit on a lucky spike? |

It ends with one line, `CRITIC | AGREE or DISAGREE | flaw | test`. A strategy the Critic disagrees with never
reaches paper. In the demo, a planted look-ahead bug passes all 7 gate tests with a Sharpe no real strategy has, and the
future-data check kills it.

## The desk: 7 agents and a Critic

The desk process (`qdesk run`, or `qdesk start` in the background) runs every agent on its own schedule in
parallel threads. Each agent is Python in [`qdesk/agents/`](qdesk/agents/) plus a Grok Bot role card in
[`bots/`](bots/). The code does the math; the Bot runs it and reports. Every decision is a line in
`.desk/decisions.jsonl`.

| Agent | Schedule | Job | Never |
|---|---|---|---|
| **Chief of Staff** | briefs 07:30 and 16:30 New York | the only Bot that talks to you; health checks, restarts | changes a limit |
| **Market Scout** | every 60 min | trend and volatility regime, data age, TradingView packets | recommends a trade |
| **Strategy Researcher** | nightly 22:00 UTC | every strategy and its sweep through the 7-test gate | approves its own work |
| **Validator** | every 6 h | survivors again at 1.5x costs, then the Critic | edits a strategy |
| **Critic** | on every research PR | future data cut off, +1 day lag, 2x costs, best market out, settings +-50% | merges or pushes |
| **Portfolio Manager** | every 15 min | correlation above 0.7 merged, inverse volatility, 12% vol target, 30% cap | sends an order |
| **Risk Officer** | every 15 min | drawdown throttle, 2% daily halt, 1x gross, stale data, kill switch | loosens a limit |
| **Execution Trader** | every 15 min | paper fills at the next price, every fill logged | trades its own idea |

A strategy moves through `candidate` (passed the gate) -> `approved` (passed again at 1.5x costs and the Critic
agreed) -> `cleared` (you passed the Jane Street gate). Only `cleared` strategies are traded. Anything that
fails later is `demoted` and leaves the book.

## The Jane Street gate

The desk never paper-trades a strategy its human cannot explain. When a strategy is approved, your Chief of
Staff runs Jane Street's `socratic-tutor` skill: a diagnostic, a skill map of 4 to 10 subskills (why the edge
exists, when it loses, sizing, costs, the unseen-data tests, what the Critic tried), and one question at a time.

> "These skills are exported from our internal repository, where we use them day to day"
> Jane Street, README of janestreet/agent_skills

You pass at level 4 of 5 on every subskill. Then you run `qdesk clear <strategy> --map .desk/gate/<strategy>.md`,
which reads every level in the saved map and refuses unless all are at 4 or above.
See [`firms/jane-street-gate/SKILL.md`](firms/jane-street-gate/SKILL.md).

## Risk controls

The limits live in code ([`qdesk/risk.py`](qdesk/risk.py)). `desk.yaml` can make them stricter; a looser value is
replaced by the code default and reported.

| Control | Default | What happens |
|---|---|---|
| Broker | paper | built-in simulator or an Alpaca paper account; there is no live-trading code |
| Drawdown throttle | 15% | every target x max(0, 1 - drawdown / 15%); flat at 15% |
| Daily loss | 2% | no new risk until tomorrow, only reductions |
| Gross exposure | 1x equity | everything scaled down to fit |
| Stale data | 72 hours | no new risk in that market |
| Kill switch | `qdesk kill` | every target is 0 on the next loop; only a human runs `qdesk resume` |
| Jane Street gate | on | nothing trades until you clear it |

## Research and data around the desk

| | What | Command |
|---|---|---|
| [TradingAgents](firms/tradingagents/SKILL.md) | TauricResearch's research terminal (Apache-2.0), called through its CLI: a cited answer on a ticker before its strategy is approved. It researches; it does not trade. | `qdesk research SPY --strategy aqr-tsmom` |
| [SEC 13F](firms/sec-13f/SKILL.md) | what Citadel, Jane Street, Renaissance, Bridgewater, Two Sigma, D. E. Shaw, Millennium, AQR and Point72 bought, added, cut and sold last quarter, from SEC EDGAR | `qdesk 13f` |
| [Citadel](firms/citadel/SKILL.md) | FastFill, rebuilt from SEC Release 33-10280 in [Carm1ne6/citadel-fastfill](https://github.com/Carm1ne6/citadel-fastfill), plus Citadel Advisors' 13F | see the skill |
| [TradingView](qdesk/tradingview.py) | a webhook receiver for the GPT-6.3 Astra Indicator's `gpt-6.3-astra/v1` packets; the Scout reads them as context | `qdesk packets serve --token <secret>` |

Live data needs `pip install -e ".[live]"`: Binance's public market data (no key) or Yahoo Finance, set with
`qdesk init --source binance` or `--source yfinance`. `qdesk.data` also loads Deribit's public DVOL index, the
implied-volatility input `bollerslev-vrp` needs. The demo and the tests never touch the network.

## Commands

| Command | What it does |
|---|---|
| `qdesk demo [--pace 55]` | the whole desk on the synthetic market, offline |
| `qdesk doctor` | checks Python, the engine, config, data, broker and optional tools |
| `qdesk init` | writes `desk.yaml`: source, markets, paper capital, broker |
| `qdesk run [--once]` | the desk 24/7 in the foreground, or one full cycle |
| `qdesk start` / `qdesk stop` | the desk 24/7 in the background |
| `qdesk tick <agent>` | one agent now: `scout`, `researcher`, `validator`, `portfolio`, `risk`, `execution`, `chief`, `trade`, `night` |
| `qdesk gate <strategy or file.json> [--lock-months 24]` | the 7-test gate on one strategy, ending with the verdict line |
| `qdesk critic <strategy> [--full]` | the Critic's five reruns, ending with the Critic line (on a strategy the gate killed it agrees and stops, unless `--full`) |
| `qdesk status [--json]` | desk process, agents, paper equity, flags, strategies waiting for you |
| `qdesk brief [--raw]` | a fresh Chief of Staff brief |
| `qdesk strategies [--json]` | the registry: firm, paper, link, quote, rule, source file |
| `qdesk research <TICKER>` | cited research from TradingAgents, saved to `.desk/research/` |
| `qdesk packets [serve]` | TradingView packets received, or the receiver itself |
| `qdesk 13f` | the funds' 13F changes (needs network and `SEC_USER_AGENT`) |
| `qdesk clear <strategy> --map <file>` | records a passed Jane Street gate quiz (you run it) |
| `qdesk kill [reason]` / `qdesk resume` | kill switch on / off |

Settings: [`desk.example.yaml`](desk.example.yaml). Files the desk writes: `.desk/` (listed in
[`GROKBOT.md`](GROKBOT.md#where-everything-lives)).

## What it can and cannot do

| It can | It cannot |
|---|---|
| Rebuild published fund strategies and test them with honest timing and costs | Tell you what a market will do |
| Reject lucky, fragile and look-ahead strategies with the gate and the Critic | Prove a strategy will make money: a survivor has only survived these tests |
| Run 24/7 on Grok Bot's cloud computer and brief you twice a day | Trade real money: there is no live-trading code |
| Let GPT-6.3 Astra research one strategy a night and hand you a PR | Merge, change a limit or approve a strategy for paper without you |
| Pull 13F filings, cited research and TradingView packets as context | Turn that context into trades on its own |

## Repository layout

```text
quant-desk-24-7/
├── qdesk/               the Python package and the `qdesk` command
│   ├── strategies/      one file per fund strategy (+ two controls that must fail)
│   ├── gate.py          the 7 tests and the Deflated Sharpe Ratio
│   ├── critic.py        the Critic's reruns
│   ├── risk.py          the hard limits and the kill switch
│   ├── agents/          the 7 agents
│   └── supervisor.py    the 24/7 scheduler
├── astra/               GPT-6.3 Astra night shift: setup.sh, night.sh, prompts/night.md
├── bots/                Grok Bot role cards: Chief of Staff, 6 agents, the Critic
├── routines/            Grok Bot schedules and GitHub triggers
├── firms/               skills: Jane Street gate, Citadel, SEC 13F, TradingAgents
├── AGENTS.md            rules for coding agents
├── RESEARCH.md          how one strategy is researched and handed off
├── GROKBOT.md           the setup playbook Grok Bot follows
└── tests/               offline tests
```

## Credits

Built on [Carm1ne6/quant-strategies](https://github.com/Carm1ne6/quant-strategies) (strategies, quotes, the 13F
tracker), roan-maverick's [ai-trading-strategy-agents](https://github.com/roan-maverick/ai-trading-strategy-agents)
(the 7-test gate), [Grok-Bot-Trader](https://github.com/roan-maverick/Grok-Bot-Trader) (the 7-agent desk) and
[tradingview-indicator-for-GPT-6.3-ASTRA](https://github.com/roan-maverick/tradingview-indicator-for-GPT-6.3-ASTRA)
(the packet receiver), all MIT; Jane Street's [agent_skills](https://github.com/janestreet/agent_skills) (MIT) and
TauricResearch's [TradingAgents](https://github.com/TauricResearch/TradingAgents) (Apache-2.0), used, not copied;
and the papers listed in [`NOTICE.md`](NOTICE.md).

Not investment advice. Paper trading only. No firm named here made, reviewed or endorses this project.
MIT License.
