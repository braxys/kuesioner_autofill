import pytest

from siakad import browser, config


class FakeEngineType:
    """Meniru playwright BrowserType. `raise_on` menentukan kegagalan."""

    def __init__(self, raise_on=None):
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
            raise RuntimeError("gagal attach")
        return _FakeBrowser()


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


class FakePW:
    """Playwright palsu: mencatat stop() dan bisa dipaksa gagal."""

    def __init__(self, raise_on=None):
        self.stopped = False
        self.raise_on = raise_on
        self.chromium = FakeEngineType(raise_on)
        self._engines = {}

    def stop(self):
        self.stopped = True

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        # cache per engine supaya panggilan bisa diperiksa
        if name not in self._engines:
            self._engines[name] = FakeEngineType(self.raise_on)
        return self._engines[name]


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
    """Ganti sync_playwright dengan versi palsu; kembalikan instance-nya."""
    holder = {}

    def install(raise_on=None):
        pw = FakePW(raise_on)
        holder["pw"] = pw
        monkeypatch.setattr(browser, "sync_playwright", lambda: FakeSyncPlaywright(pw))
        return pw

    return install


def test_attach_on_firefox_rejected_before_touching_playwright(monkeypatch):
    """Engine non-Chromium + attach harus gagal cepat, tanpa buka browser."""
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


@pytest.mark.parametrize("engine", sorted(config.CHROMIUM_ENGINES))
def test_chromium_engines_allowed_for_attach(fake_pw, engine):
    """Chromium boleh attach: tidak boleh kena AttachUnsupported."""
    pw = fake_pw()
    with browser.open_session(engine, attach=True, headless=True) as sess:
        assert sess.page is not None
    assert pw.chromium.calls[0][0] == "attach"


@pytest.mark.parametrize("engine", sorted(config.CHROMIUM_ENGINES))
def test_launch_mode_uses_persistent_profile(fake_pw, engine):
    pw = fake_pw()
    with browser.open_session(engine, attach=False, headless=True):
        pass
    launches = getattr(pw, engine).calls
    assert launches and launches[0][0] == "launch"
    assert str(config.profile_dir(engine)) in launches[0][1]["user_data_dir"]


def test_driver_stopped_on_attach_failure(fake_pw):
    """Driver Playwright tidak boleh bocor walau backend gagal dibuka."""
    pw = fake_pw(raise_on="attach")
    with pytest.raises(RuntimeError):
        browser.open_session("chromium", attach=True, headless=True)
    assert pw.stopped is True


def test_driver_stopped_on_launch_failure(fake_pw):
    pw = fake_pw(raise_on="launch")
    with pytest.raises(RuntimeError):
        browser.open_session("chrome", attach=False, headless=True)
    assert pw.stopped is True


def test_close_stops_driver(fake_pw):
    pw = fake_pw()
    sess = browser.open_session("chrome", attach=False, headless=True)
    sess.close()
    assert pw.stopped is True
    sess.close()  # idempoten
