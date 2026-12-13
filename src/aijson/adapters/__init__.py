"""Provider-neutral adapters and extensible registry."""
from . import anthropic, google, openai
from .registry import ProviderAdapter, from_provider, get_adapter, register_adapter, to_provider

register_adapter("openai", openai)
register_adapter("anthropic", anthropic)
register_adapter("google", google)

__all__ = [
    "openai", "anthropic", "google", "ProviderAdapter", "register_adapter",
    "get_adapter", "from_provider", "to_provider",
]
