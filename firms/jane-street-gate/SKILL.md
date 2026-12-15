---
name: jane-street-gate
description: The last gate before any strategy reaches the paper account, built on Jane Street's own tutor skill (janestreet/agent_skills, socratic-tutor). Use when the Validator has approved a strategy, when the human says "approve", "go paper" or "quiz me", or wants to understand a strategy before trusting it. Quizzes the human one question at a time until they can explain the strategy on their own (level 4 of 0-5 on every subskill).
---

# Jane Street gate

**Runs on:** [janestreet/agent_skills](https://github.com/janestreet/agent_skills) (MIT). One skill inside: `socratic-tutor`.

> "These skills are exported from our internal repository, where we use them day to day"
> Jane Street, README of janestreet/agent_skills

The desk never paper-trades a strategy its human cannot explain. The Validator and the Critic decide whether
a strategy is good enough. This gate decides whether **you** understand it well enough to own it.

## Setup

From the repo folder:

```bash
git clone --depth 1 https://github.com/janestreet/agent_skills .cache/agent_skills
mkdir -p .agents/skills && cp -r .cache/agent_skills/socratic-tutor .agents/skills/   # Codex reads .agents/skills
mkdir -p ~/.claude/skills && cp -r .cache/agent_skills/socratic-tutor ~/.claude/skills/   # Claude Code
```

`astra/setup.sh` does the first two lines for you. On Grok Bot, clone it into `/workspace/agent_skills` and
have the Chief of Staff read `/workspace/agent_skills/socratic-tutor/SKILL.md` before the quiz. With a plain
chatbot, paste that file into the chat, as Jane Street's README says.

## Run

1. Find the strategy that waits: `qdesk status --json`, list `awaiting_quiz`. Or the one the human names.
2. Read its paper and rule: `qdesk strategies`, then its verdict line and Critic line in `.desk/verdicts.jsonl`.
3. Build the skill map `socratic-tutor` asks for, with 4 to 10 subskills of this strategy. Start from these:
   - what the edge is and why it should exist (the paper's own argument)
   - when it loses money, and the worst stretch in its own backtest
   - how the size is set (volatility target, Kelly fraction) and what the Risk Officer does on a drawdown
   - what the costs are and what happened to it at 2x costs
   - how it was tested on data it never saw (the last 30%, walk-forward, Deflated Sharpe)
   - what the Critic tried, and what would make you switch it off
4. Diagnostic first, then one question at a time, exactly as `socratic-tutor` says (levels 0 to 5).
   Print the ASCII map after every level change.
5. The strategy passes when **every** subskill reaches level **4** (on socratic-tutor's scale: can do it
   independently).
6. Save the final map, exactly as rendered, to `.desk/gate/<strategy>.md`.
7. The human, not a Bot, runs:

   ```bash
   qdesk clear <strategy> --map .desk/gate/<strategy>.md
   ```

   The command reads every `n/5` level in the map and refuses unless there are at least 4 subskills and all
   are at 4 or 5. Only then does the Portfolio Manager include the strategy in the paper book.
8. Not passed: the strategy keeps waiting, and the next brief names the weakest subskill.

## Rules

- Never answer for the human and never accept "I get it" as an answer.
- Never write or edit the map's levels yourself. The map is the tutor's record of the session.
- No gate, no paper. No exception for "small" strategies. (`qdesk clear` can check the map, it cannot check who
  wrote it: that part is on you.)
