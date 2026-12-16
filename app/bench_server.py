"""Host-side launcher. One local socket and one isolated interpreter per benchmark."""

import fcntl
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def serve(platform, port):
    run = ROOT / "runtime" / f"bench-{port}"
    launcher = ROOT / "runtime" / platform / "python"
    path = run / (platform + ".sock")
    pidfile = run / (platform + ".pid")
    os.umask(0o077)
    run.mkdir(exist_ok=True, mode=0o700)
    with pidfile.open("a+") as pid, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        fcntl.flock(pid.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        pid.truncate(0)
        pid.write(str(os.getpid()))
        pid.flush()
        if path.is_socket():
            path.unlink()
        server.bind(str(path))
        server.listen(1)
        try:
            while True:
                conn, _ = server.accept()
                with conn:
                    proc = subprocess.Popen(
                        [str(launcher), "-u", "app/bench_worker.py", platform],
                        cwd=ROOT,
                        stdin=conn,
                        stdout=conn,
                        start_new_session=True,
                    )
                    try:
                        print("Spawned", platform, proc.pid)
                        print("Worker exited", proc.wait())
                    finally:
                        if proc.poll() is None:
                            os.killpg(proc.pid, signal.SIGTERM)
                            try:
                                proc.wait(timeout=8)
                            except subprocess.TimeoutExpired:
                                os.killpg(proc.pid, signal.SIGKILL)
                                proc.wait()
        finally:
            path.unlink(missing_ok=True)
            pidfile.unlink(missing_ok=True)


def stop(signum, frame):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    platform, port = sys.argv[1:]
    sys.path.insert(0, str(ROOT))
    from adapters.base import BENCHMARKS

    if platform not in BENCHMARKS or not port.isdecimal():
        raise SystemExit("Expected benchmark and port")
    serve(platform, port)
