"""Submit form dan verifikasi keberhasilan."""
from __future__ import annotations

from .errors import SessionExpired, StructureChanged


def find_save_button(page):
    for sel in ("form.form-add button[type=submit]", "button[type=submit]"):
        btn = page.query_selector(sel)
        if btn is not None:
            return btn
    raise StructureChanged(
        "tombol Simpan tidak ditemukan — struktur form berubah."
    )


def is_session_expired(page) -> bool:
    url = page.url.lower()
    if "sso.itera.ac.id" in url or "/login" in url:
        return True
    return page.query_selector("input[type=password]") is not None


def save_form(page) -> None:
    """Klik Simpan, tunggu navigasi. SessionExpired kalau mendarat di login."""
    if is_session_expired(page):
        raise SessionExpired("sesi habis sebelum submit — login dulu, lalu ulangi.")
    btn = find_save_button(page)
    btn.click()
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        page.wait_for_timeout(2000)
    if is_session_expired(page):
        raise SessionExpired(
            "sesi habis saat submit — jawaban mungkin tidak tersimpan."
        )


def still_listed(page, url: str) -> bool:
    """True kalau tombol 'Ikuti Kuesioner' untuk `url` masih ada."""
    for a in page.query_selector_all("a"):
        if (a.get_attribute("href") or "") == url:
            if "ikuti kuesioner" in (a.inner_text() or "").lower():
                return True
    return False
