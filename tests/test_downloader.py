"""Exercise the two trust boundaries without network access or running native code."""

import gzip
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
import urllib.request
import zipfile
from contextlib import chdir, redirect_stdout
from dataclasses import replace
from email.message import Message
from http.client import HTTPMessage
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.response import addinfourl

from scripts import catalog, release
from wheel_recipes import SDK, Downloader, Package, Runtime
from wheel_recipes._download import (
    RECEIPT,
    Installer,
    Target,
    _Redirects,
    check_installation,
    host_key,
    install,
    install_lock,
    select_target,
)
from wheel_recipes._progress import Progress
from wheel_recipes._runtime import Launcher
from wheel_recipes.build import build
from wheel_recipes.downloader import (
    manifest,
    render_downloader,
    sdk_hash,
    verify_downloader,
)
from wheel_recipes.sources import digest
from wheel_recipes.verify import verify
from wheel_recipes.wheel import pack

TAG = "linux_x86_64"
URL = "https://example.org/demo.tar.gz"
RELEASE = "https://example.org/releases/#v1.2.3"
CDN = "assets.example.org"
README = "An unofficial download.\n"
PIN = "0" * 64
PROJECT = "demo-downloader"


def archive(extra: str | None = None) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as tar:
        files = {
            "demo/LICENSE": b"License",
            "demo/bin/tool": b"command",
            "demo/lib/runtime": b"library",
        }
        if extra:
            files[extra] = b"extra"
        for name, data in files.items():
            entry = tarfile.TarInfo(name)
            entry.mode = 0o755 if name.endswith("/tool") else 0o644
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
        link = tarfile.TarInfo("demo/bin/other")
        link.type = tarfile.SYMTYPE
        link.linkname = "tool"
        tar.addfile(link)
    return gzip.compress(output.getvalue(), mtime=0)


class DownloaderTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.prefix = self.root / "private venv"
        self.prefix.mkdir()
        (self.prefix / "pyvenv.cfg").touch()
        self.state = self.prefix / "var" / "wheel-recipes" / PROJECT
        self.enterContext(patch.dict(os.environ, WHEEL_RECIPES_OFFLINE="0"))
        self.file = self.root / "demo.tar.gz"
        self.data = archive()
        self.file.write_bytes(self.data)
        self.sdk = SDK(URL, "demo", ("tool", "other"), digest(self.data))
        self.native = Package(
            PROJECT,
            "1.2.3",
            "MIT",
            {TAG: self.sdk},
            release_url=RELEASE,
            runtime=Runtime(plugin="raise RuntimeError('never import')\n"),
            readme=README,
        )
        self.pin = sdk_hash(self.native, TAG, self.root)
        self.package = replace(
            self.native, downloader=Downloader({TAG: self.pin}, (CDN,))
        )
        self.target = Target(
            TAG,
            URL,
            self.sdk.sha256,
            "demo",
            {"tool": "tool", "other": "other"},
            self.pin,
        )
        self.launcher = Launcher.from_settings(
            PROJECT, json.dumps(Runtime().settings()), False
        )
        self.installer = Installer(self.launcher, {host_key(TAG): self.target}, (CDN,))
        self.manifest_pin = digest(manifest(self.package))

    def build(self) -> tuple[Path, str]:
        [(wheel, sha)] = build(self.package, ["any"], None, self.root / "dist")
        return wheel, sha

    def test_build_offline_and_verify_without_importing(self) -> None:
        self.file.unlink()
        with patch("urllib.request.build_opener") as network:
            wheel, sha = self.build()
            self.assertEqual(wheel.name, "demo_downloader-1.2.3-py3-none-any.whl")
            self.assertEqual(
                render_downloader(self.package), (wheel.name, wheel.read_bytes())
            )
            self.assertEqual(verify_downloader(wheel, self.manifest_pin, README), sha)
            network.assert_not_called()
        with zipfile.ZipFile(wheel) as z:
            prefix = "demo_downloader-1.2.3.dist-info/"
            info = z.read(prefix + "METADATA").decode()
            self.assertIn("Project-URL: Upstream release, " + RELEASE, info)
            self.assertNotIn("Requires-Dist", info)
            self.assertIn("Root-Is-Purelib: true", z.read(prefix + "WHEEL").decode())
            scripts = z.read(prefix + "entry_points.txt").decode()
            for name in ("tool", "other", PROJECT + "-clean", PROJECT + "-fetch"):
                self.assertIn(f"{name} = ", scripts)
            self.assertEqual(z.read(prefix + "upstream.json"), manifest(self.package))
            self.assertFalse(any("/bin/" in name for name in z.namelist()))

    def test_untrusted_code_even_with_an_updated_record_is_rejected(self) -> None:
        wheel, _ = self.build()
        with zipfile.ZipFile(wheel) as z:
            files = {
                path: z.read(path)
                for path in z.namelist()
                if not path.endswith("/RECORD")
            }
        for path in (
            "unsafe.pth",
            "_wheel_recipes_demo_downloader/_download.py",
            "_wheel_recipes_demo_downloader/plugin.py",
        ):
            with self.subTest(path=path):
                data = pack(
                    {**files, path: b"raise RuntimeError()"},
                    "demo_downloader-1.2.3.dist-info",
                )
                wheel.write_bytes(data)
                with self.assertRaisesRegex(ValueError, "canonical|plugin"):
                    verify_downloader(wheel, self.manifest_pin, README)

    def test_pins_bind_release_policy_and_platforms(self) -> None:
        wheel, _ = self.build()
        with self.assertRaisesRegex(ValueError, "canonical"):
            verify_downloader(wheel, self.manifest_pin, "Different")
        for changed in (
            replace(self.package, release_url=RELEASE + "bad"),
            replace(self.package, downloader=Downloader({TAG: PIN}, (CDN,))),
            replace(
                self.package, downloader=Downloader({TAG: self.pin}, ("other.org",))
            ),
            replace(self.package, runtime=Runtime()),
            replace(self.package, targets={TAG: replace(self.sdk, sha256=PIN)}),
        ):
            with self.assertRaisesRegex(ValueError, "manifest"):
                verify_downloader(wheel, digest(manifest(changed)), README)

    def test_cli_writes_an_installable_local_pin(self) -> None:
        wheel, sha = self.build()
        readme = self.root / "README.md"
        readme.write_text(README)
        lock = self.root / "file.txt"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "wheel_recipes",
                "verify-downloader",
                str(wheel),
                "--manifest-sha256",
                self.manifest_pin,
                "--readme",
                str(readme),
                "--requirements",
                str(lock),
            ],
            check=True,
            stdout=subprocess.PIPE,
        )
        self.assertEqual(lock.read_text(), f"{wheel.as_uri()} --hash=sha256:{sha}\n")

    def test_bundled_sdk_release_url_is_bound_to_runtime(self) -> None:
        [(wheel, sha)] = build(self.native, [TAG], self.root, self.root / "dist")
        self.assertEqual(
            verify(
                wheel,
                self.file,
                sdk=self.sdk.commands,
                readme=README,
                runtime_sha256=self.native.runtime_sha256,
                sha256=self.sdk.sha256,
            ),
            sha,
        )
        with self.assertRaisesRegex(ValueError, "Runtime"):
            verify(
                wheel,
                self.file,
                sdk=self.sdk.commands,
                readme=README,
                runtime_sha256=replace(self.native, release_url=None).runtime_sha256,
                sha256=self.sdk.sha256,
            )

    def test_reject_ambiguous_or_incomplete_declarations(self) -> None:
        with self.assertRaisesRegex(ValueError, "receipt"):
            replace(self.package, downloader=Downloader({}))
        with self.assertRaisesRegex(ValueError, "redirect"):
            Downloader({TAG: self.pin}, ("*.example.org",))
        with self.assertRaisesRegex(ValueError, "release URL"):
            replace(self.package, release_url=None)
        with self.assertRaisesRegex(ValueError, "fetch|download"):
            replace(
                self.package,
                targets={TAG: replace(self.sdk, commands=(PROJECT + "-fetch",))},
            )
        tags = ("macosx_12_0_arm64", "macosx_14_0_arm64")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            manifest(
                replace(
                    self.package,
                    targets=dict.fromkeys(tags, self.sdk),
                    downloader=Downloader(dict.fromkeys(tags, self.pin)),
                )
            )
        with self.assertRaisesRegex(ValueError, "downloader"):
            render_downloader(self.native)

    def test_first_use_download_and_offline_reuse(self) -> None:
        response = addinfourl(io.BytesIO(self.data), Message(), f"https://{CDN}/file")
        with patch("urllib.request.build_opener") as network:
            network.return_value.open.return_value = response
            folder = install(self.target, self.state, (CDN,))
            with patch.dict(os.environ, WHEEL_RECIPES_OFFLINE="1"):
                self.assertEqual(install(self.target, self.state, ()), folder)
            network.return_value.open.assert_called_once_with(URL, timeout=120)
        self.assertTrue(response.closed)
        self.assertFalse((folder / "bin/other").is_symlink())
        self.assertEqual((folder / "bin/other").read_bytes(), b"command")
        self.assertEqual(digest((folder / RECEIPT).read_bytes()), self.pin)
        self.assertEqual(
            set(folder.parent.iterdir()), {folder, folder.parent / ".lock"}
        )
        check_installation(folder, self.target, None)

    def test_reject_download_and_decode_nothing(self) -> None:
        with patch("wheel_recipes._download.archive_entries") as unpack:
            with patch("urllib.request.build_opener") as network:
                with patch.dict(os.environ, WHEEL_RECIPES_OFFLINE="1"):
                    with self.assertRaisesRegex(ValueError, "offline"):
                        install(self.target, self.state, ())
                    network.assert_not_called()
                network.return_value.open.return_value = addinfourl(
                    io.BytesIO(self.data), Message(), "https://unapproved.org/"
                )
                with self.assertRaisesRegex(ValueError, "origin"):
                    install(self.target, self.state, ())
            self.file.write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                install(self.target, self.state, (), self.file)
            with patch("wheel_recipes._download.MAX_SDK", 1):
                with self.assertRaisesRegex(ValueError, "limit"):
                    install(self.target, self.state, (), self.file)
            unpack.assert_not_called()
        self.assertEqual(
            list((self.state / "sdk").iterdir()), [self.state / "sdk/.lock"]
        )

    def test_redirect_policy_checks_every_hop(self) -> None:
        guard = _Redirects({"example.org", CDN})
        for url in (
            "http://example.org/demo",
            "https://example.org:8080/demo",
            "https://example.org.evil.test/demo",
            "https://user@example.org/demo",
            "file:///tmp/demo",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "origin"):
                guard.redirect_request(
                    urllib.request.Request(URL),
                    io.BytesIO(),
                    302,
                    "Found",
                    HTTPMessage(),
                    url,
                )
        guard.validate(f"https://{CDN}/file?signature=temporary")

    def test_interactive_progress_is_optional_and_never_uses_stdout(self) -> None:
        stream = Mock()
        with (
            patch("sys.stderr", stream),
            patch("wheel_recipes._progress.import_module") as optional,
            patch.dict(os.environ, TERM="xterm", WHEEL_RECIPES_PROGRESS="ansi-footer"),
            redirect_stdout(io.StringIO()) as output,
        ):
            stream.isatty.return_value = False
            quiet = Progress()
            quiet.update("Connecting")
            quiet.close()
            stream.write.assert_not_called()
            optional.assert_not_called()
            stream.isatty.return_value = True
            with patch.dict(os.environ, WHEEL_RECIPES_PROGRESS="plain"):
                display = Progress()
                folder = install(self.target, self.state, (), self.file, display)
                check_installation(folder, self.target, None, display)
                display.close()
                optional.assert_not_called()
                messages = " ".join(c.args[0] for c in stream.write.call_args_list)
                for step in (
                    "Reading SDK",
                    "SHA-256",
                    "Extracting",
                    "Verifying",
                    "Checking installed",
                ):
                    self.assertIn(step, messages)
            with patch("sys.version_info", (3, 12)):
                footer = Progress()
                footer.update("Downloading", 1, 2, "MiB")
                footer.update("Checking")
                footer.close()
                optional.assert_called_once_with("ansi_footer")
                optional.return_value.Footer.assert_called_once_with(stream=stream)
                optional.return_value.Footer.return_value.finish.assert_called_once()
            self.assertEqual(output.getvalue(), "")

    def test_presentation_failure_does_not_skip_integrity_checks(self) -> None:
        stream = Mock()
        stream.write.side_effect = OSError("closed terminal")
        with (
            patch("sys.stderr", stream),
            patch.dict(os.environ, TERM="xterm", WHEEL_RECIPES_PROGRESS="plain"),
        ):
            display = Progress()
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                install(
                    replace(self.target, sha256=PIN), self.state, (), self.file, display
                )
            self.assertFalse(display.enabled)
            display.close()

    def test_never_make_a_partial_or_unapproved_installation_visible(self) -> None:
        with self.assertRaisesRegex(ValueError, "receipt"):
            install(replace(self.target, receipt_sha256=PIN), self.state, (), self.file)
        self.file.write_bytes(archive("demo/../../escaped"))
        changed = replace(self.target, sha256=digest(self.file.read_bytes()))
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            install(changed, self.state, (), self.file)
        self.assertEqual(
            list((self.state / "sdk").iterdir()), [self.state / "sdk/.lock"]
        )
        self.assertFalse((self.root / "escaped").exists())

    def test_receipt_replacement_does_not_authorize_a_changed_executable(self) -> None:
        folder = install(self.target, self.state, (), self.file)
        (folder / "bin/tool").write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "command changed"):
            check_installation(folder, self.target, "tool")
        receipt = folder / RECEIPT
        doc = json.loads(receipt.read_bytes())
        doc["commands"]["tool"] = digest(b"replacement")
        receipt.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "pinned installation"):
            check_installation(folder, self.target, "tool")

    def test_full_check_covers_libraries_extra_files_and_redirects(self) -> None:
        folder = install(self.target, self.state, (), self.file)
        lib = folder / "lib/runtime"
        lib.write_bytes(b"different")
        check_installation(folder, self.target, "tool")
        with self.assertRaisesRegex(ValueError, "SDK files"):
            check_installation(folder, self.target, None)
        lib.write_bytes(b"library")
        extra = folder / "extra"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "SDK files"):
            check_installation(folder, self.target, None)
        extra.unlink()
        extra.symlink_to(self.file)
        with self.assertRaisesRegex(ValueError, "redirected"):
            check_installation(folder, self.target, None)

    def test_lock_and_state_path(self) -> None:
        sdk = self.state / "sdk"
        sdk.mkdir(parents=True)
        with install_lock(sdk), self.assertRaisesRegex(ValueError, "lock"):
            install(self.target, self.state, (), self.file)
        (sdk / ".lock").unlink()
        sdk.rmdir()
        sdk.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "redirected"):
            install(self.target, self.state, (), self.file)

    def test_venv_info_check_and_strict_execution(self) -> None:
        with (
            patch("sys.prefix", str(self.prefix)),
            patch("wheel_recipes._download.select_target", return_value=self.target),
            patch.object(Installer, "launch", return_value=17) as execute,
            patch("urllib.request.build_opener") as network,
            redirect_stdout(io.StringIO()) as stdout,
        ):
            with patch("sys.argv", ["fetch", "--info"]):
                self.assertEqual(self.installer.run(), 0)
                self.assertIn(self.sdk.sha256, stdout.getvalue())
                self.assertFalse(self.state.exists())
            with (
                patch("sys.argv", ["fetch", "--check"]),
                self.assertRaisesRegex(SystemExit, "No SDK"),
            ):
                self.installer.run()
            with patch("sys.argv", ["fetch", "--archive", str(self.file)]):
                self.assertEqual(self.installer.run(), 0)
            folder = self.state / "sdk" / self.sdk.sha256[:20]
            self.assertEqual(self.installer.run("tool"), 17)
            execute.assert_called_once_with("tool", self.state, folder)
            (folder / "lib/runtime").unlink()
            with (
                patch.dict(os.environ, WHEEL_RECIPES_VERIFY_SDK="1"),
                self.assertRaisesRegex(SystemExit, "SDK files"),
            ):
                self.installer.run("tool")
            self.assertEqual(execute.call_count, 1)
            with patch("sys.argv", ["clean", "--all", "--apply"]):
                self.launcher.clean()
            self.assertFalse(self.state.exists())
            (self.prefix / "pyvenv.cfg").unlink()
            with (
                patch.dict(os.environ, WHEEL_RECIPES_USE_SYSTEM="1"),
                self.assertRaisesRegex(SystemExit, "virtual"),
            ):
                self.installer.run("tool")
            network.assert_not_called()

    @unittest.skipIf(os.name == "nt", "POSIX exec path")
    def test_child_process_finds_its_own_sdk_first(self) -> None:
        folder = self.state / "sdk" / "test"
        with (
            patch("os.execve", side_effect=SystemExit(0)) as execute,
            patch.dict(os.environ, PATH="/other"),
            self.assertRaises(SystemExit),
        ):
            self.installer.launch("tool", self.state, folder)
        self.assertEqual(execute.call_args.args[0], str(folder / "bin/tool"))
        self.assertEqual(execute.call_args.args[2]["PATH"], f"{folder}/bin:/other")

    def test_host_selection_and_windows_zip(self) -> None:
        windows = self.root / "windows.zip"
        with zipfile.ZipFile(windows, "w") as z:
            z.writestr("root/LICENSE", "License")
            z.writestr("root/bin/tool.exe", "command")
        sdk = SDK(
            "https://example.org/windows.zip",
            "root",
            ("tool",),
            digest(windows.read_bytes()),
        )
        tag = "win_amd64"
        pin = sdk_hash(replace(self.native, targets={tag: sdk}), tag, self.root)
        target = Target(tag, sdk.url, sdk.sha256, sdk.root, {"tool": "tool.exe"}, pin)
        with (
            patch("platform.system", return_value="Windows"),
            patch("platform.machine", return_value="AMD64"),
        ):
            self.assertEqual(select_target({host_key(tag): target}), target)
        folder = install(target, self.state, (), windows)
        check_installation(folder, target, None)
        mac = replace(self.target, tag="macosx_13_0_arm64")
        with (
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
        ):
            with (
                patch("platform.mac_ver", return_value=("12.5", (), "")),
                self.assertRaisesRegex(ValueError, "macOS"),
            ):
                select_target({host_key(mac.tag): mac})
            with self.assertRaisesRegex(ValueError, "Unsupported host"):
                select_target({host_key(tag): target})

    def test_publish_only_the_pinned_reconstructed_downloader(self) -> None:
        base = self.root / "candidate"
        self.assertEqual(release.platforms(self.package), ["any"])
        with patch("urllib.request.build_opener") as net:
            net.return_value.open.return_value = addinfourl(
                io.BytesIO(self.data), Message(), URL
            )
            self.assertEqual(
                release.prepare(self.package, release.MAIN, set(), base), "preview"
            )
            net.return_value.open.assert_called_once()
        plan = (PROJECT, self.package.version, "any")
        files = catalog.inspect_wheels(base, *plan)
        self.assertEqual(len(files), 1)
        with (
            chdir(self.root),
            patch.object(catalog, "index_files", return_value={}) as index,
        ):
            with self.assertRaisesRegex(ValueError, "wheel pin"):
                catalog.inspect(self.root, *plan)
            index.assert_not_called()
            lock = Path("recipes/demo/requirements.txt")
            lock.parent.mkdir(parents=True)
            lock.write_text(
                f"{PROJECT}==1.2.3 --hash=sha256:{next(iter(files.values()))}\n"
            )
            self.assertEqual(
                json.loads(catalog.inspect(self.root, *plan)["expected"]), files
            )
        with (
            patch.object(release, "sdk_hash", return_value=PIN),
            self.assertRaisesRegex(ValueError, "digest"),
        ):
            release.prepare(self.package, release.MAIN, set(), base)
