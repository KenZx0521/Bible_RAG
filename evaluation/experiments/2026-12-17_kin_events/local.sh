# Source from the repository root.
source evaluation/experiments/2026-12-17_kin_checked/local.sh
export PYTHONPATH="evaluation/experiments/2026-12-17_kin_events:$PYTHONPATH"
export KIN_EVENTS_DIR="${KIN_EVENTS_DIR:-evaluation/results_kin_events_20261217_r2}"
