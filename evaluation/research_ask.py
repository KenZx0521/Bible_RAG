"""Run the interactive research question on the deployed staging release."""

import runpy

import collect


if __name__ == "__main__":
    # The archived retriever uses BUILD both for its startup check and the
    # Neo4j reads. Bind both before the question modules import that value.
    # The benchmark runners and their frozen configuration remain unchanged.
    if collect.settings.rag_env != "staging" or collect.settings.rag_build_id != "b20261218_cea0f690":
        raise ValueError("Expected staging build b20261218_cea0f690")
    collect.BUILD = collect.settings.rag_build_id
    runpy.run_module("ask_events", run_name="__main__")
