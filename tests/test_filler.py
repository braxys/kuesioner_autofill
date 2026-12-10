import pathlib

import pytest
from playwright.sync_api import sync_playwright

from siakad import filler
from siakad.errors import StructureChanged, UnmappableScale

FIX = pathlib.Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def pw():
    with sync_playwright() as p:
        yield p


def load(pw, name):
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto((FIX / name).as_uri())
    return browser, page


def test_fills_every_group_on_itera_form(pw):
    browser, page = load(pw, "form_itera.html")
    try:
        assert filler.count_questions(page) == 5
        assert filler.fill_form(page, "Sangat Baik") == 5
        for r in page.query_selector_all("input[type=radio]:checked"):
            assert r.get_attribute("value") == "4"
    finally:
        browser.close()


def test_fills_kelas_form_with_ten_questions(pw):
    browser, page = load(pw, "form_kelas.html")
    try:
        assert filler.fill_form(page, "Sangat Baik") == 10
        checked = page.query_selector_all("input[type=radio]:checked")
        assert len(checked) == 10
        assert all(c.get_attribute("value") == "4" for c in checked)
    finally:
        browser.close()


def test_respects_chosen_rating(pw):
    browser, page = load(pw, "form_dosen.html")
    try:
        filler.fill_form(page, "Cukup")
        checked = page.query_selector_all("input[type=radio]:checked")
        assert len(checked) == 8
        assert all(c.get_attribute("value") == "2" for c in checked)
    finally:
        browser.close()


def test_maps_by_label_not_position(pw):
    """Label harus yang menentukan, bukan urutan/angka."""
    browser, page = load(pw, "form_dosen.html")
    try:
        filler.fill_form(page, "Baik")
        checked = page.query_selector_all("input[type=radio]:checked")
        assert all(c.get_attribute("value") == "3" for c in checked)
    finally:
        browser.close()


def test_unmappable_scale_raises_and_checks_nothing(pw):
    """Review Focus #1: label tak cocok -> abort, tidak centang separuh."""
    browser, page = load(pw, "form_itera.html")
    try:
        with pytest.raises(UnmappableScale):
            filler.fill_form(page, "Sangat Puas")
        assert page.query_selector_all("input[type=radio]:checked") == []
    finally:
        browser.close()


def test_no_radios_raises_structure_changed(pw, tmp_path):
    """Halaman tanpa radio = struktur berubah, bukan crash."""
    f = tmp_path / "empty.html"
    f.write_text("<html><body><p>tidak ada form</p></body></html>", encoding="utf-8")
    browser = pw.chromium.launch(headless=True)
    page = browser.new_page()
    try:
        page.goto(f.as_uri())
        with pytest.raises(StructureChanged):
            filler.fill_form(page, "Sangat Baik")
    finally:
        browser.close()
