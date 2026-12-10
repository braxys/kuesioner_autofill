# SIAKAD Auto-Filler Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CLI tool yang mengisi otomatis semua kuesioner SIAKAD ITERA yang masih tersisa, dengan skala kepuasan pilihan user dan toggle auto-save.

**Architecture:** Playwright dipakai lewat satu abstraksi engine yang punya dua backend — *launch* (profil persisten, jalan di semua browser) dan *attach* (CDP, Chromium saja). Discovery membaca halaman daftar untuk menemukan kuesioner secara dinamis; filler memetakan skala lewat teks label (bukan angka); submit memverifikasi keberhasilan dengan mengecek hilangnya tombol "Ikuti Kuesioner".

**Tech Stack:** Python 3.14, Playwright 1.65.3, pytest, argparse (stdlib).

**Spec:** `docs/2026-12-10-siakad-autofill-design.md`

## Global Constraints

- Python 3.14, Playwright 1.65.3, Windows.
- Skala: `Sangat Baik`=4, `Baik`=3, `Cukup`=2, `Kurang`=1. **Petakan lewat label, tanpa fallback ke `value`.**
- Default: `--engine chromium`, rating `Sangat Baik`, auto-save **ON**.
- Attach mode hanya untuk engine Chromium. Firefox/WebKit + attach → error jelas, bukan traceback.
- Item dengan href di luar domain `siakad.itera.ac.id` **tidak pernah** dibuka/diisi; dilaporkan sebagai dilewati.
- Jumlah kuesioner **tidak boleh** di-hardcode. Target = semua yang terdeteksi tersisa.
- Abort bersifat **per-form**: form gagal tidak pernah tersubmit separuh.
- Tidak menyimpan kredensial apa pun.
- Tidak menembus captcha.

## Review Focus

1. **Grup radio tanpa opsi yang cocok** (mis. label situs berubah jadi "Sangat Puas") → harus abort form itu dengan pesan jelas, bukan centang asal atau crash `AttributeError`.
2. **Halaman login/captcha muncul di tengah run** (sesi expired) → harus berhenti dengan pesan "sesi habis, login dulu", bukan mengisi form login atau melaporkan sukses palsu.
3. **Halaman daftar kosong / semua sudah terisi** → melaporkan "tidak ada kuesioner tersisa" dan exit 0, bukan error.
4. **Href eksternal (Google Form)** → dilewati dan dilaporkan, tidak pernah dibuka.
5. **`--attach` dengan engine non-Chromium** → pesan error yang menyebut engine-nya dan saran `--engine`, exit code 2.

---

## File Structure

| File | Tanggung jawab |
|---|---|
| `run.py` | Entry point tipis: panggil `siakad.cli.main()` |
| `siakad/config.py` | Konstanta: base URL, skala, path profil, peta engine→Playwright |
| `siakad/errors.py` | Exception domain (`SessionExpired`, `StructureChanged`, `UnmappableScale`) |
| `siakad/browser.py` | `open_session()` — abstraksi launch vs attach |
| `siakad/discovery.py` | `discover()` — temukan kuesioner dari halaman daftar |
| `siakad/filler.py` | `fill_form()` — centang radio berdasarkan label |
| `siakad/submit.py` | `save_form()`, `verify_gone()` — submit + verifikasi |
| `siakad/cli.py` | Parsing argumen, konfirmasi, orkestrasi, ringkasan |
| `tests/` | Fixture HTML asli + test per modul |

---

### Task 1: Fondasi — config, errors, entry point

**Files:**
- Create: `siakad/__init__.py`
- Create: `siakad/config.py`
- Create: `siakad/errors.py`
- Create: `run.py`
- Create: `requirements.txt`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: tidak ada
- Produces: `config.BASE_URL`, `config.LIST_URL`, `config.SCALE` (dict label→value), `config.RATING_ALIASES` (dict alias→label), `config.ENGINES` (tuple), `config.CHROMIUM_ENGINES` (frozenset), `config.DEFAULT_RATING`, `config.profile_dir(engine)`; `errors.SessionExpired`, `errors.StructureChanged`, `errors.UnmappableScale`

- [ ] **Step 1: Tulis test yang gagal**

```python
# tests/test_config.py
import pytest
from siakad import config


def test_scale_values():
    assert config.SCALE == {
        "Sangat Baik": 4, "Baik": 3, "Cukup": 2, "Kurang": 1,
    }


def test_default_rating_is_sangat_baik():
    assert config.DEFAULT_RATING == "Sangat Baik"


def test_aliases_resolve_to_canonical_labels():
    for alias in ("sangat-baik", "sangat_baik", "sb", "SANGAT BAIK"):
        assert config.resolve_rating(alias) == "Sangat Baik"
    for alias in ("baik", "b"):
        assert config.resolve_rating(alias) == "Baik"


def test_unknown_rating_raises():
    with pytest.raises(ValueError):
        config.resolve_rating("sangat jelek")


def test_chromium_engines():
    assert config.CHROMIUM_ENGINES == frozenset(
        {"chromium", "chrome", "msedge", "brave"}
    )
    assert "firefox" not in config.CHROMIUM_ENGINES


def test_profile_dir_is_per_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROFILE_ROOT", tmp_path)
    assert config.profile_dir("firefox") != config.profile_dir("chrome")
    assert "firefox" in str(config.profile_dir("firefox"))
```

- [ ] **Step 2: Jalankan test, pastikan gagal**

Run: `python -m pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'siakad'`

- [ ] **Step 3: Implementasi `siakad/config.py`**

```python
"""Konstanta dan resolusi skala."""
from __future__ import annotations

import os
import pathlib

BASE_URL = "https://siakad.itera.ac.id"
LIST_URL = f"{BASE_URL}/mahasiswa/kuesioner"

SCALE: dict[str, int] = {"Sangat Baik": 4, "Baik": 3, "Cukup": 2, "Kurang": 1}
DEFAULT_RATING = "Sangat Baik"

RATING_ALIASES: dict[str, str] = {
    "sangat baik": "Sangat Baik", "sangat-baik": "Sangat Baik",
    "sangat_baik": "Sangat Baik", "sb": "Sangat Baik",
    "baik": "Baik", "b": "Baik",
    "cukup": "Cukup", "c": "Cukup",
    "kurang": "Kurang", "k": "Kurang",
}

ENGINES = ("chromium", "chrome", "msedge", "brave", "firefox", "webkit")
CHROMIUM_ENGINES = frozenset({"chromium", "chrome", "msedge", "brave"})

PROFILE_ROOT = pathlib.Path(
    os.environ.get("LOCALAPPDATA", pathlib.Path.home())
) / "siakad-autofill"


def profile_dir(engine: str) -> pathlib.Path:
    """Direktori profil persisten per engine (cookie SSO tersimpan di sini)."""
    return PROFILE_ROOT / f"{engine}-profile"


def resolve_rating(value: str) -> str:
    """Ubah alias user jadi label kanonik. ValueError kalau tidak dikenal."""
    key = value.strip().lower()
    if key in RATING_ALIASES:
        return RATING_ALIASES[key]
    for label in SCALE:
        if label.lower() == key:
            return label
    raise ValueError(
        f"rating tidak dikenal: {value!r}. "
        f"Pilihan: {', '.join(SCALE)}"
    )
```

- [ ] **Step 4: Implementasi `siakad/errors.py`**

```python
"""Exception domain."""
from __future__ import annotations


class SiakadError(Exception):
    """Base untuk semua error yang bisa dijelaskan ke user."""


class SessionExpired(SiakadError):
    """Sesi SSO habis / belum login."""


class StructureChanged(SiakadError):
    """Struktur halaman tidak seperti yang diharapkan."""


class UnmappableScale(SiakadError):
    """Ada grup radio yang tidak punya opsi sesuai skala pilihan."""
```

- [ ] **Step 5: Implementasi `run.py`, `__init__.py`, `requirements.txt`**

```python
# run.py
from siakad.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
```

```python
# siakad/__init__.py
"""Pengisi kuesioner SIAKAD ITERA otomatis."""
__version__ = "1.0.0"
```

```
# requirements.txt
playwright>=1.65.3
pytest>=8.0
```

- [ ] **Step 6: Jalankan test, pastikan lulus**

Run: `python -m pytest tests/test_config.py -v`
Expected: PASS (6 test)

- [ ] **Step 7: Commit**

```bash
git add siakad/config.py siakad/errors.py siakad/__init__.py run.py requirements.txt tests/test_config.py
git commit -m "feat: fondasi config, errors, dan entry point"
```

---

### Task 2: Abstraksi engine browser

**Files:**
- Create: `siakad/browser.py`
- Test: `tests/test_browser.py`

**Interfaces:**
- Consumes: `config.CHROMIUM_ENGINES`, `config.profile_dir`, `config.LIST_URL`; `errors.StructureChanged`
- Produces: `browser.open_session(engine: str, attach: bool, headless: bool) -> Session`; `Session` punya atribut `page`, `close()`, dan context manager (`__enter__`/`__exit__`)

- [ ] **Step 1: Tulis test yang gagal**

```python
# tests/test_browser.py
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
```

- [ ] **Step 2: Jalankan test, pastikan gagal**

Run: `python -m pytest tests/test_browser.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'siakad.browser'`

- [ ] **Step 3: Implementasi `siakad/browser.py`**

Validasi engine & mode **sebelum** menyentuh Playwright, supaya pesan error
tidak tenggelam di traceback. `open_session` mengembalikan `Session` yang
membungkus page + fungsi penutup.

```python
"""Abstraksi engine: launch (persisten) vs attach (CDP)."""
from __future__ import annotations

from playwright.sync_api import sync_playwright

from . import config


class AttachUnsupported(Exception):
    """Attach mode hanya tersedia untuk engine Chromium."""


class Session:
    """Pembungkus page + pembersihan sumber daya."""

    def __init__(self, page, _closer):
        self.page = page
        self._closer = _closer

    def close(self):
        if self._closer:
            self._closer()
            self._closer = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def open_session(engine: str, attach: bool = False, headless: bool = False) -> Session:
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
    # ... dua backend, lihat Step 4
```

- [ ] **Step 4: Isi dua backend**

Launch mode memakai `launch_persistent_context` agar cookie SSO tersimpan
antar-run. Attach mode memakai `connect_over_cdp`.

- Launch: `getattr(p, engine).launch_persistent_context(user_data_dir=str(config.profile_dir(engine)), headless=headless)`
- Attach: `p.chromium.connect_over_cdp("http://127.0.0.1:9222")`, ambil `contexts[0]`, lalu `pages[0]` atau `new_page()`

`Session` menyimpan lambda yang menutup context/browser.

- [ ] **Step 5: Jalankan test, pastikan lulus**

Run: `python -m pytest tests/test_browser.py -v`
Expected: PASS (4 test)

- [ ] **Step 6: Commit**

```bash
git add siakad/browser.py tests/test_browser.py
git commit -m "feat: abstraksi engine launch/attach"
```

---

### Task 3: Filler — pemetaan skala lewat label

**Files:**
- Create: `siakad/filler.py`
- Test: `tests/test_filler.py`

**Interfaces:**
- Consumes: `config.SCALE`; `errors.UnmappableScale`
- Produces: `filler.fill_form(page, rating: str) -> int` (mengembalikan jumlah grup terisi); `filler.count_questions(page) -> int`

- [ ] **Step 1: Tulis test yang gagal**

```python
# tests/test_filler.py
import pathlib

import pytest
from playwright.sync_api import sync_playwright

from siakad import filler
from siakad.errors import UnmappableScale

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
    from siakad.errors import StructureChanged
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
```

- [ ] **Step 2: Jalankan test, pastikan gagal**

Run: `python -m pytest tests/test_filler.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'siakad.filler'`

- [ ] **Step 3: Implementasi `siakad/filler.py`**

Algoritma: kumpulkan grup radio by `name`; untuk tiap grup baca teks label
terdekat (`closest('label')`); cocokkan case-insensitive dengan label skala.
Validasi **semua** grup dulu, baru centang — supaya kegagalan tidak
meninggalkan form separuh terisi.

```python
"""Isi grid radio berdasarkan teks label."""
from __future__ import annotations

from .errors import StructureChanged, UnmappableScale

_LABEL_JS = "e => { const l = e.closest('label'); return l ? l.innerText : ''; }"


def _groups(page) -> dict[str, list]:
    out: dict[str, list] = {}
    for r in page.query_selector_all("input[type=radio]"):
        out.setdefault(r.get_attribute("name"), []).append(r)
    return out


def count_questions(page) -> int:
    return len(_groups(page))


def fill_form(page, rating: str) -> int:
    """Centang `rating` di semua grup. Return jumlah grup. Atomik per form."""
    groups = _groups(page)
    if not groups:
        raise StructureChanged(
            "tidak ada input radio di halaman — struktur form berubah."
        )

    # Fase validasi: tentukan target tiap grup, gagal sebelum centang apa pun.
    targets = {}
    for name, radios in groups.items():
        picked = None
        for r in radios:
            text = (r.evaluate(_LABEL_JS) or "").strip().lower()
            if text == rating.strip().lower():
                picked = r
                break
        if picked is None:
            seen = sorted({
                (r.evaluate(_LABEL_JS) or "").strip()
                for r in radios
            } - {""})
            raise UnmappableScale(
                f"grup {name!r} tidak punya opsi {rating!r}. "
                f"Opsi yang ada: {seen}. Tidak ada yang dicentang."
            )
        targets[name] = picked

    # Fase eksekusi.
    for name, r in targets.items():
        try:
            r.check(timeout=3000)
        except Exception:
            r.evaluate(
                "e => { e.checked = true;"
                " e.dispatchEvent(new Event('change', {bubbles: true})); }"
            )
        if not r.is_checked():
            raise StructureChanged(f"gagal mencentang grup {name!r}")
    return len(targets)
```

- [ ] **Step 4: Jalankan test, pastikan lulus**

Run: `python -m pytest tests/test_filler.py -v`
Expected: PASS (6 test)

- [ ] **Step 5: Commit**

```bash
git add siakad/filler.py tests/test_filler.py
git commit -m "feat: filler memetakan skala lewat label"
```

---

### Task 4: Discovery — temukan kuesioner secara dinamis

**Files:**
- Create: `siakad/discovery.py`
- Test: `tests/test_discovery.py`

**Interfaces:**
- Consumes: `config.BASE_URL`; `errors.StructureChanged`
- Produces: `discovery.Questionnaire` (dataclass: `label: str`, `url: str`, `kind: str`); `discovery.parse_list(page) -> tuple[list[Questionnaire], list[Questionnaire]]` mengembalikan `(diisi, dilewati)`; `discovery.active_sms(page) -> str | None`; `discovery.expand_kelas(page, kode: str) -> list[Questionnaire]` (page harus sudah berada di halaman kelas); `discovery.discover(page, goto) -> tuple[list, list]` — `goto` adalah callable `(url) -> None` supaya modul tidak memegang logika navigasi

- [ ] **Step 1: Tulis test yang gagal**

```python
# tests/test_discovery.py
import pathlib

import pytest
from playwright.sync_api import sync_playwright

from siakad import discovery
from siakad.errors import StructureChanged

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
```

- [ ] **Step 2: Jalankan test, pastikan gagal**

Run: `python -m pytest tests/test_discovery.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'siakad.discovery'`

- [ ] **Step 3: Implementasi `siakad/discovery.py`**

Aturan:
- Href berdomain luar → masuk `skipped`, **tidak** dibuka.
- Href `/isi/<n>` (2 segmen) → `kind="itera"`.
- Href `/kelas/<kode>` → `kind="kelas"`, disimpan untuk di-expand.
- Href yang punya parameter `sms` dan nilainya **tidak sama** dengan
  `active_sms(page)` → masuk `skipped` dengan `kind="semester"`.
- `expand_kelas` membuka halaman kelas, ambil link `Ikuti Kuesioner`;
  `/isi/28/...` → `perkuliahan`, `/isi/27/...` → `dosen`.

```python
"""Temukan kuesioner dari halaman daftar."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from . import config

_SEM_RE = re.compile(r"(\d{4})/(\d{4})\s+(Ganjil|Genap)", re.I)
_SMS_FROM_TA = {"Ganjil": "1", "Genap": "2"}


@dataclass(frozen=True)
class Questionnaire:
    label: str
    url: str
    kind: str  # itera | kelas | perkuliahan | dosen | external | semester


def _is_external(href: str) -> bool:
    host = urlparse(href).netloc.lower()
    return bool(host) and host != urlparse(config.BASE_URL).netloc.lower()


def active_sms(page) -> str | None:
    """Baca 'Semester Aktif: 2026/2027 Ganjil' -> '20261'. None kalau tak ada."""
    m = _SEM_RE.search(page.inner_text("body") or "")
    if not m:
        return None
    tahun_awal = m.group(1)
    return tahun_awal[-1] + _SMS_FROM_TA[m.group(3).capitalize()]


def _iter_links(page):
    for a in page.query_selector_all("a"):
        text = (a.inner_text() or "").strip()
        href = a.get_attribute("href") or ""
        if not href:
            continue
        low = text.lower()
        if "ikuti kuesioner" in low or low == "pilih":
            yield text, href, a


def parse_list(page):
    """Return (todo, skipped). skipped = eksternal / semester lain."""
    todo, skipped = [], []
    sms = active_sms(page)
    for text, href, a in _iter_links(page):
        row = a.evaluate("e => e.closest('tr') ? e.closest('tr').innerText : ''")
        cells = [x.strip() for x in (row or "").split("\t") if x.strip()]
        label = " / ".join(cells[:3])[:120] or href

        if _is_external(href):
            skipped.append(Questionnaire(label, href, "external"))
            continue
        got_sms = (parse_qs(urlparse(href).query).get("sms") or [None])[0]
        if sms and got_sms and got_sms != sms:
            skipped.append(Questionnaire(label, href, "semester"))
            continue
        if "/kuesioner/isi/" in href:
            todo.append(Questionnaire(label, href, "itera"))
        elif "/kuesioner/kelas/" in href:
            todo.append(Questionnaire(label, href, "kelas"))
    return todo, skipped


def expand_kelas(page, kode: str):
    """Kembalikan form perkuliahan + dosen dari halaman kelas yang sedang dibuka."""
    out = []
    for text, href, a in _iter_links(page):
        if _is_external(href) or "/kuesioner/isi/" not in href:
            continue
        kind = "perkuliahan" if "/isi/28/" in href else "dosen"
        out.append(Questionnaire(f"{kode} [{kind}]", href, kind))
    return out


def discover(page, goto):
    """Orkestrasi: buka list, parse, lalu expand tiap kelas."""
    goto(config.LIST_URL)
    todo, skipped = parse_list(page)
    expanded = []
    for q in todo:
        if q.kind == "kelas":
            goto(q.url)
            kode = q.url.split("/kelas/")[1].split("?")[0]
            expanded.extend(expand_kelas(page, kode))
        else:
            expanded.append(q)
    return expanded, skipped
```

- [ ] **Step 4: Jalankan test, pastikan lulus**

Run: `python -m pytest tests/test_discovery.py -v`
Expected: PASS (7 test)

- [ ] **Step 5: Commit**

```bash
git add siakad/discovery.py tests/test_discovery.py
git commit -m "feat: discovery dinamis + skip form eksternal"
```

---

### Task 5: Submit & verifikasi

**Files:**
- Create: `siakad/submit.py`
- Test: `tests/test_submit.py`

**Interfaces:**
- Consumes: `errors.StructureChanged`
- Produces: `submit.find_save_button(page)`; `submit.save_form(page) -> None`; `submit.is_session_expired(page) -> bool`; `submit.still_listed(page, url) -> bool`

- [ ] **Step 1: Tulis test yang gagal**

```python
# tests/test_submit.py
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
```

- [ ] **Step 2: Jalankan test, pastikan gagal**

Run: `python -m pytest tests/test_submit.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'siakad.submit'`

- [ ] **Step 3: Implementasi `siakad/submit.py`**

Deteksi sesi habis: ada `input[type=password]` **atau** URL mengandung
`sso.itera.ac.id` / `/login`. Deteksi sukses: tombol "Ikuti Kuesioner"
untuk item itu hilang dari halaman daftar.

```python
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
        raise SessionExpired("sesi habis saat submit — jawaban mungkin tidak tersimpan.")


def still_listed(page, url: str) -> bool:
    """True kalau tombol 'Ikuti Kuesioner' untuk `url` masih ada."""
    for a in page.query_selector_all("a"):
        if (a.get_attribute("href") or "") == url:
            if "ikuti kuesioner" in (a.inner_text() or "").lower():
                return True
    return False
```

- [ ] **Step 4: Jalankan test, pastikan lulus**

Run: `python -m pytest tests/test_submit.py -v`
Expected: PASS (4 test)

- [ ] **Step 5: Commit**

```bash
git add siakad/submit.py tests/test_submit.py
git commit -m "feat: submit, deteksi sesi habis, verifikasi"
```

---

### Task 6: CLI & orkestrasi

**Files:**
- Create: `siakad/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: semua modul sebelumnya
- Produces: `cli.build_parser() -> argparse.ArgumentParser`; `cli.main(argv=None) -> int`; `cli.confirm_plan(plan: dict, assume_yes: bool) -> bool`

- [ ] **Step 1: Tulis test yang gagal**

```python
# tests/test_cli.py
import pytest

from siakad import cli


def test_defaults():
    args = cli.build_parser().parse_args([])
    assert args.engine == "chromium"
    assert args.rating == "Sangat Baik"
    assert args.auto_save is True
    assert args.attach is False
    assert args.dry_run is False


def test_no_auto_save_disables_toggle():
    args = cli.build_parser().parse_args(["--no-auto-save"])
    assert args.auto_save is False


def test_rating_is_resolved_to_canonical():
    args = cli.build_parser().parse_args(["--rating", "sb"])
    assert args.rating == "Sangat Baik"


def test_bad_rating_exits_2(capsys):
    with pytest.raises(SystemExit) as e:
        cli.build_parser().parse_args(["--rating", "sangat jelek"])
    assert e.value.code == 2


def test_bad_engine_exits_2():
    with pytest.raises(SystemExit) as e:
        cli.build_parser().parse_args(["--engine", "netscape"])
    assert e.value.code == 2


def test_attach_with_firefox_fails_fast():
    """Review Focus #5: exit 2 + pesan menyebut engine."""
    code = cli.main(["--engine", "firefox", "--attach", "--yes"])
    assert code == 2


def test_confirm_plan_yes():
    assert cli.confirm_plan({"n": 3}, assume_yes=True) is True
```

- [ ] **Step 2: Jalankan test, pastikan gagal**

Run: `python -m pytest tests/test_cli.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'siakad.cli'`

- [ ] **Step 3: Implementasi `siakad/cli.py`**

Argumen: `--engine` (choices=config.ENGINES), `--rating` (divalidasi lewat
`config.resolve_rating`, `type=` yang memanggil `parser.error`),
`--no-auto-save` (`dest="auto_save"`, `action="store_false"`), `--attach`,
`--dry-run`, `--yes`, `--list`, `--only`, `--headless`, `--report`.

Alur `main`:
1. Parse argumen.
2. Kalau `attach` dan engine non-Chromium → print pesan, `return 2`.
3. `open_session(...)`; kalau `is_session_expired` → pesan login, `return 1`.
4. `discovery.discover(page, goto)` — `goto` adalah lambda yang memanggil
   `page.goto(url, wait_until="domcontentloaded")` lalu `wait_for_timeout(1500)`.
5. Kalau `--list` → print tabel (termasuk yang dilewati), `return 0`.
6. Kalau `todo` kosong → print "tidak ada kuesioner tersisa", `return 0`.
7. `confirm_plan` kecuali `--yes` / `--dry-run`.
8. Loop tiap kuesioner: `goto(q.url)`; cek `is_session_expired`; `fill_form`;
   kalau `auto_save` dan bukan `dry_run` → `save_form` lalu `goto(LIST_URL)`
   + `still_listed` untuk verifikasi; kalau `--no-auto-save` → print
   instruksi lalu `input("Enter...")`.
9. Ringkasan (tersimpan / terisi-saja / dilewati / gagal); `return 0` kalau
   semua sukses, `1` kalau ada gagal.

- [ ] **Step 4: Jalankan test, pastikan lulus**

Run: `python -m pytest tests/test_cli.py -v`
Expected: PASS (7 test)

- [ ] **Step 5: Commit**

```bash
git add siakad/cli.py tests/test_cli.py
git commit -m "feat: CLI dan orkestrasi"
```

---

### Task 7: README + verifikasi menyeluruh

**Files:**
- Create: `README.md`
- Create: `docs/superpowers/plans/2026-12-10-siakad-autofill.md` (salinan plan ini)

**Interfaces:**
- Consumes: seluruh aplikasi
- Produces: dokumentasi pemakaian

- [ ] **Step 1: Tulis `README.md`**

Isi wajib: prasyarat (`pip install -r requirements.txt`, `playwright install`),
cara login sekali, contoh semua flag, tabel engine × mode, peringatan
auto-save default ON, dan catatan bahwa Google Form PPKS dilewati.

- [ ] **Step 2: Jalankan seluruh test**

Run: `python -m pytest -v`
Expected: PASS (semua — 6 config + 4 browser + 6 filler + 7 discovery + 4 submit + 7 cli = 34 test)

- [ ] **Step 3: Smoke test tanpa jaringan**

Run: `python run.py --help`
Expected: exit 0, semua flag tampil.

- [ ] **Step 4: Commit**

```bash
git add README.md docs/ && git commit -m "docs: README dan salinan plan"
```

---

## Verifikasi Nyata (butuh user, tidak bisa diotomasi)

Login SSO punya captcha, jadi bagian ini **harus dijalankan user**:

1. `python run.py --list` → pastikan daftar kuesioner terbaca benar.
2. `python run.py --dry-run` → isi semua tanpa submit; cek beberapa form
   secara visual.
3. `python run.py --rating "Sangat Baik"` → run penuh dengan auto-save.
4. Ulangi `python run.py --list` → harus melaporkan tidak ada sisa.
