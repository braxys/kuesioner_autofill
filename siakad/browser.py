"""Abstraksi engine: launch (profil persisten) vs attach (CDP)."""
from __future__ import annotations

from playwright.sync_api import sync_playwright

from . import config

CDP_URL = "http://127.0.0.1:9222"


class AttachUnsupported(Exception):
    """Attach mode hanya tersedia untuk engine Chromium."""


class Session:
    """Pembungkus page + pembersihan sumber daya."""

    def __init__(self, page, _closer=None, _playwright=None):
        self.page = page
        self._closer = _closer
        self._playwright = _playwright

    def close(self):
        if self._closer:
            try:
                self._closer()
            except Exception:
                pass
            self._closer = None
        if self._playwright:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def open_session(engine: str, attach: bool = False, headless: bool = False) -> Session:
    """Buka sesi browser. Validasi engine & mode sebelum menyentuh Playwright."""
    if engine not in config.ENGINES:
        raise ValueError(
            f"engine tidak dikenal: {engine!r}. Pilihan: {', '.join(config.ENGINES)}"
        )
    if attach and engine not in config.CHROMIUM_ENGINES:
        raise AttachUnsupported(
            f"mode --attach tidak didukung untuk engine {engine!r} "
            f"(hanya Chromium: {', '.join(sorted(config.CHROMIUM_ENGINES))}). "
            f"Coba jalankan tanpa --attach, atau ganti --engine."
        )

    pw = sync_playwright().start()

    try:
        if attach:
            browser = pw.chromium.connect_over_cdp(CDP_URL)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            return Session(page, _closer=browser.close, _playwright=pw)

        engine_type = getattr(pw, engine)
        profile = config.profile_dir(engine)
        profile.mkdir(parents=True, exist_ok=True)
        ctx = engine_type.launch_persistent_context(
            user_data_dir=str(profile), headless=headless
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        return Session(page, _closer=ctx.close, _playwright=pw)
    except BaseException:
        # Jangan bocorkan driver: sync_playwright() berikutnya akan gagal
        # dengan "Sync API inside the asyncio loop".
        try:
            pw.stop()
        except Exception:
            pass
        raise
