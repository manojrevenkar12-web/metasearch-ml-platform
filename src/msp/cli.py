"""msp: the platform's command line.

msp dev            every design on the dev worlds; writes results/dev.json and prints its hash
msp heldout        the one held-out run (refuses a second time)
msp claims         the pre-registered claims against the latest results
msp readme         regenerate README.md and docs/charts from results/
msp render         render Airflow DAGs, Prometheus rules and Trino SQL from contracts/
msp validate       validate every contract in contracts/ (exit 1 on the first error)
msp serve          run the fare-advice service (FastAPI)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="msp")
    ap.add_argument("command", choices=["dev", "heldout", "claims", "readme", "render", "validate", "serve"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root)
    say = (lambda s: None) if a.quiet else (lambda s: print(s, file=sys.stderr))
    if a.command == "dev":
        from msp import config
        from msp.lab import study

        print("dev hash", study.write(root, "dev", study.run(config.load(root), "dev", say)))
    elif a.command == "heldout":
        from msp.lab import claims

        try:
            rec = claims.run_heldout(root, say)
        except claims.HeldoutLocked as e:
            print(e, file=sys.stderr)
            return 2
        print(f"held-out: {rec['held']} of {len(rec['claims'])} claims held (hash {rec['hash']})")
    elif a.command == "claims":
        from msp.lab import claims

        split, checked = claims.latest(root)
        print(json.dumps({"split": split, "claims": checked}, indent=1))
    elif a.command == "readme":
        from msp.lab import report

        report.write(root)
    elif a.command in ("render", "validate"):
        from msp.platform import contracts, render

        try:
            cs = contracts.load_all(root)
        except contracts.ContractError as e:
            print(e, file=sys.stderr)
            return 1
        if a.command == "render":
            for p in render.write_all(root, cs):
                print(p)
        else:
            print(f"{len(cs)} contracts valid: " + ", ".join(c.name for c in cs))
    elif a.command == "serve":
        import uvicorn

        from msp.serving.app import create_app

        uvicorn.run(create_app(root), host="0.0.0.0", port=a.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
