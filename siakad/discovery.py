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
    """Baca 'Semester Aktif: 2026/2027 Ganjil' -> '20261'. None kalau tak ada.

    Format SIAKAD: 4 digit tahun ajaran awal + kode semester
    (1=Ganjil, 2=Genap). Contoh: 2026/2027 Ganjil -> 20261.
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
