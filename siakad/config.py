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
