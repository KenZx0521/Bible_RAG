"""The vLLM client: the request it sends (thinking on, Ollama's budget) and what it reads back."""

import asyncio
import json

import httpx
import pytest

from utils.llm import factory, vllm_client
from utils.llm.vllm_client import VLLMClient

MODEL = "google/gemma-4-E4B-it"


def _serve(monkeypatch, handler):
    """Route the client's httpx calls to ``handler``; returns the requests it saw."""
    seen = []

    def record(request):
        seen.append(request)
        return handler(request)

    class Client(httpx.AsyncClient):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(record), **kwargs)

    monkeypatch.setattr(vllm_client.httpx, "AsyncClient", Client)
    return seen


def _completion(content):
    return httpx.Response(200, json={"choices": [{"message": {
        "role": "assistant", "content": content, "reasoning": "thought"}}]})


def test_chat_asks_for_thinking_and_returns_only_the_answer(monkeypatch):
    seen = _serve(monkeypatch, lambda r: _completion("摩西的岳父是葉忒羅。"))
    messages = [{"role": "user", "content": "摩西的岳父是誰？"}]

    answer = asyncio.run(VLLMClient("http://vllm:8000/", MODEL).chat(
        messages, temperature=0.2, max_tokens=300))

    assert answer == "摩西的岳父是葉忒羅。"
    assert str(seen[0].url) == "http://vllm:8000/v1/chat/completions"
    assert json.loads(seen[0].content) == {
        "model": MODEL, "messages": messages, "temperature": 0.2, "max_tokens": 300,
        "chat_template_kwargs": {"enable_thinking": True}}


def test_chat_json_asks_for_the_schema_at_temperature_zero(monkeypatch):
    seen = _serve(monkeypatch, lambda r: _completion('{"kind": "none"}'))
    messages = [{"role": "user", "content": "這題問的是誰？"}]
    schema = {"type": "object", "properties": {"kind": {"type": "string"}}, "required": ["kind"]}

    reply = asyncio.run(VLLMClient("http://vllm:8000/", MODEL).chat_json(messages, schema, max_tokens=900,
                                                                         thinking=False))

    assert reply == '{"kind": "none"}'
    assert json.loads(seen[0].content) == {
        "model": MODEL, "messages": messages, "temperature": 0, "max_tokens": 900,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}}


@pytest.mark.parametrize("given, waited", [({}, 120.0), ({"timeout": 45.0}, 45.0)])
def test_chat_json_waits_as_long_as_it_is_told(monkeypatch, given, waited):
    seen = _serve(monkeypatch, lambda r: _completion("{}"))

    asyncio.run(VLLMClient("http://vllm:8000", MODEL).chat_json([], {}, **given))

    assert seen[0].extensions["timeout"]["read"] == waited


def _late(request):
    raise httpx.ReadTimeout("", request=request)


def _unreachable(request):
    raise httpx.ConnectTimeout("", request=request)


@pytest.mark.parametrize("server, raised, said", [
    (_late, TimeoutError, "no reply within 45.0 s"), (_unreachable, httpx.ConnectTimeout, None),
    (lambda r: httpx.Response(500, request=r), httpx.HTTPStatusError, "500")])
def test_chat_json_says_a_reply_that_did_not_come_in_time_apart_from_a_server_that_failed(monkeypatch, server, raised, said):
    """The reading step keeps the two apart: one is its own time running out, the other a provider that failed."""
    _serve(monkeypatch, server)

    with pytest.raises(raised, match=said):
        asyncio.run(VLLMClient("http://vllm:8000", MODEL).chat_json([], {}, timeout=45.0))


def test_a_provider_without_structured_output_says_so():
    from utils.llm.base import LLMClient

    class Plain(LLMClient):
        async def chat(self, messages, temperature=0.3, max_tokens=1024):
            return ""

        async def health_check(self):
            return True

        @property
        def provider_name(self):
            return "plain"

    with pytest.raises(NotImplementedError):
        asyncio.run(Plain().chat_json([], {}))


def test_a_thought_that_used_up_max_tokens_answers_empty(monkeypatch):
    _serve(monkeypatch, lambda r: _completion(None))

    assert asyncio.run(VLLMClient("http://vllm:8000", MODEL).chat([])) == ""


def test_an_http_error_is_raised(monkeypatch):
    _serve(monkeypatch, lambda r: httpx.Response(400, json={"error": "too long"}))

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(VLLMClient("http://vllm:8000", MODEL).chat([]))


@pytest.mark.parametrize("handler, healthy", [
    (lambda r: httpx.Response(200, json={"data": [{"id": MODEL}]}), True),
    (lambda r: httpx.Response(200, json={"data": [{"id": "google/gemma-4-31B-it"}]}), False),
    (lambda r: httpx.Response(503), False),
    (lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused")), False),
], ids=["served", "other_model", "unavailable", "down"])
def test_health_is_the_model_being_served(monkeypatch, handler, healthy):
    seen = _serve(monkeypatch, handler)

    assert asyncio.run(VLLMClient("http://vllm:8000", MODEL).health_check()) is healthy
    assert str(seen[0].url) == "http://vllm:8000/v1/models"


def test_the_factory_builds_the_vllm_client_from_settings(monkeypatch):
    from config import settings

    monkeypatch.setattr(factory, "_instance", None)
    monkeypatch.setattr(settings, "llm_provider", "vLLM")
    monkeypatch.setattr(settings, "vllm_base_url", "http://vllm:8000")
    monkeypatch.setattr(settings, "vllm_model", MODEL)

    client = factory.get_llm_client()

    assert isinstance(client, VLLMClient) and client.provider_name == f"vLLM ({MODEL})"
    monkeypatch.setattr(factory, "_instance", None)
