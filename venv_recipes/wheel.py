"""Deterministic stored ZIPs for universal manager wheels."""

import base64
import csv
import hashlib
import io
import zipfile
from collections.abc import Mapping

from ._sdk_tree import MIB

MAX_WHEEL = 4 * MIB


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wheel_name(project: str, version: str) -> str:
    return f"{project.replace('-', '_')}-{version}-py3-none-any.whl"


def record(files: Mapping[str, bytes], path: str) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    for name, data in files.items():
        value = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        writer.writerow((name, "sha256=" + value.decode(), len(data)))
    writer.writerow((path, "", ""))
    return output.getvalue().encode()


def pack(files: dict[str, bytes], info: str) -> bytes:
    record_path = f"{info}/RECORD"
    files[record_path] = record(files, record_path)

    # Stored bytes and fixed timestamps avoid differences between zlib versions.
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as z:
        for path, data in files.items():
            entry = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, data)
    if output.tell() > MAX_WHEEL:
        raise ValueError("Manager wheel exceeds 4 MiB")
    return output.getvalue()
