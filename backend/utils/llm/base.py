"""Abstract base class for LLM clients."""

from abc import ABC, abstractmethod


class LLMClient(ABC):
    """Unified interface for LLM providers."""

    @abstractmethod
    async def chat(
        self,
        messages: list[dict],
        temperature: float = 0.1,
        max_tokens: int = 512,
    ) -> str:
        """Send chat messages and return the assistant's reply text."""

    async def chat_json(
        self,
        messages: list[dict],
        schema: dict,
        max_tokens: int = 512,
        thinking: bool = True,
        timeout: float = 120.0,
    ) -> str:
        """The reply as text that fits ``schema`` (a JSON Schema), at temperature 0, within ``timeout``
        seconds. A provider that cannot hold a reply to a schema raises NotImplementedError, and its caller
        goes on without the reply. A request the provider took and did not answer within ``timeout`` raises
        TimeoutError: the reply ran out of its time, as one cut at ``max_tokens`` ran out of its tokens. A
        provider that could not be reached raises what its client raises."""
        raise NotImplementedError(f"{self.provider_name} has no schema-bound reply")

    @abstractmethod
    async def health_check(self) -> bool:
        """Return True if the provider is reachable and the model is available."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider + model identifier, e.g. 'Ollama (gemma3:4b)'."""
