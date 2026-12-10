"""Test orkestrasi main() dengan session & discovery dipalsukan."""
import pytest

from siakad import cli, discovery
from siakad.errors import SessionExpired, StructureChanged, UnmappableScale


class FakeSession:
    def __init__(self, page):
        self.page = page
        self.closed = False
        self.closed_during_login_wait = None

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


class FakePage:
    def __init__(self, url="https://siakad.itera.ac.id/mahasiswa/kuesioner"):
        self.url = url
        self.visited = []

    def goto(self, url, **kw):
        self.visited.append(url)
        self.url = url

    def wait_for_timeout(self, ms):
        pass


class FakeStdin:
    """stdin yang mengaku TTY supaya jalur 'tunggu login' bisa diuji."""

    def isatty(self):
        return True


@pytest.fixture
def harness(monkeypatch):
    """Pasang open_session + require_logged_in + discovery palsu."""
    state = {}

    def install(todo=None, skipped=None, expired_at=None, fill_error=None,
                still_listed=False):
        """`expired_at`: None | "list" | "form" — kapan SessionExpired muncul."""
        page = FakePage()
        sess = FakeSession(page)
        state.update(page=page, sess=sess)

        monkeypatch.setattr(cli.browser, "open_session", lambda *a, **k: sess)

        def fake_require(page, expect):
            if expired_at in (expect, "any"):
                raise SessionExpired(
                    "sesi SSO habis atau belum login — login manual dulu."
                )

        monkeypatch.setattr(cli.submit, "require_logged_in", fake_require)
        monkeypatch.setattr(cli.submit, "save_form", lambda p: None)
        monkeypatch.setattr(cli.submit, "still_listed",
                            lambda p, u: still_listed)

        def fake_discover(page, goto):
            goto("https://siakad.itera.ac.id/mahasiswa/kuesioner")
            return list(todo or []), list(skipped or [])

        monkeypatch.setattr(cli.discovery, "discover", fake_discover)

        def fake_fill(page, rating):
            if fill_error:
                raise fill_error
            return 3

        monkeypatch.setattr(cli.filler, "fill_form", fake_fill)
        return state

    return install


def q(label="X", url="https://siakad.itera.ac.id/mahasiswa/kuesioner/isi/30",
      kind="itera"):
    return discovery.Questionnaire(label, url, kind)


# ------------------------------------------------------------ parser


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


# --------------------------------------------- Review Focus #2: sesi habis


def test_expired_session_exits_1_and_says_login(harness, capsys):
    harness(todo=[q()], expired_at="list")
    code = cli.main(["--yes"])
    out = capsys.readouterr()
    assert code == 1
    assert "login" in (out.out + out.err).lower()


def test_expired_session_does_not_report_success(harness, capsys):
    harness(todo=[q()], expired_at="list")
    cli.main(["--yes"])
    out = (capsys.readouterr().out).lower()
    assert "semua sudah terisi" not in out


def test_session_kept_open_while_waiting_for_manual_login(
        harness, capsys, monkeypatch):
    """Sesi harus MASIH TERBUKA saat user diminta login manual.

    Kalau browser sudah ditutup sebelum user sempat login, alur
    'login sekali' di README mustahil dijalankan.
    """
    state = harness(todo=[q()], expired_at="list")
    monkeypatch.setattr("sys.stdin", FakeStdin())

    def fake_input(*a):
        state["sess"].closed_during_login_wait = state["sess"].closed
        return ""

    monkeypatch.setattr("builtins.input", fake_input)
    cli.main(["--yes"])
    assert state["sess"].closed_during_login_wait is False


def test_login_retry_resumes_the_run(harness, capsys, monkeypatch):
    """Setelah user login (Enter), run harus lanjut, bukan langsung gagal."""
    harness(todo=[q()], expired_at="list")
    monkeypatch.setattr("sys.stdin", FakeStdin())
    monkeypatch.setattr("builtins.input", lambda *a: "")

    calls = {"n": 0}

    def only_first_time_fails(page, expect):
        calls["n"] += 1
        if calls["n"] == 1:
            raise SessionExpired("belum login")
        return None

    monkeypatch.setattr(cli.submit, "require_logged_in", only_first_time_fails)
    code = cli.main(["--yes"])
    out = capsys.readouterr().out.lower()
    assert code == 0
    assert "tersimpan : 1" in out


# ------------------------------------------- Review Focus #3: daftar kosong


def test_empty_list_exits_0(harness, capsys):
    harness(todo=[])
    code = cli.main(["--yes"])
    out = capsys.readouterr()
    assert code == 0
    assert "tidak ada kuesioner" in (out.out + out.err).lower()


def test_list_page_not_rendered_is_error_not_success(harness, capsys):
    """Daftar tidak muncul -> error, bukan 'semua sudah terisi'."""
    harness(todo=[], expired_at="list")
    code = cli.main(["--yes"])
    out = (capsys.readouterr().out + "").lower()
    assert code == 1
    assert "semua sudah terisi" not in out


def test_expired_during_discovery_is_retried_after_login(
        harness, capsys, monkeypatch):
    """Sesi habis saat membuka halaman kelas -> tawarkan login, lalu ulangi."""
    state = harness(todo=[q()])
    monkeypatch.setattr("sys.stdin", FakeStdin())
    monkeypatch.setattr("builtins.input", lambda *a: "")

    calls = {"n": 0}
    real_discover = cli.discovery.discover

    def discover_expires_once(page, goto):
        calls["n"] += 1
        if calls["n"] == 1:
            raise SessionExpired("halaman kelas tidak muncul")
        return real_discover(page, goto)

    monkeypatch.setattr(cli.discovery, "discover", discover_expires_once)
    code = cli.main(["--yes"])
    out = capsys.readouterr().out.lower()
    assert calls["n"] == 2
    assert code == 0
    assert "tersimpan : 1" in out


def test_expired_during_discovery_headless_gives_up(harness, capsys, monkeypatch):
    """Headless tidak bisa login manual -> berhenti dengan exit 1."""
    harness(todo=[q()])

    def always_expires(page, goto):
        raise SessionExpired(
            "halaman kelas IF25-21008 tidak muncul — login manual lalu ulangi."
        )

    monkeypatch.setattr(cli.discovery, "discover", always_expires)
    code = cli.main(["--yes", "--headless"])
    out = capsys.readouterr()
    assert code == 1
    assert "login" in (out.out + out.err).lower()


# ------------------------------------- Review Focus: verifikasi form kelas


KELAS_FORM_URL = ("https://siakad.itera.ac.id/mahasiswa/kuesioner/isi/28/0/"
                  "IF25-21008?sms=20261&waktu=2")


def test_kelas_form_verification_reopens_kelas_page(harness, capsys):
    """Form kelas harus diverifikasi di halaman kelas, bukan halaman daftar."""
    state = harness(todo=[q(label="IF25-21008 Jaringan Komputer [perkuliahan]",
                            url=KELAS_FORM_URL, kind="perkuliahan")])
    cli.main(["--yes"])
    visited = state["page"].visited
    assert any("/kuesioner/kelas/IF25-21008" in u for u in visited), visited


def test_failed_kelas_verification_is_reported(harness, capsys):
    """Kalau link masih ada di halaman kelas, jangan lapor tersimpan."""
    harness(todo=[q(label="IF25-21008 X [perkuliahan]",
                    url=KELAS_FORM_URL, kind="perkuliahan")],
            still_listed=True)
    code = cli.main(["--yes"])
    out = (capsys.readouterr().out).lower()
    assert code == 1
    assert "tersimpan" in out  # header ringkasan tetap ada
    assert "gagal" in out


def test_itera_form_verification_uses_list_page(harness, capsys):
    state = harness(todo=[q()])
    cli.main(["--yes"])
    visited = state["page"].visited
    assert visited[-1] == cli.config.LIST_URL


# ---------------------------------------------------------- filter --only


def test_only_filter_zero_matches_says_so(harness, capsys):
    harness(todo=[q(label="IF25-21008 Jaringan Komputer [dosen]")])
    code = cli.main(["--yes", "--only", "Kriptografi"])
    out = (capsys.readouterr().out).lower()
    assert code == 0
    assert "tidak cocok" in out or "0 kuesioner" in out
    assert "semua sudah terisi" not in out


# ------------------------------------------------------- penghentian run


def test_unmappable_reports_remaining_items(harness, capsys):
    todo = [q(label="A"), q(label="B"), q(label="C")]
    harness(todo=todo, fill_error=UnmappableScale("opsi tidak cocok"))
    code = cli.main(["--yes"])
    out = (capsys.readouterr().out).lower()
    assert code == 1
    assert "belum dikerjakan" in out


# ------------------------------------------------------------- report


def test_report_write_failure_does_not_crash(harness, capsys, tmp_path):
    harness(todo=[q()])
    bad = tmp_path / "nodir" / "out.json"
    code = cli.main(["--yes", "--report", str(bad)])
    out = (capsys.readouterr().out).lower()
    assert "laporan" in out  # pesan gagal tulis, bukan traceback
