"""Run all Python checks against a disposable, loopback-only PostgreSQL 17.

Run with the project's working interpreter from repository root. Requires Docker;
uses no existing container, volume, observation database, credentials or AI models.
"""
import argparse
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', choices=('postgres:17', 'postgres:17-alpine'), default='postgres:17')
    parser.add_argument('--smoke-audio', type=Path, help='Existing consented recording for optional real TLS/STT/VLM smoke')
    parser.add_argument('--consent', action='store_true')
    args = parser.parse_args()
    if args.smoke_audio and not args.consent:
        parser.error('--smoke-audio requires --consent')
    root = Path(__file__).resolve().parents[2]
    name = "wol-integration-test-" + uuid4().hex[:12]
    env = os.environ.copy()
    env["POSTGRES_PASSWORD"] = secrets.token_urlsafe(32)
    env["POSTGRES_USER"] = "worldoutloud"
    env["POSTGRES_DB"] = "worldoutloud_test"
    started = False
    try:
        subprocess.run(["docker", "run", "--rm", "-d", "--name", name,
                        "--tmpfs", "/var/lib/postgresql/data", "-p", "127.0.0.1::5432",
                        "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_USER", "-e", "POSTGRES_DB",
                        args.image], env=env, check=True, capture_output=True, timeout=180)
        started = True
        for _ in range(60):
            ready = subprocess.run(["docker", "exec", name, "pg_isready", "-U", "worldoutloud"],
                                   capture_output=True, timeout=5)
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("Disposable PostgreSQL did not become ready")
        port = subprocess.check_output(["docker", "port", name, "5432"], text=True, timeout=5).strip().rsplit(":", 1)[1]
        env["MIRA_TEST_DSN"] = f"host=127.0.0.1 port={port} dbname=worldoutloud_test user=worldoutloud password={env['POSTGRES_PASSWORD']}"
        # Mira's safety gate requires the test database to differ from configured observations.
        env["POSTGRES_DB"] = "worldoutloud"
        env["HF_HUB_OFFLINE"] = env["TRANSFORMERS_OFFLINE"] = "1"
        env["WOL_INTEGRATION_ENABLED"] = "0"
        tests = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v"],
                               cwd=root, env=env).returncode
        if tests or not args.smoke_audio:
            return tests
        return subprocess.run([sys.executable,'-m','tools.integration.smoke_https',
                               '--audio',str(args.smoke_audio),'--consent'],cwd=root,env=env).returncode
    except (subprocess.SubprocessError, OSError, RuntimeError):
        print("Disposable PostgreSQL verification failed. Check Docker and local image availability; no credentials are printed.", file=sys.stderr)
        return 1
    finally:
        if started:
            subprocess.run(["docker", "stop", "--time", "10", name], capture_output=True, timeout=20)


if __name__ == "__main__":
    raise SystemExit(main())
