"""Provider adapter registry for third-party provider integrations."""
from __future__ import annotations

from typing import Any, Protocol


class ProviderAdapter(Protocol):
    def from_provider(self, payload: dict[str, Any]) -> list[dict[str, Any]]: ...
    def to_provider(self, events: list[dict[str, Any]], **options: Any) -> dict[str, Any]: ...


_REGISTRY: dict[str, ProviderAdapter] = {}


def register_adapter(name: str, adapter: ProviderAdapter, *, replace: bool = False) -> None:
    key = name.strip().lower()
    if not key:
        raise ValueError("adapter name must be non-empty")
    if key in _REGISTRY and not replace:
        raise ValueError(f"adapter already registered: {key}")
    if not callable(getattr(adapter, "from_provider", None)) or not callable(
        getattr(adapter, "to_provider", None)
    ):
        raise TypeError("adapter must implement from_provider and to_provider")
    _REGISTRY[key] = adapter


def get_adapter(name: str) -> ProviderAdapter:
    try:
        return _REGISTRY[name.strip().lower()]
    except KeyError as exc:
        raise KeyError(f"no AIJSON adapter registered for provider: {name}") from exc


def from_provider(name: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    return get_adapter(name).from_provider(payload)


def to_provider(name: str, events: list[dict[str, Any]], **options: Any) -> dict[str, Any]:
    return get_adapter(name).to_provider(events, **options)
