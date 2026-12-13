"""Provider-neutral adapters. All adapters accept and return plain dictionaries."""
from . import anthropic, google, openai

__all__ = ["openai", "anthropic", "google"]
