"""Package Go and gofmt with the standard library and compiler tools.

Each archive has its own SHA-256 from https://go.dev/dl/?mode=json&include=all.
The runtime keeps build, module and telemetry files in the environment.
"""

from venv_recipes import SDK, Package, Runtime

version = "1.27.5"

pins = {
    "aix-ppc64": "0ee01aca447191c33a35ccd7e9b79d258ec09ea8837df5da7e74efbde79de890",
    "darwin-amd64": "830cfc7aa9cac957f03908131bee2a0e0e5d5b22f1596e2b5dcdd8740e1ee597",
    "darwin-arm64": "fc3e42ad253316ca380b8c79650e5949a2070035240bcba14020400eef19d2b0",
    "dragonfly-amd64": "16261c72051ff883f7e9b979fbeeabb8b92049727e07bf08b6bc1b19b40673ae",
    "freebsd-386": "047308bd5196167b2ef6609a5b2eda4e0a6be529b3487c7a1cd427c08c263068",
    "freebsd-amd64": "b1df1ca97048c895fd50b3948847fc48a291f7dad477067d2f2ef612411ae368",
    "freebsd-arm": "41c894d43ba39cf0a378c5ecbccb44def2a592c83614408ce68f89c10971f248",
    "freebsd-arm64": "0e1a965b7762d59a0d4dc76d0b67a22a28ee22d019831d80650df9598714a557",
    "illumos-amd64": "6e8eec1971af0563e7e38d1b919dde002fbecb730ea95eb021f41b54cde3ed26",
    "linux-386": "55e419f43a03c4e560658ffc0ba28b4c7c1e0b7b609305bfc3afebf0f996e1c1",
    "linux-amd64": "174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91",
    "linux-arm64": "6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb",
    "linux-armv6l": "405cb7f96e3be002c3751cff0ee4ac18a64358e3bb7c4a33321e91efbaca8b66",
    "linux-loong64": "c0adcc7dac98c56e33c4f988a740fe25e87366ea7d4954a489da968238910cae",
    "linux-mips": "7cd9ad7d0ac0a5b825c8f88fe9abe6a6209d2de461c8d10d7d20bd0537fe2ae8",
    "linux-mips64": "be44d656f71c79e821faabf0f71a480821e7f4ede3d94b98646f5c27b5ddff7a",
    "linux-mips64le": "d420635ce9d176801db296f4fc4e9d46d6aea5acefa07fa7371411fc2d527002",
    "linux-mipsle": "8b0bb6eb0aec692d07da0cec224264c434bb17b1589aeabcb1452ba1b83e27ca",
    "linux-ppc64": "7a357bf9f8f20fca2a4b50c25ae7396702e77b0bb34f178b44a036f7b23a603b",
    "linux-ppc64le": "2583e61e6f328806a95eada232b016ef845e8ee0623c71d796873a6da2fe4085",
    "linux-riscv64": "ee1248d3a7674e01d2d28845a7a81c7e8b00d7ce5552043c2ed51363fdb27097",
    "linux-s390x": "8c5e9f9734743ec4a34ff91fd3fb6a86343b889d3f28fda409917f1c6e946fa3",
    "netbsd-386": "2fa877a1ca5c5081566346da6543d261b8daeeb40eeda7d4aa4c88a0e3f8ba9b",
    "netbsd-amd64": "52108252eb31e4042110a16e28d336ad0762f59bef331ebc3f8a60961bd157c4",
    "netbsd-arm": "b20798ab561a9349b91653d3d459720ccc89b7a6603feacfe0daa254595e5e15",
    "netbsd-arm64": "e6d02f7457de25775bac973b88e16b2bce65028db150d2ffc14312d068a8d8cc",
    "openbsd-386": "ae9a923ec247638a8d5c6a7afbd7a04f30816b8d7f2778bbcf0deab7a06e96c1",
    "openbsd-amd64": "5232f04604393d07e1935d9cfc4a501e01b24cf622a01a200e3e768714859d30",
    "openbsd-arm": "5f8ce9e1bbac33c664a5f08557124c4971fcfa9c6262e9496bd03f508dec6344",
    "openbsd-arm64": "5fb52ce3b0d120a9ac9ffdab7983eb36bd55b223ce7c40b8b874839941138e49",
    "openbsd-ppc64": "ad448586e4642c333c16fd36c1a88419a772e834ef1559a07bcfefc9ccbf5e27",
    "openbsd-riscv64": "3f28ea19e9889688740eff7242dcfb847a0e9ca5339e7ae9c6320271fe49638b",
    "plan9-386": "9279a35b74baefdde5a4057a7d5e2633f664fe227079f91e0ed819bf13f0a968",
    "plan9-amd64": "4e68221ac2e0e83fef074519599b887984846bcb774f2c60cf97bfd2e8fe6c6a",
    "plan9-arm": "d712d37204797344572ec2dda916dc2c58dd672c34eee0765c73210d26128195",
    "solaris-amd64": "23819e5fe8916ba9708985708a89f28fe9187e22af4cb9c4fe1687e3bda64598",
    "windows-386": "7c9012d8203902d3298d1a9ec9a619a25c49fd98721fdd2fe5e657cfd72684aa",
    "windows-amd64": "d32fac0b088b92c35df5c230fd5e8a71f3b68c5196c5c53dd349cbcb989e1847",
    "windows-arm64": "b7e41817ec8dac63a69df507c489b0ea4d958e7fd14fd16e2cf3656b14abf2ef",
}

# Only assign fixed wheel tags where they describe the upstream binary.
tags = {
    "darwin-amd64": "macosx_13_0_x86_64",
    "darwin-arm64": "macosx_13_0_arm64",
    "linux-386": "manylinux_2_17_i686",
    "linux-amd64": "manylinux_2_17_x86_64",
    "linux-arm64": "manylinux_2_17_aarch64",
    "linux-armv6l": "linux_armv6l",
    "linux-loong64": "linux_loongarch64",
    "linux-ppc64": "manylinux_2_17_ppc64",
    "linux-ppc64le": "manylinux_2_17_ppc64le",
    "linux-riscv64": "manylinux_2_27_riscv64",
    "linux-s390x": "manylinux_2_17_s390x",
    "windows-386": "win32",
    "windows-amd64": "win_amd64",
    "windows-arm64": "win_arm64",
}


def go(platform: str) -> SDK:
    ext = "zip" if platform.startswith("windows-") else "tar.gz"
    return SDK(
        f"https://go.dev/dl/go{version}.{platform}.{ext}",
        "go",
        ("go", "gofmt"),
        pins[platform],
    )


recipe = Package(
    local_only=True,
    name="go-toolchain",
    version=version,
    revision=4,
    runtime=Runtime(
        directories={
            "GOPATH": "data/go",
            "GOMODCACHE": "cache/mod",
            "GOCACHE": "cache/build",
            "GOTMPDIR": "tmp",
            "TEST_TELEMETRY_DIR": "state/telemetry",
        },
        files={"GOENV": "config/env"},
        always={"GOROOT": "{install}", "GOTOOLCHAIN": "local"},
        # Downloaded module directories can be read-only.
        writable_directories=True,
    ),
    license="BSD-3-Clause",
    targets={tag: go(platform) for platform, tag in tags.items()},
    archives={platform: go(platform) for platform in pins if platform not in tags},
)
