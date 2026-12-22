"""Bound outstanding work and keep worker failures visible to the caller."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from itertools import islice
from typing import TypeVar

_T = TypeVar("_T")
_U = TypeVar("_U")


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
