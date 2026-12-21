"""Exercise the CLI against an isolated instance, without starting a server."""

import json
import os
import shlex

import pytest
from sqlalchemy import select

from invisibilia import cli, crypto, engine, settings
from invisibilia.config import load_config
from invisibilia.models import Broker


@pytest.fixture
def run_cli(tmp_path, monkeypatch):
    monkeypatch.delenv("INVISIBILIA_SECRET_KEY", raising=False)
    previous = os.umask(0o077)
    try:
        yield lambda *args: cli.main(["--data-dir", str(tmp_path), *args])
    finally:
        os.umask(previous)


def test_default_command_is_serve(run_cli, monkeypatch):
    def fake_serve(args, config):
        assert args.command == "serve"
        return 0

    monkeypatch.setattr(cli, "cmd_serve", fake_serve)
    assert run_cli() == 0


def test_demo_seeds_once_and_exports_to_stdout_and_file(run_cli, tmp_path, capsys):
    assert run_cli("demo") == 0
    printed = capsys.readouterr().out
    assert "Demo data created" in printed
    assert printed.strip().endswith(
        shlex.join(["invisibilia", "--data-dir", str(tmp_path), "serve"])
    )
    assert run_cli("demo") == 1
    assert "empty instance" in capsys.readouterr().err

    assert run_cli("export") == 0
    profiles = json.loads(capsys.readouterr().out)["profiles"]
    assert profiles[0]["details"]["full_name"] == "Alex Example"
    assert profiles[0]["requests"]

    output = tmp_path / "export.json"
    assert run_cli("export", str(output)) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["profiles"] == profiles


def test_tick_without_mail_does_not_open_smtp(run_cli, capsys, monkeypatch):
    def unexpected_smtp(*args):
        pytest.fail("unconfigured tick tried to open SMTP")

    monkeypatch.setattr(engine, "SmtpTransport", unexpected_smtp)
    assert run_cli("tick") == 0
    assert json.loads(capsys.readouterr().out)["sent"] == 0


def test_reset_password_stores_a_verifiable_hash(run_cli, tmp_path, monkeypatch):
    password = "fictional passphrase"
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: password)
    assert run_cli("reset-password") == 0

    factory = cli._open(load_config(tmp_path))
    with factory() as session:
        stored = settings.get(session, "auth")["password_hash"]
        assert stored != password
        assert crypto.verify_password(password, stored)


@pytest.mark.parametrize(
    ("answers", "error"),
    [
        (["short"], "at least 10 characters"),
        (["fictional passphrase", "different passphrase"], "do not match"),
    ],
)
def test_reset_password_rejects_bad_input(run_cli, monkeypatch, capsys, answers, error):
    prompts = iter(answers)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(prompts))
    assert run_cli("reset-password") == 1
    assert error in capsys.readouterr().err


def test_import_california_broker_csv(run_cli, tmp_path, capsys):
    source = tmp_path / "brokers.csv"
    source.write_text(
        "Broker ID,Data broker name:,Data broker primary contact email address:\n"
        "42,Fictional Broker,privacy@broker.example\n",
        encoding="utf-8",
    )
    assert run_cli("registry", "import", str(source)) == 0
    assert "1 new" in capsys.readouterr().out
    factory = cli._open(load_config(tmp_path))
    with factory() as session:
        broker = session.scalars(select(Broker)).one()
        assert broker.name == "Fictional Broker"
        assert broker.email == "privacy@broker.example"
