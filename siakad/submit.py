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


def looks_like_form_page(page) -> bool:
    """Halaman isi kuesioner: ada grid radio dan tombol Simpan."""
    if page.query_selector("input[type=radio]") is None:
        return False
    return page.query_selector(
        "form.form-add button[type=submit], button[type=submit]"
    ) is not None


def looks_like_list_page(page) -> bool:
    """Halaman daftar kuesioner: ada heading Kuesioner + tabel aksi.

    Sengaja tidak sekadar cek URL: SIAKAD menjawab sesi habis dengan
    redirect ke homepage publik, yang URL-nya tetap domain siakad.
    """
    body = (page.inner_text("body") or "").lower()
    if "kuesioner" not in body:
        return False
    has_heading = page.query_selector(
        "h1, h2, h3, h4, .content-header"
    ) is not None
    has_table = page.query_selector("table") is not None
    return has_heading and has_table


def require_logged_in(page, expect: str) -> None:
    """Pastikan halaman yang mendarat memang halaman yang diharapkan.

    `expect` = "list" atau "form". Melempar SessionExpired kalau yang
    muncul justru homepage publik / halaman login.
    """
    if is_session_expired(page):
        raise SessionExpired(
            "sesi SSO habis atau belum login. Login manual di jendela "
            "browser (ada captcha), lalu jalankan lagi."
        )
    if expect == "list" and not looks_like_list_page(page):
        raise SessionExpired(
            f"halaman daftar kuesioner tidak muncul (mendarat di {page.url}). "
            f"Biasanya ini berarti sesi habis — login manual lalu ulangi."
        )
    if expect == "form" and not looks_like_form_page(page):
        raise StructureChanged(
            f"bukan halaman form kuesioner (mendarat di {page.url}). "
            f"Struktur situs mungkin berubah."
        )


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
