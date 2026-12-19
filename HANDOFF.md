# AppShooties — panduan serah terima partner dan AI

Mulai dari dokumen ini, lalu baca [System.md](System.md) untuk indeks fitur, rute dan setup. Acuan kode sebelum pembaruan bonus adalah `2d729e3` di `feat/shooties-founder-tools-and-legacy`. Gunakan versi yang menyertakan dokumen ini. Cek `git status -sb` dan `git log -5 --oneline` sebelum bekerja. Branch lama di panduan awal tidak mencakup semua fitur. Status push dan deploy produksi belum dikonfirmasi.

## Produk dan akses

Shooties Smoothies beroperasi di Kantin FMIPA UI (Dallas). Aplikasi Django dengan template HTML, JS dan CSS melayani pelanggan mobile, Blendist di outlet, Manager dan Founder di HP serta desktop. Pertahankan warna oranye foto menu, gaya Passport, navigasi ringkas, teks tombol kontras dan area sentuh nyaman. Gunakan nama tampilan outlet untuk pelanggan, nama internal sebagai cadangan.

- Pengunjung dapat melihat menu dan harga. Tim Shooties memakai role member. Login berdasarkan nomor HP, gunakan profil Passport yang ada supaya stamp dan riwayat tetap terhubung.
- Blendist memakai cashier, Manager memakai manager. Cek core/decorators.py dan core/test_outlet_permissions.py untuk batas per outlet. Blendist bisa restock. Cek otorisasi server setiap aksi, termasuk URL langsung. Sebagian tabel akses lama di System.md belum mengikuti perubahan ini.
- Faris, Dije dan Bimo memakai admin aplikasi tanpa hak Django Admin. FounderSeat mengikat akun ke identitas. Hanya Bimo boleh mencatat pelunasan dan transfer tip. Gunakan setup_founders lalu changepassword per akun secara privat. Jika nama bentrok, lihat nama yang dicetak saat setup. Demo menggunakan founder_faris, dije dan bimo.

## Alur dan keputusan yang harus dipertahankan

1. **Member** — Home, Order, Passport, Member. Pilihan cabang dan cup bertahan saat login. Pickup hari yang sama, minimal 10 menit, interval 5 menit sampai 17.30 WIB. Ringkasan, metode, konfirmasi dalam satu layar. QRIS simulasi punya timer 5 menit dan pembatalan. Passport untuk satu pesanan sesuai aturan nilai Rp20.000, tanpa tip atau kombinasi pembayaran. Setelah konfirmasi, Blendist melihat order dan menandai Ready. Periksa customers/member_views.py, sales/views.py dan templates/members/.
2. **Finance** — /finance/ mengarah ke /finance/nota/, /finance/transfer/ dan /finance/kas/. Faris dan Dije default uang pribadi, Bimo kas bisnis. Pemilik bisa membatalkan atau mengoreksi sebelum lunas. Versi lama dipertahankan. Talangin mencatat seluruh nota terbuka per nama PIC dalam satu transfer, termasuk nota terlambat. Kas keluar saat diganti, biaya mengikuti tanggal transaksi. Pembayaran dilakukan di luar aplikasi. Jaga konsistensi ejaan PIC.
3. **Nota** — analytics/bills.py, vision.py, receipt_parser.py di direktori analytics dan static/bill.js. Dua foto urutan bebas atau satu dengan Hanya nota. OpenAI bila key tersedia, OCR lokal atau manual sebagai alternatif. Scan OpenAI mengirim gambar dan katalog bahan serta memakai kredit. Gunakan foto sintetis untuk tes. Periksa klasifikasi, tanggal, berat, kategori dan total sebelum menyimpan. Mas Bery memakai angka kiri untuk kg, Bery berarti stroberi, nominal singkat dicocokkan dengan transfer. Ongkir terpisah. Judul mengikuti barang dan tanggal sampai diedit.
4. **HPP dan Analytics** — analytics/costing.py dan analytics/founder.py. Pembelian stok yang terhubung ke bahan cabang, jumlah dan satuan menentukan harga. Urut tanggal belanja lalu waktu pencatatan. Gram disimpan sebagai gram dan ditampilkan juga per kg. HPP per cup tersimpan saat order dibuat. Perubahan harga tidak menghitung ulang order lama. Penerimaan fisik dicatat di Stock. Hindari menghitung pembelian stok dan konsumsi bahan dua kali. Simulasi dikecualikan dari laporan penjualan. Periksa resep dan harga kosong sebelum membaca profit.
5. **Tip** — Terpisah dari kas bisnis dan profit. Dibagi per cabang per hari ke karyawan unik yang check-in. Tanpa absensi, tunggu koreksi. Pembayaran mulai tanggal 1 bulan berikutnya per orang. Transfer pertama mengunci bagian hari terkait. Cek penyaluran manual lama agar tidak dibayar dua kali.
6. **Payroll dan izin** — employee/workforce.py, employee/models.py dan employee/urls.py. Staf mengajukan izin di /employee/leave/, peninjauan di /employee/leave/dashboard/ sesuai akses outlet. Payroll bulanan di /employee/payrolls/. Gaji dasar menurut durasi shift. Bonus per absensi memakai jumlah cup Served pada tanggal check-in WIB dan cabang yang sama. Sampai 80 cup bonus nol. Di atas 80 cup rumusnya Rp30.000 + Rp1.000 × (cup − 80). Contoh 81 cup memberi Rp31.000. Payroll tersimpan tidak dihitung ulang. Periksa potensi dua shift orang yang sama sebelum mengubah aturan. Penandaan bayar payroll tidak otomatis membuat pengeluaran Finance.
7. **Founder dan layar lama** — core/founder_tools.py menyediakan pengelolaan menu dan karyawan di /pos/kelola/. core/founder_updates.py mengelola posting Founder. Layar legacy dipertahankan di templates/legacy/. Cek shooties_pos/urls.py untuk rute aktif. Bedakan arsip dan template yang dirender.

## Menjalankan dan melanjutkan

Untuk mesin baru ikuti setup preview pada bagian F System.md dengan branch saat ini. Siapkan SQLite lokal terpisah. Jangan kirim .env, database demo, gambar nota, key atau password ke Git. Perintah berikut untuk PowerShell dari root repo setelah setup preview.

```powershell
$env:PYTHONPATH = (Resolve-Path .venv).Path
$env:DJANGO_SETTINGS_MODULE = 'shooties_preview_settings'
.\.venv\Scripts\python manage.py check
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py test
.\.venv\Scripts\python manage.py runserver 127.0.0.1:8765
```

- Verifikasi migrasi termasuk analytics 0004, core 0004, employee 0002 dan sales 0010 (menyatukan dua migrasi sales 0009: DOKU dan snapshot HPP). Backup sebelum migrasi produksi. Jalankan collectstatic saat deploy. Jangan timpa data lama. Demo cabang UI dan Demo HPP berbeda. Data lokal tidak otomatis ikut Git.
- Prioritas berikutnya untuk dibahas adalah uji transaksi DOKU sungguhan dan setelan produksinya, pemulihan akun lewat email terverifikasi dengan Resend, kelengkapan resep per outlet dan audit izin. Kode DOKU Checkout dengan webhook bertanda tangan sudah digabung dari `main` (System.md D8) dan aktif hanya bila kunci DOKU terisi. Jangan anggap pembayaran produksi sudah aktif. Status kunci dan transaksi produksi belum diverifikasi. Jangan mengubah aturan bisnis atau deploy tanpa persetujuan.
- Saat menerima perubahan, catat tujuan, role, alur, aturan gagal, dampak data lama, tes dan batasan. Cek tampilan HP dan desktop. Perbarui dokumen bersama kode. Untuk perubahan lintas fitur, uji transaksi dari awal sampai laporan termasuk pembatalan, duplikasi dan pembatasan outlet.
