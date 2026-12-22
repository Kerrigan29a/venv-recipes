"""Run a generated entry point with a deterministic network interruption."""

from __future__ import annotations

import io
import os
import socket
import sys
import urllib.error
import urllib.request
from email.message import Message
from importlib.metadata import distribution
from pathlib import Path
from unittest.mock import patch
from urllib.response import addinfourl


def main() -> None:
    name, archive, lock, mode = sys.argv[1:]
    (command,) = [p for p in distribution(name).entry_points if p.name == name]
    data = Path(archive).read_bytes()
    split = len(data) // 2
    timed_out = False

    def serve(request: urllib.request.Request, timeout: int) -> addinfourl:
        nonlocal timed_out
        headers = Message()
        if mode == "interrupt":
            assert not request.has_header("Range")
            if not timed_out:
                # socket.timeout is distinct from TimeoutError on Python 3.9.
                timed_out = True
                raise urllib.error.URLError(socket.timeout("lost connection"))
            headers["Content-Length"] = str(len(data))
            return addinfourl(io.BytesIO(data[:split]), headers, request.full_url, 200)
        assert mode == "resume" and request.get_header("Range") == f"bytes={split}-"
        headers["Content-Range"] = f"bytes {split}-{len(data) - 1}/{len(data)}"
        return addinfourl(io.BytesIO(data[split:]), headers, request.full_url, 206)

    os.environ["VENV_RECIPES_OFFLINE"] = "0"
    sys.argv = [name, "use", "--lock", lock]
    with patch("urllib.request.OpenerDirector.open", side_effect=serve) as network:
        with patch("time.sleep", side_effect=[None, KeyboardInterrupt]):
            try:
                status = command.load()()
            except KeyboardInterrupt:
                if mode != "interrupt":
                    raise
                print("Interrupted")
            else:
                assert status == 0 and mode == "resume"
        assert network.call_count == (2 if mode == "interrupt" else 1)


if __name__ == "__main__":
    main()
