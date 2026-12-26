"""Network failures and recovery without a live server or native binaries."""

import errno
import io
import ssl
import unittest
import urllib.error
from email.message import Message
from email.utils import formatdate
from http.client import HTTPMessage
from unittest.mock import Mock, call, patch
from urllib.request import Request
from urllib.response import addinfourl

from venv_recipes._progress import Progress
from venv_recipes._transfer import Redirects, download
from venv_recipes.wheel import digest

HOST = "example.org"
URL = f"https://{HOST}/release.zip"
CDN = "https://cdn.example.org/download?temporary=yes"
DATA = b"0123456789"


def response(
    data: bytes = DATA, status: int = 200, url: str = CDN, **headers: str
) -> addinfourl:
    message = Message()
    for key, value in headers.items():
        message[key.replace("_", "-")] = value
    return addinfourl(io.BytesIO(data), message, url, status)


def failure(code: int, after: str | None = None) -> urllib.error.HTTPError:
    message = HTTPMessage()
    if after:
        message["Retry-After"] = after
    return urllib.error.HTTPError(URL, code, "test", message, None)


class TransferTests(unittest.TestCase):
    def setUp(self) -> None:
        self.open = self.enterContext(patch("urllib.request.OpenerDirector.open"))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.dest = io.BytesIO()
        self.guard = Redirects({HOST, "cdn.example.org"})

    def receive(self, *replies: object) -> None:
        self.open.side_effect = replies
        download(URL, digest(DATA), self.dest, 32, self.guard, 120)
        self.assertEqual(self.dest.read(), DATA)
        for args, kwargs in self.open.call_args_list:
            self.assertEqual(args[0].full_url, URL)
            self.assertEqual(args[0].get_header("Accept-encoding"), "identity")
            self.assertEqual(kwargs["timeout"], 120)

    def test_short_responses_and_strong_validator(self) -> None:
        self.receive(
            response(DATA[:3], Content_Length="10", ETag='"upstream"'),
            response(DATA[3:7], 206, Content_Range="bytes 3-9/10", Content_Length="7"),
            response(DATA[7:], 206, Content_Range="bytes 7-9/10"),
        )
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2)])
        requests = [item.args[0] for item in self.open.call_args_list]
        self.assertFalse(requests[0].has_header("Range"))
        for request, start in zip(requests[1:], [3, 7], strict=True):
            self.assertEqual(request.get_header("Range"), f"bytes={start}-")
            self.assertEqual(request.get_header("If-range"), '"upstream"')

    def test_progress_uses_absolute_offsets_and_rechecks_the_whole_archive(
        self,
    ) -> None:
        progress = Mock(spec=Progress)
        progress.enabled = True
        self.open.side_effect = [
            response(DATA[:3], Content_Length="10"),
            response(DATA[3:], 206, Content_Range="bytes 3-9/10"),
        ]
        download(URL, digest(DATA), self.dest, 32, self.guard, 120, progress)
        self.assertEqual(
            progress.method_calls,
            [
                call.transfer(0),
                call.update("Download", 0, 10, "bytes"),
                call.update("Download", 3, 10, "bytes"),
                call.retry(1),
                call.transfer(3),
                call.update("Resume", 3, 10, "bytes"),
                call.update("Resume", 10, 10, "bytes"),
                call.received(10),
                call.update("Check SHA-256", 0, 10, "bytes"),
                call.update("Check SHA-256", 10, 10, "bytes"),
            ],
        )

    def test_weak_etag_is_never_an_if_range_validator(self) -> None:
        self.receive(
            response(DATA[:3], Content_Length="10", ETag='W/"weak"'),
            response(DATA[3:], 206, Content_Range="bytes 3-9/10"),
        )
        self.assertFalse(self.open.call_args.args[0].has_header("If-range"))

    def test_server_ignores_range_or_replaces_representation(self) -> None:
        self.receive(
            response(b"bad", Content_Length="10", ETag='"old"'),
            response(DATA, ETag='"new"'),
        )
        self.assertEqual(self.open.call_args.args[0].get_header("Range"), "bytes=3-")
        self.assertEqual(self.dest.getvalue(), DATA)

    def test_replacement_drops_the_old_validator_before_retrying(self) -> None:
        self.receive(
            response(b"bad", Content_Length="10", ETag='"old"'),
            response(DATA[:5], Content_Length="10"),
            response(DATA[5:], 206, Content_Range="bytes 5-9/10"),
        )
        retry = self.open.call_args.args[0]
        self.assertEqual(retry.get_header("Range"), "bytes=5-")
        self.assertFalse(retry.has_header("If-range"))

    def test_changed_etag_on_partial_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "ETag"):
            self.receive(
                response(DATA[:3], Content_Length="10", ETag='"old"'),
                response(DATA[3:], 206, Content_Range="bytes 3-9/10", ETag='"new"'),
            )
        self.assertEqual(self.dest.getvalue(), DATA[:3])

    def test_stale_partial_needs_a_fresh_verified_copy(self) -> None:
        self.dest.write(b"bad")
        self.receive(response(DATA[3:], 206, Content_Range="bytes 3-9/10"), response())
        self.assertFalse(self.open.call_args.args[0].has_header("Range"))
        self.assertEqual(self.dest.getvalue(), DATA)

    def test_unsatisfied_range_and_complete_cache_are_hashed(self) -> None:
        self.dest.write(b"stale")
        self.receive(failure(416), response())
        self.assertFalse(self.open.call_args.args[0].has_header("Range"))
        self.receive(failure(416))
        self.assertEqual(self.open.call_count, 3)

    def test_size_limits_apply_to_the_assembled_file(self) -> None:
        for first, reply in [
            (b"", response(b"x" * 33)),
            (b"", response(Content_Length="33")),
            (b"x" * 33, response()),
            (b"old", response(b"x" * 30, 206, Content_Range="bytes 3-32/33")),
            (b"old", response(DATA, 206, Content_Range="bytes 3-9/10")),
        ]:
            with (
                self.subTest(offset=len(first)),
                self.assertRaisesRegex(ValueError, "limit|size"),
            ):
                self.dest = io.BytesIO(first)
                self.receive(reply)
            reply.close()
        self.sleep.assert_not_called()

    def test_invalid_headers_and_status_never_append_to_cache(self) -> None:
        for reply in (
            response(status=206),
            response(status=204),
            response(status=200, Content_Range="bytes 3-9/10"),
            response(status=206, Content_Range="bytes 4-9/10"),
            response(status=206, Content_Range="bytes 3-10/10"),
            response(status=206, Content_Range="bytes 3-9/*"),
            response(status=206, Content_Range="bytes 3-9/10", Content_Length="2"),
            response(Content_Length="NaN"),
            response(Content_Length="33"),
            response(Content_Encoding="gzip"),
            response(Transfer_Encoding="chunked", Content_Length="10"),
            response(url="http://example.org/download"),
            response(url="https://other.invalid/file"),
        ):
            self.dest = io.BytesIO(b"old")
            with self.subTest(reply=reply.headers), self.assertRaises(ValueError):
                self.receive(reply)
            self.assertEqual(self.dest.getvalue(), b"old")
            self.assertTrue(reply.closed)
        duplicate = response(Content_Length="10")
        duplicate.headers["Content-Length"] = "10"
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.receive(duplicate)
        self.sleep.assert_not_called()

    def test_timeout_and_retry_after(self) -> None:
        now = 1700000000
        with patch("time.time", return_value=now):
            self.receive(
                urllib.error.URLError(TimeoutError()),
                failure(429, "3"),
                failure(503, formatdate(now + 7, usegmt=True)),
                response(),
            )
        self.assertEqual(self.sleep.call_args_list, [call(1), call(3), call(7)])

    def test_bounded_retries_and_no_permanent_error_retries(self) -> None:
        with self.assertRaisesRegex(ValueError, "HTTP 502"):
            self.receive(*(failure(502) for _ in range(4)))
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2), call(4)])
        self.sleep.reset_mock()
        for error in (
            failure(429, "120"),
            failure(403),
            failure(404),
            failure(416),
            urllib.error.URLError(ssl.SSLCertVerificationError()),
            OSError(errno.ENOSPC, "disk full"),
        ):
            with self.subTest(error=error), self.assertRaises((ValueError, OSError)):
                self.receive(error)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.receive(response(b"wrong"))
        self.assertEqual(self.dest.getvalue(), b"")
        self.sleep.assert_not_called()

    def test_redirect_policy_checks_every_hop(self) -> None:
        for url in (
            "http://example.org/demo",
            "https://example.org:8080/demo",
            "https://example.org.evil.test/demo",
            "https://user@example.org/demo",
            "file:///tmp/demo",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "origin"):
                self.guard.redirect_request(
                    Request(URL),
                    io.BytesIO(),
                    302,
                    "Found",
                    HTTPMessage(),
                    url,
                )
        self.guard.validate(CDN)

    def test_redirect_carries_only_normal_request_headers(self) -> None:
        request = Request(URL, headers={"Range": "bytes=3-", "If-Range": '"v1"'})
        result = self.guard.redirect_request(
            request, io.BytesIO(), 302, "Found", HTTPMessage(), CDN
        )
        assert result is not None
        self.assertEqual(result.get_header("Range"), "bytes=3-")
        self.assertEqual(result.get_header("If-range"), '"v1"')
        self.assertEqual(result.full_url, CDN)
