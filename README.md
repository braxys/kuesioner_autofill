# SIAKAD Auto-Filler

Mengisi otomatis kuesioner [SIAKAD ITERA](https://siakad.itera.ac.id) — evaluasi
perkuliahan, kepuasan dosen, dan survei kepuasan layanan — dengan skala
kepuasan pilihan Anda.

Dibuat karena mengisi ~19 form × ~170 pertanyaan tiap akhir semester itu
melelahkan dan isinya selalu sama.

## Peringatan

**Default-nya MENYIMPAN otomatis.** Tanpa flag, tool akan mengisi lalu
menekan Simpan untuk setiap kuesioner. Pakai `--dry-run` dulu kalau ingin
melihat hasilnya sebelum tersimpan. Tool selalu menampilkan ringkasan dan
minta konfirmasi sebelum mulai (kecuali `--dry-run` atau `--yes`).

## Prasyarat

```bash
pip install -r requirements.txt
playwright install
```

Python 3.10+ (diuji pada 3.14). Windows, Linux, macOS.

## Pemakaian

### 1. Login sekali

```bash
python run.py --list
```

Browser akan terbuka. **Login manual** di jendela itu — SSO ITERA memakai
captcha, jadi langkah ini tidak bisa diotomasi. Setelah login, cookie
tersimpan di profil khusus tool, dan run berikutnya tidak perlu login lagi
sampai sesinya kedaluwarsa.

### 2. Cek apa yang akan diisi

```bash
python run.py --list
```

### 3. Coba dulu tanpa menyimpan

```bash
python run.py --dry-run
```

Semua form terisi, tidak ada yang tersimpan, lalu browser ditutup. Untuk
memeriksa hasil isian sebelum disimpan, pakai `--no-auto-save`: form
dibiarkan terbuka dan Anda yang menekan Simpan sendiri.

### 4. Jalankan sungguhan

```bash
python run.py
```

Kalau sesi ternyata sudah kedaluwarsa, tool **tidak** menutup browser:
jendelanya tetap terbuka dan Anda diminta login manual, lalu tekan Enter
untuk melanjutkan run yang sama.

## Pilihan

| Flag | Arti |
|---|---|
| `--rating SKALA` | `Sangat Baik` (default), `Baik`, `Cukup`, `Kurang`. Singkatan: `sb`, `b`, `c`, `k`. |
| `--no-auto-save` | Matikan auto-save: form terisi, Anda klik Simpan sendiri, tekan Enter untuk lanjut. |
| `--engine NAMA` | `chromium` (default), `chrome`, `msedge`, `brave`, `firefox`, `webkit`. |
| `--attach` | Menempel ke Chromium yang sudah jalan di port 9222 (Chromium saja). |
| `--dry-run` | Isi tanpa simpan, tanpa konfirmasi. |
| `--yes` | Lewati konfirmasi. |
| `--only TEKS` | Hanya kuesioner yang label/URL-nya memuat teks itu. |
| `--headless` | Tanpa jendela. |
| `--report FILE` | Simpan ringkasan ke JSON. |

Contoh:

```bash
# semua "Baik"
python run.py --rating "Baik"

# cuma mata kuliah tertentu, tanpa auto-save
python run.py --only Kriptografi --no-auto-save

# pakai Firefox
python run.py --engine firefox
```

## Browser yang Didukung

| Engine | Launch | Attach (CDP) | Catatan |
|---|---|---|---|
| chromium | ✅ | ✅ | browser bawaan Playwright |
| chrome | ✅ | ✅ | butuh Google Chrome terpasang |
| msedge | ✅ | ✅ | butuh Microsoft Edge terpasang |
| brave | ✅ | ✅ | butuh Brave terpasang |
| firefox | ✅ | ❌ | |
| webkit | ✅ | ❌ | |

`--attach` hanya untuk Chromium, karena Firefox tidak punya CDP. Attach
**bukan** jalan pintas bebas login: Chrome/Edge menolak remote debugging
pada profil default, jadi Anda tetap perlu profil terpisah yang sudah
login. Manfaat attach adalah browsernya bisa Anda tonton dan intervensi
saat proses berjalan.

Profil disimpan per engine di:

```
%LOCALAPPDATA%\siakad-autofill\<engine>-profile
```

Hapus folder itu untuk "logout" / mulai bersih.

## Apa yang Diisi, Apa yang Tidak

**Diisi:** semua kuesioner SIAKAD yang masih tersisa di halaman daftar —
jumlahnya dideteksi otomatis, tidak di-hardcode, jadi semester dengan
mata kuliah berbeda tetap jalan.

**Dilewati:**

- **Form eksternal** (link ke `docs.google.com` atau domain lain). Ini
  termasuk *Kuesioner Survei Kekerasan Seksual*, yang bukan skala rating,
  butuh login Google, dan berbasis consent — isi sendiri kalau mau. URL-nya
  ditampilkan di ringkasan akhir.
- **Kuesioner semester lain** (parameter `sms` tidak cocok dengan semester
  aktif).

## Cara Kerjanya

- Skala dipetakan lewat **teks label**, bukan angka. Kalau kampus mengubah
  skala, tool berhenti dengan pesan jelas alih-alih salah centang.
- Kalau ada grup pertanyaan yang opsinya tidak dikenali, form itu
  **tidak dicentang sama sekali** — tidak ada submit separuh jadi.
- Keberhasilan diverifikasi dengan mengecek tombol "Ikuti Kuesioner" hilang
  dari halaman asalnya — halaman daftar untuk survei ITERA, halaman kelas
  untuk form perkuliahan/dosen — bukan sekadar "tidak ada error".
- Sesi habis terdeteksi dan menghentikan run, bukan dilaporkan sukses palsu.
- Halaman yang mendarat dicek isinya, bukan cuma URL-nya: SIAKAD menjawab
  sesi habis dengan redirect ke homepage publik yang domainnya sama.

## Test

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

Test memakai fixture HTML dari halaman SIAKAD asli; tidak menyentuh server.

## Batasan

- Captcha SSO tidak bisa ditembus — login selalu manual.
- Kalau SIAKAD mengubah struktur halaman, tool akan berhenti dengan pesan
  "struktur berubah", bukan menebak. Laporkan/Perbaiki selector-nya.
- Gunakan dengan bijak. Ini mengisi penilaian atas nama Anda; jawaban
  "Sangat Baik" untuk semua pertanyaan adalah pilihan Anda, bukan penilaian
  yang diverifikasi tool.
