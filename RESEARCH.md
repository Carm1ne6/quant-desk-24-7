# RESEARCH.md

How one strategy is researched on this desk, by GPT-6.3 Astra at night or by a human. The rules are short on
purpose. A rule you cannot check in code or in a file is not a rule.

## 1. The locked years

The last **24 months** of data are locked while you work.

- Every test you run while reading, rebuilding or tuning is `qdesk gate <strategy> --lock-months 24`.
  It hides the last 24 months from the whole test, including its own out-of-sample split.
- When the work is done, you get **one shot** at the full history: `qdesk gate <strategy>`, then
  `qdesk critic <strategy>`. If you change the code after the shot, the shot is spent and the PR says so.
- Every run of `qdesk gate` is written to `.desk/verdicts.jsonl`, and `qdesk gate` counts every earlier run of
  the same strategy on this desk as a trial for the Deflated Sharpe. The more you tune, the higher the bar.
  Your notes list every run you made.

## 2. Costs

Every backtest pays **5 bps of fees plus 5 bps of slippage** on every unit of turnover (the defaults of
`qdesk/backtest.py` and `desk.yaml`). The gate also reruns at 2x costs; the Validator reruns at 1.5x; the
Critic at 2x. Never lower a cost to make a strategy pass.

Signals are decided at the close of day t and filled at the open of day t+1. A strategy never sees a price
after the close it decides on.

## 3. The pass bar

A strategy survives only if it passes all 7 tests (thresholds in `qdesk/gate.py`):

| # | Test | Bar |
|---|---|---|
| 1 | Trades | at least 20 |
| 2 | Sharpe in-sample (first 70%) | at least 0.5 |
| 3 | Sharpe out-of-sample (last 30%, never used for selection) | at least 0.5 |
| 4 | Max drawdown | at most 35% |
| 5 | Walk-forward | positive Sharpe in at least 60% of periods |
| 6 | 2x fees and slippage | still profitable |
| 7 | Deflated Sharpe Ratio (Bailey and Lopez de Prado, 2014) | at least 0.90, trials correlation-clustered |

Then the Critic (`qdesk critic`) tries to kill it: the future cut off (past weights must not change), one extra
day of signal lag, 2x costs, the best market removed, and every setting moved by 50% each way. A strategy the Critic disagrees with does not reach paper.

## 4. The verdict line

`qdesk gate` prints it last. Copy it exactly; never type it yourself.

```
STRATEGY | SURVIVES or DIES | SHARPE IS / OOS | MAX DD | DSR | WHAT KILLED IT
```

## 5. The handoff

1. Branch: `research/<strategy>-<YYYY-MM-DD>`.
2. Commit only: the strategy file, its tests, and `research/<strategy>/<YYYY-MM-DD>.md` (your notes: the
   paper's rule in its own words with the page, every difference you found in the code, every trial's verdict
   line, the final `qdesk gate` and `qdesk critic` output).
3. Push the branch and open a pull request with `gh pr create`. **The title is the verdict line.**
4. Never merge. The Critic Bot reruns the strategy on the PR and comments. A human reads both and decides.
5. After a merge, the strategy still has to pass the Validator, the Critic and the human's Jane Street gate
   quiz before the paper account trades it.

## 6. What a good night looks like

One strategy, read from its paper, rebuilt where the code was wrong, tested on years it never saw, and handed
off with every number traceable to a command. A strategy that dies, with the reason, is a good night.
