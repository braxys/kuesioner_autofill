import pytest

from siakad import cli


def test_defaults():
    args = cli.build_parser().parse_args([])
    assert args.engine == "chromium"
    assert args.rating == "Sangat Baik"
    assert args.auto_save is True
    assert args.attach is False
    assert args.dry_run is False


def test_no_auto_save_disables_toggle():
    args = cli.build_parser().parse_args(["--no-auto-save"])
    assert args.auto_save is False


def test_rating_is_resolved_to_canonical():
    args = cli.build_parser().parse_args(["--rating", "sb"])
    assert args.rating == "Sangat Baik"


def test_bad_rating_exits_2():
    with pytest.raises(SystemExit) as e:
        cli.build_parser().parse_args(["--rating", "sangat jelek"])
    assert e.value.code == 2


def test_bad_engine_exits_2():
    with pytest.raises(SystemExit) as e:
        cli.build_parser().parse_args(["--engine", "netscape"])
    assert e.value.code == 2


def test_attach_with_firefox_fails_fast(capsys):
    """Review Focus #5: exit 2 + pesan menyebut engine."""
    code = cli.main(["--engine", "firefox", "--attach", "--yes"])
    assert code == 2
    err = capsys.readouterr()
    assert "firefox" in (err.out + err.err).lower()


def test_confirm_plan_yes():
    assert cli.confirm_plan({"n": 3}, assume_yes=True) is True


def test_confirm_plan_no(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: "n")
    assert cli.confirm_plan({"n": 3}, assume_yes=False) is False


def test_confirm_plan_yes_answer(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    assert cli.confirm_plan({"n": 3}, assume_yes=False) is True
