"""Parsing argumen, konfirmasi, orkestrasi, dan ringkasan."""
from __future__ import annotations

import argparse
import sys

from . import browser, config, discovery, filler, submit
from .errors import SessionExpired, SiakadError, StructureChanged, UnmappableScale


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
        with browser.open_session(args.engine, attach=args.attach,
                                  headless=args.headless) as sess:
            page = sess.page

            def goto(url: str) -> None:
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)

            goto(config.LIST_URL)
            if submit.is_session_expired(page):
                print(
                    "error: sesi SSO belum login atau sudah habis.\n"
                    "Buka SIAKAD di jendela browser itu, login manual "
                    "(ada captcha), lalu jalankan lagi.",
                    file=sys.stderr,
                )
                return 1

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
                print("Tidak ada kuesioner tersisa. Semua sudah terisi.")
                _print_skipped(skipped)
                return 0

            mode = "auto-save ON  -> akan MENYIMPAN otomatis" if args.auto_save \
                else "auto-save OFF -> isi saja, simpan manual"
            if args.dry_run:
                mode = "DRY-RUN       -> isi saja, tidak disimpan"

            plan = {"engine": f"{args.engine}"
                             + (" (attach)" if args.attach else " (launch)"),
                    "mode": mode, "rating": args.rating, "n": len(todo)}
            if not args.dry_run and not confirm_plan(plan, args.yes):
                print("Dibatalkan. Tidak ada yang diubah.")
                return 0

            saved, filled, failed = [], [], []
            for i, q in enumerate(todo, 1):
                print(f"\n[{i}/{len(todo)}] {q.label[:70]}")
                try:
                    goto(q.url)
                    if submit.is_session_expired(page):
                        raise SessionExpired(
                            "sesi habis di tengah run — login lagi, lalu ulangi."
                        )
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
                        goto(config.LIST_URL)
                        if submit.still_listed(page, q.url):
                            print("  ! masih ada di daftar — mungkin belum tersimpan")
                            failed.append((q, "belum tersimpan"))
                        else:
                            print("  tersimpan")
                            saved.append(q)
                        continue

                    submit.save_form(page)
                    goto(config.LIST_URL)
                    if submit.still_listed(page, q.url):
                        print("  ! masih ada di daftar — verifikasi gagal")
                        failed.append((q, "verifikasi gagal"))
                    else:
                        print("  tersimpan")
                        saved.append(q)

                except (UnmappableScale, StructureChanged, SessionExpired) as e:
                    print(f"  BERHENTI: {e}")
                    failed.append((q, str(e)))
                    break
                except SiakadError as e:
                    print(f"  gagal: {e}")
                    failed.append((q, str(e)))

            print("\n" + "=" * 50)
            print(f"Tersimpan : {len(saved)}")
            print(f"Terisi    : {len(filled)} (dry-run)")
            print(f"Gagal     : {len(failed)}")
            for q, why in failed:
                print(f"  - {q.label[:60]}: {why}")
            _print_skipped(skipped)

            if args.report:
                import json
                with open(args.report, "w", encoding="utf-8") as f:
                    json.dump({
                        "rating": args.rating,
                        "saved": [q.__dict__ for q in saved],
                        "filled": [q.__dict__ for q in filled],
                        "failed": [{"label": q.label, "url": q.url, "why": w}
                                   for q, w in failed],
                        "skipped": [q.__dict__ for q in skipped],
                    }, f, ensure_ascii=False, indent=2)
                print(f"Laporan: {args.report}")

            return 1 if failed else 0

    except browser.AttachUnsupported as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except SiakadError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
