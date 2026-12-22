"""Exercise the two trust boundaries without network access or running native code."""

import errno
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
from venv_recipes import SDK, GitHubReleases, Manager, Package, Runtime, SDKTemplate
from venv_recipes._commands import Commands
from venv_recipes._download import (
    RECEIPT,
    Target,
    check_installation,
    host_key,
    install,
    install_lock,
    select_host,
)
from venv_recipes._progress import Progress
from venv_recipes._releases import Release
from venv_recipes._runtime import Launcher
from venv_recipes._selection import Selection
from venv_recipes._transfer import Redirects
from venv_recipes.build import build
from venv_recipes.manager import (
    manifest,
    render_manager,
    sdk_hash,
    verify_manager,
)
from venv_recipes.sources import digest
from venv_recipes.verify import verify
from venv_recipes.wheel import pack

TAG = "linux_x86_64"
SOURCE = GitHubReleases("example/demo")
RELEASE = SOURCE.url
URL = SOURCE.asset_url("1.2.3", "demo.tar.gz")
CDN = "assets.example.org"
README = "An unofficial download.\n"
PIN = "0" * 64
PROJECT = "demo-manager"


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


class ManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.prefix = self.root / "private venv"
        self.prefix.mkdir()
        (self.prefix / "pyvenv.cfg").touch()
        self.state = self.prefix / "var" / "venv-recipes" / PROJECT
        self.enterContext(patch.dict(os.environ, VENV_RECIPES_OFFLINE="0"))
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
        self.template = SDKTemplate("demo.tar.gz", "demo", self.sdk.commands)
        self.manager = Manager(SOURCE, {TAG: self.template}, (CDN,))
        self.package = replace(
            self.native, release_url=None, targets={}, manager=self.manager
        )
        self.target = self.manager.target(TAG, "1.2.3", self.sdk.sha256, self.pin)
        self.selection = Selection(self.manager, TAG, self.state)
        self.launcher = Launcher.from_settings(
            PROJECT, json.dumps(Runtime().settings()), False
        )
        self.installer = Commands(self.launcher, self.manager)
        self.manifest_pin = digest(manifest(self.package))

    def extract(
        self,
        target: Target,
        source: Path | None = None,
        progress: Progress | None = None,
    ) -> Path:
        self.selection.versions.mkdir(parents=True, exist_ok=True)
        dest = self.selection.directory(target.version)
        self.assertEqual(install(target, dest, (CDN,), source, progress), target)
        return dest / "tree"

    def build(self) -> tuple[Path, str]:
        [(wheel, sha)] = build(self.package, ["any"], None, self.root / "dist")
        return wheel, sha

    def test_build_offline_and_verify_without_importing(self) -> None:
        self.file.unlink()
        with patch("urllib.request.build_opener") as network:
            wheel, sha = self.build()
            self.assertEqual(wheel.name, "demo_manager-1.2.3-py3-none-any.whl")
            self.assertEqual(
                render_manager(self.package), (wheel.name, wheel.read_bytes())
            )
            self.assertEqual(verify_manager(wheel, self.manifest_pin, README), sha)
            network.assert_not_called()
        with zipfile.ZipFile(wheel) as z:
            prefix = "demo_manager-1.2.3.dist-info/"
            info = z.read(prefix + "METADATA").decode()
            self.assertIn("Project-URL: Upstream releases, " + RELEASE, info)
            self.assertNotIn("Requires-Dist", info)
            self.assertIn("Root-Is-Purelib: true", z.read(prefix + "WHEEL").decode())
            scripts = z.read(prefix + "entry_points.txt").decode()
            for name in ("tool", "other", PROJECT + "-clean", PROJECT):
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
            "_venv_recipes_demo_manager/_download.py",
            "_venv_recipes_demo_manager/plugin.py",
        ):
            with self.subTest(path=path):
                data = pack(
                    {**files, path: b"raise RuntimeError()"},
                    "demo_manager-1.2.3.dist-info",
                )
                wheel.write_bytes(data)
                with self.assertRaisesRegex(ValueError, "canonical|plugin"):
                    verify_manager(wheel, self.manifest_pin, README)

    def test_pins_bind_release_policy_and_platforms(self) -> None:
        wheel, _ = self.build()
        with self.assertRaisesRegex(ValueError, "canonical"):
            verify_manager(wheel, self.manifest_pin, "Different")
        for changed in (
            replace(
                self.package,
                manager=replace(self.manager, source=GitHubReleases("other/demo")),
            ),
            replace(
                self.package,
                manager=replace(self.manager, redirect_hosts=("other.org",)),
            ),
            replace(self.package, runtime=Runtime()),
            replace(
                self.package,
                manager=replace(
                    self.manager, targets={TAG: replace(self.template, root="new")}
                ),
            ),
            replace(
                self.package,
                manager=replace(self.manager, asset_versions={"1.2.3": "1.0.0"}),
            ),
        ):
            with self.assertRaisesRegex(ValueError, "manifest"):
                verify_manager(wheel, digest(manifest(changed)), README)

    def test_cli_writes_an_installable_local_pin(self) -> None:
        wheel, sha = self.build()
        readme = self.root / "README.md"
        readme.write_text(README)
        lock = self.root / "file.txt"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "venv_recipes",
                "verify-manager",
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
        with self.assertRaisesRegex(ValueError, "templates"):
            Manager(SOURCE, {})
        with self.assertRaisesRegex(ValueError, "redirect"):
            replace(self.manager, redirect_hosts=("*.example.org",))
        with self.assertRaisesRegex(ValueError, "release URL"):
            replace(self.package, release_url=RELEASE)
        with self.assertRaisesRegex(ValueError, "conflicts"):
            replace(
                self.package,
                manager=replace(
                    self.manager,
                    targets={TAG: replace(self.template, commands=(PROJECT,))},
                ),
            )
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            Manager(
                SOURCE,
                dict.fromkeys(
                    ("macosx_12_0_arm64", "macosx_14_0_arm64"), self.template
                ),
            )
        with self.assertRaisesRegex(ValueError, "manager"):
            render_manager(self.native)

    def test_first_use_download_and_offline_reuse(self) -> None:
        response = addinfourl(
            io.BytesIO(self.data), Message(), f"https://{CDN}/file", 200
        )
        with patch("urllib.request.build_opener") as network:
            network.return_value.open.return_value = response
            self.selection.use("1.2.3", Progress(), locked=self.target)
            folder = self.selection.folder(self.target)
            with patch.dict(os.environ, VENV_RECIPES_OFFLINE="1"):
                self.assertEqual(self.selection.use("1.2.3", Progress()), self.target)
            network.return_value.open.assert_called_once()
            self.assertEqual(network.return_value.open.call_args.args[0].full_url, URL)
            self.assertEqual(network.return_value.open.call_args.kwargs["timeout"], 120)
        self.assertTrue(response.closed)
        self.assertFalse((folder / "bin/other").is_symlink())
        self.assertEqual((folder / "bin/other").read_bytes(), b"command")
        self.assertEqual(digest((folder / RECEIPT).read_bytes()), self.pin)
        self.assertEqual(
            set(folder.parent.iterdir()), {folder, folder.parent / "lock.json"}
        )
        check_installation(folder, self.target, None)

    def test_reject_download_and_decode_nothing(self) -> None:
        with patch("venv_recipes._download.archive_entries") as unpack:
            with patch("urllib.request.build_opener") as network:
                with patch.dict(os.environ, VENV_RECIPES_OFFLINE="1"):
                    with self.assertRaisesRegex(ValueError, "offline"):
                        self.extract(self.target)
                    network.assert_not_called()
                network.return_value.open.return_value = addinfourl(
                    io.BytesIO(self.data), Message(), "https://unapproved.org/"
                )
                with self.assertRaisesRegex(ValueError, "origin"):
                    self.extract(self.target)
            self.file.write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.extract(self.target, self.file)
            with patch("venv_recipes._download.MAX_SDK", 1):
                with self.assertRaisesRegex(ValueError, "limit"):
                    self.extract(self.target, self.file)
            unpack.assert_not_called()
        self.assertEqual(list(self.selection.versions.iterdir()), [])

    def test_interruption_resumes_in_a_new_manager_and_keeps_the_old_sdk(self) -> None:
        self.cli(
            "use", "1.2.4", "--archive", str(self.file), "--sha256", self.sdk.sha256
        )
        length = len(self.data)
        first = Message()
        first["Content-Length"] = str(length)
        part = self.state / "cache/downloads" / (self.sdk.sha256 + ".part")
        with (
            patch("venv_recipes._download.archive_entries") as unpack,
            patch("time.sleep", side_effect=KeyboardInterrupt),
            patch(
                "urllib.request.OpenerDirector.open",
                return_value=addinfourl(io.BytesIO(self.data[:40]), first, URL, 200),
            ),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.selection.use("1.2.3", Progress(), locked=self.target)
        unpack.assert_not_called()
        self.assertEqual(self.cli("current"), "1.2.4\n")
        self.assertFalse(self.selection.directory("1.2.3").exists())
        self.assertEqual(part.read_bytes(), self.data[:40])
        second = Message()
        second["Content-Range"] = f"bytes 40-{length - 1}/{length}"
        remaining = addinfourl(io.BytesIO(self.data[40:]), second, URL, 206)
        fresh = Selection(self.manager, TAG, self.state)
        with patch("urllib.request.OpenerDirector.open", return_value=remaining) as net:
            self.assertEqual(
                fresh.use("1.2.3", Progress(), locked=self.target), self.target
            )
        self.assertEqual(net.call_args.args[0].get_header("Range"), "bytes=40-")
        self.assertEqual(self.cli("current"), "1.2.3\n")
        self.assertFalse(part.exists())

    def test_disk_full_during_extraction_can_recover_offline(self) -> None:
        part = self.state / "cache/downloads" / (self.sdk.sha256 + ".part")
        response = addinfourl(io.BytesIO(self.data), Message(), URL, 200)
        with (
            patch("urllib.request.OpenerDirector.open", return_value=response) as net,
            patch(
                "venv_recipes._download.write_tree",
                side_effect=OSError(errno.ENOSPC, "disk full"),
            ),
            self.assertRaisesRegex(OSError, "disk full"),
        ):
            self.selection.use("1.2.3", Progress(), locked=self.target)
        net.assert_called_once()
        self.assertEqual(part.read_bytes(), self.data)
        self.assertFalse((self.state / "active").exists())
        self.assertFalse(self.selection.directory("1.2.3").exists())
        with (
            patch.dict(os.environ, VENV_RECIPES_OFFLINE="1"),
            patch("urllib.request.build_opener") as network,
        ):
            part.write_bytes(b"X" + self.data[1:])
            with (
                patch("venv_recipes._download.archive_entries") as unpack,
                self.assertRaisesRegex(ValueError, "offline"),
            ):
                self.selection.use("1.2.3", Progress(), locked=self.target)
            unpack.assert_not_called()
            part.write_bytes(self.data)
            self.assertEqual(
                self.selection.use("1.2.3", Progress(), locked=self.target), self.target
            )
        network.assert_not_called()
        self.assertFalse(part.exists())
        self.assertEqual(self.selection.current(), self.target)

    def test_partial_download_cannot_overwrite_another_file(self) -> None:
        part = self.state / "cache/downloads" / (self.sdk.sha256 + ".part")
        part.parent.mkdir(parents=True)
        with patch("urllib.request.build_opener") as network:
            os.link(self.file, part)
            with self.assertRaisesRegex(ValueError, "private partial"):
                self.selection.use("1.2.3", Progress(), locked=self.target)
            if os.name != "nt":
                part.unlink()
                part.symlink_to(self.file)
                with self.assertRaisesRegex(ValueError, "redirected"):
                    self.selection.use("1.2.3", Progress(), locked=self.target)
        network.assert_not_called()
        self.assertEqual(self.file.read_bytes(), self.data)

    def test_redirect_policy_checks_every_hop(self) -> None:
        guard = Redirects({"example.org", CDN})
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
            patch("venv_recipes._progress.import_module") as optional,
            patch.dict(os.environ, TERM="xterm", VENV_RECIPES_PROGRESS="ansi-footer"),
            redirect_stdout(io.StringIO()) as output,
        ):
            stream.isatty.return_value = False
            quiet = Progress()
            quiet.update("Connecting")
            quiet.close()
            stream.write.assert_not_called()
            optional.assert_not_called()
            stream.isatty.return_value = True
            with patch.dict(os.environ, VENV_RECIPES_PROGRESS="plain"):
                display = Progress()
                folder = self.extract(self.target, self.file, display)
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
            patch.dict(os.environ, TERM="xterm", VENV_RECIPES_PROGRESS="plain"),
        ):
            display = Progress()
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.extract(replace(self.target, sha256=PIN), self.file, display)
            self.assertFalse(display.enabled)
            display.close()

    def test_never_make_a_partial_or_unapproved_installation_visible(self) -> None:
        with self.assertRaisesRegex(ValueError, "receipt"):
            self.extract(replace(self.target, receipt_sha256=PIN), self.file)
        self.file.write_bytes(archive("demo/../../escaped"))
        changed = replace(self.target, sha256=digest(self.file.read_bytes()))
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            self.extract(changed, self.file)
        self.assertEqual(list(self.selection.versions.iterdir()), [])
        self.assertFalse((self.root / "escaped").exists())

    def test_receipt_replacement_does_not_authorize_a_changed_executable(self) -> None:
        folder = self.extract(self.target, self.file)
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
        folder = self.extract(self.target, self.file)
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
        sdk = self.selection.versions
        sdk.mkdir(parents=True)
        with install_lock(sdk), self.assertRaisesRegex(ValueError, "lock"):
            self.selection.use(
                "1.2.3", Progress(), locked=self.target, archive=self.file
            )
        (sdk / ".lock").unlink()
        sdk.rmdir()
        sdk.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "redirected"):
            self.selection.use(
                "1.2.3", Progress(), locked=self.target, archive=self.file
            )

    def test_venv_info_check_and_strict_execution(self) -> None:
        with (
            patch("sys.prefix", str(self.prefix)),
            patch.object(Manager, "host", return_value=TAG),
            patch.object(
                GitHubReleases,
                "resolve",
                return_value=Release("1.2.3", False, {"demo.tar.gz": self.sdk.sha256}),
            ),
            patch.object(Commands, "launch", return_value=17) as execute,
            patch("urllib.request.build_opener") as network,
            redirect_stdout(io.StringIO()) as stdout,
        ):
            with patch("sys.argv", [PROJECT, "info"]):
                self.assertEqual(self.installer.run(), 0)
                self.assertIn(self.sdk.sha256, stdout.getvalue())
                self.assertFalse(self.state.exists())
            with (
                patch("sys.argv", [PROJECT, "check"]),
                self.assertRaisesRegex(SystemExit, "No SDK"),
            ):
                self.installer.run()
            with patch(
                "sys.argv", [PROJECT, "use", "1.2.3", "--archive", str(self.file)]
            ):
                self.assertEqual(self.installer.run(), 0)
            folder = self.selection.folder(self.target)
            self.assertEqual(self.installer.run("tool"), 17)
            execute.assert_called_once_with("tool", self.state, folder)
            (folder / "lib/runtime").unlink()
            with (
                patch.dict(os.environ, VENV_RECIPES_VERIFY_SDK="1"),
                self.assertRaisesRegex(SystemExit, "SDK files"),
            ):
                self.installer.run("tool")
            self.assertEqual(execute.call_count, 1)
            with patch("sys.argv", ["clean", "--all", "--apply"]):
                self.launcher.clean()
            self.assertFalse(self.state.exists())
            (self.prefix / "pyvenv.cfg").unlink()
            with (
                patch.dict(os.environ, VENV_RECIPES_USE_SYSTEM="1"),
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
        target = Target(
            tag, sdk.url, sdk.sha256, sdk.root, {"tool": "tool.exe"}, "1.2.3", pin
        )
        with (
            patch("platform.system", return_value="Windows"),
            patch("platform.machine", return_value="AMD64"),
        ):
            self.assertEqual(select_host({host_key(tag): tag}), tag)
        folder = self.extract(target, windows)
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
                select_host({host_key(mac.tag): mac.tag})
            with self.assertRaisesRegex(ValueError, "Unsupported host"):
                select_host({host_key(tag): tag})

    def test_publish_only_the_pinned_reconstructed_manager(self) -> None:
        base = self.root / "candidate"
        self.assertEqual(release.platforms(self.package), ["any"])
        with (
            patch("urllib.request.build_opener") as net,
            patch.object(
                GitHubReleases,
                "resolve",
                return_value=Release("1.2.3", False, {"demo.tar.gz": self.sdk.sha256}),
            ),
        ):
            net.return_value.open.return_value = addinfourl(
                io.BytesIO(self.data), Message(), URL, 200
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
            patch.object(
                GitHubReleases,
                "resolve",
                return_value=Release("1.2.3", False, {"demo.tar.gz": None}),
            ),
            self.assertRaisesRegex(ValueError, "published SHA-256"),
        ):
            release.prepare(self.package, release.MAIN, set(), base)

    def test_promote_exact_manager_bytes_without_resolving_new_sdks(self) -> None:
        name, raw = render_manager(self.package)
        request = f"{PROJECT}=={self.package.wheel_version}"
        files = {name: digest(raw)}
        with (
            patch.object(release, "resolve_sdks") as resolve,
            patch.object(release, "published", return_value=files) as index,
        ):
            target = self.root / "approved"
            self.assertEqual(
                release.prepare(self.package, release.MAIN, set(), target, request),
                "preview",
            )
            self.assertEqual((target / name).read_bytes(), raw)
            index.assert_called_once_with(release.TEST, self.package)
            for i, existing in enumerate(({}, {name: PIN}, {**files, "extra": PIN})):
                index.return_value = existing
                with self.assertRaisesRegex(ValueError, "match TestPyPI"):
                    release.prepare(
                        self.package, release.MAIN, set(), self.root / str(i), request
                    )
            with self.assertRaisesRegex(ValueError, "selected release"):
                release.prepare(self.package, release.MAIN, set(), target, "other==1")
            resolve.assert_not_called()

    def cli(self, *args: str) -> str:
        with (
            patch("sys.prefix", str(self.prefix)),
            patch.object(Manager, "host", return_value=TAG),
            patch("sys.argv", [PROJECT, *args]),
            redirect_stdout(io.StringIO()) as stdout,
        ):
            self.assertEqual(self.installer.run(), 0)
        return stdout.getvalue()

    def test_select_latest_on_first_use_then_keep_it_offline(self) -> None:
        progress = Progress()
        release = Release("2.0.0", False, {"demo.tar.gz": self.sdk.sha256})
        with (
            patch.object(GitHubReleases, "resolve", return_value=release) as resolve,
            patch("urllib.request.build_opener") as network,
        ):
            network.return_value.open.return_value = addinfourl(
                io.BytesIO(self.data), Message(), f"https://{CDN}/file", 200
            )
            target = self.selection.launch_target("tool", progress)
            self.assertEqual(target.version, "2.0.0")
            self.assertEqual(target.receipt_sha256, self.pin)
            self.assertEqual(self.cli("current"), "2.0.0\n")
            self.assertIn("2.0.0 *", self.cli("list", "--installed"))
            with patch.dict(os.environ, VENV_RECIPES_OFFLINE="1"):
                self.assertEqual(
                    self.selection.launch_target("other", progress), target
                )
                self.assertEqual(self.cli("use", "2.0.0"), "2.0.0\n")
            self.assertEqual(json.loads(self.cli("lock")), target.lock())
            resolve.assert_called_once_with("stable")
            network.return_value.open.assert_called_once()
            self.assertEqual(
                network.return_value.open.call_args.args[0].full_url,
                SOURCE.asset_url("2.0.0", "demo.tar.gz"),
            )

    def test_list_prereleases_unavailable_assets_and_unhashed_versions(self) -> None:
        available = Release("2.1.0", False, {"demo.tar.gz": self.sdk.sha256})
        results = [
            Release("3.0.0-rc1", True, {}),
            available,
            Release("2.0.0", False, {}),
            Release("1.0.0", False, {"demo.tar.gz": None}),
        ]
        with (
            patch.object(GitHubReleases, "resolve", return_value=available),
            patch.object(GitHubReleases, "releases", return_value=results),
        ):
            stable = self.cli("list")
            self.assertNotIn("rc1", stable)
            self.assertIn("2.1.0\tlatest stable", stable)
            self.assertIn("1.0.0\trequires --sha256", stable)
            self.assertIn("2.0.0\tno archive", stable)
            self.assertIn("3.0.0-rc1\tprerelease", self.cli("list", "--all"))
            self.assertFalse(self.state.exists())

    def test_verification_failure_never_changes_active_version(self) -> None:
        self.cli(
            "use", "1.2.3", "--archive", str(self.file), "--sha256", self.sdk.sha256
        )
        with patch("urllib.request.build_opener") as network:
            with self.assertRaisesRegex(SystemExit, "SHA-256"):
                self.cli("use", "1.2.4", "--archive", str(self.file), "--sha256", PIN)
            self.assertFalse(self.selection.directory("1.2.4").exists())
            with self.assertRaisesRegex(SystemExit, "SHA-256"):
                self.cli("use", "1.2.3", "--sha256", PIN)
            self.assertEqual(self.cli("current"), "1.2.3\n")
            self.assertIn("Verified", self.cli("check", "--jobs", "2"))
            network.assert_not_called()
        with patch.object(
            GitHubReleases,
            "resolve",
            return_value=Release("1.2.3", False, {"demo.tar.gz": PIN}),
        ):
            with self.assertRaisesRegex(SystemExit, "upstream"):
                self.cli("use", "stable")
        self.assertEqual(self.cli("current"), "1.2.3\n")

    def test_locked_install_and_offline_rollback(self) -> None:
        lock = self.root / "sdk.lock"
        lock.write_text(json.dumps(self.target.lock()))
        with (
            patch.dict(os.environ, VENV_RECIPES_OFFLINE="1"),
            patch("urllib.request.build_opener") as network,
        ):
            self.cli("use", "--lock", str(lock), "--archive", str(self.file))
            self.assertEqual(json.loads(self.cli("lock")), self.target.lock())
            self.cli(
                "use", "1.2.4", "--archive", str(self.file), "--sha256", self.sdk.sha256
            )
            with self.assertRaisesRegex(SystemExit, "match"):
                self.cli("check", "--lock", str(lock))
            self.cli("use", "--lock", str(lock))
            self.assertIn("Verified", self.cli("check", "--lock", str(lock)))
            with self.assertRaisesRegex(SystemExit, "active"):
                self.cli("remove", "1.2.3", "--apply")
            self.assertIn("Preview", self.cli("remove", "1.2.4"))
            self.assertIn("1.2.4", self.cli("list", "--installed"))
            self.cli("remove", "1.2.4", "--apply")
            self.assertNotIn("1.2.4", self.cli("list", "--installed"))
            network.assert_not_called()

    def test_external_lock_detects_a_forged_local_reference(self) -> None:
        lock = self.root / "reviewed.json"
        lock.write_text(json.dumps(self.target.lock()))
        self.cli("use", "--lock", str(lock), "--archive", str(self.file))
        folder = self.selection.folder(self.target)
        forged = dict(self.target.lock(), receipt_sha256=PIN)
        (folder.parent / "lock.json").write_text(json.dumps(forged))
        with self.assertRaisesRegex(SystemExit, "supplied lock"):
            self.cli("check", "--lock", str(lock))
        with self.assertRaisesRegex(ValueError, "receipt"):
            check_installation(
                folder, replace(self.target, receipt_sha256=None), "tool"
            )

    def test_external_lock_in_parent_directory(self) -> None:
        lock = self.root / "approved.lock"
        lock.write_text(json.dumps(self.target.lock()))
        with chdir(self.prefix), patch.dict(os.environ, VENV_RECIPES_OFFLINE="1"):
            self.cli("use", "--lock", "../approved.lock", "--archive", str(self.file))
            self.assertIn("Verified", self.cli("check", "--lock", "../approved.lock"))

    @unittest.skipIf(os.name == "nt", "Symlink creation can require privileges")
    def test_external_lock_rejects_a_link_to_another_file(self) -> None:
        lock = self.root / "reviewed.lock"
        lock.write_text(json.dumps(self.target.lock()))
        link = self.root / "shortcut"
        link.symlink_to(lock)
        with self.assertRaisesRegex(SystemExit, "redirected"):
            self.cli("use", "--lock", str(link), "--archive", str(self.file))
        self.assertFalse(self.state.exists())

    def test_untrusted_lock_cannot_change_origins_and_paths(self) -> None:
        lock = self.root / "untrusted.json"
        with patch("urllib.request.build_opener") as network:
            for updates in (
                {"version": "../../escape"},
                {"url": "https://other.invalid/demo.tar.gz"},
                {"platform": "win32"},
                {"receipt_sha256": ""},
                {"extra": "other"},
            ):
                lock.write_text(json.dumps({**self.target.lock(), **updates}))
                with self.assertRaises(SystemExit):
                    self.cli("use", "--lock", str(lock))
            lock.write_text('{"version":"1.0","version":"2.0"}')
            with self.assertRaisesRegex(SystemExit, "Duplicate"):
                self.cli("use", "--lock", str(lock))
            network.assert_not_called()
            self.assertFalse(self.state.exists())

    def test_missing_redirected_or_damaged_state_never_falls_back_to_latest(
        self,
    ) -> None:
        self.cli(
            "use", "1.2.3", "--archive", str(self.file), "--sha256", self.sdk.sha256
        )
        active = self.state / "active"
        active.unlink()
        with patch.object(GitHubReleases, "resolve") as resolve:
            with self.assertRaisesRegex(ValueError, "Missing SDK selector"):
                self.selection.launch_target("tool", Progress())
            active.write_text("../../escape")
            with self.assertRaisesRegex(ValueError, "exact"):
                self.selection.launch_target("tool", Progress())
            active.unlink()
            active.symlink_to(self.file)
            with self.assertRaisesRegex(ValueError, "redirected"):
                self.selection.launch_target("tool", Progress())
            active.unlink()
            active.write_text("1.2.3\n")
            lock = self.selection.directory("1.2.3") / "lock.json"
            lock.unlink()
            lock.symlink_to(self.file)
            with self.assertRaisesRegex(ValueError, "redirected"):
                self.selection.launch_target("tool", Progress())
            resolve.assert_not_called()

    def test_derived_lock_and_standalone_local_sdk(self) -> None:
        from venv_recipes.manager import local_sdk, measure, save_sdk

        target = self.manager.target(TAG, "1.2.3", self.sdk.sha256)
        with patch("urllib.request.build_opener") as network:
            self.assertEqual(measure(target, (), self.root), self.target)
            relative = self.root / "downloads"
            path, sha = save_sdk(self.manager, target, relative, self.root)
            self.assertEqual(digest(path.read_bytes()), sha)
            native = local_sdk(self.package, [target])
            self.assertTrue(native.local_only)
            self.assertEqual(native.version, target.version)
            self.assertEqual(native.targets[TAG], self.sdk)
            self.assertIsNone(native.manager)
            [(wheel, _)] = build(native, [TAG], relative, self.root / "local-sdk")
            self.assertIn("demo_manager_sdk", wheel.name)
            with self.assertRaisesRegex(ValueError, "numeric"):
                local_sdk(self.package, [replace(target, version="1.2.3-rc1")])
            network.assert_not_called()
