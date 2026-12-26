"""Bounded HTTPS downloads. Only a complete, verified file may be decoded."""

from __future__ import annotations

import errno
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from email.message import Message
from email.utils import parsedate_to_datetime
from http.client import HTTPMessage, IncompleteRead
from typing import IO, Callable, TypeVar
from urllib.parse import urlsplit

from ._progress import CHECK_HASH, Progress, byte_counter
from ._sdk_tree import MIB, Reader, copy_hash

_T = TypeVar("_T")
DELAYS = (1, 2, 4)
MAX_DELAY = 30
TRANSIENT = {408, 429, 500, 502, 503, 504}


class _Restart(ValueError):
    """A previous partial file cannot be used for the next attempt."""


class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts: set[str] | None = None) -> None:
        self.hosts = hosts

    def validate(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None:
            raise ValueError("Expected an HTTPS response from an approved origin")
        if self.hosts is not None and parts.netloc.lower() not in self.hosts:
            raise ValueError("Unapproved SDK download origin")

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        self.validate(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _delay(value: str | None, minimum: int) -> float:
    """Never retry earlier than a valid Retry-After value."""
    if value is None:
        return minimum
    value = value.strip()
    if re.fullmatch(r"[0-9]+", value):
        return max(minimum, int(value) if len(value) < 10 else MAX_DELAY + 1)
    try:
        until = parsedate_to_datetime(value)
        if until.tzinfo is not None:
            return max(minimum, until.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return minimum


def _transient(error: object) -> bool:
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    if isinstance(
        error,
        (
            TimeoutError,
            socket.timeout,
            ConnectionError,
            IncompleteRead,
            ssl.SSLEOFError,
        ),
    ):
        return True
    if isinstance(error, socket.gaierror):
        return error.errno == socket.EAI_AGAIN
    return isinstance(error, OSError) and error.errno in (
        errno.EHOSTUNREACH,
        errno.ENETUNREACH,
        errno.ENETDOWN,
    )


def retry(operation: Callable[[], _T], progress: Progress | None = None) -> _T:
    """Retry idempotent reads only. Leave policy, TLS and storage errors visible."""
    for attempt in range(len(DELAYS) + 1):
        try:
            return operation()
        except _Restart:
            if attempt == len(DELAYS):
                raise
            delay: float = 0
        except urllib.error.HTTPError as error:
            error.close()
            if error.code not in TRANSIENT or attempt == len(DELAYS):
                raise
            delay = _delay(error.headers.get("Retry-After"), DELAYS[attempt])
            if delay > MAX_DELAY:
                raise
        except (OSError, IncompleteRead) as error:
            if not _transient(error) or attempt == len(DELAYS):
                raise
            delay = DELAYS[attempt]
        if progress is not None:
            progress.retry(delay)
        if delay:
            time.sleep(delay)
    raise AssertionError("Unreachable retry state")


def _header(headers: Message, key: str) -> str | None:
    values = headers.get_all(key, [])
    if len(values) > 1:
        raise ValueError(f"Ambiguous {key} in download response")
    return values[0] if values else None


@dataclass(frozen=True)
class _Body:
    """Absolute byte offsets. The exclusive end can precede the archive total."""

    start: int
    end: int | None
    total: int | None
    validator: str | None


def _response_body(
    headers: Message, status: int, *, offset: int, validator: str | None, limit: int
) -> _Body:
    """Check all headers before allowing a response to replace or extend a partial file."""
    if (_header(headers, "Content-Encoding") or "identity").lower() != "identity":
        raise ValueError("Unexpected content encoding for archive")
    length = _header(headers, "Content-Length")
    if length is not None and not re.fullmatch(r"[0-9]{1,16}", length):
        raise ValueError("Invalid Content-Length")
    size = int(length) if length is not None else None
    encoding = _header(headers, "Transfer-Encoding")
    if encoding is not None and (encoding.lower() != "chunked" or size is not None):
        raise ValueError("Unexpected transfer encoding for archive")
    span = _header(headers, "Content-Range")
    etag = _header(headers, "ETag")
    if status == 200 and span is None:
        # The server may not support byte ranges, or If-Range did not match.
        start = 0
        validator = None
        end = total = size
    elif status == 206 and offset:
        match = re.fullmatch(
            r"bytes ([0-9]{1,16})-([0-9]{1,16})/([0-9]{1,16})", span or ""
        )
        if not match:
            raise ValueError("Missing or invalid Content-Range")
        start, last, total = map(int, match.groups())
        end = last + 1
        if (
            start != offset
            or not start < end <= total
            or (size is not None and size != end - start)
        ):
            raise ValueError("Inconsistent Content-Range")
        if validator and etag and validator != etag:
            raise ValueError("The server changed the ETag during a partial download")
    else:
        raise ValueError("Unexpected download response or range")
    if total is not None and total > limit:
        raise ValueError("Download exceeds the size limit")
    if etag and re.fullmatch(r'"[!#-~]{0,512}"', etag):
        validator = etag
    return _Body(start, end, total, validator)


@dataclass
class _Download:
    url: str
    expected: str
    dest: IO[bytes]
    limit: int
    guard: Redirects
    timeout: int
    progress: Progress | None
    validator: str | None = None

    def _verified(self) -> bool:
        length = self.dest.seek(0, os.SEEK_END)
        self.dest.seek(0)
        if self.progress is not None:
            self.progress.received(length)
        report = byte_counter(self.progress, CHECK_HASH, length)
        sha, _ = copy_hash(self.dest, None, self.limit, report)
        self.dest.seek(0)
        return sha.hex() == self.expected

    def _reset(self) -> None:
        self.dest.seek(0)
        self.dest.truncate()
        self.validator = None

    def _copy(self, stream: Reader, body: _Body) -> None:
        if body.start == 0:
            self._reset()
        self.validator = body.validator
        position = body.start
        if self.progress is not None:
            self.progress.transfer(position)
        label = "Resume" if position else "Download"
        report = byte_counter(self.progress, label, body.total, start=position)
        while data := stream.read(MIB):
            position += len(data)
            if position > self.limit or (body.end is not None and position > body.end):
                raise ValueError("Download exceeded the declared size or size limit")
            if self.dest.write(data) != len(data):
                raise OSError("Incomplete write to local archive")
            if report:
                report(position)
        if body.total is not None and position != body.total:
            raise IncompleteRead(b"", body.total - position)

    def attempt(self) -> None:
        # Always restart from the reviewed URL. A CDN redirect may have expired.
        # A partial file is untrusted, even when its name contains the expected hash.
        offset = self.dest.seek(0, os.SEEK_END)
        if offset > self.limit:
            raise ValueError("Partial download exceeds the size limit")
        headers = {"Accept-Encoding": "identity", "User-Agent": "venv-recipes"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
            if self.validator:
                headers["If-Range"] = self.validator
        request = urllib.request.Request(self.url, headers=headers)
        opener = urllib.request.build_opener(self.guard)
        try:
            with opener.open(request, timeout=self.timeout) as response:
                self.guard.validate(response.geturl())
                body = _response_body(
                    response.headers,
                    response.status,
                    offset=offset,
                    validator=self.validator,
                    limit=self.limit,
                )
                self._copy(response, body)
        except urllib.error.HTTPError as error:
            if error.code != 416 or not offset:
                raise
            error.close()
            if self._verified():
                return
            self._reset()
            raise _Restart(
                "Server refused the partial download. Retry from scratch."
            ) from None
        if not self._verified():
            self._reset()
            if body.start:
                # A stale prefix must never authorize the wrong bytes. Give a
                # subsequent attempt a chance to obtain a clean full response.
                raise _Restart("Resumed archive SHA-256 mismatch")
            raise ValueError("Archive SHA-256 mismatch")


def download(
    url: str,
    sha256: str,
    dest: IO[bytes],
    limit: int,
    guard: Redirects,
    timeout: int,
    progress: Progress | None = None,
) -> None:
    """Fill a private seekable file, checking the whole result before returning."""
    guard.validate(url)
    transfer = _Download(url, sha256, dest, limit, guard, timeout, progress)
    try:
        retry(transfer.attempt, progress)
    except urllib.error.HTTPError as error:
        raise ValueError(f"Archive download returned HTTP {error.code}") from error
    except IncompleteRead as error:
        raise ValueError(
            "Incomplete download. Run the command again to retry."
        ) from error
