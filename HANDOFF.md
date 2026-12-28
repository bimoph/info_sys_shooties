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
6. **Payroll dan izin** — `employee/attendance.py` (absen), `employee/days.py` (hari kerja), `employee/workforce.py` (payroll dan izin). Satu shift per orang per hari. Blendist memakai akunnya sendiri yang terhubung ke `Employee.user`. Lupa absen pulang diisi lewat notes, lalu diterima atau dicabut di payroll. Payroll memakai centang per hari: dicentang berarti gaji harian penuh ditambah bonus, tidak dicentang berarti tidak dibayar. Senin sampai Sabtu yang ada absennya tercentang otomatis. Minggu dan hari di Manage → Holidays tidak. Sampai 80 cup bonus nol. Di atas 80 cup rumusnya Rp30.000 + Rp1.000 × (cup − 80). Contoh 81 cup memberi Rp31.000. Payroll tersimpan tidak dihitung ulang. Tandai dibayar membuat satu pengeluaran gaji di Finance per outlet tempat hari itu dikerjakan. Centang "Sudah dicatat manual" bila gajinya sudah ada di Finance.
7. **Founder dan layar lama** — Menu founder: Home, Analytics, Sales & Stock, Finance, Manage, Web V1 (`core/navigation.py`). `core/manage.py` berisi delapan bagian Manage dan Create reset link di `/pos/kelola/`. `core/founder_updates.py` mengelola Home dan posting Founder. `core/founder_tools.py` dan `core/web_v1.py` hanya untuk Web V1. Seluruh web lama berjalan di `/pos/legacy/web/` dengan template asli dari commit `f4ac322` di `templates/legacy/v1/`.
8. **Hapus berarti sembunyikan** — Cabang, karyawan, pelanggan, menu, add-on, bahan dan metode bayar memakai `core/softdelete.py`. `objects` hanya data aktif, `all_objects` termasuk yang dihapus. Laporan dan riwayat harus memakai `all_objects` agar nama lama tetap tampil. Akun dinonaktifkan. Pesanan dibatalkan dengan alasan, dan `Order.objects` tidak memuat pesanan batal.
9. **Saldo kas dan catatan lama** — `analytics.finance.balance` menghitung dari saldo awal yang diisi Bimo. `analytics/imports.py` mengimpor CSV catatan lama. Baris impor masuk laporan bulan lama dan tidak mengubah saldo kas. `Entry.store` hanya boleh kosong untuk baris impor.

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

- Verifikasi migrasi termasuk analytics 0005, core 0006, customers 0005, employee 0004, inventory 0005 dan sales 0011. Sales 0011 mengisi harga add-on lama dengan harga saat migrasi dijalankan dan menandainya sebagai perkiraan. Backup sebelum migrasi produksi. Jalankan collectstatic saat deploy. Jangan timpa data lama. Demo cabang UI dan Demo HPP berbeda. Data lokal tidak otomatis ikut Git.
- Prioritas berikutnya untuk dibahas adalah uji transaksi DOKU sungguhan dan setelan produksinya, setup Meta untuk reset password lewat WhatsApp, kelengkapan resep per outlet dan audit izin. Kode DOKU Checkout dengan webhook bertanda tangan sudah digabung dari `main` (System.md D8) dan aktif hanya bila kunci DOKU terisi. Jangan anggap pembayaran produksi sudah aktif. Status kunci dan transaksi produksi belum diverifikasi. Jangan mengubah aturan bisnis atau deploy tanpa persetujuan.
- Saat menerima perubahan, catat tujuan, role, alur, aturan gagal, dampak data lama, tes dan batasan. Cek tampilan HP dan desktop. Perbarui dokumen bersama kode. Untuk perubahan lintas fitur, uji transaksi dari awal sampai laporan termasuk pembatalan, duplikasi dan pembatasan outlet.

## Prioritas versi UAT

Disepakati Faris pada 27 Desember 2026. Target: versi pertama siap dicoba founder lain, UAT pekan berikutnya, lalu go live pada minggu pertama atau kedua Januari 2027. Detail dibahas satu per satu bersama Faris. **Jangan mulai koding sebuah prioritas sebelum status detailnya "Disepakati".** Status itu hanya diberikan setelah usulan agent dijawab dan Faris menyatakan tidak ada tambahan lagi.

| No | Prioritas | Cakupan | Poin QA terkait | Status detail |
| --- | --- | --- | --- | --- |
| P-1 | Lupa password | Member lewat WhatsApp. Blendist dan founder lewat bantuan founder. Pemilik akun selalu mengisi password-nya sendiri. | 1 | Selesai dikoding 27 Des 2026, menunggu dicek Faris |
| P-2 | Keuangan | Pencatatan dan tampilan keuangan. | - | Selesai dikoding 27 Des 2026, menunggu dicek Faris |
| P-3 | Absen Blendist | Alur absen, termasuk absen ganda dan check-out ulang. Termasuk halaman Employee untuk Blendist dan payroll dengan centang per hari. Foto absen perlu penyimpanan yang bertahan. | 9 | Selesai dikoding 27 Des 2026, menunggu dicek Faris. Penyimpanan foto ikut P-7 |
| P-4 | Halaman kelola founder | Mengelola data tanpa Django Admin, dengan tampilan yang mudah untuk founder nonprogrammer. Termasuk tombol **Create reset link** dari P-1. Usulan versi pertama: akun, pelanggan, karyawan, menu, add-on, hari libur, cabang, dan metode pembayaran. | 13 (sebagian) | Selesai dikoding 27 Des 2026, menunggu dicek Faris |
| P-5 | UI/UX semua tampilan | Member, Blendist, dan founder. Termasuk menyederhanakan menu founder yang terlalu banyak. Usulan: mulai dari antrean Blendist dan layar yang dipakai saat UAT. | 3, 12 | Selesai dikoding 27 Des 2026, menunggu dicek Faris |
| P-6 | Pembenahan data | Stok antar cabang, hapus menu, dan celah kasir. Agent mengerjakan logikanya, Faris mengecek hasilnya. | 6, 7, 8 | Selesai dikoding 27 Des 2026, menunggu dicek Faris |
| P-7 | Server UAT | Alamat yang bisa dibuka founder dari HP, database terpisah dari produksi, setelan aman, dan penyimpanan foto. | 11 (sebagian) | Belum dibahas |

**Hasil coding 27 Desember 2026.** Semua P-1 sampai P-6 sudah ada di working tree dan belum di-commit. 133 tes lulus di Python 3.12, `makemigrations --check` bersih, dan semua halaman dibuka dengan empat role tanpa error. Tampilan dicek di browser pada 1366, 1180, 820, 390 dan 360 px.

Pilihan agent yang perlu dilihat Faris saat UAT:

- Notes lupa absen yang belum dicek dianggap diterima saat payroll disimpan. Halamannya memberi peringatan dan meminta konfirmasi dulu.
- Payroll yang sudah ditandai dibayar tidak bisa dibatalkan dari Finance. Belum ada tombol untuk membatalkan pembayaran payroll.
- Hari dibayar tanpa absen dibebankan ke outlet yang paling banyak dikerjakan orang itu pada payroll tersebut.
- Impor hanya menerima nominal positif. Baris negatif ditandai untuk diperbaiki. Cash Flow tidak diimpor.
- Pada bulan lama, pembelian stok dari impor dihitung sebagai biaya karena HPP per cup belum ada.
- Kategori lama ditebak dari namanya dan bisa diganti sekaligus di pratinjau. Yang tidak dikenali masuk Operasional lain.
- Saldo awal bisa dikoreksi Bimo, dan perubahannya tercatat.
- Home berisi penjualan, cup, pesanan dan absensi hari ini per outlet, serta daftar yang menunggu founder.

Belum diuji: kamera di HP sungguhan, berbagi reset link lewat WhatsApp, impor memakai file asli Bimo, dan migrasi pada PostgreSQL.

**Detail P-1, tautan reset dari founder (disepakati 27 Desember 2026):**

- Letaknya di halaman kelola founder (P-4), pada bagian akun. Tidak ada halaman reset terpisah, jadi bagian ini dikerjakan bersama P-4.
- Founder membuka daftar akun, lalu menekan tombol **Create reset link** (nama tombol memakai bahasa Inggris). Tautannya disalin atau dibagikan lewat WhatsApp founder sendiri. Aplikasi tidak mengirim pesan.
- Berlaku untuk akun Blendist, founder, dan member. Untuk member, kirim hanya ke nomor HP yang terdaftar di akun itu. Alur WhatsApp otomatis tetap menjadi jalur utama member setelah Meta siap.
- Pemilik akun mengisi password-nya sendiri. Founder tidak pernah menentukan atau melihat password orang lain.
- Tautan berlaku 24 jam dan sekali pakai. Membuat tautan baru langsung mematikan tautan lama untuk akun itu, supaya tautan yang bocor bisa dibatalkan. Password lama berlaku sampai yang baru dibuat, lalu semua sesi lama keluar.
- Aplikasi mencatat pembuat tautan, akun tujuan, dan waktunya. Tautannya sendiri tidak dicatat.
- Akun superuser hanya bisa direset oleh superuser. Pembatasan ini diperiksa di server.

**Detail P-2, keuangan (disepakati 27 Desember 2026):**

Poin bertanda "Usulan" adalah rancangan agent yang belum dijawab khusus oleh Faris. Pakai sebagai arah awal dan tunjukkan hasilnya saat UAT.

- [Disetujui] **Saldo kas.** Bimo mengisi saldo awal dan tanggal mulainya sekali. Aplikasi menghitung uang Shooties sekarang dari saldo awal, ditambah kas masuk dan dikurangi kas keluar sejak tanggal itu. Mengikuti aturan kas yang ada: talangan mengurangi kas saat diganti, tip tidak dihitung, simulasi dikecualikan.
- [Disetujui] **Gaji otomatis.** Payroll yang ditandai dibayar langsung tercatat sekali sebagai uang keluar kategori gaji. Menggantikan aturan lama bahwa payroll tidak otomatis masuk Finance. Payroll lama tidak dicatat ulang otomatis, dan gaji yang sudah dicatat manual tidak boleh terhitung dua kali.
- [Disetujui] **Unduh laporan.** Tombol di halaman arus kas mengunduh data satu bulan dalam CSV yang bisa dibuka di Excel.

- [Permintaan Faris, disetujui] **Impor catatan lama.** Keuangan tercatat di Google Sheet, contohnya dimulai April 2025, dan mau dimasukkan ke sistem tanpa diketik satu per satu. Disetujui: versi pertama lewat unggah CSV, belum ada sambungan langsung ke Google Sheet.
  - Usulan alur: unggah CSV → cocokkan kolom → pratinjau dengan baris bermasalah ditandai → simpan. Satu impor bisa dibatalkan sekaligus, dan file yang sama tidak bisa masuk dua kali.
  - Contoh dari Faris (27 Des 2026) berisi tiga catatan. Ini menggantikan jawaban sebelumnya bahwa isinya hanya pengeluaran:
    - Fixed Cost: `Date, Category, Description, Amount (IDR), Store`
    - Variable Cost: `Date, Category, Description, Amount (IDR)`, tanpa Store
    - Revenue: `Date, Description, Amount (IDR)`, tanpa Store. Description berisi metode bayar (QRIS, Cash), jadi satu tanggal bisa punya beberapa baris.
  - Format: tanggal bulan/hari/tahun; nominal seperti `Rp5,000,000` (koma pemisah ribuan), kadang angka polos tanpa Rp, dan bisa negatif di Cash Flow.
  - Cash Flow adalah rekap per periode dari ketiga catatan itu ditambah modal awal. Usulan: jangan diimpor sebagai transaksi supaya tidak dobel, pakai untuk mencocokkan total hasil impor. Modal awal dicatat sekali. Hitungan saldo berjalannya sudah dicek dan cocok. Tanggal periode terakhir sama dengan periode sebelumnya, kemungkinan salah ketik.
  - Usulan: kategori lama (misalnya Store Renovation, Supplies, RND) dipetakan ke kategori aplikasi saat impor.
  - Usulan: pratinjau menandai hari yang penjualannya sudah ada di aplikasi supaya pendapatan tidak dobel.
  - [Disetujui] Catatan lama tidak memuat siapa yang menalangi, dan itu tidak perlu dilengkapi. Baris impor tidak membuat talangan atau tagihan ke founder. Pencatatan talangan dimulai saat pindah ke sistem baru.
  - [Disetujui] Sejak tanggal pindah, semua transaksi baru dicatat di sistem baru. Tanggal pindahnya belum ditentukan.
  - [Disetujui] Baris tidak lengkap tetap masuk dengan tanda "Perlu dilengkapi", karena catatan lama tidak seragam. Outlet yang tidak tertulis tidak ditebak: uangnya dihitung di total Shooties, tetapi belum masuk laporan outlet sampai founder melengkapinya. Hanya baris tanpa tanggal atau nominal yang harus diperbaiki sebelum disimpan.
  - [Permintaan Faris] Semua baris impor harus bisa diedit, baik di pratinjau maupun setelah disimpan.
    - [Disetujui] Ketiga founder boleh mengedit baris impor, dan riwayat perubahannya tersimpan. Entri biasa tetap mengikuti aturan sekarang, yaitu hanya pencatatnya.
    - Catatan teknis outlet: `Entry.store` saat ini wajib diisi, jadi perlu cara menyimpan entri tanpa outlet, dan laporan per outlet harus ikut disesuaikan.
  - Usulan: impor hanya untuk transaksi sebelum tanggal pindah, dan saldo awal kas diisi per tanggal itu. Baris impor tampil di laporan bulan lama tetapi tidak mengubah saldo kas, karena sudah termasuk dalam saldo awal.
  - File keuangan asli tidak boleh masuk Git.

**Detail P-3, absen Blendist dan payroll (disepakati 27 Desember 2026):**

Poin bertanda "Usulan" adalah rancangan agent yang belum dijawab khusus oleh Faris. Pakai sebagai arah awal dan tunjukkan hasilnya saat UAT.

- [Keputusan Faris] Halaman Leave menampilkan izin yang menunggu di atas dan riwayat izin yang sudah ditinjau di bawahnya, tanpa filter status. Riwayat memuat nama peninjau dan jamnya, dan keputusan bisa dibatalkan (Undo) sehingga izin kembali menunggu.
- [Keputusan Faris] Absen hanya lewat kamera yang langsung menyala, tanpa upload. Perlu HTTPS, jadi server UAT harus memakai alamat HTTPS.
- [Disetujui] Satu Blendist hanya boleh satu shift per hari. Absen masuk kedua di hari yang sama ditolak, sehingga gaji dan bonus tidak dobel.
- [Permintaan Faris] Kalau lupa absen pulang, Blendist bisa menulis notes sendiri. Usulan agent agar founder atau manager yang mengisi jamnya tidak dipakai.
  - [Permintaan Faris] Notes ditaruh di absen hari yang lupa itu, dan Blendist mencantumkan sendiri jam pulangnya.
  - [Permintaan Faris] Founder memvalidasi saat perhitungan payroll: diterima kalau memang lupa, atau dicabut kalau mencurigakan. Jadi absen dengan notes harus terlihat jelas di halaman payroll sebelum payroll disimpan.
  - [Permintaan Faris] Semua ini harus bisa diaudit. Usulan isi riwayat: jam yang ditulis, alasan, waktu notes dibuat, siapa founder yang memvalidasi, dan keputusannya. Notes yang dicabut tetap tersimpan.
  - [Disetujui] Secara default, hari dengan notes dihitung sebagai hari kerja memakai jam yang ditulis Blendist. Kalau mencurigakan, founder mencabut jam itu dan mengisi jam yang benar. Gajinya tidak otomatis nol.
  - Usulan: absen tanpa jam pulang dan tanpa notes ditandai di halaman payroll supaya tidak terlewat.
- [Permintaan Faris] Blendist punya tampilan kalender berisi hari masuk, jam masuk, dan jam pulangnya.
  - Kondisi sekarang: belum ada kalender. Role cashier hanya melihat absen hari ini di outletnya, dan nama karyawan dipilih dari daftar saat absen. Akun login (`User`) belum terhubung ke `Employee`, jadi keduanya perlu dihubungkan dulu.
  - Usulan: notes lupa absen pulang ditulis dengan menekan harinya di kalender.
  - [Disetujui] Setiap Blendist login memakai akun sendiri. Absen otomatis atas nama pemilik akun, tanpa memilih nama dari daftar, dan kalendernya hanya menampilkan absen miliknya.
  - Dampak ke P-4: membuat karyawan di halaman Manage perlu sekaligus membuat atau menghubungkan akun loginnya. Karyawan lama perlu dihubungkan ke akunnya.
- [Permintaan Faris] Blendist bisa melihat ringkasan bulan berjalan miliknya sendiri di halaman absen.
  - Usulan isi: jumlah hari masuk, total jam kerja, jumlah izin, dan bonus.
  - [Disetujui] Nominal gajinya ikut ditampilkan, dengan label "Perkiraan" sampai payroll disimpan founder. Blendist hanya bisa melihat miliknya sendiri, dan ini diperiksa di server.
- [Permintaan Faris] Susunan halaman absen Blendist, dirancang untuk HP karena mereka absen dari HP:
  - Letaknya di halaman Employee pada tampilan Blendist, dengan dua tab: **Absen** dan **Ringkasan**. Tab Absen (check-in) selalu terbuka pertama.
  - Tab Ringkasan berisi ringkasan bulan berjalan, kalender hari masuk dan izin, lalu daftar per hari (jam masuk dan jam pulang). Kalender ditaruh di tab ini atas keputusan Faris.
  - Tab Absen berisi tombol absen masuk atau pulang.
  - Menekan satu hari di daftar membuka pop-up detail berisi foto bukti absen. Usulan: menekan hari di kalender membuka pop-up yang sama.
  - Usulan isi pop-up lainnya: outlet, jam kerja terhadap 9 jam, notes, dan tombol tulis notes bila lupa absen pulang.
  - Foto bukti bergantung pada penyimpanan foto yang bertahan (P-7).
- [Permintaan Faris] Blendist mengajukan izin dari halaman absen.
  - Kondisi sekarang: pengajuan izin sudah ada di halaman terpisah `/employee/leave/`, dan Manager atau Founder menyetujuinya di `/employee/leave/dashboard/`. Pakai model dan aturan yang sudah ada, cukup gabungkan ke halaman absen.
  - [Permintaan Faris] Izin otomatis muncul sebagai notes di payroll karyawan itu.
  - Usulan: notes izin di payroll hanya informasi (tanggal, jenis, alasan, status) dan tidak mengubah gaji. Sekarang hari tanpa absen memang tidak dibayar.
  - Usulan: izin tampil di kalender Blendist beserta statusnya (Menunggu, Disetujui, Ditolak).
- [Permintaan Faris] Saat menyiapkan payroll, founder bisa mengecek dan mengedit setiap hari kerja karyawan. Contoh: izin setengah hari tetap dihitung masuk, atau sudah mengajukan izin tetapi ternyata masuk.
  - [Permintaan Faris] Bentuknya centang per hari: dicentang berarti dibayar, tidak dicentang berarti tidak dibayar. Usulan pilihan Penuh, Setengah hari, dan Tidak masuk tidak dipakai.
  - Usulan: halaman payroll menampilkan daftar hari per karyawan berisi absen, izin, dan notes. Hari dengan absen, termasuk yang memakai notes lupa absen pulang, tercentang otomatis. Hari izin tanpa absen tidak tercentang.
  - [Permintaan Faris] Hari kerja adalah Senin sampai Sabtu. Hari Minggu secara default tidak dicentang, jadi tidak dibayar.
  - [Permintaan Faris] Tanggal merah ditandai di payroll dan secara default tidak dibayar, sama seperti hari Minggu.
  - [Permintaan Faris] Pengaturan hari Minggu dan tanggal merah bisa diedit founder di Manage (P-4).
  - Usulan: daftar tanggal merah disimpan per tahun, karena ditetapkan pemerintah tiap tahun dan bisa berubah. Cuti bersama tidak otomatis dianggap tanggal merah.
  - Usulan: kalau ada yang absen di hari Minggu atau tanggal merah, harinya tetap tampil dengan tanda, dan founder bisa mencentangnya.
  - [Disetujui] Hari yang dicentang dibayar gaji harian penuh, berapa pun jam kerjanya. Ini menggantikan aturan lama menurut jam (9 jam penuh, 8,5 jam dikurangi Rp10.000, 5 jam setengah, di bawah itu nol). Bonus cup tidak berubah.
  - [Permintaan Faris] Jam kerja tetap ditampilkan terhadap 9 jam, misalnya "2 jam / 9 jam" atau "1 jam 30 menit / 9 jam". Hari yang pendek tidak perlu diberi tanda.
  - Payroll yang sudah tersimpan tidak dihitung ulang.
  - Usulan: perubahan dilakukan sebelum payroll disimpan, dengan nilai lama, nilai baru, pelaku, dan alasan tercatat. Payroll yang sudah tersimpan tetap terkunci sesuai QA poin 9.
- Usulan: salah absen dikoreksi oleh founder atau manager, dengan riwayat perubahan sesuai QA poin 9.

**Detail P-4, halaman Manage (disepakati 27 Desember 2026):**

Poin bertanda "Usulan" adalah rancangan agent yang belum dijawab khusus oleh Faris. Pakai sebagai arah awal dan tunjukkan hasilnya saat UAT.

- Sudah diputuskan dari bahasan lain: akun dengan tombol Create reset link (P-1), akun login Blendist terhubung ke data karyawan (P-3), serta pengaturan hari Minggu dan tanggal merah (P-3).
- Usulan isi versi pertama: Accounts, Employees, Customers, Menu, dan Holidays.
- [Permintaan Faris] Tambah bagian cabang. Usulan nama: **Branches**.
  - Usulan isi: tambah cabang, serta edit nama, nama tampilan, dan alamat.
  - [Disetujui] Cabang tidak bisa dihapus, hanya ditutup, supaya riwayatnya aman. Di kode sekarang, menghapus `Store` ikut menghapus order, absensi, dan bahan cabang itu (CASCADE). Status tutup belum ada di model, jadi perlu kolom baru.
- [Permintaan Faris] Tambah bagian **Payment Methods**.
  - Usulan isi: tambah, ubah nama, dan aktif/nonaktifkan (`is_active` sudah ada).
  - Catatan teknis: kode mengenali **QRIS** dan **Shooties Passport** dari namanya, jadi nama keduanya dikunci di halaman ini. Mengubahnya bisa merusak checkout member dan hitungan kas. Menambah metode di sini hanya untuk pencatatan, bukan menyambungkan pembayaran baru.
- [Permintaan Faris] Tambah bagian **Add-ons**.
  - Usulan isi: nama, harga, menu yang memakainya, dan aktif/nonaktif. Modelnya (`AddOn`) sudah ada.
  - Catatan teknis: peringkat add-on di Analytics lama (`analytics/views.py`) menghitung pendapatan dari harga add-on saat ini, jadi mengubah harga ikut mengubah angka lama.
- [Disetujui] Harga dicatat di setiap transaksi saat terjual, untuk add-on dan juga smoothie. Harga baru hanya berlaku untuk penjualan berikutnya, dan laporan lama memakai harga waktu itu. Kerjakan ini sebelum harga add-on bisa diedit di Manage.
  - Kondisi smoothie sekarang: total order sudah tersimpan dan laporan memakai total itu, jadi angka penjualan lama aman. Harga per smoothie di order POS (`OrderItem`) belum tersimpan, sedangkan di checkout member (`MemberCheckoutItem.unit_price`) sudah.
  - Catatan teknis: tambah kolom harga di `OrderItem` dan `OrderItemAddOn`, isi saat order dibuat, lalu ubah peringkat add-on supaya memakai harga itu.
  - Usulan data lama: harga jual lama tidak pernah tersimpan. Add-on lama diisi harga yang berlaku saat migrasi dijalankan, sehingga angkanya berhenti berubah, dan ditandai sebagai perkiraan agar sejalan dengan QA poin 7. Harga smoothie lama dibiarkan kosong, tidak ditebak.
- [Permintaan Faris] Semua penghapusan data memakai soft delete: data disembunyikan dari pemakaian sehari-hari, tetapi tetap tersimpan di database.
  - Usulan cakupan awal: cabang, karyawan, pelanggan, menu, add-on, metode pembayaran, bahan, dan akun (akun memakai `is_active` bawaan Django, sehingga tidak bisa login). Transaksi keuangan tetap memakai pembatalan (`voided_at`) yang sudah ada.
  - Usulan: simpan siapa yang menghapus dan kapan. Laporan dan transaksi lama tetap menampilkan nama data yang sudah dihapus.
  - Catatan teknis: tombol hapus lama, termasuk di Django Admin, juga harus mengikuti aturan ini. Terkait P-6 tentang hapus menu.
  - [Disetujui] Ketiga founder boleh menghapus dan memulihkan data, dan pelakunya tercatat. Akun superuser tetap hanya bisa diubah oleh superuser, sama seperti di P-1.

**Detail P-5, UI/UX (disepakati 27 Desember 2026):**

Pedoman desain lengkap ada di bagian Prinsip UI/UX. Poin bertanda "Usulan" adalah rancangan agent yang belum dijawab khusus oleh Faris.

- Masalah dari Faris: menu founder terlalu banyak dan membingungkan, yaitu Home, Analytics, Finance, HPP, Payroll, Customer, Sales, Stock, Kelola Shooties, dan Tampilan Lama.
- Menu baru ada lima, ditambah Tampilan Lama sebagai menu keenam. Lima menu utama memakai bahasa Inggris: **Home**, **Analytics**, **Sales & Stock**, **Finance**, dan **Manage**.
- [Disetujui] Isi menu: Home berisi ringkasan hari ini. Analytics berisi grafik dan laporan penjualan. Sales & Stock berisi Sales dan Stock. Finance berisi Cash flow, transaksi, transfer, dan HPP. [Keputusan Faris] Employee berisi Payroll, Attendance, dan Leave, terpisah dari Finance. Manage berisi delapan bagian dari P-4: Accounts, Employees, Customers, Menu, Add-ons, Holidays, Branches, dan Payment Methods.
- Usulan tampilan HP: keenam menu langsung ada di navigasi bawah yang menempel di layar, tanpa tombol Lainnya. Navigasi ini menggantikan menu atas, jadi hanya ada satu navigasi. Cek keterbacaan enam label di layar 360 px. Di desktop, menu tetap di posisi biasa. Tombol Keluar pindah ke profil.
- [Keputusan Faris] Tampilan Lama tidak boleh dikeluarkan dari menu. Founder harus tetap bisa membukanya dari menu.
  - [Keputusan Faris] Tampilan Lama menjadi menu keenam, di urutan terakhir.
  - [Keputusan Faris] Namanya di menu diganti menjadi **Web V1**.
- [Disetujui] Urutan merapikan tampilan: Blendist dulu, mulai dari layar antrean, lalu founder.
- [Keputusan Faris] UI/UX member tidak diubah dulu. Perapian spacing member (QA poin 3) dan halaman lupa password sudah dikerjakan sebelum keputusan ini.
  - [Disetujui, pengecualian untuk versi UAT] Bar kecil di halaman pesan member berisi jumlah cup, total, dan tombol Checkout. Muncul di atas navigasi setelah ada menu dipilih, dan tidak menutupi isi halaman. Alasannya, di layar 390 px tombol sekarang ada 1.723 px dari atas.
  - Saran untuk nanti, belum disetujui: menu yang belum tersedia dibuat lebih ringkas, karena di data demo 3 dari 5 menu memakai kartu penuh padahal tidak bisa dipesan.
- [Disetujui] Semua tampilan mengikuti gaya halaman member: oranye Shooties dengan latar terang, serta warna, font, tombol, dan jarak yang sama. Acuannya `templates/members/base.html`.
- [Keputusan Faris] Tampilan founder boleh memakai bahasa Inggris, terutama untuk nama menu, judul, dan istilah yang terdengar aneh dalam bahasa Indonesia.
  - Usulan: menu, judul, tombol, dan label data founder memakai bahasa Inggris. Penjelasan dan pesan error tetap bahasa Indonesia yang sederhana. Tampilan Blendist dan member tetap bahasa Indonesia.
- [Keputusan Faris] Perangkat utama tiap tampilan:
  - Antrean Blendist: tablet, dipakai mendatar (landscape).
    - Usulan susunan: kolom pesanan yang sedang dibuat dan yang sudah siap berdampingan, dengan tombol besar.
  - Absen Blendist: HP, tetapi harus tetap baik di tablet.
  - Founder: laptop 50%, iPad 30%, HP 20%. Rancang untuk laptop dulu, lalu pastikan nyaman di iPad dan HP.
    - Pengecualian: menambah transaksi Finance sebagian besar dilakukan di HP, jadi form ini dirancang untuk HP dulu.
    - Usulan: tombol tambah transaksi mudah dijangkau jempol, nominal memakai keypad angka, foto nota langsung dari kamera, dan tanggal hari ini serta outlet terakhir sudah terisi.
  - Member: HP.
- [Disetujui] Antrean Blendist: pesanan baru muncul sendiri dalam maksimal 10 detik dengan tanda "baru" dan bunyi yang bisa dimatikan. Kriteria lengkap ada di QA poin 12.

**Detail P-6, pembenahan data (disepakati 27 Desember 2026):**

- [Disetujui] Pesanan tidak bisa dihapus, hanya dibatalkan. Sebelum Ready, Blendist boleh membatalkan dan wajib menulis alasan. Setelah Ready, hanya Manager atau Founder. Stok dan stamp dikembalikan sekali. Kriteria lengkap ada di QA poin 8.
- [Keputusan Faris] Pesanan online yang sudah dibayar tidak bisa dibatalkan, baik oleh member maupun Blendist. Jadi aturan pembatalan Blendist sebelum Ready berlaku untuk pesanan kasir.
  - Usulan: kalau outlet benar-benar tidak bisa membuatnya, hanya founder yang menangani, karena uangnya harus dikembalikan.
- [Permintaan Faris] Blendist bisa menutup sementara pesanan online (halaman member) untuk cabangnya sendiri saat outlet ramai, supaya tidak keteteran.
  - [Permintaan Faris] Satu tombol di bagian atas layar antrean untuk menutup, dan tombol yang sama untuk membuka lagi.
  - Usulan: status online yang sedang tutup selalu terlihat jelas di layar antrean supaya tidak lupa dibuka. Member melihat bahwa cabang sedang tidak menerima pesanan online. Kasir di outlet tetap bisa mencatat pesanan.
  - Usulan: pesanan yang sudah dibayar, atau yang sedang dalam waktu pembayaran, tetap diproses. Penutupan hanya menahan checkout baru, dan diperiksa di server.
  - Usulan: pelaku dan waktu buka/tutup tercatat.
  - [Permintaan Faris] Buat tampilan member saat online tutup. Ini juga pengecualian dari keputusan UI/UX member tidak diubah dulu.
    - [Permintaan Faris] Member diberi tahu bahwa online tutup karena sedang ramai pesanan, diminta menunggu sebentar, dan diberi perkiraan sekitar 10 menit.
    - Usulan teks di atas menu: "Lagi ramai pesanan nih, jadi pesanan online tutup sebentar. Tunggu ya, coba lagi sekitar 10 menit lagi."
    - Usulan: 10 menit adalah perkiraan, bukan hitung mundur. Kalau setelah 10 menit masih tutup, teksnya menjadi "Outlet masih ramai. Tunggu sebentar lagi ya."
    - [Disetujui] Blendist diingatkan untuk membuka lagi setelah 10 menit, walaupun antrean belum sepi.
    - Usulan: menu dan harga tetap bisa dilihat, tetapi tombol tambah dan Checkout nonaktif. Isi keranjang tidak hilang.
    - [Keputusan Faris] Jangan menyarankan cabang lain. Saat ini belum ada cabang lain, dan kalaupun nanti ada, jaraknya kemungkinan jauh.
    - Usulan: kalau outlet tutup saat member sedang di ringkasan, tampilkan pesan yang sama sebelum pembayaran dimulai. Saat outlet buka lagi, halaman ikut terbuka tanpa dimuat ulang.
  - [Disetujui] Besoknya pesanan online otomatis terbuka lagi.
  - [Permintaan Faris] Saat online tutup dan antrean tinggal satu pesanan atau kosong, layar antrean memberi notifikasi yang menyarankan untuk membuka lagi. Aplikasi tidak membukanya sendiri di hari yang sama.
  - Usulan: yang dihitung adalah pesanan yang belum Ready di cabang itu. Notifikasinya berisi tombol **Buka lagi** dan **Nanti**. Kalau Nanti dipilih, muncul lagi paling cepat 10 menit kemudian.

**Wajib sebelum go live, di luar versi UAT:** poin QA 2, 5, 10, 13, dan sisa 11. Kunci sandbox DOKU dan akun Meta bergantung pada pihak luar, jadi mulai diurus lebih awal.

## Prinsip UI/UX

**Keputusan Faris tentang tampilan, 27 Desember 2026. Aturan ini didahulukan dari usulan lain di dokumen ini:**

- Web V1 dibiarkan persis seperti aslinya. Jangan mengubah `templates/legacy/`.
- [Keputusan Faris] Aturan tampilan yang diberikan untuk Blendist berlaku juga untuk Founder, dan sebaliknya. Web V1 tetap pengecualian.
- [Keputusan Faris] Navbar memakai ikon di sebelah teks di semua ukuran layar dan semua akun.
- Pakai komponen yang sudah ada sebelum membuat yang baru. Navbar semua akun staff adalah satu file, `templates/navbar.html`, dengan menu dari `core/navigation.py`.
- Gaya layar Blendist mengikuti tampilan member, dengan susunan layar lama. Komponennya ada di `templates/staff_parts.html`.
- [Keputusan Faris] Tabel dipakai untuk daftar yang isinya kira-kira 10 baris ke atas, seperti Pesanan dan Finance. Home tidak memakai tabel.
- [Keputusan Faris] Urutan navbar Blendist sama dengan Home: Home, Pesanan, Absen, Stok, Pelanggan. Banner Home Blendist sudah disukai. Isinya sapaan, judul, tanggal dan jam server, lalu nama cabang. Jangan diubah lagi tanpa permintaan.
- [Keputusan Faris] Tabel diberi border, dan baris judulnya harus tampak beda dari isinya. Gayanya di `templates/staff_parts.html`.
- [Keputusan Faris] Ikon Ready satu centang dan Served dua centang. Lonceng putih saat bunyi nyala, latar oranye dengan ikon putih saat dimatikan.
- [Keputusan Faris] Satu kolom berisi satu jenis data. Kolom Nama di antrean hanya nama. Jam ambil punya kolom sendiri, dan pesanan yang dibuat Blendist ditulis Langsung.
- [Keputusan Faris] Jumlah cup yang harus dibuat tampil sebagai card per menu di atas tabel Pending.
- [Keputusan Faris] Warna tombol mengikuti kepentingannya. Oranye penuh hanya untuk aksi utama layar (Pesanan baru), oranye muda `#ffb55e` untuk Served karena itu langkah terakhir, putih bergaris oranye untuk Ready, garis oranye untuk ajakan di notifikasi, putih untuk sisanya.
- [Keputusan Faris] Tiap bagian halaman founder (punya judul sendiri) duduk di card putih (`panel`, atau `section` di `founder/base.html`) supaya batasnya jelas. Card tidak dipakai untuk tiap baris isi.
- [Keputusan Faris] Satu sel berisi satu nilai. Nilai kedua mendapat kolom sendiri atau dipindah ke rincian.
- [Keputusan Faris] Finance tidak punya halaman menu sendiri. Urutan tab: Cash flow, Add transaction, Transfers, Import, HPP. Tombol di Cash flow tanpa ikon.
- [Keputusan Faris] Payroll berupa daftar satu baris per bulan dan karyawan. Tampilan awalnya semua bulan sejak Januari, termasuk yang belum ada datanya, lalu bisa difilter per bulan.
- [Keputusan Faris] Stok dan HPP diurutkan per bagian: Buah (mangga, stroberi, pisang), Bubuk (coklat, creamer, vanilla, oat, protein, gula), Cairan (yogurt, air, es batu), Kemasan (packaging, sedotan). Bahan lain masuk Lainnya. Letak gula dan es batu masih usulan. Urutannya di `PARTS`, `inventory/counting.py`.
- [Keputusan Faris] Angka stok ditampilkan dalam kg dan liter, bukan gram dan ml. Resep tetap gram dan ml.
- [Keputusan Faris] Halaman Update stok menekankan pengisian saat mau tutup, baik tutup setengah hari maupun akhir hari. Salah tulis dibetulkan dengan mengisi ulang bahan yang salah, sampai 7 hari ke belakang.
- [Keputusan Faris] Stok diisi sekali sehari saat mau tutup, dan yang ditulis hanya sisa akhirnya, tanpa tambah atau kurang. Tombol Tambah stok disembunyikan. Riwayat stok berupa tabel harian, dan harinya ditekan untuk melihat sisa bahan. Es batu tidak diisi otomatis.
- [Keputusan Faris] Nominal di Cash flow cukup dibedakan warna: hijau untuk masuk, merah untuk keluar, tanpa tulisan.
- [Keputusan Faris] Di layar founder dan manager, judul, menu, card, kolom, dan label memakai bahasa Inggris. Kalimat penjelas boleh bahasa Indonesia. Halaman yang dipakai bersama Blendist memakai `{% say 'Stok' %}` dan `{% when tanggal "j M" %}` dari `core/templatetags/staff.py`. Blendist tetap bahasa Indonesia.
- [Keputusan Faris] Akun manager dibuat mirip founder, tetapi tanpa Finance. Menunya Home, Analytics, Sales & Stock, Employee, dan Customers, hanya untuk cabangnya. Analytics manager berisi penjualan tanpa biaya, HPP, dan profit. Manager tetap boleh menandai gaji sudah dibayar untuk cabangnya, dan itu tercatat di Finance.
- [Keputusan Faris] Founder memegang semua cabang. Halaman founder dibuka dengan semua cabang, lalu bisa disaring per cabang lewat dropdown. Logikanya di `core/branches.py`. Web V1 tidak ikut berubah.
- [Keputusan Faris] Home founder: banner seperti Home Blendist dengan tanggal dan jam server yang berjalan (WIB), lalu Today dan Needs attention (dengan shortcut Add transaction), lalu Shooties Update dan Shooties Gallery. Founder bisa upload foto ke galeri, dan foto hanya terlihat oleh founder.
- [Keputusan Faris] Analytics founder berisi Profit (`/analytics/`) dan Sales (`/analytics/sales/`, `analytics/sales_report.py`). Sales memuat grafik harian penjualan dan cup, pie menu dan metode bayar, jam ramai, add-on, dan tabel harian. Total Sales harus sama dengan Profit. Manager hanya punya Sales dan Operations.
- [Keputusan Faris] Membuka dan menutup pesanan online di Queue selalu lewat dialog konfirmasi.
- [Keputusan Faris] Riwayat pesanan member menampilkan 10 pesanan per halaman.
- [Keputusan Faris] Tiap status di riwayat pesanan member punya warna sendiri (`MemberCheckout.status_color`). Notifikasi tutup di member memakai gaya peringatan staff (`msg_style.html`), pesan ramai ditambah gambar cup minta maaf.
- [Keputusan Faris] Profit dibagi dua bagian berurutan: **Yearly view** dengan keterangan tahun, lalu **Monthly view** dengan keterangan bulan. Keterangannya tidak tebal.
- [Keputusan Faris] Rata-rata dan median penjualan di Analytics tidak menghitung hari atau bulan tanpa penjualan.
- [Keputusan Faris] Filter langsung berlaku saat dipilih, tanpa tombol Apply atau Show. Pakai atribut `data-auto` pada form (skripnya di `founder/base.html`).
- Grafik selalu punya label sumbu dan tooltip, dan angka pembanding sejajar dalam kolom. Pakai `founder/bars.html`, `founder/pie.html`, dan `founder/rank.html`.
- [Keputusan Faris] Analytics memakai filter tahun dan bulan, dengan pilihan setahun penuh. Labelnya cukup Profit, Revenue, dan Cost.
- Jangan menambah warna cokelat. Warna diambil dari logo: oranye `#f28f3b`, merah `#ae3040`, hijau `#9ccc3c`. Tombol utama founder memakai gradasi oranye yang sama dengan member.
- Tombol dan judul penting memakai ikon dari satu set, `{% icon 'nama' %}` di `core/templatetags/staff.py`.
- Notifikasi memakai kelas `msg`: ikon, judul tebal, penjelasan, lalu satu tombol. Acuannya gambar Dribbble dari Faris.
- [Keputusan Faris] Khusus founder, Ready dan Served di Queue ada di menu titik tiga supaya tidak kepencet. Blendist dan manager tetap memakai tombol langsung.
- Antrean hanya berisi tombol yang diminta. Riwayat dibuka dari submenu manager dan founder.
- [Keputusan Faris] Verifikasi QRIS manual dihapus dari semua layar dan logika. Pembayaran member semuanya lewat DOKU. Pembayaran DOKU yang gagal menjadi pesanan hanya muncul di Needs attention saat ada.
- Sebelum versi ini dipasang di server, pastikan tidak ada pembayaran member lama yang masih menunggu verifikasi, dan kunci DOKU produksi sudah terisi. Tanpa kunci, member tidak bisa membayar online.
- Kalau arah desain belum jelas, minta referensi ke Faris dulu.

Pedoman dari Faris (27 Desember 2026) untuk setiap fitur yang dikembangkan.

1. **User-first design.** Desain mengikuti kebutuhan dan alur kerja user, bukan struktur database atau kemudahan coding.
2. **Simplicity & cognitive load.** Kurangi informasi, pilihan, dan langkah yang tidak perlu. Tampilkan yang paling relevan dulu, dan buka detail tambahan secara bertahap (progressive disclosure).
3. **Visual hierarchy.** Yang paling penting langsung terlihat lewat ukuran, weight, warna, spacing, dan posisi. Setiap halaman punya satu primary action yang jelas.
4. **Consistency.** Satu design system untuk typography, warna, spacing, button, input, card, icon, dan navigasi. Pakai ulang komponen yang ada sebelum membuat yang baru.
5. **Recognition over recall.** User tidak perlu menghafal atau menebak fungsi tombol. Label jelas, familiar, dan sesuai konteks.
6. **Feedback & system status.** Setiap action punya feedback. Siapkan loading, success, error, empty, dan disabled state.
7. **Error prevention.** Validasi yang informatif, konfirmasi untuk tindakan berisiko, dan undo jika memungkinkan.
8. **Mobile-first & accessibility.** Nyaman dengan satu tangan, mudah dibaca, tombol mudah ditekan, kontras memadai, dan tidak mengandalkan warna saja.
9. **Efficiency.** Minimalkan klik dan input untuk aktivitas yang sering dilakukan. Jangan minta data yang sudah tersedia.
10. **Aesthetic & minimalist design.** Whitespace, alignment rapi, dan warna yang terarah. Hindari dekorasi, shadow, border, atau animasi tanpa fungsi. Clean, modern, dan sesuai brand Shooties.
11. **Context-aware design.** Founder butuh insight dan kontrol bisnis. Blendist butuh kecepatan dan kejelasan saat bekerja. Customer butuh flow yang intuitif. Jangan paksa ketiganya memakai interface yang sama.

**Usability principles:**

- **Fitts's Law:** action penting mudah dijangkau dan ditekan, khususnya di HP.
- **Bigger Hit Areas:** area sentuh tombol dan icon diperbesar, termasuk label yang terkait.
- **Hick's Law:** batasi jumlah pilihan yang muncul sekaligus.
- **Miller's Law:** kelompokkan informasi menjadi bagian kecil yang mudah dipahami.
- **Doherty Threshold:** utamakan respons cepat, dan beri feedback langsung jika proses butuh waktu.
- **Postel's Law:** toleransi variasi format input yang valid tanpa mengorbankan validasi dan keamanan.
- **Jakob's Law:** pakai pola interaksi yang sudah familiar.
- **Frequency of Use:** utamakan akses ke fitur yang paling sering dipakai.

**Animation principles:**

- **Squash & Stretch:** efek tekan yang halus agar tombol terasa responsif.
- **Anticipation:** petunjuk sebelum sebuah perubahan terjadi.
- **Staging:** motion mengarahkan fokus user.
- **Pose to Pose:** transisi antara state yang jelas.
- **Follow Through:** sedikit gerakan lanjutan yang natural.
- **Slow In & Slow Out:** easing agar transisi tidak kaku.
- **Arcs:** lintasan gerak natural jika relevan.
- **Secondary Action:** micro-interaction yang mendukung aksi utama.
- **Timing:** interaksi singkat, snappy, dan konsisten.
- **Exaggeration:** tekankan feedback penting tanpa berlebihan.
- **Solid Drawing:** jaga proporsi, kedalaman, dan perspektif visual.
- **Appeal:** interface terasa menarik dan berkarakter brand.

Animasi dipakai secara selektif, tanpa mengorbankan kecepatan, accessibility (termasuk reduced motion), keterbacaan, atau konsistensi. Untuk POS, absensi, dan finance, utamakan fungsi dan clarity. Micro-interaction yang lebih playful hanya untuk tampilan customer.

**Aturan kerja:**

- Review UI dan user flow yang ada sebelum mengubahnya.
- Pertahankan semua fungsi yang sudah ada. Kerjakan hanya fitur yang sedang dibahas.
- Jangan redesign halaman lain atau menambah scope tanpa persetujuan Faris.
- Kalau ada keputusan desain yang perlu diambil Faris, jelaskan trade-off dengan sederhana, tanyakan satu hal saja, lalu tunggu jawabannya.
- Setelah implementasi, periksa apakah user bisa menyelesaikan tujuan utamanya tanpa kebingungan.

**Aturan anti-slop:** Bekerja sebagai senior product designer dan design engineer. Shooties harus terasa dirancang manusia dengan sengaja, bukan aplikasi generik buatan AI.

1. **Design with purpose.** Pahami tugas user sebelum memilih layout. Setiap elemen punya alasan fungsional.
2. **Jaga brand dan design system Shooties.** Pakai ulang warna, typography, spacing, dan komponennya. Jangan membuat identitas visual baru tanpa perlu.
3. **Hindari gaya AI generik:** gradient dekoratif, card yang terlalu membulat, glassmorphism, badge yang tidak perlu, icon acak, layout berulang, shadow berlebihan, dan animasi tanpa arti.
4. **Jangan masukkan semuanya ke dalam card.** Susun informasi dengan whitespace, alignment, typography, dan garis pemisah tipis.
5. **Hierarchy jelas.** Informasi utama dan action utama langsung dikenali. Warna dipakai dengan tujuan, bukan hiasan.
6. **Konsisten tapi tidak monoton.** Layout dan kepadatan informasi mengikuti tujuan halaman. Dashboard finance tidak boleh terlihat seperti landing page marketing.
7. **Micro-interaction yang bermakna.** Tombol langsung merespons, transisi natural, setiap action memberi feedback, dan setelan reduced motion dihormati.
8. **Utamakan usability:** teks mudah dibaca, kontras memadai, area sentuh lega, navigasi intuitif, dan responsif di HP.
9. **Teks UI singkat, natural, dan spesifik.** Hindari kalimat marketing generik, judul yang tidak perlu, dan penjelasan berulang.
10. **Kritik desain sendiri sebelum selesai.** Cari elemen yang tidak perlu, spacing tidak konsisten, hierarchy lemah, dan pola yang terlihat seperti template. Sederhanakan dulu sebelum menambah.

Karakter tiap tampilan:

- **Customer:** ramah, playful, dan mudah.
- **Blendist:** cepat, praktis, dan jelas saat jam sibuk.
- **Founder:** profesional, berbasis data, membantu mengambil keputusan, dan mudah dipindai.

**Alur kerja anti-ui-slop:** Faris meminta skill [anti-ui-slop](https://buildwithclaude.com/skill/anti-ui-slop) dipakai untuk UI/UX. Skill ini belum dipasang, tetapi alurnya dipakai langsung:

1. Baca layar, konteks, dan komponen yang ada. Tentukan user utama, action utama, isi, dan batasannya.
2. Untuk perombakan besar, tulis design contract singkat dulu. Perbaikan kecil tetap kecil.
3. Pakai label dan data nyata Shooties. Jangan mengarang angka, aktivitas, testimoni, atau tombol untuk mengisi ruang.
4. Lengkapi semua state, termasuk tampilan untuk role yang tidak punya akses.
5. Buka hasilnya di ukuran perangkat utama, lalu perbaiki yang terpotong, bertumpuk, atau tidak berfungsi sebelum dinyatakan selesai.

Layanan referensi UIZZE yang disebut di skill itu berbayar dan tidak dipakai.

**Penerapan bersama keputusan P-5:** gaya oranye member menyamakan warna, font, tombol, dan jarak, sedangkan susunan layar mengikuti kebutuhan tiap role (poin 11). Perangkat utama tiap tampilan ada di P-5. Semua layar tetap harus bisa dipakai di HP (poin 8).

## Daftar QA bersama

Dimulai Faris pada 19 Desember 2026 untuk di-QA bareng-bareng. Setiap poin ditulis supaya bisa langsung dikerjakan AI agent.

**Aturan untuk agent:** kerjakan satu poin per perubahan. Baca bagian terkait di System.md lebih dulu. Bagian **Keputusan** harus dijawab founder sebelum koding, jangan ditebak. Semua kriteria sukses harus terbukti, lalu jalankan `check` dan seluruh tes (baseline 73 lulus di Python 3.12). Founder yang mencentang poin setelah QA bersama.

**Prioritas (usulan audit):** Urutan kerja saat ini mengikuti [Prioritas versi UAT](#prioritas-versi-uat). P1 dikerjakan sebelum aplikasi dipakai luas, P2 sesudahnya, P3 bisa menyusul. Poin 5 sampai 14 berasal dari audit kode pada commit `f4ac322`. Poin 5 sampai 10 dibuktikan lewat tes lokal, kecuali bagian yang ditandai "dari kode". Produksi belum diperiksa.

| No | Poin | Prioritas | Status |
| --- | --- | --- | --- |
| 1 | Lupa password member | P2 | Kode sudah dibuat, menunggu setup Meta dan QA |
| 2 | Pembayaran DOKU | P1 | Kode ada, menunggu kunci sandbox |
| 3 | Spacing tampilan Member | P3 | Sudah dirapikan, menunggu QA |
| 4 | Petunjuk password berbahasa Inggris | P3 | Belum dikerjakan |
| 5 | Akun member bisa diambil alih | P1 | Belum dikerjakan, menunggu keputusan |
| 6 | Penjualan memotong stok cabang lain | P1 | Belum dikerjakan |
| 7 | Hapus menu merusak riwayat pesanan | P1 | Belum dikerjakan |
| 8 | Celah kasir: hapus order, Passport, order kosong | P1 | Belum dikerjakan, menunggu keputusan |
| 9 | Absensi ganda dan check-out ulang | P1 | Belum dikerjakan |
| 10 | Batas percobaan login | P2 | Belum dikerjakan |
| 11 | Setelan keamanan dan data lama di Git | P1 | Belum dikerjakan, menunggu keputusan |
| 12 | Antrean Blendist tidak diperbarui otomatis | P2 | Belum dikerjakan |
| 13 | Privasi dan akses data pelanggan | P2 | Belum dikerjakan, menunggu keputusan |
| 14 | Pencarian nomor HP | P3 | Belum dikerjakan |

### 1. [ ] Lupa password member

- **Masalah awal:** Member yang lupa password tidak bisa memulihkan akun sendiri.
- **Cara yang dipilih Faris (19 Desember 2026):** member mengirim pesan WhatsApp yang sudah terisi ke nomor Shooties. Shooties tidak mengirim pesan apa pun.
- **Alur:** Lupa password → masukkan nomor HP → Buka WhatsApp → tekan Kirim → kembali ke halaman → buat password baru → halaman masuk dengan pesan "Password berhasil diganti" → masuk dengan password baru [Keputusan Faris, 27 Desember 2026: tidak login otomatis]. Detail teknis ada di System.md D2.
- **Lokasi kode:** `customers/password_reset.py` (alur), `customers/whatsapp.py` (webhook), `customers/models.py` (`PasswordReset`), `templates/members/password_reset.html`, `customers/test_password_reset.py`. Migrasi: customers 0004.
- **Status:** alur lolos tes otomatis dan dicoba dengan WhatsApp sungguhan memakai nomor uji Meta. Nomor produksi belum ada.
- **Setup oleh founder, belum dikerjakan:**
  0. [Keputusan Faris, 27 Desember 2026] Uji coba memakai app Meta AppShooties (app baru, menggantikan rencana memakai FarisLab), dengan nomor uji gratis dari Meta. Untuk produksi Faris cenderung memakai nomor baru khusus reset password, karena nomor Shooties masih aktif di aplikasi WhatsApp dan ditolak Meta saat didaftarkan. Pindah nomor cukup mengganti setelan `WHATSAPP_`. Pesan WhatsApp sungguhan dari HP sudah berhasil lewat ngrok pada 27 Desember 2026. Akun WhatsApp nomornya harus dihubungkan ke app Meta lewat `POST /<WABA_ID>/subscribed_apps`; tanpa itu webhook terverifikasi tetapi pesan tidak pernah dikirim.
  1. Siapkan nomor khusus Shooties dan akun Meta Business. Sebelum memakai nomor yang aktif di aplikasi WhatsApp Business, cek syarat pemindahannya di Meta.
  2. Buat aplikasi di Meta for Developers, tambahkan WhatsApp, lalu daftarkan nomornya.
  3. Isi environment server: `WHATSAPP_NUMBER` (format 628…), `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, dan `WHATSAPP_VERIFY_TOKEN` (teks acak buatan sendiri). Jangan simpan di Git.
  4. Deploy dan jalankan migrasi setelah disetujui.
  5. Daftarkan webhook `https://<domain>/webhooks/whatsapp/` dengan verify token yang sama, lalu aktifkan `messages`.
  6. Cek biaya dan syarat terbaru di halaman resmi Meta.
- **Kriteria sukses, sudah dibuktikan tes otomatis:**
  - [x] Tautan "Lupa password?" ada di halaman masuk. Password baru berfungsi dan yang lama ditolak.
  - [x] Stamp dan profil tetap sama. Sesi di perangkat lain keluar.
  - [x] Kode sekali pakai, berlaku 15 menit, dan maksimal 5 permintaan per nomor dalam 15 menit.
  - [x] Pesan dari nomor lain dan webhook tanpa signature Meta yang sah ditolak.
  - [x] Hanya browser yang meminta kode yang bisa membuat password baru.
  - [x] Nomor terdaftar dan tidak terdaftar mendapat halaman yang sama sebelum nomornya terbukti.
  - [x] Akun staff dan founder tidak bisa diubah lewat alur ini.
- **Kriteria sukses, masih perlu QA bersama:**
  - [ ] Tombol membuka WhatsApp di Android dan iPhone dengan pesan terisi, dan member tidak perlu mengetik.
  - [ ] Setelah pesan terkirim, halaman lanjut otomatis dalam beberapa detik saat dibuka kembali.
  - [ ] Pesan dari nomor WhatsApp yang berbeda tidak melanjutkan reset.
  - [ ] Pengguna WhatsApp yang memakai username tetap bisa reset. Nomornya mungkin tidak dikirim Meta. Kalau begitu, pesannya diabaikan dan perlu bantuan Blendist.
  - [ ] Tidak ada tagihan pesan keluar di akun Meta.
- **Risiko yang tersisa:** Penipu bisa meminta kode untuk nomor korban, lalu membujuk korban mengirim pesan itu. Pesannya sudah berisi peringatan. Pencegahan yang lebih kuat adalah membalas dengan tautan reset, tetapi balasan bisa berbayar.
- **Belum termasuk:** celah pendaftaran profil lama di poin 5. Cara pembuktian nomor yang sama bisa dipakai ulang di sana.

### 2. [ ] Pembayaran DOKU

- **Masalah:** Pembayaran QRIS DOKU belum pernah dicoba dari awal sampai akhir di lokal. Kunci `DOKU_CLIENT_ID` dan `DOKU_SECRET_KEY` belum terisi, sehingga demo memakai QRIS simulasi.
- **Tujuan:** Terbukti bahwa pembayaran DOKU membuat tepat satu order, dan kasus gagal ditangani dengan benar.
- **Kondisi sekarang:** Kode dan tes otomatis sudah ada. Tes memakai respons tiruan, jadi koneksi ke DOKU belum terbukti. Detail ada di System.md D8.
- **Lokasi kode:** `sales/doku.py`, `sales/doku_views.py`, `sales/services.py` (`settle_gateway_payment`, `complete_member_checkout`), `customers/member_views.py`, `sales/test_doku.py`.
- **Yang dibutuhkan dari founder:** kunci **sandbox** DOKU, diisi sendiri lewat environment lokal dan tidak masuk Git. Pastikan `DOKU_ENV=sandbox`.
- **Persiapan:** Notifikasi DOKU perlu URL publik HTTPS ke `/payments/doku/notify/`. Di lokal pakai tunnel (ngrok tidak didukung DOKU) atau tombol cek pembayaran. Notifikasi otomatis tetap harus diuji minimal sekali lewat URL publik.
- **Kriteria sukses:**
  - [ ] Tombol Bayar dengan QRIS membuka halaman sandbox DOKU dengan nominal yang sama, termasuk tip.
  - [ ] Setelah dibayar, order muncul sekali di antrean Blendist tanpa verifikasi manual.
  - [ ] Stok dan stamp berubah sekali sesuai pesanan. Order berlabel Simulasi.
  - [ ] Notifikasi yang sama dikirim dua kali tidak membuat order ganda.
  - [ ] Notifikasi dengan signature salah ditolak dengan 401 dan tidak mengubah data.
  - [ ] Tidak dibayar selama 5 menit: pesanan ditutup, tanpa order dan tanpa stamp.
  - [ ] Nominal berbeda, terlambat, atau masuk setelah dibatalkan: tidak membuat order dan muncul di Needs attention pada Home founder.
  - [ ] DOKU tidak bisa dihubungi: member melihat pesan dan bisa mencoba lagi.
  - [ ] Hasil setiap skenario, termasuk nomor invoice sandbox, dicatat di bagian ini.
- **Di luar cakupan:** kunci produksi, transaksi uang sungguhan, dan deploy. Semuanya perlu persetujuan founder secara terpisah.

### 3. [ ] Spacing tampilan Member

- **Masalah:** Jarak, tepi, dan sudut elemen tidak konsisten. Contoh di Home sebelum diperbaiki: kartu 16 px dari tepi, promo 27 px, navigasi bawah 10 px. Sekitar separuh nilai jarak di luar kelipatan 4.
- **Standar yang dipakai:** jarak 4, 8, 12, 16, 24, 32 px. Sudut 8 px untuk elemen kecil, 12 px untuk tombol dan input, 20 px untuk kartu. Tepi layar HP 16 px. Isi kartu 16 px di HP dan 24 px mulai lebar 480 px lewat `--card-space`. Pengecualian: ruang 56 px di bawah kartu oranye dan geser 40 px, supaya kartu promo menumpuk.
- **Yang sudah dikerjakan:** jarak di semua halaman Member, Passport, dan pendaftaran Passport diseragamkan. Hanya gaya tampilan yang berubah, alur dan teks tetap.
- **Lokasi kode:** `templates/members/` (variabel di `nav_style.html`), `templates/customers/member_profile.html`, `templates/customers/register.html`.
- **Kriteria sukses:**
  - [ ] Di HP, kartu dan navigasi bawah sejajar 16 px dari tepi kiri dan kanan. Promo masuk 16 px lagi, sejajar dengan isi kartu oranye.
  - [ ] Jarak antar kartu dan antar bagian di Home sama, yaitu 16 px.
  - [ ] Tidak ada geser ke samping pada lebar 320, 390, dan 1280 px.
  - [ ] Tombol jumlah cup minimal 44 × 44 px.
  - [ ] Navigasi bawah tidak menutupi tombol terakhir ketika halaman digulir sampai bawah.
  - [ ] Founder menyetujui tampilan Home, ringkasan, pembayaran, riwayat, Passport, profil, masuk, dan daftar di HP sungguhan.

### 4. [ ] Petunjuk password berbahasa Inggris

- **Masalah:** Aturan password di `/member/daftar/` dan form ubah password di `/member/profil/` memakai teks bawaan Django berbahasa Inggris, misalnya "Your password must contain at least 8 characters."
- **Tujuan:** Semua label, petunjuk, dan pesan error password untuk member memakai Bahasa Indonesia.
- **Penyebab:** `LANGUAGE_CODE = "en-us"` di `shooties_pos/settings.py`.
- **Lokasi kode:** `shooties_pos/settings.py`, `customers/forms.py`, `customers/member_views.py`, `templates/members/account.html`.
- **Saran:** coba `LANGUAGE_CODE = "id"`. Pengaturan ini berlaku untuk seluruh aplikasi, jadi periksa format angka, tanggal, dan input nominal di POS dan Finance. Kalau ada yang berubah, pakai `translation.override("id")` khusus di form member, seperti di `customers/password_reset.py`.
- **Kriteria sukses:**
  - [ ] Petunjuk password dan label konfirmasi password tampil dalam Bahasa Indonesia di halaman daftar dan ubah password.
  - [ ] Pesan error berbahasa Indonesia untuk password terlalu pendek, terlalu umum, hanya angka, dan konfirmasi berbeda.
  - [ ] Pesan salah nomor atau password di halaman masuk berbahasa Indonesia.
  - [ ] Aturan keamanan password tidak berubah, minimal 8 karakter.
  - [ ] Format rupiah, tanggal, dan input angka di POS, Finance, dan Analytics tetap sama.
- **Perlu dikonfirmasi:** Teks Inggris juga ada di halaman Passport, pendaftaran Passport (`/register/`), dan tombol demo "I already paid". Tanyakan ke founder apakah ikut diterjemahkan.

### 5. [ ] Akun member bisa diambil alih

- **Masalah:** Siapa pun yang tahu nomor HP pelanggan tanpa akun bisa membuka profil Passport, menekan daftar, lalu membuat password. Stamp dan riwayat ikut berpindah. Nama, total belanja, dan jumlah pesanan juga terlihat.
- **Tujuan:** Profil lama hanya bisa diklaim oleh orang yang terbukti sebagai pemilik nomor.
- **Lokasi kode:** `customers/views.py` (`member_profile`, `passport_claim`, `signup_token`), `customers/member_views.py` (`signup`), `templates/customers/member_profile.html`.
- **Keputusan:** cara membuktikan pemilik nomor, sama dengan poin 1. Usulan: pakai ulang verifikasi WhatsApp dari poin 1, dengan Blendist sebagai cadangan. Putuskan juga apakah cek stamp tanpa login tetap ada.
- **Kriteria sukses:**
  - [ ] Tahu nomor HP saja tidak cukup untuk membuat password atau mengklaim cup gratis.
  - [ ] Halaman publik tidak menampilkan nama, total belanja, riwayat, atau token pendaftaran.
  - [ ] Nomor terdaftar dan tidak terdaftar menghasilkan respons publik yang sama.
  - [ ] Pemilik asli bisa mengklaim profil, dengan stamp dan riwayat utuh.
  - [ ] Bukti kepemilikan sekali pakai, kedaluwarsa, dan percobaannya dibatasi.
  - [ ] Member yang sudah punya akun tidak terdampak.
  - [ ] Ada tes untuk percobaan ambil alih dan klaim yang sah.

### 6. [ ] Penjualan memotong stok cabang lain

**Status:** sudah dikoding dan lulus tes otomatis 27 Des 2026. Menunggu dicek bersama.

- **Masalah:** Satu menu bisa punya resep dengan bahan dari beberapa cabang. Menjual satu cup di cabang A mengurangi stok A dan B. Pembatalan order mengembalikan stok dengan cara yang sama.
- **Tujuan:** Transaksi hanya mengubah stok cabang tempat order dibuat.
- **Lokasi kode:** `sales/services.py` (`deduct_recipe_stock`, `complete_member_checkout`), `sales/views.py` (`create_order`, `delete_order`), `inventory/models.py` (`SmoothieIngredient`).
- **Saran:** saring resep menurut `ingredient__store` milik order, untuk pemotongan dan pengembalian. Pengembalian memakai `F()` supaya aman dari perubahan bersamaan.
- **Kriteria sukses:**
  - [ ] Penjualan POS, QRIS member, dan Passport di cabang A tidak mengubah stok cabang B.
  - [ ] Pembatalan mengembalikan stok cabang A tepat sebesar yang dipotong.
  - [ ] Catatan stok (`StockEntry`) hanya dibuat untuk cabang order.
  - [ ] Cabang tanpa resep lengkap tidak memotong cabang lain, dan kekurangannya terlihat oleh Founder atau Manager.
  - [ ] Stok lama tidak diubah otomatis. Selisihnya dikoreksi lewat hitung fisik.
  - [ ] Ada tes dua cabang untuk ketiga jalur penjualan dan pembatalan.

### 7. [ ] Hapus menu merusak riwayat pesanan

**Status:** sudah dikoding dan lulus tes otomatis 27 Des 2026. Menunggu dicek bersama.

- **Masalah:** Menghapus menu ikut menghapus item di order POS lama karena `OrderItem.smoothie` memakai `CASCADE`. Order tetap ada tanpa isi, sehingga jumlah cup, bonus, dan HPP berubah. Add-on memakai aturan yang sama (dari kode).
- **Tujuan:** Menu bisa berhenti dijual tanpa mengubah transaksi lama.
- **Lokasi kode:** `sales/models.py` (`OrderItem`, `OrderItemAddOn`), `inventory/views.py` (`smoothie_menu_delete`), `core/founder_tools.py`.
- **Saran:** ganti ke `PROTECT` dan sediakan tindakan arsip atau berhenti jual. Simpan nama dan harga jual di item saat order dibuat.
- **Kriteria sukses:**
  - [ ] Menu yang pernah dijual tidak bisa dihapus dari jalur mana pun, termasuk Django Admin.
  - [ ] Menu bisa diarsipkan, lalu hilang dari POS dan halaman member.
  - [ ] Jumlah cup, omzet, HPP, dan bonus tanggal lama sama sebelum dan sesudah diarsipkan.
  - [ ] Mengubah nama atau harga menu tidak mengubah order lama.
  - [ ] Migrasi mempertahankan semua data. Order lama tanpa harga tersimpan ditandai, tidak diisi tebakan.
  - [ ] Ada tes untuk menu, add-on, dan laporan.

### 8. [ ] Celah kasir: hapus order, Passport, dan order kosong

**Status:** sudah dikoding dan lulus tes otomatis 27 Des 2026. Menunggu dicek bersama.

- **Masalah:**
  - Blendist bisa menghapus order POS secara permanen tanpa alasan atau jejak, dan stamp pelanggan tidak ditarik.
  - Pembayaran Shooties Passport diterima tanpa kartu pelanggan yang valid.
  - Keranjang kosong tetap membuat order Rp0.
  - `create_order` mencetak isi form, termasuk nomor HP, ke log.
- **Tujuan:** Setiap order dan pembatalan sah, punya isi, dan bisa ditelusuri.
- **Lokasi kode:** `sales/views.py` (`create_order`, `delete_order`), `sales/models.py`, `templates/sales/orders.html`, `customers/models.py` (`Passport`).
- **Keputusan (disetujui Faris, P-6):** Blendist boleh membatalkan sebelum order Ready dengan alasan. Sesudahnya hanya Manager atau Founder.
- **Kriteria sukses:**
  - [ ] Order dibatalkan, bukan dihapus. Pelaku, waktu, dan alasan tersimpan.
  - [ ] Order batal tidak dihitung di omzet, jumlah cup, bonus, dan HPP.
  - [ ] Stok kembali sekali dan stamp dari order itu ditarik sekali.
  - [ ] Passport ditolak tanpa kode klaim yang sah milik pelanggan terkait. Kode tidak bisa dipakai dua kali.
  - [ ] Keranjang kosong atau tanpa item sah ditolak dengan pesan jelas, tanpa order baru.
  - [ ] Data pelanggan tidak muncul di log.
  - [ ] Ada tes hak akses per role dan cabang.

### 9. [ ] Absensi ganda dan check-out ulang

**Status:** sudah dikoding dan lulus tes otomatis 27 Des 2026. Menunggu dicek bersama.

- **Masalah:** Karyawan yang sama bisa check-in dua kali sekaligus. Check-out bisa diulang, sehingga jam kerja dan gaji bertambah. Dalam tes, gaji berubah dari Rp0 menjadi Rp100.000.
- **Tujuan:** Satu shift dihitung sekali dan tidak berubah tanpa koreksi yang tercatat.
- **Lokasi kode:** `employee/views.py` (`check_in`, `check_out`), `employee/models.py`, `employee/workforce.py`.
- **Catatan aturan:** Pertahankan rumus bonus mulai cup ke-81 dan pembagian tip. Satu orang hanya boleh satu shift per hari (keputusan Faris, P-3).
- **Kriteria sukses:**
  - [ ] Check-in ditolak bila karyawan masih punya shift terbuka, termasuk saat tombol ditekan dua kali bersamaan.
  - [ ] Check-out kedua ditolak. Jam dan gaji tetap.
  - [ ] Koreksi hanya oleh Manager atau Founder, dengan nilai lama, nilai baru, pelaku, dan alasan tersimpan.
  - [ ] Payroll yang sudah tersimpan tidak berubah.
  - [ ] Data ganda lama ditampilkan untuk ditinjau, tidak dihapus otomatis.
  - [ ] Ada tes untuk check-in ganda, check-out ulang, dan koreksi.

### 10. [ ] Batas percobaan login

- **Masalah:** Password bisa dicoba terus-menerus. Tes 30 kali gagal tidak dibatasi.
- **Lokasi kode:** `shooties_pos/urls.py`, `core/views.py` (`StaffAuthenticationForm`), `customers/member_views.py` (`MemberLoginView`), `shooties_pos/settings.py`.
- **Saran:** simpan hitungan di database atau cache bersama, karena memori server di Vercel tidak bertahan antar proses.
- **Kriteria sukses:**
  - [ ] Setelah 5 kali gagal, login ditahan 15 menit (usulan), untuk staff, member, dan `/admin/`.
  - [ ] Pesan tidak mengungkap apakah akun ada.
  - [ ] Login benar sebelum batas menghapus hitungan.
  - [ ] Staff lain di jaringan outlet yang sama tetap bisa login.
  - [ ] Batas tetap berlaku setelah server dimulai ulang.

### 11. [ ] Setelan keamanan dan data lama di Git

- **Masalah:**
  - `SECRET_KEY` punya nilai cadangan yang lemah, `DEBUG` bawaan aktif, dan `ALLOWED_HOSTS` bisa menerima semua host.
  - Pengalihan HTTPS, HSTS, dan cookie khusus HTTPS belum diatur. `check --deploy` memberi 5 peringatan.
  - `db.sqlite3`, `data.json`, dan foto di `media/` masih terlacak Git beserta riwayatnya.
  - Penyimpanan foto di disk Vercel kemungkinan tidak bertahan (dari kode, belum diuji).
- **Lokasi kode:** `shooties_pos/settings.py`, `vercel.json`, `vercel_build.py`, `.gitignore`.
- **Keputusan:** layanan penyimpanan foto, dan apakah riwayat Git dibersihkan. Pembersihan riwayat memengaruhi semua salinan repo, jadi harus disepakati Bimo, Faris, dan Dije.
- **Kriteria sukses:**
  - [ ] Produksi gagal menyala dengan pesan jelas bila `SECRET_KEY` kosong. `DEBUG` mati secara bawaan dan host dibatasi.
  - [ ] Dengan setelan produksi, `check --deploy` tidak memberi peringatan. HSTS dimulai dengan durasi pendek.
  - [ ] Preview lokal tetap berjalan di HTTP.
  - [ ] Database, ekspor data, dan foto tidak lagi terlacak Git, sedangkan file lokalnya tetap ada.
  - [ ] Password atau kunci yang pernah ada di file tersebut diganti oleh founder.
  - [ ] Foto absensi dan nota tetap ada setelah deploy ulang, dan hanya bisa dibuka role yang berhak.
- **Batasan:** Agent tidak mengubah riwayat Git, kunci produksi, atau deploy tanpa persetujuan founder.

### 12. [ ] Antrean Blendist tidak diperbarui otomatis

**Status:** sudah dikoding dan lulus tes otomatis 27 Des 2026. Menunggu dicek bersama.

- **Masalah:** Pesanan baru tidak muncul di papan order sampai halaman dimuat ulang, sehingga pesanan member bisa terlewat.
- **Lokasi kode:** `templates/sales/orders.html`, `sales/views.py` (`view_order`), `sales/urls.py`.
- **Kriteria sukses:**
  - [ ] Pesanan baru muncul maksimal 10 detik tanpa memuat ulang.
  - [ ] Ada tanda visual untuk pesanan baru. Suara bisa dinyalakan atau dimatikan.
  - [ ] Pembaruan tidak mengganggu tombol yang sedang ditekan atau posisi gulir.
  - [ ] Koneksi terputus terlihat jelas, lalu pulih sendiri.
  - [ ] Blendist hanya menerima pesanan cabangnya.
  - [ ] Jam ambil terlihat dan urutannya membantu Blendist menyiapkan pesanan terdekat.
  - [ ] Nyaman di HP dan tablet.

### 13. [ ] Privasi dan akses data pelanggan

- **Masalah:** Blendist bisa melihat, mengubah, dan menghapus semua pelanggan, termasuk nomor HP pelanggan dari cabang lain. Kebijakan privasi belum ada.
- **Lokasi kode:** `customers/views.py`, `customers/urls.py`, `sales/views.py` (daftar pelanggan di `create_order`), `templates/customers/`, `templates/members/account.html`.
- **Keputusan:** data pelanggan yang boleh dilihat tiap role, dan isi kebijakan privasi. Usulan: Blendist hanya mencari dengan nomor lengkap dan melihat nomor yang disamarkan.
- **Kriteria sukses:**
  - [ ] Blendist tidak bisa membuka daftar semua pelanggan atau menghapus pelanggan, termasuk lewat URL langsung.
  - [ ] Blendist tetap bisa menemukan pelanggan di kasir dan menambah stamp.
  - [ ] Halaman order tidak mengirim seluruh data pelanggan ke browser.
  - [ ] Pelanggan yang punya order tidak bisa dihapus dengan cara yang merusak riwayat.
  - [ ] Halaman kebijakan privasi berbahasa Indonesia tersedia dari halaman daftar, dengan isi yang disetujui founder.
  - [ ] Ada tes akses untuk tiap role.

### 14. [ ] Pencarian nomor HP

- **Masalah:** Pencarian nomor memeriksa pelanggan satu per satu, termasuk saat login, sehingga melambat bila pelanggan bertambah. Nomor `0812…` dan `+62812…` dianggap berbeda, sehingga profil bisa ganda.
- **Lokasi kode:** `customers/utils.py`, `customers/models.py`, `customers/forms.py`, `customers/views.py`.
- **Saran:** simpan nomor dalam satu format di kolom berindeks, lalu cari lewat kolom itu.
- **Kriteria sukses:**
  - [ ] `0812…`, `62812…`, dan `+62812…`, dengan spasi atau tanda hubung, menemukan pelanggan yang sama.
  - [ ] Pencarian memakai satu query berindeks, berapa pun jumlah pelanggan.
  - [ ] Nomor yang sama tidak bisa didaftarkan dua kali.
  - [ ] Migrasi melaporkan nomor ganda lama untuk ditinjau. Stamp dan riwayat tidak digabung otomatis.
  - [ ] Member lama tetap bisa masuk dengan format nomor yang biasa dipakai.
