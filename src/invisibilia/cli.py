"""Command line: run the dashboard, run the engine once, manage the broker list."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shlex
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .config import Config, load_config, prepare_data_dir


def _open(config: Config):
    from .crypto import init_cipher, load_master_key
    from .db import make_engine, make_session_factory

    prepare_data_dir(config)
    init_cipher(load_master_key(config.key_path, config.secret_key))
    return make_session_factory(make_engine(config.db_path))


def cmd_serve(args: argparse.Namespace, config: Config) -> int:
    import uvicorn

    from .web.app import create_app

    host = args.host or config.host
    port = args.port or config.port
    if host not in ("127.0.0.1", "localhost", "::1"):
        print(
            f"Warning: listening on {host}. Anyone who can reach this address can see the "
            "login page. Put it behind HTTPS and set INVISIBILIA_SECURE_COOKIES=1.",
            file=sys.stderr,
        )
    print(f"Invisibilia {__version__}: http://{host}:{port}  (data in {config.data_dir})")
    uvicorn.run(create_app(config), host=host, port=port, log_level="warning")
    return 0


def cmd_tick(args: argparse.Namespace, config: Config) -> int:
    from . import engine
    from .db import session_scope
    from .web.app import ensure_registry

    factory = _open(config)
    with session_scope(factory) as session:
        ensure_registry(session)
        summary = engine.tick(session)
    print(json.dumps(summary))
    return 0


def cmd_demo(args: argparse.Namespace, config: Config) -> int:
    from . import demo
    from .db import session_scope
    from .web.app import ensure_registry

    factory = _open(config)
    with session_scope(factory) as session:
        ensure_registry(session)
        try:
            demo.seed(session)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    command = ["invisibilia", "serve"]
    if args.data_dir:
        command[1:1] = ["--data-dir", args.data_dir]
    print(f"Demo data created in {config.data_dir}. Start it with: {shlex.join(command)}")
    return 0


def cmd_reset_password(args: argparse.Namespace, config: Config) -> int:
    from . import settings
    from .crypto import hash_password
    from .db import session_scope

    factory = _open(config)
    first = getpass.getpass("New password: ")
    if len(first) < 10:
        print("Choose a password of at least 10 characters.", file=sys.stderr)
        return 1
    if first != getpass.getpass("Again: "):
        print("The two passwords do not match.", file=sys.stderr)
        return 1
    with session_scope(factory) as session:
        settings.update(session, "auth", password_hash=hash_password(first))
    print("Password changed.")
    return 0


def cmd_export(args: argparse.Namespace, config: Config) -> int:
    from .db import session_scope
    from .web.admin import export_data

    factory = _open(config)
    with session_scope(factory) as session:
        body = json.dumps(export_data(session), indent=2, ensure_ascii=False)
    if args.output == "-":
        print(body)
    else:
        path = Path(args.output)
        path.write_text(body, encoding="utf-8")
        path.chmod(0o600)
        print(f"Wrote {path} (not encrypted: keep it safe).")
    return 0


def cmd_registry_build(args: argparse.Namespace, config: Config) -> int:
    """Maintainers: turn the official CSV into the bundled JSON file."""
    from .registry import build_payload, parse_ca_registry

    brokers = parse_ca_registry(args.csv)
    payload = build_payload(
        brokers, edition=args.edition, retrieved=args.retrieved or date.today().isoformat()
    )
    out = Path(args.output)
    out.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(brokers)} brokers to {out}")
    return 0


def cmd_registry_import(args: argparse.Namespace, config: Config) -> int:
    from . import settings
    from .db import session_scope
    from .registry import build_payload, parse_ca_registry, sync_brokers

    brokers = parse_ca_registry(args.csv)
    today = date.today().isoformat()
    payload = build_payload(brokers, edition=f"imported {today}", retrieved=today)
    factory = _open(config)
    with session_scope(factory) as session:
        result = sync_brokers(session, payload)
        settings.put(
            session,
            "registry",
            {**settings.get(session, "registry"), **payload["source"], "user_imported": True},
        )
    print(
        f"{result['added']} new, {result['updated']} refreshed, "
        f"{result['removed']} no longer listed."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="invisibilia",
        description="Self-hosted personal data removal: ask data brokers to delete your data.",
    )
    parser.add_argument("--version", action="version", version=f"invisibilia {__version__}")
    parser.add_argument("--data-dir", help="Where data is kept (default: ~/.invisibilia)")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="Run the dashboard (default)")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.set_defaults(func=cmd_serve)

    tick = sub.add_parser("tick", help="Send what is due and check for replies once, then exit")
    tick.set_defaults(func=cmd_tick)

    demo = sub.add_parser("demo", help="Fill an empty instance with fictional demo data")
    demo.set_defaults(func=cmd_demo)

    reset = sub.add_parser("reset-password", help="Set a new dashboard password")
    reset.set_defaults(func=cmd_reset_password)

    export = sub.add_parser("export", help="Write all stored data as JSON")
    export.add_argument("output", nargs="?", default="-", help="File to write (default: stdout)")
    export.set_defaults(func=cmd_export)

    reg = sub.add_parser("registry", help="Manage the broker list")
    reg_sub = reg.add_subparsers(dest="registry_command", required=True)
    imp = reg_sub.add_parser("import", help="Update brokers from an official registry CSV")
    imp.add_argument("csv")
    imp.set_defaults(func=cmd_registry_import)
    build = reg_sub.add_parser("build", help="Rebuild the bundled broker file (maintainers)")
    build.add_argument("csv")
    build.add_argument("--edition", required=True)
    build.add_argument("--retrieved")
    build.add_argument(
        "--output",
        default=str(Path(__file__).parent / "data" / "brokers.ca-registry.json"),
    )
    build.set_defaults(func=cmd_registry_build)
    return parser


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)  # everything we create is readable by this user only
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(args.data_dir)
    if not getattr(args, "func", None):
        args = parser.parse_args([*(argv or sys.argv[1:]), "serve"])
    return args.func(args, config)


if __name__ == "__main__":
    raise SystemExit(main())
