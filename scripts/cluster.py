"""Run commands with a disposable, isolated PostgreSQL instance."""

import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    bin_dir = Path(subprocess.check_output(["pg_config", "--bindir"], text=True).strip())
    mode = sys.argv[1]
    with tempfile.TemporaryDirectory(prefix="juniper-", dir="/tmp") as root:
        data = Path(root) / "data"
        control = [bin_dir / "pg_ctl", "-D", data, "-w"]

        def django(*args):
            subprocess.run(
                [sys.executable, "manage.py", *args],
                check=True,
                env={**os.environ, "JUNIPER_SOCKET": root},
            )

        subprocess.run(
            [
                bin_dir / "initdb",
                "-D",
                data,
                "-A",
                "trust",
                "-U",
                "juniper",
                "--no-sync",
                "--no-instructions",
                "--locale=C",
                "-E",
                "UTF8",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                *control,
                "-o",
                f"-c listen_addresses='' -k {root}",
                "-l",
                Path(root) / "server.log",
                "start",
            ],
            check=True,
        )
        try:
            if mode == "test":
                django("makemigrations", "--check", "--dry-run")
                django("test", "claims", "-v", "2")
                return
            django("migrate", "--noinput")
            django("load_claims", *(sys.argv[2:] if mode == "serve" else []))
            if mode == "benchmark":
                django("benchmark", *sys.argv[2:])
            elif mode == "impact":
                django("impact")
            elif mode == "serve":
                port = os.environ.get("PORT", "4313")
                print(f"Juniper · http://127.0.0.1:{port}", flush=True)
                django("runserver", f"127.0.0.1:{port}", "--noreload")
            else:
                raise ValueError(mode)
        finally:
            subprocess.run([*control, "-m", "fast", "stop"], check=True)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        main()
    except KeyboardInterrupt:
        pass
