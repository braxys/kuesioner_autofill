# SIAKAD Auto-Filler — Design Doc

Tanggal: 2026-12-10
Status: DISETUJUI (user, 2026-12-10)

## Intent & Why

Mengisi kuesioner SIAKAD ITERA tiap akhir semester itu repetitif: 19 form,
~170 pertanyaan, semua skala sama. Target user adalah mahasiswa ITERA
(pemilik repo ini dulu, lalu siapa pun yang clone).

Yang diinginkan: satu alat yang bisa **mengisi** kuesioner secara otomatis
dengan skala kepuasan pilihan user, dan **menyimpan** otomatis secara
default — dengan toggle untuk mematikannya jadi mode isi-saja.

Sukses = 19 kuesioner terisi dengan skala yang dipilih, tanpa salah centang,
dan tanpa login ulang tiap kali dipakai.

## Goals

1. Isi otomatis semua kuesioner SIAKAD yang tersedia untuk semester aktif.
2. Skala kepuasan bisa dipilih user (Sangat Baik / Baik / Cukup / Kurang).
3. Auto-save sebagai toggle, **default ON** (full otomatis). Bisa dimatikan
   jadi mode isi-saja.
4. Jalan di semua browser: Chrome, Edge, Brave, Firefox (+ WebKit).
5. Sesi login tersimpan — login manual sekali (captcha), tidak diulang.
6. Kuesioner ditemukan otomatis, bukan ID hardcode.

## Non-Goals

- Mengisi Google Form survei PPKS (bukan skala rating, butuh login Google,
  isinya sensitif dan berbasis consent).
- Menembus captcha atau menyimpan password user.
- Mengisi kuesioner semester lain / arsip.
- GUI. Kontrol via CLI.
- **Atomisitas lintas 19 form.** Dengan auto-save ON, submit tidak bisa
  dibatalkan. Jaminan yang diberikan adalah per-form (lihat Filler).

## Anti-Goals (gagal walau teknis jalan)

- Salah centang karena memetakan nilai berdasarkan angka, bukan label.
- Submit tanpa sepengetahuan user saat auto-save OFF.
- Menyimpan kredensial user dalam bentuk apa pun.
- Merusak data kalau halaman berubah struktur (harus gagal keras, bukan
  asal centang).

## Constraints

- **Firefox tidak bisa attach mode.** CDP hanya Chromium. Ini yang
  memaksa arsitektur hybrid.
- **Attach mode BUKAN nol-login.** Chrome/Edge menolak remote debugging
  pada profil default (sejak Chrome 136). Jadi `--attach` menempel ke
  Chromium yang dijalankan dengan `--remote-debugging-port` + profil
  terpisah — dan profil terpisah itu belum punya cookie SSO. Artinya user
  tetap login manual sekali di profil tersebut. Manfaat attach yang
  sebenarnya: bisa ditonton/diintervensi manual, dan satu sesi browser
  dipakai ulang lintas run. (Klaim "nol login" di draft sebelumnya salah.)
- Login SSO punya captcha → wajib manual, tidak bisa diotomasi.
- Skala saat ini: Sangat Baik=4, Baik=3, Cukup=2, Kurang=1. Dipetakan lewat
  **teks label**, bukan angka, supaya tahan perubahan.
- Windows, Python 3.14, Playwright 1.65.3 sudah terpasang.

## Terverifikasi Terhadap Halaman Asli

Selector dan asumsi di bawah ini **sudah diverifikasi** pada HTML asli
situs (bukan tebakan), dari run 19 kuesioner yang berhasil:

- Semua 19 form adalah **grid radio murni**. Terukur per form:
  `textarea = 0`, `select = 0`, `checkbox = 0`, `input[type=text] = 0`.
  Tidak ada field esai wajib, tidak ada pagination.
- Tiap grup radio: 4 opsi, label `Sangat Baik` / `Baik` / `Cukup` /
  `Kurang`, value `4` / `3` / `2` / `1`.
- Form submit: `<form class="form-add" action=".../kuesioner/simpan/<id>"
  method="post">`, tombol `button[type=submit]` teks "Simpan".
- Submit = **navigasi halaman penuh** (bukan AJAX). Setelah sukses,
  redirect ke halaman daftar / halaman kelas.
- Penanda sukses yang andal: tombol "Ikuti Kuesioner" untuk item itu
  **hilang** dari halaman daftar.
- Jumlah pertanyaan terukur: ITERA Dosen 5, Tenaga Kependidikan 5, UPPS 11,
  Perkuliahan 10, Dosen 8.

Kalau suatu saat penanda ini tidak ketemu lagi, artinya situs berubah →
gagal keras, jangan asal centang.

## Approaches

**A. Launch mode saja** — tool buka browser sendiri dengan profil persisten.
Jalan di semua browser. Trade-off: butuh login manual sekali per browser.
Ditolak sendirian: user minta cakupan penuh termasuk nol-login.

**B. Attach mode (CDP) saja** — menempel ke browser yang sudah terbuka.
Nol login. Trade-off: Chromium saja, Firefox gugur. Ditolak sendirian:
tidak memenuhi "semua browser".

**C. Hybrid — DIPILIH.** Dua mode. Launch mode jadi default (cakupan
penuh, semua browser). `--attach` sebagai jalur alternatif untuk Chromium
yang ingin browsernya bisa ditonton dan diintervensi saat proses berjalan.
Satu interface, dua backend.

Catatan jujur: attach mode **bukan** nol-login (lihat Constraints). Jadi
alasan memilih hybrid bukan "nol login", melainkan cakupan browser penuh
lewat launch mode + fleksibilitas attach untuk Chromium.

## Design

### Struktur

```
D:\Projects\siakad-autofill\
  run.py                 # entry point CLI
  siakad/
    __init__.py
    cli.py               # parsing argumen + orkestrasi
    browser.py           # engine abstraction: launch vs attach
    discovery.py         # temukan kuesioner dari halaman daftar
    filler.py            # isi form berdasarkan label
    submit.py            # submit + verifikasi
    config.py            # path profil, konstanta, skala
  docs/
    2026-12-XX-siakad-autofill-design.md
  requirements.txt
  README.md
```

### Engine abstraction (`browser.py`)

Satu fungsi `open_session(engine, mode, profile_dir)` mengembalikan
`(page, closer)`.

| Engine | Launch | Attach (CDP) |
|---|---|---|
| chromium | ✅ | ✅ |
| chrome | ✅ | ✅ |
| msedge | ✅ | ✅ |
| brave | ✅ | ✅ |
| firefox | ✅ | ❌ |
| webkit | ✅ | ❌ |

Attach pada engine non-Chromium → gagal dengan pesan jelas, bukan
traceback.

Launch mode pakai `launch_persistent_context(user_data_dir=profile_dir)`
supaya cookie SSO tersimpan. Profil default:
`%LOCALAPPDATA%\siakad-autofill\<engine>-profile`.

### Discovery (`discovery.py`)

Buka `/mahasiswa/kuesioner`, parse tabel, kumpulkan:
- Kuesioner ITERA: link `Ikuti Kuesioner` dengan href `/isi/<id>`
- Kuesioner kelas: link `Pilih` → buka halaman kelas → ambil link
  `Ikuti Kuesioner` (Perkuliahan + Dosen)

Kembalikan list `Questionnaire(label, url, kind)`.

Tidak ada ID hardcode. Kalau struktur berubah dan tidak ada yang ketemu →
gagal keras dengan pesan "struktur halaman berubah".

**Filter semester aktif.** Halaman daftar hanya memuat semester aktif
(terverifikasi: seluruh URL membawa `sms=20261&waktu=2`, cocok dengan
header "Semester Aktif: 2026/2027 Ganjil"). Tetap ada pengaman: tool
membaca semester aktif dari header, lalu **melewati** item yang
`sms`-nya tidak cocok, dan mencatatnya di log. Ini menjaga Non-Goal
"jangan sentuh semester lain" tanpa ID hardcode.

**Skip form eksternal.** Item yang href-nya mengarah ke domain di luar
`siakad.itera.ac.id` (mis. `docs.google.com`) **tidak pernah** dibuka
atau diisi. Item itu dilaporkan sebagai "dilewati: form eksternal" di
ringkasan akhir, lengkap dengan URL-nya, supaya user bisa mengisinya
sendiri. Ini yang menangani Kuesioner Survei Kekerasan Seksual tanpa
perlu menyebut namanya.

**Target sepenuhnya dinamis.** Jumlah kuesioner **tidak pernah**
di-hardcode. "19" hanyalah hasil observasi satu semester. Tool mengisi
apa pun yang terdeteksi masih tersisa di halaman daftar, berapa pun
jumlahnya. Semester depan dengan 7 mata kuliah atau 11 mata kuliah
berjalan tanpa perubahan kode.

### Filler (`filler.py`)

Untuk setiap form:
1. Kumpulkan grup radio (`input[type=radio]`, group by `name`).
2. Untuk tiap grup, cari radio yang label terdekatnya cocok dengan skala
   pilihan (case-insensitive, trim).
3. Kalau ada grup tanpa opsi yang cocok → **abort**, jangan centang
   sebagian.
4. Centang, verifikasi `is_checked()` tiap grup.

**Tidak ada fallback ke `value`.** Anti-goal "jangan petakan lewat angka"
adalah batasan keras: kalau label tidak terbaca, itu sinyal situs berubah,
dan tool harus berhenti — bukan diam-diam menebak lewat angka. (Reviewer
menangkap kontradiksi ini di draft sebelumnya; sudah dihapus.)

**Cakupan "abort": per form, bukan atomik lintas 19.** Dengan auto-save ON,
form 1..n sudah tersubmit dan tidak bisa dibatalkan saat form n+1 gagal.
Jadi janji atomik lintas-run tidak mungkin dipenuhi tanpa preflight pass
dua-langkah yang mahal. Yang dijanjikan secara eksplisit:

- Form yang gagal **tidak pernah** tersubmit dalam keadaan terisi separuh.
- Form yang sudah sukses tetap sukses; run berhenti dan melaporkan
  posisi berhenti + sisa yang belum dikerjakan.
- Tidak ada rollback palsu yang diklaim.

### Toggle auto-save (`submit.py`)

- **ON (default):** isi lalu klik `form.form-add button[type=submit]`, tunggu
  navigasi, verifikasi hilang dari daftar, lanjut otomatis ke form berikutnya
  sampai habis.
- **OFF:** isi form, berhenti. Print instruksi: "form terisi, klik Simpan
  sendiri". Tunggu user menekan Enter di terminal sebelum lanjut ke form
  berikutnya. Verifikasi: setelah Enter, cek apakah tombol "Ikuti Kuesioner"
  untuk item itu hilang dari halaman daftar.

### CLI (`cli.py`)

```
python run.py                          # engine=chromium, rating=Sangat Baik, auto-save ON
python run.py --engine firefox
python run.py --rating "Baik"
python run.py --no-auto-save           # matikan toggle: isi saja, simpan manual
python run.py --attach                 # nempel ke browser existing (CDP)
python run.py --dry-run                # isi tanpa simpan & tanpa tanya
python run.py --only "Kriptografi"     # filter
python run.py --list                   # tampilkan kuesioner, jangan isi
```

`--rating` menerima label persis atau singkatan (`sangat-baik`, `sb`,
`baik`, `cukup`, `kurang`). Default `sangat-baik`.

Skala divalidasi terhadap label yang benar-benar ada di halaman. Kalau
user minta skala yang tidak ada di form → gagal dengan pesan jelas.

Toggle auto-save pakai `--no-auto-save` untuk mematikannya (default ON).
Alasan pakai flag negatif: default yang aman-untuk-dipakai adalah full
otomatis, dan flag positif `--auto-save` yang selalu ON tidak berguna.

### Guard rails (konsekuensi default ON)

Karena default sekarang submit otomatis, sebelum run dimulai tool menampilkan
ringkasan rencana dan minta konfirmasi sekali:

```
Engine    : chromium (launch)
Mode      : auto-save ON  -> akan MENYIMPAN otomatis
Rating    : Sangat Baik
Target    : 19 kuesioner (3 ITERA + 16 kelas)
Lanjut? [y/N]
```

- Jawaban selain `y` → batal, tidak ada yang berubah.
- `--yes` untuk melewati konfirmasi (berguna buat scripting).
- `--dry-run` tidak butuh konfirmasi karena tidak submit apa pun.
- Konfirmasi ini **tidak** menggantikan anti-goal "jangan submit tanpa
  sepengetahuan user" — justru itu implementasinya.

### Output

- Log progres per kuesioner ke stdout (label, jumlah pertanyaan, status).
- Ringkasan akhir: total tersimpan / terisi-saja / gagal.
- `--report <file.json>` opsional untuk menyimpan hasil.

## Yang Sudah Diputuskan

- Mode hybrid C (user).
- CLI, bukan GUI (user).
- Auto-save default **ON** = full otomatis; `--no-auto-save` untuk mode
  isi-saja (user).
- Rating default **Sangat Baik**; `--rating` untuk mengganti (user).
- Google Form PPKS dilewati (saya, alasan di Non-Goals).
- Pemetaan skala lewat label, **tanpa fallback angka** (saya; anti-goal
  diperlakukan sebagai batasan keras).
- Abort per-form, bukan atomik lintas-run (saya; atomisitas lintas-run
  mustahil dengan submit sekuensial, jadi tidak dijanjikan).
- Filter semester via parameter `sms` (saya).
- Tanpa assertion jumlah hardcode; target = semua yang terdeteksi masih
  tersisa, berapa pun jumlahnya. Completeness dicek dengan "tidak ada
  tombol Ikuti Kuesioner tersisa" (user).
- Profil persisten per engine (saya, supaya login sekali).
- Attach mode dipertahankan meski bukan nol-login (saya; nilainya adalah
  browser yang bisa ditonton & diintervensi, dan sesi dipakai ulang).

## Yang Diserahkan ke Builder

- Nama flag persis dan teks bantuan.
- Format log dan ringkasan.
- Cara menunggu Enter yang tidak menggantung di non-TTY.
- Handling kalau SSO session expired di tengah run.
- Test strategy (mock HTML fixture, bukan hit server asli).
- `--dump-html` untuk debugging kalau situs berubah.
