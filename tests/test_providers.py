"""Catalog and release checksum policies, including negative cases."""

import io
import json
import os
import unittest
from dataclasses import replace
from email.message import Message
from unittest.mock import patch
from urllib.response import addinfourl

from venv_recipes import GitHubReleases, JSONReleases, Manager, SDKTemplate
from venv_recipes._releases import Release
from venv_recipes.manager import resolve_sdks
from venv_recipes.wheel import digest

SHA = "1" * 64
BASE = "https://example.org/dl/"
SOURCE = JSONReleases(BASE, BASE + "?format=json&all=1", "demo")
TEMPLATE = SDKTemplate("demo{version}.x86.tar.gz", "demo", ("demo",))
TAG = "manylinux_2_17_x86_64"


def catalog_item(
    version: str, stable: bool = True, **file: object
) -> dict[str, object]:
    row = {
        "filename": TEMPLATE.filename(version),
        "version": "demo" + version,
        "kind": "archive",
        "sha256": SHA,
        **file,
    }
    return {"version": "demo" + version, "stable": stable, "files": [row]}


class CatalogProviderTests(unittest.TestCase):
    def test_listing_skips_unrelated_tags_but_an_invalid_request_is_an_error(
        self,
    ) -> None:
        source = replace(SOURCE)
        row = catalog_item("1.09")
        rows = [row, {**row, "version": "other2.0"}, {**row, "version": "demo2.0-rc."}]
        with patch("venv_recipes._releases._metadata", return_value=rows):
            self.assertEqual([item.version for item in source.releases()], ["1.09"])
            with self.assertRaisesRegex(ValueError, "exact upstream version"):
                source.resolve("2.0-rc.")

    def test_editing_one_result_does_not_change_the_cached_catalog(self) -> None:
        source = replace(SOURCE)
        name = "demo2.0.x86.tar.gz"
        with patch(
            "venv_recipes._releases._metadata", return_value=[catalog_item("2.0")]
        ) as read:
            listed = next(source.releases())
            exact = source.resolve("2.0")
            listed.assets.clear()
            self.assertEqual(exact.digest(name), SHA)
            exact.assets.clear()
            self.assertEqual(source.resolve("stable").digest(name), SHA)
            read.assert_called_once()

    def test_exported_settings_do_not_change_the_recipe(self) -> None:
        manager = Manager(
            SOURCE,
            {TAG: TEMPLATE},
            asset_versions={"2.0": "1.9"},
            minimum_glibc={TAG: "2.17"},
        )
        exported = manager.settings()
        for key in ("asset_versions", "minimum_glibc"):
            mapping = exported[key]
            assert isinstance(mapping, dict)
            mapping.clear()
        self.assertEqual(manager.filename(TAG, "2.0"), "demo1.9.x86.tar.gz")
        self.assertEqual(manager.settings()["minimum_glibc"], {TAG: "2.17"})

    def test_numeric_stable_selection_shares_one_snapshot(self) -> None:
        source = replace(SOURCE)
        rows = [
            catalog_item("2.9"),
            catalog_item("2.11rc1"),
            catalog_item("2.11beta2"),
            catalog_item("2.10.1"),
            catalog_item("3.0", False),
            catalog_item("1"),
        ]
        extra = replace(TEMPLATE, archive="demo{version}.bsd.tar.gz")
        manager = Manager(source, {TAG: TEMPLATE}, archives={"freebsd-amd64": extra})
        with patch("venv_recipes._releases._metadata", return_value=rows) as get:
            (target,) = resolve_sdks(manager, [TAG])
            self.assertEqual(target.url, BASE + "demo2.10.1.x86.tar.gz")
            self.assertEqual(target.sha256, SHA)
            self.assertEqual(len(list(source.releases())), len(rows))
            for version in ("2.11rc1", "2.11beta2", "3.0"):
                self.assertTrue(source.resolve(version).prerelease)
            self.assertEqual(source.resolve("1").version, "1")
            with self.assertRaisesRegex(ValueError, "not found"):
                source.resolve("2.11")
            with self.assertRaisesRegex(ValueError, "disagree"):
                resolve_sdks(manager, [TAG], expected="2" * 64)
            get.assert_called_once_with(SOURCE.index)
        (offline,) = resolve_sdks(
            manager, ["freebsd-amd64"], "2.11rc1", SHA, offline=True
        )
        self.assertEqual(offline.url, BASE + "demo2.11rc1.bsd.tar.gz")
        installed = Manager.from_settings(json.dumps(manager.settings()))
        self.assertEqual(installed, replace(manager, archives={}))
        self.assertNotIn("archives", manager.settings())

    def test_reject_unsafe_origins_and_filenames(self) -> None:
        for location in (
            "http://example.org/",
            "https://a@b/",
            BASE + "../",
            BASE + "#other",
            BASE + "%2f",
            BASE + "\t",
            "https://example.org:443/dl/",
        ):
            with self.subTest(location=location), self.assertRaises(ValueError):
                replace(SOURCE, index=location)
        for directory in (BASE[:-1], BASE + "?q=/"):
            with self.assertRaises(ValueError):
                replace(SOURCE, url=directory)
        for filename in ("demo1.2.zip", "demo2.0.x/y.zip", "demo2.0.%2f.zip"):
            with self.assertRaises(ValueError):
                SOURCE.asset_url("2.0", filename)
        with self.assertRaises(ValueError):
            replace(SOURCE, tag_prefix="../")

    def test_invalid_or_ambiguous_catalog(self) -> None:
        row = catalog_item("2.0")
        files = row["files"]
        assert isinstance(files, list)
        bad: tuple[object, ...] = (
            [catalog_item("1.09"), catalog_item("1.9")],
            {},
            [],
            [row, row],
            [{**row, "stable": 1}],
            [{**row, "files": files * 2}],
            [catalog_item("2.0", url="https://other.invalid/demo.zip")],
            [catalog_item("2.0", filename="demo2.0.0-other/escape.zip")],
            [catalog_item("2.0", sha256="aa")],
            [{**row, "version": "demo3.0"}],
            [catalog_item("2.0", False)],
        )
        for data in bad:
            with (
                self.subTest(data=data),
                patch("venv_recipes._releases._metadata", return_value=data),
                self.assertRaises(ValueError),
            ):
                replace(SOURCE).resolve("stable")
        with (
            patch(
                "urllib.request.OpenerDirector.open",
                return_value=addinfourl(
                    io.BytesIO(b'[{"version":"demo1","version":"demo2"}]'),
                    Message(),
                    SOURCE.index,
                    200,
                ),
            ),
            patch.dict(os.environ, VENV_RECIPES_OFFLINE="0"),
            self.assertRaisesRegex(ValueError, "Duplicate key"),
        ):
            replace(SOURCE).resolve("stable")

    def test_missing_digests_and_non_archive_files(self) -> None:
        for kind in ("archive", "installer", "source"):
            with patch(
                "venv_recipes._releases._metadata",
                return_value=[catalog_item("2.0", kind=kind, sha256="")],
            ):
                source = replace(SOURCE)
                release = source.resolve("2.0")
                name = TEMPLATE.filename("2.0")
                with self.assertRaises(ValueError):
                    release.digest(name)
                if kind == "archive":
                    self.assertEqual(release.digest(name, SHA), SHA)
                else:
                    with self.assertRaisesRegex(ValueError, "No upstream asset"):
                        release.digest(name, SHA)


class ChecksumProviderTests(unittest.TestCase):
    source = GitHubReleases("example/tool", checksums="sums-{version}.txt")
    member = "demo-1.0.zip"
    checksum_name = "sums-1.0.txt"
    entry = f"{SHA}  {member}\n".encode()

    def resolution(
        self, payload: bytes, *, received: bytes | None = None, url: str | None = None
    ) -> Release:
        target = self.source.asset_url("1.0", self.checksum_name)
        data = payload if received is None else received
        response = addinfourl(io.BytesIO(data), Message(), url or target, 200)
        release = Release(
            "1.0", False, {self.member: SHA, self.checksum_name: digest(payload)}
        )
        with (
            patch.object(GitHubReleases, "_read"),
            patch.object(GitHubReleases, "_parse", return_value=release),
            patch("urllib.request.OpenerDirector.open", return_value=response) as get,
        ):
            result = self.source.resolve("stable")
            self.assertEqual(get.call_args.args[0].full_url, target)
            return result

    def test_checksum_file_itself_is_hashed_and_origins_restricted(self) -> None:
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.resolution(self.entry, received=self.entry + b"x")
        with self.assertRaisesRegex(ValueError, "origin"):
            self.resolution(self.entry, url="https://other.example/sums.txt")
        release = self.resolution(self.entry)
        self.assertEqual(release.digest(self.member), SHA)
        with self.assertRaisesRegex(ValueError, "disagree"):
            release.digest(self.member, "2" * 64)
        with self.assertRaisesRegex(ValueError, "No upstream asset"):
            release.digest("other", SHA)

    def test_consistency_cannot_be_bypassed_by_an_explicit_pin(self) -> None:
        for line in (
            self.entry.replace(b"1", b"2", 1),
            self.entry.replace(b"demo", b"other"),
        ):
            with self.assertRaisesRegex(ValueError, "disagree"):
                self.resolution(line).digest(self.member, SHA)
        for invalid in (
            b"",
            self.entry * 2,
            b"garbage",
            self.entry + b"-----BEGIN PGP SIGNATURE-----\n",
        ):
            with self.assertRaises(ValueError):
                self.resolution(invalid)

    def test_only_read_the_cleartext_body(self) -> None:
        body = (
            b"-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\n"
            + self.entry.replace(b"  ", b" *")
            + b"-----BEGIN PGP SIGNATURE-----\n"
            + self.entry
            + b"-----END PGP SIGNATURE-----\n"
        )
        result = self.resolution(body.replace(b"\n", b"\r\n"))
        self.assertEqual(result.digest(self.member), SHA)
        for injected in (self.entry + body, body + self.entry):
            with self.assertRaisesRegex(ValueError, "cleartext"):
                self.resolution(injected)

    def test_an_exact_historical_archive_can_require_an_independent_pin(self) -> None:
        for value in (None, SHA):
            release = Release("1.0", False, {self.member: value})
            with (
                patch.object(GitHubReleases, "_read"),
                patch.object(GitHubReleases, "_parse", return_value=release),
            ):
                with self.assertRaisesRegex(ValueError, "checksum list"):
                    self.source.resolve("stable")
                if value:
                    with self.assertRaisesRegex(ValueError, "checksum list"):
                        self.source.resolve("1.0")
                else:
                    old = self.source.resolve("1.0")
                    with self.assertRaisesRegex(ValueError, "independent"):
                        old.digest(self.member)
                    self.assertEqual(old.digest(self.member, SHA), SHA)
        for filename in ("", "../SHA256SUMS", "{bad}", "{version}{version}"):
            with self.assertRaises(ValueError):
                replace(self.source, checksums=filename)
