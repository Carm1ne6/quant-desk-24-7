#!/usr/bin/env bash
# One headless night shift of GPT-6.3 Astra in Codex: rebuild one strategy from its paper, gate it, open a PR.
#
#   ./astra/night.sh                         # Astra picks the strategy (see astra/prompts/night.md)
#   STRATEGY=aqr-tsmom ./astra/night.sh      # or name it
#   ASTRA_EFFORT=persistent ./astra/night.sh # up to 24 h on one task; turn Persistent mode on in Codex first
#   PROMPT=improve ./astra/night.sh          # the self-improving night: read the journal's kills first
#                                            # (astra/prompts/improve.md)
#
# ASTRA_EFFORT = low | medium | high | xhigh (default) | max | persistent
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v codex >/dev/null 2>&1; then
  echo "codex is not installed. Install it with:" >&2
  echo "  npm install -g @openai/codex" >&2
  exit 1
fi
if ! command -v qdesk >/dev/null 2>&1; then
  echo "qdesk is not on PATH. Run ./astra/setup.sh first (or: pip install -e .)." >&2
  exit 1
fi

EFFORT="${ASTRA_EFFORT:-xhigh}"
case "$EFFORT" in
  low|medium|high|xhigh|max|persistent) ;;
  *) echo "ASTRA_EFFORT must be low, medium, high, xhigh, max or persistent (got '$EFFORT')." >&2; exit 1 ;;
esac

STRATEGY="${STRATEGY:-auto}"
PROMPT="${PROMPT:-night}"
case "$PROMPT" in
  night|improve) ;;
  *) echo "PROMPT must be night or improve (got '$PROMPT')." >&2; exit 1 ;;
esac
if ! [[ "$STRATEGY" =~ ^[a-z0-9-]+$ ]]; then
  echo "STRATEGY must be a strategy name like aqr-tsmom, or auto (got '$STRATEGY')." >&2
  exit 1
fi

DATE="$(date -u +%F)"
OUT=".desk/astra/$DATE"
mkdir -p "$OUT"

ARGS=(exec -m gpt-6.3-astra -s workspace-write -c sandbox_workspace_write.network_access=true
      --skip-git-repo-check -C "$ROOT" -o "$OUT/last_message.md")
if [ "$EFFORT" = "persistent" ]; then
  echo "Persistent mode must be on in Codex settings (no effort override is passed)."
else
  ARGS+=(-c "model_reasoning_effort=$EFFORT")
fi

echo "Astra night shift $DATE, prompt $PROMPT, strategy $STRATEGY, effort $EFFORT. Last message: $OUT/last_message.md"
{ printf "Today's date: %s\nStrategy: %s\n\n" "$DATE" "$STRATEGY"; cat "astra/prompts/$PROMPT.md"; } | codex "${ARGS[@]}" -
