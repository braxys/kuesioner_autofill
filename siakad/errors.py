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
