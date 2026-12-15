# Grok Bot routines

The desk process (`qdesk start`, which runs `qdesk run` in the background) already runs every agent on its
own schedule on the cloud computer. These Grok Bot routines are the team's **check-ins**: each Bot reads its
agent's files, reports in the Trading Desk chat, and restarts or alerts when something is wrong.

Grok Bot runs a routine on a schedule or on a trigger, and two runs of one routine are at least 5 minutes
apart. Every routine below respects that. Create each one for the Bot named, with the schedule and prompt
exactly as written.

| # | Bot | When | What it does |
|---|---|---|---|
| 1 | Chief of Staff | Daily 07:30 New York | Morning brief |
| 2 | Chief of Staff | Daily 16:30 New York | Close report |
| 3 | Chief of Staff | Every hour, at :00 | Health check, restart the desk if it stopped |
| 4 | Chief of Staff | Sunday 18:00 New York | Weekly review |
| 5 | Market Scout | Every hour, at :10 | Regime changes, with the X post that explains them |
| 6 | Strategy Researcher | Daily 22:30 UTC | The night's hunt |
| 7 | Validator | Every 6 hours, at 00:15, 06:15, 12:15, 18:15 UTC | Approvals, demotions, Critic lines |
| 8 | Portfolio Manager | Daily 13:00 UTC | Target weights |
| 9 | Risk Officer | Every 30 minutes, at :05 and :35 | Alert on any limit, halt or kill switch |
| 10 | Execution Trader | Daily 16:15 New York | Today's fills |
| 11 | Critic | Trigger: GitHub pull request opened or updated | Try to kill the strategy in the PR |
| 12 | Chief of Staff | Trigger: GitHub pull request merged | Send the strategy to the Jane Street gate |

The desk process itself: Scout every 60 minutes, Researcher nightly at 22:00 UTC, Validator every 6 hours at
1.5x costs, Portfolio Manager, Risk Officer and Execution Trader every 15 minutes, Chief of Staff briefs at
07:30 and 16:30 New York.

Every prompt starts in the repo folder: `cd /workspace/quant-desk-24-7 && . .venv/bin/activate`.

---

### 1. Morning brief (Chief of Staff, daily 07:30 New York)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate && qdesk brief --raw
Send me the brief. Start with "Needs your decision". Keep it under 25 lines. Every number must come from the brief.
```

### 2. Close report (Chief of Staff, daily 16:30 New York)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate && qdesk brief --raw
Send me the close report: paper equity, today's P&L, drawdown, today's fills, and anything that needs my decision.
```

### 3. Health check (Chief of Staff, every hour at :00)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate && qdesk status --json
If desk_running is false, run: qdesk start, then tell me it restarted.
If any agent status is "error", tell me which agent and its summary. Otherwise stay silent.
```

### 4. Weekly review (Chief of Staff, Sunday 18:00 New York)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate && qdesk brief --raw
Also read the last 7 days of .desk/decisions.jsonl and .desk/fills.jsonl.
Send me: equity change this week, strategies approved, demoted and cleared, every limit that fired, every fill.
Do not suggest loosening any risk limit.
```

### 5. Regime watch (Market Scout, every hour at :10)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate && qdesk tick scout
Read .desk/state/scout.json. For every line in "changes", post it in the Trading Desk chat and add the most
important X post from the last 6 hours that explains the move, with its link, labelled as news.
If "changes" is empty, stay silent.
```

### 6. Hunt report (Strategy Researcher, daily 22:30 UTC)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate
Read .desk/state/researcher.json. Post: "Hunt done: X tested, Y passed the gate, Z new candidates for the Validator."
X is "tested", Y is "passed", Z is the number of names in "new_candidates".
Then post the verdict line of each survivor exactly as written.
If the file is older than 26 hours, run qdesk tick researcher first and tell the Chief of Staff.
```

### 7. Validation (Validator, every 6 hours at 00:15, 06:15, 12:15, 18:15 UTC)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate
Read .desk/state/validator.json. Post "Validator: X approved, Y demoted, Z waiting for the Jane Street gate"
and, for each rejection, its verdict line and its Critic line.
For every demotion, comment on the journal issue (gh issue list --label journal) with its verdict line and the
test it failed, starting with "VALIDATOR | DEMOTED |".
```

### 8. Portfolio (Portfolio Manager, daily 13:00 UTC)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate
Read .desk/state/portfolio.json. Post the target weight per market in one line and list merged duplicates.
```

### 9. Risk watch (Risk Officer, every 30 minutes at :05 and :35)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate && qdesk status --json
If "flags" is not empty or "killed" is true, alert the Chief of Staff with the exact text. Otherwise stay silent.
```

### 10. Fills (Execution Trader, daily 16:15 New York)
```
cd /workspace/quant-desk-24-7 && . .venv/bin/activate
Read today's lines in .desk/fills.jsonl and .desk/state/execution.json.
Post each fill in one line and the paper equity. If execution.json has errors, alert the Chief of Staff.
```

### 11. Critic review (Critic, trigger: GitHub pull request opened or synchronized on this repository)
```
Only if the PR's head branch starts with research/ and is in this repository (not a fork).
The strategy name is the first field of the PR title, before the first " | ".
cd /workspace/quant-desk-24-7 && git fetch origin main "pull/<PR>/head:review/pr-<PR>"
git diff --name-only origin/main...review/pr-<PR>
If a file outside qdesk/strategies/, tests/ and research/ changed, comment exactly
"CRITIC | DISAGREE | the PR changes files outside qdesk/strategies/, tests/ and research/ | scope" and stop.
git worktree add "/workspace/qd-review/pr-<PR>" "review/pr-<PR>" && cd "/workspace/qd-review/pr-<PR>"
/workspace/quant-desk-24-7/.venv/bin/python -m qdesk critic <strategy> --root .desk-review
Comment on the PR with the last line it printed, exactly, then the table of checks above it.
Then comment the same last line on the journal issue (gh issue list --label journal), with the PR number.
Then: cd /workspace/quant-desk-24-7 && git worktree remove --force "/workspace/qd-review/pr-<PR>"
Never merge, push, approve or edit the PR.
```

### 12. Merged strategy (Chief of Staff, trigger: GitHub pull request merged on this repository)
```
cd /workspace/quant-desk-24-7 && git pull --ff-only && . .venv/bin/activate && pip install -e . -q
qdesk stop && qdesk start && qdesk tick researcher
Tell me: "<strategy> is merged. Before it can reach paper you pass the Jane Street gate. Reply 'quiz me' to start."
When I reply, follow firms/jane-street-gate/SKILL.md.
```

---

**If the desk process cannot stay running on this computer**, add these routines instead and the agents
still work, one tick at a time: Market Scout `qdesk tick scout` hourly, Strategy Researcher
`qdesk tick night` daily at 22:00 UTC, Execution Trader `qdesk tick trade` every 15 minutes, Chief of Staff
`qdesk brief --raw` at 07:30 and 16:30 New York.
