"""Parsing argumen, konfirmasi, orkestrasi, dan ringkasan."""
from __future__ import annotations

import argparse
import sys

from playwright.sync_api import Error as PlaywrightError

from . import browser, config, discovery, filler, submit
from .errors import SessionExpired, SiakadError, StructureChanged, UnmappableScale

# Kind yang form-nya berada di dalam halaman kelas, bukan di halaman daftar.
_KELAS_KINDS = ("perkuliahan", "dosen")


def _rating_arg(value: str) -> str:
    try:
        return config.resolve_rating(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run.py",
        description="Isi otomatis kuesioner SIAKAD ITERA.",
    )
    p.add_argument("--engine", choices=config.ENGINES, default="chromium",
                   help="browser yang dipakai (default: chromium)")
    p.add_argument("--rating", type=_rating_arg, default=config.DEFAULT_RATING,
                   metavar="SKALA",
                   help=f"skala kepuasan (default: {config.DEFAULT_RATING}). "
                        f"Pilihan: {', '.join(config.SCALE)}")
    p.add_argument("--no-auto-save", dest="auto_save", action="store_false",
                   help="matikan auto-save: isi saja, simpan manual")
    p.add_argument("--attach", action="store_true",
                   help="menempel ke Chromium yang sudah jalan (port 9222)")
    p.add_argument("--dry-run", action="store_true",
                   help="isi tanpa simpan dan tanpa konfirmasi")
    p.add_argument("--yes", action="store_true", help="lewati konfirmasi")
    p.add_argument("--list", dest="list_only", action="store_true",
                   help="tampilkan kuesioner lalu keluar")
    p.add_argument("--only", default=None,
                   help="hanya kuesioner yang label/URL-nya memuat teks ini")
    p.add_argument("--headless", action="store_true", help="jalankan tanpa jendela")
    p.add_argument("--report", default=None, metavar="FILE",
                   help="simpan ringkasan hasil ke file JSON")
    return p


def confirm_plan(plan: dict, assume_yes: bool) -> bool:
    """Tampilkan ringkasan rencana dan minta konfirmasi sekali."""
    print()
    print(f"  Engine    : {plan.get('engine', '-')}")
    print(f"  Mode      : {plan.get('mode', '-')}")
    print(f"  Rating    : {plan.get('rating', '-')}")
    print(f"  Target    : {plan.get('n', 0)} kuesioner")
    print()
    if assume_yes:
        return True
    try:
        ans = input("Lanjut? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return ans in ("y", "ya", "yes")


def _wait_for_login() -> bool:
    """Tunggu user login manual di jendela browser yang masih terbuka.

    Mengembalikan True kalau user menekan Enter (artinya: coba lagi).
    Tanpa TTY (mis. dijalankan dari skrip/CI) langsung False supaya
    tidak menggantung.
    """
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
    except (AttributeError, ValueError):
        return False
    print(
        "\nLogin manual di jendela browser itu (SSO memakai captcha), "
        "lalu tekan Enter di sini untuk melanjutkan.",
        file=sys.stderr,
    )
    try:
        input()
    except (EOFError, KeyboardInterrupt):
        return False
    return True


def _print_skipped(skipped) -> None:
    if not skipped:
        return
    print("\nDilewati:")
    for q in skipped:
        reason = {
            "external": "form eksternal (isi manual)",
            "semester": "bukan semester aktif",
        }.get(q.kind, q.kind)
        print(f"  - {q.label[:70]}")
        print(f"    {reason}: {q.url}")


def _verification_url(q) -> str:
    """Di mana tombol/link form ini bisa dicek setelah submit.

    Form ITERA ada di halaman daftar; form perkuliahan/dosen ada di
    halaman kelas asalnya, bukan di halaman daftar.
    """
    if q.kind in _KELAS_KINDS:
        url = discovery.kelas_url_for(q.url)
        if url:
            return url
    return config.LIST_URL


def _print_plan(mode: str, args, n: int) -> dict:
    return {
        "engine": f"{args.engine}" + (" (attach)" if args.attach else " (launch)"),
        "mode": mode,
        "rating": args.rating,
        "n": n,
    }


def _write_report(path: str, args, saved, filled, failed, skipped, remaining) -> None:
    import json

    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "rating": args.rating,
                "saved": [q.__dict__ for q in saved],
                "filled": [q.__dict__ for q in filled],
                "failed": [{"label": q.label, "url": q.url, "why": w}
                           for q, w in failed],
                "remaining": [q.__dict__ for q in remaining],
                "skipped": [q.__dict__ for q in skipped],
            }, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"Laporan gagal ditulis ke {path}: {e}")
        return
    print(f"Laporan: {path}")


def _run(args, sess) -> int:
    """Inti orkestrasi. Dipisah supaya sesi bisa ditutup di satu tempat."""
    page = sess.page

    def goto(url: str) -> None:
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)
        except PlaywrightError as e:
            raise SiakadError(f"gagal membuka {url}: {e}") from e

    def ensure_list_page() -> bool:
        """Pastikan halaman daftar benar-benar terbuka. False = menyerah."""
        try:
            submit.require_logged_in(page, expect="list")
            return True
        except SessionExpired as e:
            print(f"error: {e}", file=sys.stderr)
            if args.headless or not _wait_for_login():
                return False
            # Browser masih hidup selama user login; cek ulang.
            goto(config.LIST_URL)
            submit.require_logged_in(page, expect="list")
            return True

    goto(config.LIST_URL)
    if not ensure_list_page():
        return 1

    try:
        todo, skipped = discovery.discover(page, goto)
    except SessionExpired as e:
        # Sesi bisa habis di tengah discovery (mis. saat membuka halaman
        # kelas). Tawarkan login ulang, lalu ulangi discovery dari awal.
        print(f"error: {e}", file=sys.stderr)
        if args.headless or not _wait_for_login():
            return 1
        goto(config.LIST_URL)
        submit.require_logged_in(page, expect="list")
        todo, skipped = discovery.discover(page, goto)


    if args.only:
        needle = args.only.lower()
        todo = [q for q in todo
                if needle in q.label.lower() or needle in q.url.lower()]

    if args.list_only:
        print(f"\n{len(todo)} kuesioner akan diisi:")
        for i, q in enumerate(todo, 1):
            print(f"  {i:2}. [{q.kind:11}] {q.label[:70]}")
        _print_skipped(skipped)
        return 0

    if not todo:
        if args.only:
            print(f"Tidak ada kuesioner yang cocok dengan filter "
                  f"{args.only!r} (0 kuesioner). Tidak ada yang diubah.")
        else:
            print("Tidak ada kuesioner tersisa. Semua sudah terisi.")
        _print_skipped(skipped)
        return 0

    mode = "auto-save ON  -> akan MENYIMPAN otomatis" if args.auto_save \
        else "auto-save OFF -> isi saja, simpan manual"
    if args.dry_run:
        mode = "DRY-RUN       -> isi saja, tidak disimpan"

    plan = _print_plan(mode, args, len(todo))
    if not args.dry_run and not confirm_plan(plan, args.yes):
        print("Dibatalkan. Tidak ada yang diubah.")
        return 0

    saved, filled, failed = [], [], []
    remaining = []
    stopped = False

    for i, q in enumerate(todo):
        print(f"\n[{i + 1}/{len(todo)}] {q.label[:70]}")
        try:
            goto(q.url)
            submit.require_logged_in(page, expect="form")
            n = filler.fill_form(page, args.rating)
            print(f"  terisi: {n} pertanyaan ({args.rating})")

            if args.dry_run:
                filled.append(q)
                continue

            if not args.auto_save:
                print("  -> form sudah terisi. Klik Simpan sendiri di "
                      "browser, lalu tekan Enter di sini.")
                try:
                    input()
                except EOFError:
                    pass
            else:
                submit.save_form(page)

            goto(_verification_url(q))
            if submit.still_listed(page, q.url):
                print("  ! masih ada di daftar — verifikasi gagal")
                failed.append((q, "verifikasi gagal"))
            else:
                print("  tersimpan")
                saved.append(q)

        except (UnmappableScale, StructureChanged, SessionExpired) as e:
            print(f"  BERHENTI: {e}")
            failed.append((q, str(e)))
            remaining = list(todo[i + 1:])
            stopped = True
        except SiakadError as e:
            print(f"  gagal: {e}")
            failed.append((q, str(e)))

        if stopped:
            break

    print("\n" + "=" * 50)
    print(f"Tersimpan : {len(saved)}")
    print(f"Terisi    : {len(filled)} (dry-run)")
    print(f"Gagal     : {len(failed)}")
    for q, why in failed:
        print(f"  - {q.label[:60]}: {why}")
    if remaining:
        print(f"Belum dikerjakan: {len(remaining)}")
        for q in remaining:
            print(f"  - {q.label[:60]}")
    _print_skipped(skipped)

    if args.report:
        _write_report(args.report, args, saved, filled, failed, skipped, remaining)

    return 1 if failed else 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    if args.attach and args.engine not in config.CHROMIUM_ENGINES:
        print(
            f"error: --attach tidak didukung untuk engine {args.engine!r}. "
            f"Hanya Chromium: {', '.join(sorted(config.CHROMIUM_ENGINES))}. "
            f"Coba tanpa --attach, atau ganti --engine.",
            file=sys.stderr,
        )
        return 2

    try:
        sess = browser.open_session(args.engine, attach=args.attach,
                                    headless=args.headless)
    except (browser.AttachUnsupported, browser.AttachFailed) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except SiakadError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    try:
        return _run(args, sess)
    except SiakadError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        sess.close()
