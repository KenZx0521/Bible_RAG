# From the repository root, in a dedicated shell
source evaluation/experiments/2026-12-17_kin_events/local.sh
export PYTHONPATH="evaluation/experiments/2026-12-19_revision:$PYTHONPATH"
export RAG_BUILD_ID=b20261218_cea0f690
export LLM_PROVIDER=vllm VLLM_BASE_URL=http://127.0.0.1:8010 VLLM_MODEL=google/gemma-4-E4B-it
export RAG_REGNAL_CARD=true RAG_GEN_CARD=true NO_PROXY=localhost,127.0.0.1
export OPENBLAS_NUM_THREADS=1
