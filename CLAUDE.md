# AppShooties — panduan untuk Claude Code

Repo Django untuk Shooties Smoothies. Founder adalah Bimo, Faris, dan Dije. Gunakan Bahasa Indonesia untuk komunikasi dengan tim, dan ikuti istilah bisnis yang sudah disepakati.

## Mulai dari sini

- [HANDOFF.md](HANDOFF.md) — konteks terkini, keputusan bisnis, progres, batasan, dan setup lokal. Baca terlebih dahulu.
- [System.md](System.md) — deskripsi sistem, mapping role, alur, rincian fitur, indeks URL dan file, serta startup.
- `git status -sb` dan `git log -5 --oneline` — cek branch, perubahan lokal, dan commit aktif sebelum bekerja.

Baseline serah terima adalah branch `feat/shooties-founder-tools-and-legacy`, commit `16be07e`. Dokumen yang lebih baru dan kode aktif menjadi acuan bila informasi historis berbeda. Status produksi perlu diperiksa secara terpisah.

## Indeks berdasarkan tugas

| Fitur | Dokumen | Lokasi kode |
| --- | --- | --- |
| Role dan autentikasi | System B, D1, HANDOFF | `core/models.py`, `core/decorators.py`, `core/views.py` |
| Member, Passport, profil | System D2 | `customers/`, `templates/members/` |
| Checkout, pickup, QRIS, tip | System D8 | `customers/member_views.py`, `sales/`, `templates/members/` |
| POS dan antrean | System D3 | `sales/views.py`, `sales/models.py` |
| Inventori, menu, resep | System D4, D10 | `inventory/`, `core/founder_tools.py` |
| Pelanggan | System D5 | `customers/` |
| Absensi, izin, payroll | System D6, HANDOFF | `employee/attendance.py`, `employee/days.py`, `employee/workforce.py`, `employee/models.py` |
| Analytics | System D7, D9 | `analytics/founder.py`, `templates/founder/analytics.html` |
| Finance, Talangin dan transfer tip | System D9, HANDOFF | `analytics/finance.py`, `analytics/imports.py`, `analytics/models.py`, `templates/founder/` |
| HPP dan snapshot biaya order | System D10 | `analytics/costing.py`, `sales/models.py` |
| Scan nota | System D11 | `analytics/bills.py`, `analytics/vision.py`, `analytics/receipt_parser.py`, `static/bill.js` |
| Manage, reset link, Home, posting | HANDOFF | `core/manage.py`, `core/navigation.py`, `core/founder_updates.py`, `templates/founder/` |
| URL dan setup | System E, F | `shooties_pos/urls.py`, `requirements.txt` |

## Aturan bisnis yang perlu dijaga

- Bonus Blendist mulai cup ke-81 per cabang dan hari. Bonus Rp30.000 ditambah Rp1.000 untuk tiap cup di atas 80.
- Hanya Bimo dapat mencatat pelunasan talangan dan pembayaran tip. Faris dan Dije memakai uang pribadi secara default.
- Tip dibagi rata ke staff yang hadir pada hari dan cabang terkait. Tip terpisah dari profit.
- HPP order memakai snapshot harga ketika order dibuat. Harga pembelian baru memperbarui harga bahan untuk order selanjutnya.
- QRIS member memakai DOKU Checkout bila `DOKU_CLIENT_ID` dan `DOKU_SECRET_KEY` terisi (System D8). Tanpa kunci, member tidak bisa membayar online dan hanya demo lokal yang memakai simulasi. Verifikasi QRIS manual sudah dihapus, jangan dibuat lagi. Reset password member memakai pesan WhatsApp masuk (System D2) dan aktif bila empat setelan `WHATSAPP_` terisi.
- Payroll memakai centang per hari: dicentang dibayar gaji harian penuh ditambah bonus. Tandai dibayar mencatat gaji di Finance satu kali.
- Data dihapus dengan disembunyikan (`core/softdelete.py`), pesanan dibatalkan dengan alasan. Riwayat memakai `all_objects`.
- Tampilan Member berorientasi HP. Founder harus nyaman pada HP maupun desktop.
- Setiap perubahan tampilan mengikuti Prinsip UI/UX dan aturan kerjanya di HANDOFF.md.
- Web V1 (`core/web_v1.py`, `templates/legacy/`) tidak boleh diubah tampilannya.

## Alur pengembangan

1. Baca bagian dokumentasi dan file terkait, lalu pahami alur yang ada sebelum mengedit.
2. Periksa dampak perubahan terhadap role, outlet, transaksi historis, migrasi dan laporan.
3. Gunakan database preview terpisah. Pertahankan data yang sudah ada saat menambah model atau kolom.
4. Jalankan Django check dan tes sesuai System F serta cek tampilan jika ada perubahan UI. Baseline versi UAT adalah 119 tes lulus di Python 3.12 (`.python-version`). Di Python 3.8, 5 tes DOKU gagal karena `str.removeprefix`.
5. Perbarui System.md dan HANDOFF.md jika ada perubahan fitur atau keputusan bisnis. Catat hasil tes dan pekerjaan yang masih tertunda.
6. Simpan pekerjaan di branch yang disepakati. Jangan sertakan kredensial, .env, database lokal, maupun foto nota dalam commit.
