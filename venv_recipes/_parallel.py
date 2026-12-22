"""Bound outstanding work and keep worker failures visible to the caller."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterable, Iterator
from itertools import islice
from typing import TypeVar

_T = TypeVar("_T")
_U = TypeVar("_U")


def default_workers() -> int:
    """Scale with the CPUs available to this process, including affinity limits."""
    available = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    affinity = getattr(os, "sched_getaffinity", None)
    if affinity is not None:
        try:
            available = min(available, len(affinity(0)))
        except OSError:
            pass
    gil = getattr(sys, "_is_gil_enabled", lambda: True)()
    return max(1, min(32, (available + 1) // 2 if gil else available))


def worker_count(requested: int | None = None) -> int:
    count = default_workers() if requested is None else requested
    if not 1 <= count <= 32:
        raise ValueError("Choose auto or 1 to 32 workers")
    return count


def workers(value: str) -> int:
    return worker_count(None if value == "auto" else int(value))


def ordered_map(
    function: Callable[[_T], _U], items: Iterable[_T], workers: int
) -> Iterator[_U]:
    if workers == 1:
        yield from map(function, items)
        return
    from concurrent.futures import ThreadPoolExecutor

    # Python before 3.14 eagerly schedules the whole iterator in Executor.map.
    iterator = iter(items)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while batch := list(islice(iterator, workers * 32)):
            yield from pool.map(function, batch)
