"""Provider-neutral adapters, streaming conversion and fidelity helpers."""
from . import anthropic, fidelity, google, openai, streaming
from .registry import ProviderAdapter, from_provider, get_adapter, register_adapter, to_provider

register_adapter("openai", openai)
register_adapter("anthropic", anthropic)
register_adapter("google", google)

__all__ = [
    "openai", "anthropic", "google", "streaming", "fidelity", "ProviderAdapter",
    "register_adapter", "get_adapter", "from_provider", "to_provider",
]
