import pathlib

import pytest
from playwright.sync_api import sync_playwright

from siakad import submit
from siakad.errors import SessionExpired, StructureChanged

FIX = pathlib.Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def pw():
    with sync_playwright() as p:
        yield p


def page_for(pw, name):
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto((FIX / name).as_uri())
    return browser, page


def test_finds_save_button(pw):
    browser, page = page_for(pw, "form_itera.html")
    try:
        btn = submit.find_save_button(page)
        assert btn is not None
        assert btn.inner_text().strip() == "Simpan"
    finally:
        browser.close()


def test_missing_save_button_raises(pw, tmp_path):
    f = tmp_path / "x.html"
    f.write_text("<html><body><form class='form-add'></form></body></html>",
                 encoding="utf-8")
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        with pytest.raises(StructureChanged):
            submit.find_save_button(page)
    finally:
        browser.close()


def test_detects_login_page(pw, tmp_path):
    """Review Focus #2: halaman login -> SessionExpired, bukan sukses palsu."""
    f = tmp_path / "login.html"
    f.write_text(
        "<html><body><h1>Login</h1>"
        "<input type='text' name='username'>"
        "<input type='password' name='password'></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        assert submit.is_session_expired(page) is True
    finally:
        browser.close()


def test_real_form_not_flagged_as_login(pw):
    browser, page = page_for(pw, "form_itera.html")
    try:
        assert submit.is_session_expired(page) is False
    finally:
        browser.close()


def test_save_form_raises_session_expired_before_click(pw, tmp_path):
    f = tmp_path / "login2.html"
    f.write_text(
        "<html><body><form class='form-add' action='/x' method='post'>"
        "<input type='password' name='p'>"
        "<button type='submit'>Simpan</button></form></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        with pytest.raises(SessionExpired):
            submit.save_form(page)
    finally:
        browser.close()


def test_still_listed_true_when_link_present(pw):
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        url = "https://siakad.itera.ac.id/mahasiswa/kuesioner/isi/30"
        assert submit.still_listed(page, url) is True
    finally:
        browser.close()


def test_still_listed_false_when_absent(pw):
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        url = "https://siakad.itera.ac.id/mahasiswa/kuesioner/isi/9999"
        assert submit.still_listed(page, url) is False
    finally:
        browser.close()


# ------------------------------------------------- konteks halaman


def test_looks_like_list_page_true(pw):
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        assert submit.looks_like_list_page(page) is True
    finally:
        browser.close()


def test_looks_like_list_page_false_on_homepage(pw, tmp_path):
    """Homepage publik (hasil redirect) BUKAN halaman daftar."""
    f = tmp_path / "home.html"
    f.write_text(
        "<html><body><nav>Beranda Pengumuman</nav>"
        "<h1>Portal Akademik Resmi ITERA</h1>"
        "<a href='/login/login'>Masuk SSO</a></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        assert submit.looks_like_list_page(page) is False
    finally:
        browser.close()


def test_looks_like_form_page_true(pw):
    browser, page = page_for(pw, "form_itera.html")
    try:
        assert submit.looks_like_form_page(page) is True
    finally:
        browser.close()


def test_looks_like_form_page_false_on_list(pw):
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        assert submit.looks_like_form_page(page) is False
    finally:
        browser.close()


def test_require_logged_in_raises_on_homepage(pw, tmp_path):
    """Redirect ke homepage = sesi habis, bukan 'tidak ada kuesioner'."""
    f = tmp_path / "home2.html"
    f.write_text(
        "<html><body><h1>Portal Akademik Resmi ITERA</h1></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        with pytest.raises(SessionExpired):
            submit.require_logged_in(page, expect="list")
    finally:
        browser.close()


def test_require_logged_in_ok_on_list(pw):
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        submit.require_logged_in(page, expect="list")  # tidak raise
    finally:
        browser.close()


def test_require_logged_in_ok_on_form(pw):
    browser, page = page_for(pw, "form_itera.html")
    try:
        submit.require_logged_in(page, expect="form")
    finally:
        browser.close()
