import pytest

from siakad import browser, config


def test_attach_on_firefox_rejected_before_touching_playwright():
    """Engine non-Chromium + attach harus gagal cepat, tanpa buka browser."""
    with pytest.raises(browser.AttachUnsupported) as exc:
        browser.open_session("firefox", attach=True, headless=True)
    msg = str(exc.value)
    assert "firefox" in msg.lower()
    assert "--engine" in msg


def test_attach_on_webkit_rejected():
    with pytest.raises(browser.AttachUnsupported):
        browser.open_session("webkit", attach=True, headless=True)


def test_unknown_engine_rejected():
    with pytest.raises(ValueError) as exc:
        browser.open_session("netscape", attach=False, headless=True)
    assert "netscape" in str(exc.value)


def test_chromium_engines_allowed_for_attach():
    """Tidak benar-benar connect; cukup pastikan tidak ditolak di awal."""
    for eng in sorted(config.CHROMIUM_ENGINES):
        try:
            browser.open_session(eng, attach=True, headless=True)
        except browser.AttachUnsupported:
            pytest.fail(f"{eng} seharusnya boleh attach")
        except Exception:
            pass  # gagal connect itu wajar, bukan AttachUnsupported
