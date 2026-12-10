import pathlib

import pytest
from playwright.sync_api import sync_playwright

from siakad import discovery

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


def test_parses_itera_and_kelas_links(pw):
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        todo, skipped = discovery.parse_list(page)
        itera = [q for q in todo if q.kind == "itera"]
        kelas = [q for q in todo if q.kind == "kelas"]
        assert len(itera) == 2
        assert len(kelas) == 2
        assert itera[0].url.endswith("/isi/30")
        assert "IF25-21008" in kelas[0].url
    finally:
        browser.close()


def test_external_forms_are_skipped_not_opened(pw):
    """Review Focus #4: Google Form tidak boleh masuk daftar isi."""
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        todo, skipped = discovery.parse_list(page)
        assert all("docs.google.com" not in q.url for q in todo)
        assert any("docs.google.com" in q.url for q in skipped)
        assert any("Kekerasan" in q.label for q in skipped)
    finally:
        browser.close()


def test_empty_list_returns_nothing(pw, tmp_path):
    """Review Focus #3: tidak ada kuesioner -> list kosong, bukan error."""
    f = tmp_path / "empty.html"
    f.write_text(
        "<html><body><h1>Kuesioner</h1><p>Tidak ada kuesioner.</p></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        todo, skipped = discovery.parse_list(page)
        assert todo == []
    finally:
        browser.close()


def test_kelas_page_expands_to_two_forms(pw):
    browser, page = page_for(pw, "kelas_page.html")
    try:
        got = discovery.expand_kelas(page, "IF25-21008")
        assert len(got) == 2
        kinds = sorted(q.kind for q in got)
        assert kinds == ["dosen", "perkuliahan"]
    finally:
        browser.close()


def test_active_sms_read_from_header(pw):
    """Semester aktif dibaca dari header, bukan hardcode."""
    browser, page = page_for(pw, "list_page_synthetic.html")
    try:
        assert discovery.active_sms(page) == "20261"
    finally:
        browser.close()


def test_active_sms_absent_returns_none(pw, tmp_path):
    f = tmp_path / "nosem.html"
    f.write_text("<html><body><p>tidak ada semester</p></body></html>",
                 encoding="utf-8")
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        assert discovery.active_sms(page) is None
    finally:
        browser.close()


def test_discover_skips_mismatched_semester(pw, tmp_path):
    """Item dengan sms != semester aktif tidak boleh masuk todo."""
    f = tmp_path / "mixed.html"
    f.write_text(
        "<html><body><p>Semester Aktif: 2026/2027 Ganjil</p>"
        "<table><tr><td>1</td><td>Aktif</td><td>"
        "<a href='https://siakad.itera.ac.id/mahasiswa/kuesioner/isi/30'>Ikuti Kuesioner</a>"
        "</td></tr></table>"
        "<table><tr><td>1</td><td>Lama</td><td>"
        "<a href='https://siakad.itera.ac.id/mahasiswa/kuesioner/kelas/IF25-99999?sms=20252&waktu=1'>Pilih</a>"
        "</td></tr></table></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        todo, skipped = discovery.parse_list(page)
        assert all("sms=20252" not in q.url for q in todo)
    finally:
        browser.close()
