"""One local RUAWeb controller per isolated SAPIEN container, no TCP listener."""

import os
from pathlib import Path
import socket
import subprocess
import sys

path = Path("/run/rua/worker.sock")
if path.is_socket():
    path.unlink()
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
    server.bind(str(path))
    os.chmod(path, 0o600)
    server.listen(1)
    while True:
        conn, _ = server.accept()
        with conn:
            subprocess.run(
                [sys.executable, "-u", str(Path(__file__).with_name("bench_worker.py")), "twin"],
                stdin=conn,
                stdout=conn,
            )
