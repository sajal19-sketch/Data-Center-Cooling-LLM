#!/usr/bin/env python3
"""
Open a workshop session in the 3D lab replay.

    python3 replay.py                 # newest session
    python3 replay.py --list          # list sessions
    python3 replay.py 20261026_101500 # a specific session (folder name in workshop/)
    python3 replay.py --showcase      # a real overnight session (SkyDryPhoenixMax), included in the repo

It starts a small local web server (your browser can't load the 3D files
straight from disk) and opens your browser. Press Ctrl+C to stop.
"""

import argparse
import functools
import http.server
import json
import socket
import sys
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sessions():
    return sorted(p.parent for p in (HERE / "workshop").glob("*/replay.json"))


def free_port(start=8765):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return 0


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main():
    p = argparse.ArgumentParser(description="3D replay of an Inventor's Workshop session")
    p.add_argument("session", nargs="?", help="session folder name (default: newest)")
    p.add_argument("--list", action="store_true")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-open", action="store_true", help="don't open the browser")
    p.add_argument("--demo", action="store_true", help="open the built-in demo (test data) instead of your sessions")
    p.add_argument("--showcase", action="store_true", help="open the included real session (night 3, SkyDryPhoenixMax)")
    args = p.parse_args()

    all_s = sessions()
    if args.list:
        for s in all_s:
            r = json.loads((s / "replay.json").read_text())
            f = r["final"]
            passed = sum(t["passed"] for t in f["results"])
            print(f"{s.name}  {f['design']['name']:<24} {passed}/{len(f['results'])} tests"
                  f"{'  (test data)' if r.get('mock') else ''}")
        return
    if args.showcase:
        args.demo = True
        rel = "/viewer/showcase/replay.json"
        label = "showcase: real session from night 3 (SkyDryPhoenixMax)"
    elif args.demo:
        rel = "/viewer/demo/replay.json"
        label = "demo (test data)"
    elif not all_s:
        sys.exit("No sessions yet. Run:  python3 workshop.py   (or try:  python3 replay.py --demo)")
    if args.demo:
        pass
    elif args.session:
        match = [s for s in all_s if s.name == args.session or s.name.startswith(args.session)]
        if not match:
            sys.exit(f"No session '{args.session}'. Use --list.")
        sess = match[-1]
    else:
        sess = all_s[-1]
    if not args.demo:
        rel = f"/workshop/{sess.name}/replay.json"
        label = sess.name

    port = args.port or free_port()
    handler = functools.partial(Quiet, directory=str(HERE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    url = f"http://127.0.0.1:{port}/viewer/index.html?replay={rel}"
    print(f"3D replay of {label}\n  {url}\nPress Ctrl+C to stop.")
    if not args.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
