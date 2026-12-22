"""Trusted readers shared by command and SDK builds and verification."""

import gzip
import sys
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager
from importlib import import_module
from io import BufferedIOBase
from types import ModuleType
from typing import IO

TarReader = Callable[[IO[bytes]], AbstractContextManager[BufferedIOBase]]


def zstd_module() -> ModuleType:
    module = "compression.zstd" if sys.version_info >= (3, 14) else "backports.zstd"
    try:
        return import_module(module)
    except ImportError as exc:
        if sys.version_info >= (3, 14):
            raise ValueError("This Python build lacks compression.zstd") from exc
        raise ValueError(
            "Install wheel-recipes[zstd] in the current environment "
            "or use Python 3.14+ to read .tar.zst"
        ) from exc


def _gzip_reader() -> TarReader:
    return lambda source: gzip.GzipFile(fileobj=source, mode="rb")


def _zstd_reader() -> TarReader:
    zstd = zstd_module()

    @contextmanager
    def decode(source: IO[bytes]) -> Generator[BufferedIOBase, None, None]:
        try:
            with zstd.open(source, "rb") as stream:
                yield stream
        except zstd.ZstdError as exc:
            raise ValueError(f"Invalid Zstandard input: {exc}") from exc

    return decode


# Only the engine chooses which code to load. A wheel can supply a filename.
_TAR_READERS: dict[str, Callable[[], TarReader]] = {
    ".tar.gz": _gzip_reader,
    ".tar.zst": _zstd_reader,
}
TAR_SUFFIXES = tuple(_TAR_READERS)


def tar_reader(name: str) -> TarReader:
    """Load a decoder without opening or decompressing the archive."""
    for suffix, load in _TAR_READERS.items():
        if name.endswith(suffix):
            return load()
    raise ValueError(f"Unsupported tar archive: {name}")
