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
