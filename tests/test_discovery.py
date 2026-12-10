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


def test_real_captured_list_page(pw):
    """Fixture HTML asli: 3 ITERA + 8 kelas + 1 Google Form.

    8 kelas x 2 form = 16, jadi total 19 form — angka yang sama dengan
    verifikasi manual di semester 20261.
    """
    browser, page = page_for(pw, "list_page.html")
    try:
        todo, skipped = discovery.parse_list(page)
        itera = [q for q in todo if q.kind == "itera"]
        kelas = [q for q in todo if q.kind == "kelas"]
        assert len(itera) == 3
        assert len(kelas) == 8
        assert len(todo) + len(skipped) == 12
        assert len(skipped) == 1
        assert skipped[0].kind == "external"
        # nama mata kuliah harus terbaca dari tabel asli
        labels = " ".join(q.label for q in kelas).lower()
        assert "jaringan komputer" in labels
        assert "kriptografi" in labels
        # href asli memakai &amp; — harus ter-decode, bukan mentah
        assert all("&amp;" not in q.url for q in todo)
        assert all("sms=20261" in q.url for q in kelas)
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


def test_kelas_page_without_forms_raises_not_silently_empty(pw, tmp_path):
    """Halaman kelas tanpa link form = sesi habis / struktur berubah.

    Kalau ini diam-diam menghasilkan [], 16 form kelas hilang tanpa
    peringatan dan run melaporkan sukses palsu.
    """
    from siakad.errors import SessionExpired, StructureChanged

    f = tmp_path / "home.html"
    f.write_text(
        "<html><body><h1>Portal Akademik Resmi ITERA</h1>"
        "<a href='/login/login'>Masuk SSO</a></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        with pytest.raises((SessionExpired, StructureChanged)):
            discovery.expand_kelas(page, "IF25-21008")
    finally:
        browser.close()


def test_expand_kelas_keeps_course_name_in_label(pw):
    """Reviewer: label tidak boleh cuma kode, --only harus bisa cari nama."""
    browser, page = page_for(pw, "kelas_page.html")
    try:
        got = discovery.expand_kelas(page, "IF25-21008")
        joined = " ".join(q.label for q in got).lower()
        assert "jaringan komputer" in joined
    finally:
        browser.close()


def test_expand_kelas_matches_only_on_name(pw):
    """Filter '--only Kriptografi' harus bisa cocok lewat nama mata kuliah."""
    browser, page = page_for(pw, "kelas_page.html")
    try:
        got = discovery.expand_kelas(page, "IF25-21008")
        assert not any("kriptografi" in q.label.lower() for q in got)
        assert any("jaringan komputer" in q.label.lower() for q in got)
    finally:
        browser.close()


def test_relative_href_resolved_against_base(pw, tmp_path):
    """Href relatif harus dijadikan absolut, bukan dibiarkan mentah."""
    f = tmp_path / "rel.html"
    f.write_text(
        "<html><body><p>Semester Aktif: 2026/2027 Ganjil</p>"
        "<table><tr><th>No.</th><th>Judul</th><th>Aksi</th></tr>"
        "<tr><td>1</td><td>Relatif</td><td>"
        "<a href='/mahasiswa/kuesioner/isi/30'>Ikuti Kuesioner</a>"
        "</td></tr></table></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        todo, _ = discovery.parse_list(page)
        assert len(todo) == 1
        assert todo[0].url.startswith("https://siakad.itera.ac.id/")
    finally:
        browser.close()


def test_unknown_form_id_not_mislabeled_dosen(pw, tmp_path):
    """Id form yang tidak dikenal jangan otomatis dicap 'dosen'."""
    f = tmp_path / "unknown.html"
    f.write_text(
        "<html><body><table>"
        "<tr><td>1</td><td>Misterius</td><td>"
        "<a href='https://siakad.itera.ac.id/mahasiswa/kuesioner/isi/99/0/IF25-1'>"
        "Ikuti Kuesioner</a></td></tr></table></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        got = discovery.expand_kelas(page, "IF25-1")
        assert len(got) == 1
        assert got[0].kind != "dosen"
        assert "99" in got[0].kind
    finally:
        browser.close()


def test_active_sms_ignores_earlier_semester_text(pw, tmp_path):
    """Reviewer: heading arsip di atas jangan dipakai sebagai semester aktif."""
    f = tmp_path / "archive.html"
    f.write_text(
        "<html><body>"
        "<h3>Arsip 2024/2025 Genap</h3>"
        "<p>Semester Aktif: 2026/2027 Ganjil</p>"
        "<table><tr><td>1</td><td>X</td><td>"
        "<a href='https://siakad.itera.ac.id/mahasiswa/kuesioner/kelas/IF1?sms=20261&waktu=2'>Pilih</a>"
        "</td></tr></table></body></html>",
        encoding="utf-8",
    )
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        assert discovery.active_sms(page) == "20261"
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
