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
    available = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    affinity = getattr(os, "sched_getaffinity", None)
    if affinity is not None:
        try:
            available = min(available, len(affinity(0)))
        except OSError:
            pass
    gil = getattr(sys, "_is_gil_enabled", lambda: True)()
    return max(1, min(32, (available + 1) // 2 if gil else available))


def workers(value: str) -> int:
    if value == "auto":
        return default_workers()
    count = int(value)
    if not 1 <= count <= 32:
        raise ValueError("Choose auto or 1 to 32 workers")
    return count


def ordered_map(
    function: Callable[[_T], _U], items: Iterable[_T], workers: int
) -> Iterator[_U]:
    if not 1 <= workers <= 32:
        raise ValueError("Choose between 1 and 32 workers")
    if workers == 1:
        yield from map(function, items)
        return
    from concurrent.futures import ThreadPoolExecutor

    # Python before 3.14 eagerly schedules the whole iterator in Executor.map.
    iterator = iter(items)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while batch := list(islice(iterator, workers * 32)):
            yield from pool.map(function, batch)
