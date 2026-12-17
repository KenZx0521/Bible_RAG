# Source from the repository root. Does not start or modify any services.
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=packages:backend:evaluation:ragdata/src:evaluation/experiments/2026-12-17_kin_auto:evaluation/experiments/2026-12-17_kg_ablation
export RAG_ENV=staging RAG_BUILD_ID=b20261103_615c1ceb RAG_KEYWORD_SLOT=true
export CONTRACTS_ROOT=/mnt/ollama-data/bible_rag_store/contracts
export NEO4J_URI=bolt://127.0.0.1:7687 POSTGRES_HOST=127.0.0.1 QDRANT_HOST=127.0.0.1
export HF_HOME=/mnt/ollama-data/huggingface HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export HF_HUB_DISABLE_PROGRESS_BARS=1 TOKENIZERS_PARALLELISM=false
export KIN_EVIDENCE_DIR="${KIN_EVIDENCE_DIR:-evaluation/results_kin_evidence_20261217_r2}"
