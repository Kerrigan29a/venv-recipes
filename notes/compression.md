# SDK compression

Local experiment on macOS Intel, 21 December 2026

## What the generator reads

The [Lean 4.37.1 release](https://api.github.com/repos/leanprover/lean4/releases/tags/v4.37.1) offers tar.zst and ZIP for each target. On Intel Mac the downloads are 700,290,143 bytes and 987,089,805 bytes respectively. There is no upstream tar.xz. The [recipe](../recipes/lean/recipe.py) pins the smaller archive by SHA-256. Recompressing it would require decoding Zstandard first and would produce a different archive digest.

Keep tar.zst for Lean. The smaller download saves about 287 MB per Intel Mac build from upstream. The [shared readers](../wheel_recipes/archives.py) can use a third-party decoder in the build and verification environment. Add formats when a recipe needs them, following the [development guide](../docs/development.md#adding-an-archive-format).

## What installers accept

The [wheel specification](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) defines a ZIP layout. The [ZIP specification, section 4.4.5](https://pkware.cachefly.net/webdocs/casestudies/APPNOTE.TXT) assigns separate method numbers to LZMA and XZ. Python's [zipfile](https://docs.python.org/3/library/zipfile.html) provides ZIP_LZMA with no adjustable compression level. The generator currently uses DEFLATE for SDK files and stores launchers uncompressed.

Tested six local wheel 1.0 files offline in disposable environments. Each contained one text file compressed with the indicated method and uncompressed metadata, including a hashed RECORD. The XZ test used an XZ stream with method 95 in both ZIP headers. Each successful install was checked against the original text bytes.

| ZIP method | uv 0.14.0, Python 3.14.11 | pip 26.3.1, Python 3.12.16 | pip 26.3.1, Python 3.14.11 |
|---|---|---|---|
| Stored (0) | Yes | Yes | Yes |
| DEFLATE (8) | Yes | Yes | Yes |
| BZIP2 (12) | No | Yes | Yes |
| LZMA (14) | No | Yes | Yes |
| Zstandard (93) | Yes | No | Yes |
| XZ (95) | No | No | No |

Keep DEFLATE for general installation. Embedding a single tar.xz as ordinary data would require a separate extraction step and ownership of the resulting files. The wheel installer would only track the archive.

## Sample compression

From the local Lean 4.37.1 Intel Mac wheel, sort paths lexicographically, select `.olean.private` files under `/lib/lean/` and concatenate their contents up to 64 MiB. The sample spans 164 entries, ending partway through the last one. Its SHA-256 is `8c4c93d97cc64cdd9695ceb134903cf30e323bda11f1c946d39ef5993613f357`.

One run with CPython 3.14.11, using the standard library and measuring process CPU time. Decoding includes comparing the result with the original input. XZ used `lzma.FORMAT_XZ` with `9 | lzma.PRESET_EXTREME`.

| Codec and level | Size (MiB) | Encode (s) | Decode and verify (s) |
|---|---:|---:|---:|
| zlib 9 | 21.194 | 29.48 | 0.211 |
| Zstandard 3 | 20.903 | 0.51 | 0.193 |
| Zstandard 19 | 18.071 | 31.34 | 0.164 |
| Zstandard 22 | 17.936 | 45.82 | 0.211 |
| XZ 9 extreme | 15.615 | 42.70 | 1.001 |

XZ used 12.9% fewer bytes than Zstandard 22 on this sample. The test compresses one block of similar files. Wheel entries are compressed individually and the complete SDK contains other file types. These results cannot predict the final wheel size.
