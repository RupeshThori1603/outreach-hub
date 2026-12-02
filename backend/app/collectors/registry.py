"""Collector registry. Import a module here to make the source available."""
from __future__ import annotations

from .arbeitnow import ArbeitnowCollector
from .base import BaseCollector, CollectorContext, NormalizedLead, RobotsChecker, strip_html
from .careers import CompanyCareersCollector
from .devto import DevToCollector
from .github import GitHubCollector
from .himalayas import HimalayasCollector
from .hn import HNThreadsCollector
from .jobicy import JobicyCollector
from .linkedin import LinkedInSearchCollector
from .lobsters import LobstersCollector
from .naukri import NaukriSearchCollector
from .reddit import RedditCollector
from .remotive import RemotiveCollector
from .remoteok import RemoteOKCollector
from .search_dork import SearchDorkCollector
from .workingnomads import WorkingNomadsCollector
from .wwr import WWRCollector
from .yc import YCCollector

# Step 2 core collectors.
CORE_COLLECTORS: list[type[BaseCollector]] = [
    HNThreadsCollector,
    RemoteOKCollector,
    WWRCollector,
    RemotiveCollector,
    GitHubCollector,
]

# Populated in step 8 with the remaining sources.
EXTRA_COLLECTORS: list[type[BaseCollector]] = [
    HimalayasCollector,
    JobicyCollector,
    ArbeitnowCollector,
    CompanyCareersCollector,
    SearchDorkCollector,
    # Step 4 additions.
    WorkingNomadsCollector,
    YCCollector,
    RedditCollector,
    LobstersCollector,
    DevToCollector,
    LinkedInSearchCollector,
    NaukriSearchCollector,
]


def _build_registry() -> dict[str, BaseCollector]:
    registry: dict[str, BaseCollector] = {}
    for cls in list(CORE_COLLECTORS) + list(EXTRA_COLLECTORS):
        instance = cls()
        registry[instance.key] = instance
    return registry


REGISTRY: dict[str, BaseCollector] = _build_registry()


def get_collector(key: str) -> BaseCollector | None:
    return REGISTRY.get(key)


def all_collectors() -> list[BaseCollector]:
    return list(REGISTRY.values())


__all__ = [
    "BaseCollector",
    "CollectorContext",
    "NormalizedLead",
    "RobotsChecker",
    "REGISTRY",
    "get_collector",
    "all_collectors",
    "strip_html",
]
