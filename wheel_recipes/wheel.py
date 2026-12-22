"""Deterministic stored ZIPs for command and downloader wheels."""

import base64
import csv
import hashlib
import io
import zipfile
from collections.abc import Mapping

from .sources import MAX_WHEEL


def record(files: Mapping[str, bytes], path: str) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    for name, data in files.items():
        value = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        writer.writerow((name, "sha256=" + value.decode(), len(data)))
    writer.writerow((path, "", ""))
    return output.getvalue().encode()


def pack(files: dict[str, bytes], info: str, command: str | None = None) -> bytes:
    record_path = f"{info}/RECORD"
    files[record_path] = record(files, record_path)

    # Stored bytes and fixed timestamps avoid differences between zlib versions.
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as z:
        for path, data in files.items():
            entry = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100755 if path == command else 0o100644) << 16
            z.writestr(entry, data)
    if output.tell() > MAX_WHEEL:
        raise ValueError("Wheel exceeds the size limit of this prototype")
    return output.getvalue()
