# Source from the project root in a dedicated shell.
source evaluation/experiments/2026-12-17_kin_evidence/local.sh
export PYTHONPATH="evaluation/experiments/2026-12-17_kin_checked:evaluation/experiments/2026-12-17_kin_evidence:$PYTHONPATH"
export KIN_CHECKED_DIR="${KIN_CHECKED_DIR:-evaluation/results_kin_checked_20261217_r2}"
