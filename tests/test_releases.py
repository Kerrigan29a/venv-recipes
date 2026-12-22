"""The index can supply release data only within the reviewed provider policy."""

import io
import json
import os
import unittest
import urllib.error
from dataclasses import replace
from email.message import Message
from unittest.mock import call, patch
from urllib.response import addinfourl

from venv_recipes import GitHubReleases, Manager, SDKTemplate
from venv_recipes._releases import Release, exact_version
from venv_recipes.manager import resolve_sdks

SOURCE = GitHubReleases("example/sdk")
API = "https://api.github.com/repos/example/sdk/releases"
SHA = "1" * 64
TAG = "linux_x86_64"
TEMPLATE = SDKTemplate(
    "demo-{version}.tar.gz",
    "demo-{version}",
    ("tool", "extra"),
    commands_since={"extra": "2.10.0"},
)
POLICY = Manager(SOURCE, {TAG: TEMPLATE})


def record(version: str = "2.10.0", **updates: object) -> dict[str, object]:
    name = TEMPLATE.filename(version)
    return {
        "tag_name": "v" + version,
        "prerelease": False,
        "draft": False,
        "assets": [
            {
                "name": name,
                "browser_download_url": SOURCE.asset_url(version, name),
                "digest": "sha256:" + SHA,
                "state": "uploaded",
            }
        ],
        **updates,
    }


class ReleasesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.dict(os.environ, VENV_RECIPES_OFFLINE="0"))

    def test_upstream_version_spelling_is_preserved(self) -> None:
        with patch.object(GitHubReleases, "_read", return_value=record("1.09")) as read:
            release = SOURCE.resolve("1.09")
            read.assert_called_once_with("/tags/v1.09")
            self.assertIn("demo-1.09.tar.gz", release.assets)
            self.assertIn("/v1.09/", POLICY.resolve(TAG, release).url)
            with self.assertRaises(ValueError):
                SOURCE.resolve("1.9")

    def test_upstream_stable_is_not_inferred_from_order(self) -> None:
        for selector, path in [("stable", "/latest"), ("2.10.0", "/tags/v2.10.0")]:
            url = API + path
            response = addinfourl(
                io.BytesIO(json.dumps(record()).encode()), Message(), url
            )
            with patch("urllib.request.build_opener") as network:
                network.return_value.open.return_value = response
                (target,) = resolve_sdks(POLICY, [TAG], selector)
                req = network.return_value.open.call_args.args[0]
                self.assertEqual(req.full_url, url)
                self.assertEqual(target.version, "2.10.0")
                self.assertEqual(target.sha256, SHA)
                self.assertEqual(target.root, "demo-2.10.0")
                self.assertIsNone(target.receipt_sha256)
                self.assertTrue(response.closed)

    def test_latest_never_accepts_a_draft_or_preview(self) -> None:
        for candidate in (
            record(draft=True),
            record(prerelease=True),
            record("3.0.0-rc2"),
            record(tag_name="stable"),
            record(tag_name="v1.0/../../other"),
        ):
            with (
                patch.object(GitHubReleases, "_read", return_value=candidate),
                self.assertRaises(ValueError),
            ):
                SOURCE.resolve("stable")
        with patch.object(
            GitHubReleases, "_read", return_value=record("3.0.0-rc2", prerelease=True)
        ):
            self.assertTrue(SOURCE.resolve("3.0.0-rc2").prerelease)
            with self.assertRaises(ValueError):
                SOURCE.resolve("3.0.0")

    def test_release_pages_are_bounded_and_deduplicated(self) -> None:
        first = [record(f"1.0.{i}") for i in range(50)]
        second = [
            first[-1],
            record("1.2.0"),
            record(draft=True),
            record(tag_name="nightly"),
        ]
        with patch.object(GitHubReleases, "_read", side_effect=[first, second]) as read:
            self.assertEqual(len(list(SOURCE.releases())), 51)
            self.assertEqual(
                read.call_args_list,
                [call("?per_page=50&page=1"), call("?per_page=50&page=2")],
            )
        with (
            patch("venv_recipes._releases.MAX_PAGES", 1),
            patch.object(GitHubReleases, "_read", return_value=first),
            self.assertRaisesRegex(ValueError, "limit"),
        ):
            list(SOURCE.releases())
        malformed: tuple[object, ...] = (first + second, {}, None)
        for data in malformed:
            with (
                patch.object(GitHubReleases, "_read", return_value=data),
                self.assertRaisesRegex(ValueError, "listing"),
            ):
                list(SOURCE.releases())

    def test_offline_refuses_discovery_and_preserves_known_pins(self) -> None:
        with (
            patch.dict(os.environ, VENV_RECIPES_OFFLINE="1"),
            patch("urllib.request.build_opener") as network,
        ):
            with self.assertRaisesRegex(ValueError, "offline"):
                SOURCE.resolve("stable")
            (target,) = resolve_sdks(POLICY, [TAG], "1.3.0", SHA, offline=True)
            self.assertEqual(target.executables, {"tool": "tool"})
            for version, sha in [("stable", SHA), ("1.3.0", None), (None, SHA)]:
                with self.assertRaises(ValueError):
                    resolve_sdks(POLICY, [TAG], version, sha, offline=True)
            network.assert_not_called()

    def test_release_must_include_exactly_the_expected_asset(self) -> None:
        latest = record()
        assets = latest["assets"]
        assert isinstance(assets, list)
        asset = assets[0]
        for changes in (
            {"browser_download_url": "https://example.org/demo.tar.gz"},
            {"digest": "sha1:" + SHA},
            {"digest": "sha256:abc"},
        ):
            with self.assertRaises(ValueError):
                SOURCE._parse(record(assets=[{**asset, **changes}]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            SOURCE._parse(record(assets=assets * 2))
        pending = SOURCE._parse(record(assets=[{**asset, "state": "new"}]))
        assert pending is not None
        with self.assertRaisesRegex(ValueError, "No upstream asset"):
            POLICY.resolve(TAG, pending, SHA)
        unhashed = SOURCE._parse(record(assets=[{**asset, "digest": None}]))
        assert unhashed is not None
        with self.assertRaisesRegex(ValueError, "independent"):
            POLICY.resolve(TAG, unhashed)
        self.assertEqual(POLICY.resolve(TAG, unhashed, SHA).sha256, SHA)
        verified = SOURCE._parse(record())
        assert verified is not None
        with self.assertRaisesRegex(ValueError, "disagree"):
            POLICY.resolve(TAG, verified, "2" * 64)

    def test_metadata_redirect_errors_and_size(self) -> None:
        self.enterContext(patch("time.sleep"))
        with patch("urllib.request.build_opener") as network:
            request = network.return_value.open
            request.return_value = addinfourl(
                io.BytesIO(b"{}"), Message(), API + "/other"
            )
            with self.assertRaisesRegex(ValueError, "redirect"):
                SOURCE.resolve("stable")
            request.return_value = addinfourl(
                io.BytesIO(b" " * 10), Message(), API + "/latest"
            )
            with (
                patch("venv_recipes._releases.MIB", 1),
                self.assertRaisesRegex(ValueError, "exceeds"),
            ):
                SOURCE.resolve("stable")
            for code, reason in [
                (404, "not found"),
                (403, "limit"),
                (429, "limit"),
                (503, "503"),
            ]:
                request.side_effect = urllib.error.HTTPError(
                    API, code, "", Message(), None
                )
                with self.assertRaisesRegex(ValueError, reason):
                    SOURCE.resolve("stable")

    def test_no_untrusted_path_or_template_expansion(self) -> None:
        for value in (
            "",
            "latest",
            "v1.2.3",
            "1.2.3-rc/",
            "1.2.3#test",
            "1.2%2E",
            "../1.0",
            "1.0?token",
            "0.1-rc.",
        ):
            with self.assertRaises(ValueError):
                exact_version(value)
        for repo in (
            "user/repo/extra",
            "repo",
            "user/..",
            "https://example.com/",
            "a/b?c",
        ):
            with self.assertRaises(ValueError):
                GitHubReleases(repo)
        for name in (
            "../demo.tar.gz",
            "{version!r}.tar.gz",
            "{version.__class__}.zip",
            "demo.exe",
            "{version}{version}.zip",
        ):
            with self.assertRaises(ValueError):
                replace(TEMPLATE, archive=name)
        with self.assertRaises(ValueError):
            replace(POLICY, asset_versions={"2.0": "../../wrong"})
        with self.assertRaises(ValueError):
            replace(TEMPLATE, commands_since={"unknown": "1.0.0"})
        with self.assertRaises(ValueError):
            replace(TEMPLATE, commands_since={"tool": "1.0.0", "extra": "1.0.0"})

    def test_alias_is_scoped_to_tag_and_numeric_command_series(self) -> None:
        policy = replace(POLICY, asset_versions={"2.9.1": "2.9.0"})
        release = Release("2.9.1", False, {"demo-2.9.0.tar.gz": SHA})
        target = policy.resolve(TAG, release)
        self.assertEqual(
            target.url,
            "https://github.com/example/sdk/releases/download/v2.9.1/demo-2.9.0.tar.gz",
        )
        self.assertEqual(target.root, "demo-2.9.0")
        self.assertNotIn("extra", target.executables)
        self.assertIn("extra", policy.target(TAG, "2.10.0-rc1", SHA).executables)
        self.assertEqual(Manager.from_settings(json.dumps(policy.settings())), policy)
