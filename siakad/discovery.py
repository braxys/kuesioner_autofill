"""Temukan kuesioner dari halaman daftar."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlparse

from . import config
from .errors import SessionExpired, StructureChanged

# "Semester Aktif: 2026/2027 Ganjil"
_SEM_RE = re.compile(
    r"semester\s+aktif\s*:?\s*(\d{4})\s*/\s*(\d{4})\s+(Ganjil|Genap)", re.I
)
_SMS_FROM_TA = {"Ganjil": "1", "Genap": "2"}

# id form -> kind
_FORM_KIND = {"27": "dosen", "28": "perkuliahan"}


@dataclass(frozen=True)
class Questionnaire:
    label: str
    url: str
    kind: str  # itera | kelas | perkuliahan | dosen | external | semester | isi-<n>


def _abs(href: str) -> str:
    """Jadikan href absolut terhadap BASE_URL (href relatif sering muncul)."""
    return urljoin(config.BASE_URL, href)


def _is_external(href: str) -> bool:
    host = urlparse(_abs(href)).netloc.lower()
    return bool(host) and host != urlparse(config.BASE_URL).netloc.lower()


def active_sms(page) -> str | None:
    """Baca 'Semester Aktif: 2026/2027 Ganjil' -> '20261'. None kalau tak ada.

    Dicari lewat label "Semester Aktif" supaya heading arsip lain tidak
    ikut terbaca. Format: 4 digit tahun ajaran awal + 1=Ganjil / 2=Genap.
    """
    m = _SEM_RE.search(page.inner_text("body") or "")
    if not m:
        return None
    return f"{m.group(1)}{_SMS_FROM_TA[m.group(3).capitalize()]}"


def _iter_links(page):
    for a in page.query_selector_all("a"):
        text = (a.inner_text() or "").strip()
        href = a.get_attribute("href") or ""
        if not href:
            continue
        low = text.lower()
        if "ikuti kuesioner" in low or low == "pilih":
            yield text, _abs(href), a


def _row_label(a) -> str:
    row = a.evaluate("e => e.closest('tr') ? e.closest('tr').innerText : ''")
    cells = [x.strip() for x in (row or "").split("\t") if x.strip()]
    return " / ".join(cells[:3])[:160]


def parse_list(page):
    """Return (todo, skipped). skipped = eksternal / semester lain."""
    todo, skipped = [], []
    sms = active_sms(page)
    for text, href, a in _iter_links(page):
        label = _row_label(a) or href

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


def _kind_from_url(href: str) -> str:
    """Petakan id form ke kind. Id tak dikenal -> 'isi-<n>', bukan 'dosen'."""
    m = re.search(r"/kuesioner/isi/(\d+)", href)
    if not m:
        return "isi-unknown"
    return _FORM_KIND.get(m.group(1), f"isi-{m.group(1)}")


def _course_name_from_page(page, kode: str) -> str:
    """Ambil nama mata kuliah dari halaman kelas ('IF25-21008 / Jaringan Komputer')."""
    body = page.inner_text("body") or ""
    m = re.search(rf"{re.escape(kode)}\s*/\s*([^\n\r]+)", body)
    return m.group(1).strip() if m else ""


def looks_like_kelas_page(page, kode: str) -> bool:
    """Halaman kelas benar-benar terbuka (bukan redirect ke homepage).

    Dicek dari isinya: kode mata kuliah muncul DAN ada heading kuesioner.
    SIAKAD menjawab sesi habis dengan redirect ke homepage publik yang
    domainnya tetap sama, jadi URL saja tidak cukup.
    """
    body = (page.inner_text("body") or "").lower()
    if "kuesioner" not in body:
        return False
    if kode.lower() not in body:
        return False
    return page.query_selector("h1, h2, h3, h4, .content-header") is not None


def expand_kelas(page, kode: str, nama: str = ""):
    """Kembalikan form perkuliahan + dosen dari halaman kelas yang sedang dibuka.

    Nama mata kuliah diambil dari halaman itu sendiri (atau dari `nama`
    kalau diberikan), supaya `--only` bisa mencocokkan nama — bukan cuma
    kode mata kuliah.

    Halaman kelas yang tidak memuat satu pun link form berarti sesi habis
    (redirect ke homepage) atau struktur berubah. Itu harus gagal keras:
    kalau diam-diam mengembalikan [], semua form kelas hilang tanpa suara.
    """
    if not nama:
        nama = _course_name_from_page(page, kode)
    out = []
    for text, href, a in _iter_links(page):
        if _is_external(href) or "/kuesioner/isi/" not in href:
            continue
        kind = _kind_from_url(href)
        bagian = f"{kode} {nama}".strip()
        out.append(Questionnaire(f"{bagian} [{kind}]", href, kind))
    if not out:
        if not looks_like_kelas_page(page, kode):
            raise SessionExpired(
                f"halaman kelas {kode} tidak muncul (mendarat di {page.url}). "
                f"Biasanya ini berarti sesi habis — login manual lalu ulangi."
            )
        raise StructureChanged(
            f"halaman kelas {kode} tidak memuat link kuesioner apa pun. "
            f"Struktur situs mungkin berubah."
        )
    return out


def kelas_url_for(form_url: str) -> str | None:
    """URL halaman kelas asal dari URL form perkuliahan/dosen.

    Form kelas berpola /kuesioner/isi/<id>/<x>/<KODE>?sms=..&waktu=..
    sedangkan halaman kelasnya /kuesioner/kelas/<KODE>?sms=..&waktu=..
    Dipakai untuk verifikasi: link form hanya muncul di halaman kelas,
    tidak pernah di halaman daftar.
    """
    p = urlparse(form_url)
    m = re.search(r"/kuesioner/isi/\d+/[^/]+/([^/]+)/?$", p.path)
    if not m:
        return None
    kode = m.group(1)
    query = f"?{p.query}" if p.query else ""
    return urljoin(config.BASE_URL, f"/mahasiswa/kuesioner/kelas/{kode}{query}")


def discover(page, goto):
    """Orkestrasi: buka list, parse, lalu expand tiap kelas."""
    goto(config.LIST_URL)
    todo, skipped = parse_list(page)
    expanded = []
    for q in todo:
        if q.kind == "kelas":
            goto(q.url)
            kode = q.url.split("/kelas/")[1].split("?")[0]
            # nama mata kuliah diambil dari label baris tabel
            nama = q.label.split(" / ")[1] if " / " in q.label else ""
            expanded.extend(expand_kelas(page, kode, nama))
        else:
            expanded.append(q)
    return expanded, skipped
