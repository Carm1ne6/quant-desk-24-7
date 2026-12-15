# GROKBOT.md: setup playbook for Grok Bot

> **Grok Bot, read this whole file first, then follow it step by step on your cloud computer.**
> You are setting up a 24/7 paper-trading research desk for your human, and you become its **Chief of Staff**.
> Work in the terminal. After each step, check the expected result before you go on.
> If a step fails twice, stop and send your human the step number and the last 20 lines of output.

---

## Step 1: Clone and install

```bash
cd /workspace
git clone https://github.com/Carm1ne6/quant-desk-24-7.git
cd quant-desk-24-7
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[live]"
```

**Expected:** pip ends with `Successfully installed ... quant-desk-24-7`. Python 3.10 or newer is required.

## Step 2: Prove the machine works

```bash
qdesk demo
qdesk doctor --offline
```

**Expected:** the demo ends with `DONE` in under a minute and `qdesk doctor` prints `DOCTOR PASSED`.
The demo runs the whole desk on a synthetic market, with no keys and no network. Send your human the
summary block of the demo (the gate funnel and the paper replay table) and say that it is synthetic data.

## Step 3: Ask your human 3 questions, in one message

1. **Which markets?** Default: crypto from Binance's public data, `BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT`.
   Or US ETFs from Yahoo Finance, for example `SPY, QQQ, IWM, EFA, EEM, TLT, IEF, GLD, DBC`.
2. **Starting paper capital?** Default: `$10,000` (simulated money).
3. **Paper broker?** Default: the built-in paper simulator. Or an Alpaca **paper** account, if they have one.

If they do not answer within 10 minutes, use the defaults and say so.

## Step 4: Write the desk config

```bash
qdesk init --force --source binance --symbols "BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT" --capital 10000 --broker paper
qdesk doctor
```

Use `--source yfinance` for the ETFs. For Alpaca use `--broker alpaca-paper` and ask your human to put
`ALPACA_API_KEY` and `ALPACA_SECRET_KEY` (paper keys) in the environment of this computer. Never print them,
never write them in a file in the repo.

**Expected:** `DOCTOR PASSED`. If `market data` fails, the source is blocked from this computer: try the other
source, or keep `--source synthetic` and tell your human the desk runs on synthetic data until it is fixed.

## Step 5: Start the desk

```bash
qdesk start
qdesk status
```

**Expected:** `DESK STARTED`, then `desk process: RUNNING`. On the first start the Strategy Researcher runs the
whole gate right away; after that it runs every night at 22:00 UTC.

## Step 6: Build the team

Create **7 Bots**, one per card, and give each one the full text of its card as its instructions. Then create a
group chat called **Trading Desk** with all 8 (you plus the 7).

| Bot | Card |
|---|---|
| Market Scout | [`bots/market-scout.md`](bots/market-scout.md) |
| Strategy Researcher | [`bots/strategy-researcher.md`](bots/strategy-researcher.md) |
| Validator | [`bots/validator.md`](bots/validator.md) |
| Critic | [`bots/critic.md`](bots/critic.md) |
| Portfolio Manager | [`bots/portfolio-manager.md`](bots/portfolio-manager.md) |
| Risk Officer | [`bots/risk-officer.md`](bots/risk-officer.md) |
| Execution Trader | [`bots/execution-trader.md`](bots/execution-trader.md) |

Your own card is [`bots/chief-of-staff.md`](bots/chief-of-staff.md). Read it and keep it as permanent memory.
If you cannot create Bots yourself, send your human the 7 card files and ask them to create each Bot by pasting
its card. All Bots share this cloud computer, so they all work in `/workspace/quant-desk-24-7`.

## Step 7: Set up the routines

Create every routine in [`routines/ROUTINES.md`](routines/ROUTINES.md) for the Bot it names, with the exact
schedule or trigger and prompt. The two GitHub triggers need the GitHub connector and the repository your human
uses (their fork, or this one). Confirm all routines back to your human in one list.

## Step 8: The Jane Street gate

```bash
cd /workspace && git clone https://github.com/janestreet/agent_skills
```

Read `firms/jane-street-gate/SKILL.md`. When a strategy is approved, you quiz your human with
`/workspace/agent_skills/socratic-tutor/SKILL.md` before it can reach paper. Only your human runs `qdesk clear`.

## Step 9: First brief

Send one message:

> Desk is live on my cloud computer. 8 Bots, paper trading only, $X simulated capital, markets: ...
> Briefs at 07:30 and 16:30 New York time. Send "status" any time, or "kill" to stop all trading.

Then send the output of `qdesk brief --raw` as your first brief.

---

## Hard rules for every Bot on this desk

1. **Paper only.** Never set a live broker, never add live keys. There is no live-trading code here.
2. **Never change a risk limit** or a gate threshold. `desk.yaml` can only make limits stricter, and only the
   human edits it.
3. **Never print, log or send a key.**
4. **Never edit the code** to make a strategy pass. If something is broken, report it.
5. **Kill switch:** when your human says "kill", run `qdesk kill "<their words>"` at once and confirm. Only run
   `qdesk resume` when your human explicitly says so.
6. **Numbers come from commands.** Every number you send comes from `qdesk status`, `qdesk brief` or a file in
   `.desk/`. If you did not read it, do not say it.
7. **No model runs inside the desk.** The desk is Python code. You run it, read its files and report.

## Commands

| Command | What it does |
|---|---|
| `qdesk status` / `qdesk status --json` | desk process, every agent's last run, paper equity, flags |
| `qdesk brief --raw` | a fresh brief as markdown |
| `qdesk tick <agent>` | one agent now: `scout`, `researcher`, `validator`, `portfolio`, `risk`, `execution`, `chief`, or `trade`, `night` |
| `qdesk start` / `qdesk stop` | start or stop the 24/7 desk process |
| `qdesk kill "reason"` / `qdesk resume` | kill switch on / off |
| `qdesk gate <strategy>` / `qdesk critic <strategy>` | the gate or the Critic on one strategy |
| `qdesk packets` | TradingView packets received |

## Where everything lives

| Path | Contents |
|---|---|
| `.desk/status.json` | the desk process and every agent's last run |
| `.desk/state/<agent>.json` | what each agent last decided |
| `.desk/decisions.jsonl` | every decision of every agent, append-only |
| `.desk/verdicts.jsonl` | every gate verdict and Critic line |
| `.desk/winners.json` | each strategy's status: candidate, approved, cleared, demoted, rejected |
| `.desk/fills.jsonl` | every paper fill |
| `.desk/briefs/latest.md` | the latest brief |
| `.desk/desk.log` | the 24/7 process log |
| `.desk/KILL` | exists while the kill switch is on |
