"""network-agent CLI.

  network-agent run [--force]   daily run (resumes today's unfinished run)
  network-agent info            re-render info.md
  network-agent gmail-login     connect Gmail once
  network-agent serve           API for the Android app (bind to the Tailscale IP)
"""
import argparse
import os
import sys

from agent import db


def load_env() -> None:
    env = db.ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main() -> None:
    load_env()
    ap = argparse.ArgumentParser(prog="network-agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--force", action="store_true", help="run even if today's run completed or schedule paused")
    sub.add_parser("info")
    sub.add_parser("gmail-login", help="connect Gmail (opens a browser)")
    s = sub.add_parser("serve", help="run the API for the Android app")
    s.add_argument("--host", default=os.environ.get("NA_API_HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(os.environ.get("NA_API_PORT", "8787")))
    a = ap.parse_args()
    if a.cmd == "gmail-login":
        from agent import cv, gmail
        print("Connected as", gmail.login(cv.load_profile()["identity"]["email"]))
        return
    if a.cmd == "serve":
        import uvicorn
        if not os.environ.get("NA_API_TOKEN"):
            sys.exit("NA_API_TOKEN missing in .env")
        uvicorn.run("agent.api:app", host=a.host, port=a.port)
        return
    if a.cmd == "run":
        from agent.run import run
        sys.exit(run(force=a.force))
    if a.cmd == "info":
        from agent import infomd
        infomd.write(db.connect())
        print(f"wrote {infomd.PATH}")


if __name__ == "__main__":
    main()
