import pytest

from siakad import browser, config


class _FakePage:
    def goto(self, *a, **k):
        return None


class _FakeContext:
    pages = []

    def new_page(self):
        return _FakePage()

    def close(self):
        pass


class _FakeBrowser:
    contexts = []

    def new_context(self):
        return _FakeContext()

    def close(self):
        pass


class FakeEngineType:
    """Meniru playwright BrowserType."""

    def __init__(self, name, raise_on=None):
        self.name = name
        self.raise_on = raise_on
        self.calls = []

    def launch_persistent_context(self, **kw):
        self.calls.append(("launch", kw))
        if self.raise_on == "launch":
            raise RuntimeError("gagal launch")
        return _FakeContext()

    def connect_over_cdp(self, url):
        self.calls.append(("attach", {"url": url}))
        if self.raise_on == "attach":
            raise RuntimeError("cdp mati")
        return _FakeBrowser()


class FakePW:
    """Playwright palsu dengan surface SAMA seperti Playwright asli.

    Hanya chromium / firefox / webkit. Ini penting: kalau fake-nya
    memalsukan 'chrome'/'brave', bug channel-mapping tidak akan ketahuan.
    """

    REAL_ENGINES = ("chromium", "firefox", "webkit")

    def __init__(self, raise_on=None):
        self.stopped = False
        self.raise_on = raise_on
        self._engines = {n: FakeEngineType(n, raise_on) for n in self.REAL_ENGINES}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        engines = object.__getattribute__(self, "_engines")
        if name in engines:
            return engines[name]
        raise AttributeError(f"'FakePW' object has no attribute {name!r}")

    def stop(self):
        self.stopped = True


class FakeSyncPlaywright:
    def __init__(self, fake_pw):
        self._fake_pw = fake_pw

    def start(self):
        return self._fake_pw

    def __enter__(self):
        return self._fake_pw

    def __exit__(self, *a):
        self._fake_pw.stop()
        return False


@pytest.fixture
def fake_pw(monkeypatch):
    holder = {}

    def install(raise_on=None):
        pw = FakePW(raise_on)
        holder["pw"] = pw
        monkeypatch.setattr(browser, "sync_playwright",
                            lambda: FakeSyncPlaywright(pw))
        return pw

    return install


# ---------------------------------------------------------------- validasi


def test_attach_on_firefox_rejected_before_touching_playwright(monkeypatch):
    def boom():
        raise AssertionError("sync_playwright tidak boleh dipanggil")

    monkeypatch.setattr(browser, "sync_playwright", boom)
    with pytest.raises(browser.AttachUnsupported) as exc:
        browser.open_session("firefox", attach=True, headless=True)
    msg = str(exc.value)
    assert "firefox" in msg.lower()
    assert "--engine" in msg


def test_attach_on_webkit_rejected(monkeypatch):
    monkeypatch.setattr(
        browser, "sync_playwright",
        lambda: pytest.fail("sync_playwright tidak boleh dipanggil"),
    )
    with pytest.raises(browser.AttachUnsupported):
        browser.open_session("webkit", attach=True, headless=True)


def test_unknown_engine_rejected(monkeypatch):
    monkeypatch.setattr(
        browser, "sync_playwright",
        lambda: pytest.fail("sync_playwright tidak boleh dipanggil"),
    )
    with pytest.raises(ValueError) as exc:
        browser.open_session("netscape", attach=False, headless=True)
    assert "netscape" in str(exc.value)


# ------------------------------------------------- channel / engine mapping


@pytest.mark.parametrize("engine,expected_attr", [
    ("chromium", "chromium"),
    ("chrome", "chromium"),
    ("msedge", "chromium"),
    ("brave", "chromium"),
    ("firefox", "firefox"),
    ("webkit", "webkit"),
])
def test_engine_maps_to_real_playwright_attribute(fake_pw, engine, expected_attr):
    """chrome/msedge/brave TIDAK ada sebagai atribut Playwright.

    Semua engine harus dipetakan ke atribut yang benar-benar ada.
    """
    fake_pw()
    assert browser.playwright_attr(engine) == expected_attr
    assert browser.playwright_attr(engine) in FakePW.REAL_ENGINES


def test_chrome_uses_channel(fake_pw):
    pw = fake_pw()
    with browser.open_session("chrome", attach=False, headless=True):
        pass
    kw = pw.chromium.calls[0][1]
    assert kw.get("channel") == "chrome"


def test_msedge_uses_channel(fake_pw):
    pw = fake_pw()
    with browser.open_session("msedge", attach=False, headless=True):
        pass
    kw = pw.chromium.calls[0][1]
    assert kw.get("channel") == "msedge"


def test_brave_uses_executable_path(fake_pw, monkeypatch):
    monkeypatch.setattr(browser, "_find_brave", lambda: r"C:\brave\brave.exe")
    pw = fake_pw()
    with browser.open_session("brave", attach=False, headless=True):
        pass
    kw = pw.chromium.calls[0][1]
    assert kw.get("executable_path") == r"C:\brave\brave.exe"


def test_brave_missing_raises_clear_error(fake_pw, monkeypatch):
    monkeypatch.setattr(browser, "_find_brave", lambda: None)
    fake_pw()
    with pytest.raises(browser.EngineUnavailable) as exc:
        browser.open_session("brave", attach=False, headless=True)
    assert "brave" in str(exc.value).lower()


def test_plain_chromium_has_no_channel(fake_pw):
    pw = fake_pw()
    with browser.open_session("chromium", attach=False, headless=True):
        pass
    kw = pw.chromium.calls[0][1]
    assert "channel" not in kw


@pytest.mark.parametrize("engine", sorted(config.CHROMIUM_ENGINES))
def test_chromium_engines_allowed_for_attach(fake_pw, engine):
    pw = fake_pw()
    with browser.open_session(engine, attach=True, headless=True) as sess:
        assert sess.page is not None
    assert pw.chromium.calls[0][0] == "attach"


def test_launch_uses_persistent_profile(fake_pw):
    pw = fake_pw()
    with browser.open_session("chromium", attach=False, headless=True):
        pass
    kw = pw.chromium.calls[0][1]
    assert str(config.profile_dir("chromium")) in kw["user_data_dir"]


# ----------------------------------------------------- pembersihan driver


def test_driver_stopped_on_attach_failure(fake_pw):
    pw = fake_pw(raise_on="attach")
    with pytest.raises(browser.AttachFailed) as exc:
        browser.open_session("chromium", attach=True, headless=True)
    assert "9222" in str(exc.value)
    assert pw.stopped is True


def test_driver_stopped_on_launch_failure(fake_pw):
    pw = fake_pw(raise_on="launch")
    with pytest.raises(browser.EngineUnavailable):
        browser.open_session("chromium", attach=False, headless=True)
    assert pw.stopped is True


def test_close_stops_driver(fake_pw):
    pw = fake_pw()
    sess = browser.open_session("chromium", attach=False, headless=True)
    sess.close()
    assert pw.stopped is True
    sess.close()  # idempoten
