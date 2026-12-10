"""Run the service, inspect or invoke its commands, and replay the seeded demonstration."""
import argparse
from importlib import import_module
import json
import logging
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from runtime import auth, dispatch, gateway, services, storage, web
from runtime.errors import BusinessError


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--database", help="Override the SQLite file for this invocation")
    commands = root.add_subparsers(dest="action", required=True)
    commands.add_parser("seed", help="Install demo records without resetting existing state")
    commands.add_parser("demo", help="Replay the business example in a temporary database")
    commands.add_parser("api", help="Serve the authenticated HTTP API")
    commands.add_parser("gateway", help="Forward HTTP traffic to the API container")
    call = commands.add_parser("call", help="Invoke a business command on the local database")
    call.add_argument("command")
    call.add_argument("--body", default="{}")
    call.add_argument("--role", choices=auth.ROLES, default="viewer")
    call.add_argument("--request-key")
    ls = commands.add_parser("commands", help="List operations for a role")
    ls.add_argument("--role", choices=auth.ROLES, default="viewer")
    handover = commands.add_parser("handover", help="Replay the shift calibration handover and write the order")
    handover.add_argument("--out-dir", default="artifacts", help="Directory for 校准单.md and calibration-order.json")
    bench = commands.add_parser("bench-shift", help="Time 100 repeated shift calibration result queries")
    bench.add_argument("--shift", default="S1")
    bench.add_argument("--iterations", type=int, default=100)
    bench.add_argument("--threshold-ms", type=float, default=8.0)
    for name, help_text in (("monitor", "Run a background operation"), ("health", "Check a background process")):
        runner = commands.add_parser(name, help=help_text)
        runner.add_argument("service", choices=services.JOBS)
    return root


def seed(path):
    module = import_module("domain.seed")
    from domain import shift as shift_module
    with storage.transaction(path) as conn:
        result = module.seed(conn)
        shift_result = shift_module.seed_scenario(conn)
    return {"status": "seeded", "result": result, "shift": shift_result}


def demo():
    module = import_module("domain.seed")
    with TemporaryDirectory(prefix="service-replay-") as directory:
        path = Path(directory) / "scenario.sqlite3"
        seed(path)
        with storage.transaction(path) as conn:
            return module.demo(conn)


def main(argv=None):
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    try:
        if args.action == "call":
            outcome = dispatch.invoke(args.command, json.loads(args.body), args.role, args.database, args.request_key)
        elif args.action == "commands":
            outcome = {"commands": dispatch.list_for(args.role)}
        elif args.action == "seed":
            outcome = seed(args.database)
        elif args.action == "demo":
            outcome = demo()
        elif args.action == "handover":
            from domain import handover as handover_module
            outcome = handover_module.run(args.database, args.out_dir)
        elif args.action == "bench-shift":
            seed(args.database)
            from domain import shift as shift_module
            conn = storage.connect(args.database)
            try:
                report = shift_module.benchmark_queries(
                    conn, args.shift, args.iterations, args.threshold_ms
                )
            finally:
                conn.close()
            print(dispatch.canonical(report))
            return 0 if report["pass"] else 4
        elif args.action == "health":
            return 0 if services.healthy(args.service) else 1
        elif args.action == "monitor":
            services.monitor(args.service)
            return 0
        elif args.action == "api":
            seed(args.database)
            web.serve()
            return 0
        else:
            gateway.serve()
            return 0
        print(dispatch.canonical(outcome))
        return 0
    except (BusinessError, ValueError) as error:
        result = error.payload() if isinstance(error, BusinessError) else {"error": "invalid_input", "detail": str(error)}
        print(dispatch.canonical(result), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
