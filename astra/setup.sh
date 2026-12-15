#!/usr/bin/env bash
# Install the desk and give Codex its skills.
#   ./astra/setup.sh            # pip install -e ., the skill links, Jane Street's socratic-tutor
#   ./astra/setup.sh --no-js    # skip cloning janestreet/agent_skills
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

JS=1
for a in "$@"; do
  case "$a" in
    --no-js) JS=0 ;;
    *) echo "unknown option: $a (only --no-js)" >&2; exit 1 ;;
  esac
done

PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ]; then echo "python was not found on PATH." >&2; exit 1; fi
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Python 3.10+ is required")'
"$PY" -m pip install -e .

# Codex reads skills from .agents/skills/<name>/SKILL.md
mkdir -p .agents/skills
link() {  # link <name> <target relative to .agents/skills>
  local p=".agents/skills/$1"
  if [ -L "$p" ]; then echo "link ok: $p"; return; fi
  if [ -e "$p" ]; then echo "$p exists and is not a link; left as it is."; return; fi
  ln -s "$2" "$p"
  echo "link made: $p -> $2"
}
for d in firms/*/; do
  name="$(basename "$d")"
  [ -f "$d/SKILL.md" ] && link "$name" "../../firms/$name"
done

if [ "$JS" = "1" ]; then
  if [ -d .agents/skills/socratic-tutor ]; then
    echo "socratic-tutor ok: .agents/skills/socratic-tutor"
  elif command -v git >/dev/null 2>&1; then
    mkdir -p .cache
    if [ ! -d .cache/agent_skills ]; then
      git clone --depth 1 https://github.com/janestreet/agent_skills .cache/agent_skills
    fi
    cp -r .cache/agent_skills/socratic-tutor .agents/skills/socratic-tutor
    echo "copied Jane Street's socratic-tutor into .agents/skills/ (MIT, see .cache/agent_skills/LICENSE.md)"
  else
    echo "git not found: skipped janestreet/agent_skills (see firms/jane-street-gate/SKILL.md)."
  fi
fi

qdesk doctor || true

if command -v codex >/dev/null 2>&1; then
  echo "codex found: $(command -v codex). Next: ./astra/night.sh"
else
  echo "codex is not on PATH. Install it with: npm install -g @openai/codex"
fi
