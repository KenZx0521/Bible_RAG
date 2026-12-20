#!/usr/bin/env bash
# Stable entry point for the thesis experiments. Use a subshell for staging settings.
set -e
cd "$(dirname "${BASH_SOURCE[0]}")/.."
D=evaluation/experiments/2026-12-17_kin_events
case "${1:-summary}" in
    summary)
        exec python3 "$D/baseline.py" ;;
    check)
        for program in kin_auto/summarize kin_evidence/summary kin_checked/summary kin_events/summary
        do
            python3 "evaluation/experiments/2026-12-17_${program}.py"
        done
        exec python3 "$D/baseline.py" ;;
    ask)
        shift
        if [[ " $* " == *" --evidence-review "* || " $* " == *" --selective-review "* ]]; then
            source evaluation/experiments/2026-12-19_grounding/env.sh
        else
            source "$D/local.sh"
        fi
        export RAG_BUILD_ID=b20261218_cea0f690
        exec backend/.venv/bin/python evaluation/research_ask.py "$@" ;;
    *)
        echo 'Usage: bash evaluation/research.sh [summary | check | ask [--evidence-only | --evidence-review | --selective-review] QUESTION ...]' >&2
        exit 2 ;;
esac
