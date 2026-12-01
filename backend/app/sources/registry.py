import importlib
import pkgutil

from app.sources import adapters
from app.sources.base import SourceAdapter
from app.sources.generic import GenericAdapter


def _discover() -> list[type[SourceAdapter]]:
    for module in pkgutil.iter_modules(adapters.__path__):
        importlib.import_module(f"{adapters.__name__}.{module.name}")

    def walk(base: type[SourceAdapter]) -> list[type[SourceAdapter]]:
        found: list[type[SourceAdapter]] = []
        for subclass in base.__subclasses__():
            found += [subclass, *walk(subclass)]
        return found

    return [adapter for adapter in walk(SourceAdapter) if adapter is not GenericAdapter]


_specific = _discover()


def adapter_for_url(url: str) -> SourceAdapter:
    for adapter in _specific:
        if adapter.matches(url):
            return adapter()
    return GenericAdapter()


def adapter_by_name(name: str) -> SourceAdapter:
    for adapter in [*_specific, GenericAdapter]:
        if adapter.name == name:
            return adapter()
    raise KeyError(name)


def adapter_names() -> list[str]:
    return [adapter.name for adapter in [*_specific, GenericAdapter]]
