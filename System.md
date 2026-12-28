# AppShooties

## A. System Summary

AppShooties adalah aplikasi pendukung Shooties Smoothies! yang dibuat pada Mei 2025, oleh Bimo Faris dan Dije. Awalnya memiliki 4 menu andalan: Berry Go!, Jeya's Fav!, Choco Peel! dan Sun Blast!. Sampai saat ini ada menu tambahan VaniLab! dan Choco Berry! Berlokasi di Kantin Dalas FMIPA UI

Harapannya AppShooties, bisa jadi sistem aplikasi yang menunjang dari segi bisnis, bagi Founder (Admin), Blendist (staff) dan TimShooties (member)

| Acuan | Keterangan |
| --- | --- |
| Kode | Branch `faris-2`, dengan commit dasar `b68417d642d4b6e914a62a7745393b84f155b034` dan perubahan checkout member pada checkout kerja. |
| Backend | Python, Django `4.2.26`, Django ORM, autentikasi Django dengan `core.User`, dan Django Admin. Dependensi ada di [`requirements.txt`](requirements.txt). |
| Frontend | HTML yang dirender dengan Django Templates, CSS, dan JavaScript. Chart.js untuk grafik, html5-qrcode untuk scan, QRCode.js untuk membuat QR, dan html2canvas untuk kartu yang bisa dibagikan. Library tersebut dimuat dari CDN. |
| Database dan file | SQLite untuk setup lokal. PostgreSQL via `psycopg2-binary` jika `DEBUG=False` dan `USE_SQLITE=False`. WhiteNoise untuk aset statis dan Pillow untuk dukungan gambar. |
| Deploy dan waktu | [`vercel.json`](vercel.json) memuat konfigurasi Python/WSGI serta perintah `collectstatic` dan `migrate`. Status deployment tidak diperiksa. Zona waktu bisnis di Django adalah `Asia/Jakarta`. |

Dua pintu masuk utama adalah `/` untuk TimShooties dan `/pos/` untuk operasional staf. Saat mencari kode suatu layar, mulai dari URL, ikuti fungsi Python di `views.py`, lalu lihat model yang dipakai dan template HTML yang dirender.

## B. Feature Mapping & Role Access

### Role yang ada di kode

| Nama dalam bisnis | Representasi | Perilaku saat ini |
| --- | --- | --- |
| Founder (Admin) | `core.User.role = admin` | Melihat order hari ini lintas store, mengakses analitik, dan melihat menu pengelolaan di UI. Riwayat order tetap mengikuti store akun. |
| Manager | `core.User.role = manager` | Melihat menu pengelolaan dan bisa membuka analitik. Papan order hari ini mengikuti store akun. |
| Blendist (staff)      | `core.User.role = cashier` | Role bawaan akun staf. Papan order mengikuti store akun, daftar absensi mengikuti store dan hari ini, dan log stok hanya menampilkan penambahan manual. Beberapa tautan disembunyikan di UI. |
| Tim Shooties (member) | `core.User.role = member` dan `customers.Customer.user` | Masuk ke `/member/`, pesan smoothie, bayar QRIS lewat DOKU, dan lihat status sendiri. Akun member tidak punya akses modul staf. |
| Pengunjung | Sesi tanpa login | Bisa membuka halaman depan dan halaman pendaftaran/masuk. Profil Passport lama tanpa akun masih dapat dibuka memakai nomor. Profil yang sudah terhubung memerlukan sesi pemilik akun. |
| Akses Django Admin | Flag `is_active`, `is_staff`, `is_superuser` dan izin model | Masuk `/admin/` memerlukan akun aktif dengan `is_staff=True`. Akses tiap model mengikuti izin Django. Role `admin` dan flag Django ini diatur terpisah. |

**Staf login** di dokumen ini mencakup `admin`, `manager`, dan `cashier`. **Store** berarti outlet yang terhubung ke akun, order, bahan, atau absensi. Filter daftar berdasarkan store hanya berlaku di view yang menerapkannya. Tombol tersembunyi di HTML tidak membatasi akses langsung ke URL.

Nama outlet untuk Tim Shooties memakai `Store.member_name`, yang membaca `display_name` dan memakai `name` jika nama tampilan kosong atau hanya berisi spasi. `display_name` bersifat opsional dan dapat diedit lewat Django Admin → Stores. Nama tampilan digunakan pada pilihan outlet, menu, pembayaran, judul halaman, dan riwayat pesanan member. Migrasi `core.0003_store_display_name` menambahkan kolom dengan nilai awal kosong serta mengisi outlet bernama `UI` menjadi **Kantin FMIPA UI (Dallas)**. Jalankan `python manage.py migrate` saat deploy untuk menerapkannya pada database yang sudah ada. Migrasi mempertahankan ID outlet beserta data dan relasinya.

| Fitur | Kegunaan | Akses yang diterapkan dan tampilan menu | Detail |
| --- | --- | --- | --- |
| Login, dashboard staf, Django Admin | Masuk ke POS dan mengelola data konfigurasi | Login publik, POS untuk staf login, Django Admin mengikuti izin Django. Navigasi umum menampilkan Analytics untuk `admin`/`manager` saat template menerima `role`. Beranda manager juga memuat Analytics, Payroll, dan Leave cabangnya. | [D1](#d1-login-dan-dashboard-staf) |
| Portal member dan Passport | Daftar, lihat riwayat dan stamp, buat QR klaim | Profil dan QR untuk member dengan akun hanya tersedia bagi pemilik akun. Profil lama tanpa akun tetap memakai nomor. Validasi QR di POS memerlukan staf login. | [D2](#d2-portal-member-dan-passport) |
| Order dan pembayaran member | Pilih outlet dan menu, bayar QRIS, pantau pesanan | Member hanya melihat checkout sendiri. Tidak ada verifikasi QRIS manual oleh staff. Blendist menerima order lunas di POS. | [D8](#d8-order-dan-pembayaran-member) |
| Penjualan dan antrean | Buat order, kelola status, lihat riwayat pembayaran | Semua staf login, dibatasi outlet akun di server. Riwayat order hanya A/M. Pembatalan sebelum Ready oleh staf outlet, setelahnya hanya A/M. | [D3](#d3-penjualan-dan-antrean) |
| Inventori, menu, resep, add-on | Kelola stok, menu per outlet, dan resep | Semua staf login pada rute inventori. Tombol kelola bahan/menu dan export CSV disembunyikan untuk `cashier`, tetapi server tetap menerima akses URL terkait. Add-on dikelola founder di Manage. | [D4](#d4-inventori-menu-dan-add-on) |
| Manajemen pelanggan | Kelola profil pelanggan, cek nomor, lihat pengeluaran | Semua staf login. Hapus dan pulihkan hanya founder lewat Manage. Daftar, detail, dan laporan pelanggan tidak dibatasi per store. | [D5](#d5-manajemen-pelanggan) |
| Absensi dan payroll | Catat jam kerja, susun gaji, tandai pembayaran | Blendist hanya melihat dan mengisi absennya sendiri. Payroll hanya A/M, Manager terbatas outlet akun. | [D6](#d6-absensi-dan-payroll) |
| Finance dan profit | Buku kas, talangan, biaya dan profit per cabang | Founder saja, termasuk akses foto bukti | [D9](#d9-finance-founder) |
| Analitik penjualan dan operasional | Lihat cup, nominal penjualan, kecepatan layanan, dan snapshot stok | `admin` dan `manager` saja. Server mengarahkan `cashier` ke halaman 403. | [D7](#d7-analitik) |

## C. Flow System

### Saat ini

1. **Order dan stok.** Staf memilih menu yang tersedia di store akun, jumlah cup, add-on, metode pembayaran, dan member jika ada. Sistem menyimpan order serta itemnya, lalu mengurangi stok bahan sesuai resep dan mencatat mutasinya. Order masuk ke antrean **Pending**, lalu staf dapat memindahkan ke **Ready** dan **Served**.
2. **Order dan Passport.** Untuk transaksi tanpa metode Passport yang terhubung ke pelanggan, jumlah cup menambah stamp sampai 5. Setelah 5 stamp, member dapat membuat QR. Saat staf menggunakan klaim yang valid pada order Passport dengan satu cup, sistem menandai hadiah terpakai dan membuka kartu baru.
3. **Absensi dan gaji.** Blendist absen masuk dan pulang dengan akunnya sendiri, satu shift per hari. Founder/Manager mencentang hari yang dibayar per karyawan per bulan, lalu menyimpan payroll. Hari yang dicentang dibayar gaji harian penuh ditambah bonus untuk **lebih dari 80 cup**. Tandai dibayar mencatat pengeluaran gaji di Finance satu kali.
4. **Order Tim Shooties.** Member memilih outlet dan jumlah cup, lalu membayar QRIS lewat DOKU. Notifikasi DOKU membuat order POS, mutasi stok, dan stamp dalam satu transaksi database. Blendist melanjutkan Pending → Ready → Served.

### Ingin ditambahkan

| Perubahan | Hubungan dengan sistem saat ini |
| --- | --- |
| Setiap order mencatat revenue & cost COGS dari form expense terbaru. | Order sudah menyimpan `total_price`. OrderItem menyimpan HPP per cup saat penjualan. Lihat D10. |
| Menambahkan Expense, untuk bisa mencatat inflow dan outflow kas bisnis. | Pencatatan penjualan dan status pembayaran payroll sudah ada. Finance membaca Sales otomatis dan mencatat uang masuk serta keluar. Gaji tercatat saat payroll ditandai dibayar. |
| Bonus harian Blendist | Berlaku mulai cup ke-81 per cabang per hari. |
| Menambah fitur izin dari sisi staff, dan diapprove oleh Founder (Admin). | Alur izin dan persetujuan akan terhubung dengan absensi. Saat ini absensi mencatat check-in dan check-out. |

## D. Feature Detail

### D1. Login dan dashboard staf

- **Success Criteria** — Staf dapat login, melihat outletnya di dashboard POS, dan membuka modul operasional. Akun dengan izin Django dapat memakai Django Admin untuk mengelola data.
- **Flow & Access** — Buka `/login/`, lalu masuk ke `/pos/` jika tidak ada tujuan `next`. Keluar lewat tombol Logout yang mengirim POST. `/admin/` punya pemeriksaan izin sendiri.
- **Business Rule** — `cashier` adalah role bawaan `User`. Akun bisa dibuat tanpa store, tetapi alur order, menu, stok, dan absensi memakai store akun. Isi store untuk akun demo operasional.
- **Data & Relational** — `User` mewarisi `AbstractUser` dan punya FK opsional ke `Store`. `Store` juga direferensikan oleh order, bahan, absensi, dan menu.
- **Source code** — [`shooties_pos/urls.py`](shooties_pos/urls.py), [`shooties_pos/settings.py`](shooties_pos/settings.py), [`core/views.py`](core/views.py), [`core/models.py`](core/models.py), [`core/decorators.py`](core/decorators.py), [`core/admin.py`](core/admin.py), [`templates/login.html`](templates/login.html), [`templates/core/home.html`](templates/core/home.html), [`templates/base.html`](templates/base.html).
- **Cara verifikasi** — Buka `/pos/` tanpa login dan pastikan diarahkan ke login. Masuk dengan akun demo, cek judul outlet dan menu, lalu logout. Bandingkan akses `/analytics/` menggunakan `admin`, `manager`, dan `cashier`.

### D2. Portal member dan Passport

- **Success Criteria** — TimShooties bisa daftar atau menemukan profil, melihat riwayat dan statistik belanja, melihat progres Passport, dan membuka QR klaim saat kartu penuh.
- **Flow & Access** — `/` menerima nomor telepon, `/register/` membuat profil lama, dan `/<phone>/` menampilkan profil. Jika profil sudah terhubung ke akun member, akses profil dan pembuatan QR dibatasi ke akun pemiliknya. Staf login memindai atau memvalidasi QR dari halaman order.
- **Business Rule** — Pencarian membandingkan digit nomor telepon dengan mengabaikan format. Form registrasi menolak huruf dan meminta minimal tujuh digit. Profil mengambil nomor tersimpan dari URL. Setiap cup pada order non-Passport untuk member mendapat satu stamp hingga maksimal 5, tanpa memindahkan kelebihan stamp ke kartu berikutnya. UUID dibuat saat klaim diminta dan dipakai kembali sampai penukaran. Membuka QR belum menukarkan hadiah. Penukaran menyimpan waktu klaim dan order, lalu membuka kartu baru.
- **Data & Relational** — `Customer` terhubung dengan `Passport` dan `Order`. Profil membaca riwayat order dan item untuk menghitung ringkasan. Menampilkan profil dapat membuat Passport aktif jika belum ada.
- **Source code** — [`customers/views.py`](customers/views.py), [`customers/models.py`](customers/models.py), [`customers/forms.py`](customers/forms.py), [`customers/utils.py`](customers/utils.py), [`templates/customers/member_lookup.html`](templates/customers/member_lookup.html), [`templates/customers/register.html`](templates/customers/register.html), [`templates/customers/member_profile.html`](templates/customers/member_profile.html), dan [`templates/sales/create_order.html`](templates/sales/create_order.html). JavaScript QR dan berbagi kartu berada di template profil.
- **Cara verifikasi** — Cari member demo `080000000001`, cek 3/5 stamp, lalu buat order berbayar 2 cup untuk member itu. Cek QR muncul pada 5/5. Tukarkan melalui POS dengan satu cup, lalu cek riwayat klaim dan kartu baru 0/5.

**Reset password lewat WhatsApp.** Aktif bila `WHATSAPP_NUMBER`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, dan `WHATSAPP_VERIFY_TOKEN` terisi. Kode ada di [`customers/password_reset.py`](customers/password_reset.py) dan [`customers/whatsapp.py`](customers/whatsapp.py).

- **Alur** — Member memasukkan nomor di `/member/lupa-password/`. Server membuat kode sekali pakai dan tautan `wa.me` dengan pesan terisi. Member mengirimnya dari nomor sendiri. Meta memanggil `POST /webhooks/whatsapp/`, lalu server memeriksa signature, nomor tujuan, kode, dan nomor pengirim. Halaman memeriksa status setiap 3 detik, kemudian membuka form password baru. Setelah disimpan, member diarahkan ke halaman masuk dengan pesan sukses dan nomor terisi, lalu masuk dengan password barunya. Keranjang yang tersimpan dilanjutkan setelah masuk.
- **Aturan** — Kode berlaku 15 menit dan disimpan sebagai digest. Maksimal 5 permintaan per nomor dalam 15 menit. Password baru hanya bisa dibuat di browser yang meminta kode, dan sesi lain keluar. Akun staff dan founder tidak terpengaruh. Format `08…`, `62…`, dan `+62…` dianggap sama.
- **Demo lokal** — `WHATSAPP_DEMO=True` bersama `DEBUG=True` menampilkan tombol simulasi, hanya untuk akses dari komputer yang sama dan selama setelan WhatsApp belum lengkap. Jangan aktifkan di produksi.

### D3. Penjualan dan antrean

- **Success Criteria** — Blendist bisa memasukkan order guest atau member, melihat cup yang harus dibuat, memindahkan status, dan membuka riwayat order.
- **Flow & Access** — `/sales/` → New Order → pilih menu, cup, add-on, pelanggan opsional, dan metode bayar → simpan. Papan memuat Pending, Ready, Served, dan ringkasan cup pending per menu. `admin` melihat order hari ini lintas store. `manager` dan `cashier` melihat store sendiri. `/sales/order_list/` selalu mengikuti store akun, termasuk untuk `admin`.
- **Business Rule** — Form memakai metode pembayaran aktif dan memilih QRIS sebagai default jika tersedia. Harga menu dan add-on disimpan di `OrderItem.unit_price` dan `OrderItemAddOn.unit_price` saat terjual. Keranjang kosong ditolak. Metode Passport mewajibkan klaim milik pelanggan itu yang belum terpakai, satu cup. Pesanan tidak dihapus, hanya dibatalkan dengan alasan: stok dan stamp yang memang tercatat pada order dikembalikan sekali. Pesanan online yang sudah dibayar tidak bisa dibatalkan. Papan antrean menyegarkan diri tiap 8 detik. Staf bisa menutup pesanan online outletnya, dan terbuka lagi sendiri keesokan hari.
- **Data & Relational** — `Order` punya `Store`, `PaymentMethod`, pelanggan opsional, nominal, dan status. `OrderItem` menyimpan menu dan kuantitas. `OrderItemAddOn` menghubungkan item dengan `AddOn`. Resep `SmoothieIngredient` memicu mutasi `StockEntry`, sedangkan `Customer` dan `Passport` menerima perubahan loyalti.
- **Source code** — [`sales/urls.py`](sales/urls.py), [`sales/views.py`](sales/views.py), [`sales/models.py`](sales/models.py), [`sales/forms.py`](sales/forms.py), [`templates/sales/create_order.html`](templates/sales/create_order.html), [`templates/sales/orders.html`](templates/sales/orders.html), [`templates/sales/partials/order_table.html`](templates/sales/partials/order_table.html), [`templates/sales/order_list.html`](templates/sales/order_list.html). JavaScript keranjang, validasi UI, scan, dan panggilan aksi berada di template.
- **Cara verifikasi** — Siapkan satu menu dengan resep dan add-on aktif. Buat order demo dengan 2 cup. Cek nominal, baris add-on, stok yang berkurang sesuai resep, lalu pindahkan Pending → Ready → Served. Cek order di riwayat store dan nominalnya di laporan pembayaran. Uji hapus di data demo terpisah dan cek saldo stok serta mutasi pembatalan.

### D4. Inventori, menu dan add-on

- **Success Criteria** — Staf bisa melihat saldo dan mutasi bahan. Founder/Manager menemukan menu pengelolaan resep di UI, dan akun dengan izin Django dapat mengatur add-on.
- **Flow & Access** — `/inventory/` menampilkan bahan store akun. Dari sana staf membuka Update stok (`/inventory/update/`) sekali sehari saat mau tutup dan menulis sisa akhir tiap bahan, dengan mengetik atau menempel catatan harian. Riwayat stok berisi satu baris per hari dan cabang (jam update, oleh siapa), dan harinya dibuka untuk melihat sisa bahan. Tombol Tambah stok disembunyikan, alamat `/inventory/add-stock/` masih ada. Halaman smoothie menampilkan menu store akun, detailnya mengubah nama/harga dan resep. Founder juga membukanya dari Manage → Recipes, yaitu halaman yang sama. Add-on dikelola di Manage → Add-ons. Tautan pengelolaan dan CSV yang dibatasi tampilan dijelaskan di [bagian B](#b-feature-mapping--role-access).
- **Business Rule** — Stok tetap disimpan dalam gram dan ml seperti resep, tetapi ditampilkan dan diisi dalam kg dan liter (`inventory/units.py`). Form Bahan dan unduhan CSV masih memakai satuan simpan. Hari yang sudah lewat bisa dibetulkan sampai 7 hari (`?day=2026-12-23`, `StockCount.corrected_at`). Sisa sekarang ikut berubah hanya bila bahan itu belum dihitung lagi sesudahnya. Update stok mengganti saldo dengan sisa yang ditulis. Selisihnya dicatat sebagai `stock_count`, bahan yang dikosongkan tidak berubah, dan update terakhir pada hari itu yang tampil. Catatan tempelan dibaca `inventory/counting.py`: angka tanpa satuan dianggap jumlah kemasan 1 kg atau 1 liter, galon air 19 liter, es batu 1 plastik 25 kg, `Oat 800 g : 2` berarti 1.600 gram, dan baris yang tidak jelas ditampilkan untuk diisi sendiri. Tidak ada yang tersimpan sebelum Simpan stok ditekan. Tambah stok membuat `manual_add` dan menaikkan saldo. Pemakaian resep saat penjualan membuat `sale_deduct`; pembatalan membuat `sale_cancellation`. Edit atau hapus entri yang sudah ada mengubah histori tanpa menghitung ulang saldo bahan. `cashier` hanya melihat riwayat harian. Daftar semua mutasi ada di Riwayat stok untuk Manager dan Founder. Daftar mutasi tidak memfilter store untuk ketiga role. Satu bahan hanya muncul sekali per resep. Add-on aktif dapat dipakai pada menu yang ditautkan. Pengurangan stok di POS mengikuti resep smoothie, sementara add-on belum punya relasi resep bahan.
- **Data & Relational** — `Ingredient` menyimpan satuan, saldo, ambang stok rendah, dan store. `StockEntry` menyimpan kuantitas, waktu dan jenis mutasi. `StockCount` menyimpan cabang, waktu, pencatat, dan sisa bahan pada satu update. `SmoothieMenu` bisa tersedia di beberapa store. `SmoothieIngredient` menghubungkan menu dan bahan. `AddOn` bisa ditautkan ke beberapa menu.
- **Source code** — [`inventory/urls.py`](inventory/urls.py), [`inventory/views.py`](inventory/views.py), [`inventory/models.py`](inventory/models.py), [`inventory/forms.py`](inventory/forms.py), [`inventory/admin.py`](inventory/admin.py), dan [`templates/inventory/`](templates/inventory/).
- **Cara verifikasi** — Tambah bahan demo dan catat stok masuk. Cek saldo serta riwayat, lalu kaitkan bahan ke satu resep dan buat order uji. Bandingkan riwayat Admin dan Cashier, termasuk hasil CSV dengan filter role yang sama. Gunakan bahan demo tersendiri untuk memeriksa efek edit dan hapus histori.

### D5. Manajemen pelanggan

- **Success Criteria** — Staf dapat mencari data pelanggan dari daftar atau saat membuat order, melihat detail dan riwayat, serta mengelola profil dan melihat peringkat pengeluaran.
- **Flow & Access** — Semua staf login dapat membuka `/customers/`, menambah atau mengubah profil, serta membuka laporan pengeluaran. Form POS memanggil endpoint cek nomor, buat pelanggan, dan validasi Passport.
- **Business Rule** — Model mengharuskan nomor unik sesuai nilai yang tersimpan. Pencarian nomor untuk portal dan endpoint POS membandingkan digit. Endpoint tambah cepat mengembalikan pelanggan yang sudah ada jika nomornya cocok dan mengembalikan 400 jika nama atau nomor kosong. Laporan menjumlahkan `Order.total_price`, bisa difilter tanggal, dan mengurutkan nominal tertinggi dahulu. Menghapus pelanggan menyembunyikannya dan menonaktifkan akunnya. Riwayat dan Passport tetap tersimpan dan bisa dipulihkan.
- **Data & Relational** — `Customer`, `Order`, `OrderItem`, dan `Passport`. Riwayat pelanggan membaca order yang terhubung dengan profilnya.
- **Source code** — [`customers/urls.py`](customers/urls.py), [`customers/views.py`](customers/views.py), [`customers/models.py`](customers/models.py), [`customers/forms.py`](customers/forms.py), [`customers/utils.py`](customers/utils.py), dan [`templates/customers/`](templates/customers/).
- **Cara verifikasi** — Buat profil demo, cari dengan variasi spasi pada nomor di POS, dan cek hasil mengarah ke profil yang sama. Buat satu order untuk profil itu lalu cek riwayat dan laporan. Uji penghapusan hanya pada profil demo yang terpisah.

### D6. Absensi dan payroll

- **Success Criteria** — Blendist mengisi absen sendiri dan melihat ringkasan bulannya. Founder/Manager menyusun payroll per orang per bulan dan menandainya dibayar.
- **Flow & Access** — `/employee/attendance/` untuk Blendist berisi tab Absen dan Ringkasan, untuk A/M berisi daftar absensi. Lupa absen pulang diisi dengan jam dan notes, lalu diterima atau dicabut di payroll. `/employee/payrolls/` → Cek hari kerja → centang hari → Simpan payroll → Tandai dibayar.
- **Business Rule** — Hari dicentang dibayar `daily_salary` penuh. Durasi kerja hanya ditampilkan. Senin–Sabtu dengan absen tercentang otomatis. Minggu dan hari libur di `SpecialDay` tidak, tetapi bisa dicentang manual. Notes yang belum dicek diberi peringatan, lalu dianggap diterima saat payroll disimpan. Bonus untuk **lebih dari 80 cup** adalah Rp30.000 ditambah Rp1.000 per cup di atas 80, dihitung dari cup Served pada tanggal dan outlet absensi. Angka disimpan di `PayrollDay` dan tidak dihitung ulang. `mark_paid` membuat `Entry` kategori gaji per outlet, kecuali founder memilih sudah dicatat manual.
- **Foto absen** — Halaman absen langsung menyalakan kamera depan (`templates/employee/_photo_form.html`), tanpa pilihan upload. Foto wajib ada saat absen masuk dan pulang. Browser hanya mengizinkan kamera di HTTPS atau `localhost`.
- **Data & Relational** — `Employee.user` (akun login), `Employee.daily_salary`, `Attendance` → `Employee`, `Store`, `Payroll`; `PayrollDay`, `SpecialDay`; `Entry.payroll`. Foto lokal memakai penyimpanan media Django.
- **Source code** — [`employee/urls.py`](employee/urls.py), [`employee/attendance.py`](employee/attendance.py), [`employee/days.py`](employee/days.py), [`employee/workforce.py`](employee/workforce.py), [`employee/models.py`](employee/models.py), dan [`templates/employee/`](templates/employee/).
- **Cara verifikasi** — Untuk karyawan demo dengan gaji harian Rp100.000, siapkan satu absensi dan 81 cup Served pada outlet dan tanggal yang sama. Payroll hari itu Rp131.000. Tandai dibayar, lalu cek satu pengeluaran gaji di Cash flow. Jalankan `python manage.py test employee analytics`.

### D7. Analitik

- **Success Criteria** — Founder dan Manager bisa melihat volume dan nominal penjualan, metode bayar, menu dan add-on populer, durasi layanan, serta ringkasan stok historis.
- **Flow & Access** — Buka `/analytics/` atau `/analytics/operations/` sebagai `admin` atau `manager`. Filter order memakai tanggal, store, menu, dan pembagian waktu. Tanggal snapshot stok di dashboard operasional bisa dipilih terpisah.
- **Business Rule** — Penjualan menjumlahkan `Order.total_price` dan kuantitas `OrderItem`. Filter menu memilih order yang punya menu terpilih, lalu agregasi membaca seluruh item dalam order tersebut. Nominal add-on memakai harga saat terjual. Data sebelum migrasi sales 0011 adalah perkiraan. Durasi layanan memakai selisih antara created, ready, dan served ketika timestamp tersedia. Snapshot stok ditujukan untuk pukul 23.00 Jakarta di store akun. Pengujian dengan satu bahan di store akun mengonfirmasi bahwa halaman gagal dengan `FieldError` karena view memfilter `StockEntry.store`, sementara model menghubungkan store lewat `ingredient`. Log penjualan juga menyimpan angka negatif sementara rumus snapshot mengasumsikan jumlah mutasi positif.
- **Data & Relational** — Analitik membaca `Order`, `OrderItem`, `OrderItemAddOn`, `SmoothieMenu`, `Store`, `Ingredient`, dan `StockEntry`. Perhitungan dilakukan di view, dengan Chart.js di template.
- **Source code** — [`analytics/urls.py`](analytics/urls.py), [`analytics/views.py`](analytics/views.py), [`templates/analytics/dashboard.html`](templates/analytics/dashboard.html), dan [`templates/analytics/operations_dashboard.html`](templates/analytics/operations_dashboard.html).
- **Cara verifikasi** — Dengan order demo berstatus Served, cek filter tanggal/store, total rupiah, cup, dan waktu layanan. Uji juga store dengan minimal satu bahan untuk memeriksa snapshot dan store kosong untuk melihat keadaan tanpa data. Cek `cashier` diarahkan ke `/no-permission/`.

### D8. Order dan pembayaran member

Pada preview development, pembayaran memakai **placeholder QRIS** dan tombol **I already paid**. POST dengan `action=check_payment` mensimulasikan pembayaran berhasil, lalu membuat order POS, mutasi stok, dan stamp melalui `sales.services.complete_member_checkout`. Pemanggilan ulang mengembalikan order yang sama. Checkout menyimpan `is_simulated=True` dan referensi `DEMO-…`, dan POS memberi label **Simulasi**. Data demo tersebut ikut masuk ke stok, Passport, dan laporan lokal.

Mode ini aktif bila `DEBUG=True` dan `MEMBER_PAYMENT_PLACEHOLDER=True`. Setting placeholder secara default mengikuti `DEBUG` dan dapat dimatikan lewat environment `MEMBER_PAYMENT_PLACEHOLDER=False`. Dengan `DEBUG=False`, tombol simulasi dan proses konfirmasi demo dinonaktifkan. Jalankan `python manage.py migrate` untuk menambahkan kolom `is_simulated`, termasuk saat deploy. Alur verifikasi manual yang dijelaskan berikut tetap tersedia ketika placeholder mati.

**DOKU Checkout (QRIS).** Aktif bila environment `DOKU_CLIENT_ID` dan `DOKU_SECRET_KEY` terisi. `DOKU_ENV` bernilai `sandbox` (bawaan) atau `production`. Tanpa kunci, member melihat "Pembayaran online belum tersedia". Hanya demo lokal yang memakai simulasi. Kode ada di [`sales/doku.py`](sales/doku.py), [`sales/doku_views.py`](sales/doku_views.py), dan `settle_gateway_payment` di [`sales/services.py`](sales/services.py).

- **Alur** — Tombol **Bayar dengan QRIS** mengirim `action=qris_ready`. Server membuat invoice 30 karakter, memanggil `POST /checkout/v1/payment` dengan `payment_method_types=["QRIS"]` dan `payment_due_date` 5 menit, menyimpan `gateway_invoice` serta `gateway_url`, memulai tenggat 5 menit, lalu mengarahkan member ke halaman DOKU. DOKU mengembalikan member ke detail checkout.
- **Konfirmasi otomatis** — DOKU mengirim HTTP Notification ke `POST /payments/doku/notify/`. Signature HMAC-SHA256 (Client-Id, Request-Id, Request-Timestamp, Request-Target = path URL, Digest body) diverifikasi dengan Secret Key. Hanya `transaction.status = SUCCESS` yang diproses. Pembayaran dicatat di `gateway_paid_at`/`gateway_amount`, lalu `complete_member_checkout` membuat order POS, mutasi stok, dan stamp. Notifikasi ulang tidak membuat order ganda. Referensi tersimpan sebagai `DOKU-<invoice>`.
- **Cek manual** — Tombol **Saya sudah bayar · Cek pembayaran** memanggil `GET /orders/v1/status/<invoice>`. Pembayaran yang `transaction.date`-nya sebelum tenggat tetap diterima walau notifikasi atau pengecekan datang setelah waktu habis. Pembatalan oleh member juga mengecek status DOKU lebih dulu.
- **Tindak lanjut** — Pembayaran DOKU yang nominalnya berbeda, terlambat, atau masuk setelah pesanan dibatalkan tidak membuat order. Jumlahnya muncul di **Needs attention** pada Home founder, dan daftarnya di `/sales/member-payments/`. Halaman ini tidak ada di menu. Founder/Manager menghubungi pelanggan untuk refund atau pesanan manual, lalu menandai sudah ditindaklanjuti (`gateway_resolved_at`). Refund lewat API DOKU belum dibuat.
- **Sandbox** — Pembayaran dengan `DOKU_ENV=sandbox` ditandai `is_simulated=True` sehingga POS memberi label **Simulasi**. Pastikan `DOKU_ENV=production` dengan kunci produksi sebelum menerima transaksi sungguhan.
- **Tanpa cadangan manual** — [Keputusan Faris, 27 Desember 2026] Referensi dan verifikasi QRIS manual dihapus, semua pembayaran member lewat DOKU. Jika DOKU gagal dibuka, member mencoba lagi. Kolom lama (`payment_reference`, `Store.qris_image_url`) disimpan untuk riwayat.
- **Setup** — Isi Notification URL di DOKU Back Office dengan `https://<domain>/payments/doku/notify/`. URL harus publik dan HTTPS. Untuk uji lokal gunakan tunnel seperti localhost.run (ngrok tidak didukung DOKU), atau gunakan tombol cek pembayaran. Jalankan `python manage.py migrate` untuk migrasi `sales.0009_member_doku_gateway`.

Pendaftaran dari tombol **Daftar Tim Shooties** pada profil Passport memakai tautan bertanda tangan dengan masa berlaku satu jam. Form mengisi nama dan nomor telepon dari Customer yang sama dan meminta password beserta konfirmasinya. Akun terhubung ke profil lama sehingga stamp serta riwayat order tetap mengikuti Customer tersebut. Login member memakai nomor telepon dan password. Username internal dibuat otomatis. Profil lama masih terbuka berdasarkan nomor tanpa OTP, sehingga pendaftaran dari profil tersebut mengikuti akses publik yang sudah ada.

- **Success Criteria** — Tim Shooties bisa daftar/masuk, memilih outlet dan menu, membayar lewat DOKU, serta melihat status pesanan sendiri. Blendist melihat pesanan setelah pembayaran dikonfirmasi dan order berhasil dibuat.
- **Flow & Access** — Tamu membuka `/member/` → pilih cabang, menu dan jumlah cup serta jam ambil → Checkout → masuk atau daftar → ringkasan, metode dan konfirmasi. Sesi `smoothie_cart` menyimpan pilihan. Sistem mengecek ulang menu dan harga sebelum membuka checkout. Detail checkout membaca `?status=1` setiap 8 detik selama tab aktif sampai pesanan diambil. Hanya pemilik yang bisa membaca status. Demo lokal memakai **I already paid**. **Cek pembayaran** membaca status tersimpan. Bila DOKU aktif, member membayar di halaman QRIS DOKU dan order dibuat otomatis. Order lunas masuk Pending di outletnya dan dilanjutkan Blendist. Profil lama dihubungkan melalui tombol daftar pada halaman Passport.
- **Foto menu Home** — `inventory/catalog.py` mencocokkan nama menu dengan empat foto bawaan di `static/menu/` memakai `slugify`. Menu lain memakai ilustrasi cup. Menu andalan tanpa harga valid atau relasi ke cabang terpilih tampil sebagai **Belum tersedia** tanpa tombol pesan. Saat mengganti nama, cek kembali pemetaan foto. Deploy aset dengan `python manage.py collectstatic --noinput`.
- **Foto khusus** — Django Admin → Smoothie menus → Picture. Foto unggahan didahulukan. Kosongkan untuk memakai gambar bawaan. Jalankan `python manage.py migrate` untuk menambah kolom opsional. Produksi perlu penyimpanan media persisten dan akses baca melalui `MEDIA_URL`. Unggahan tidak ikut `collectstatic`.
- **Promo Passport** — Beli 5 cup berbayar untuk membuka 1 cup gratis. Banner mengarah ke profil member atau pencarian Passport untuk tamu. Tambahkan tautan promo di `.promo-track` pada `templates/members/promos.html` untuk mengaktifkan geser horizontal dan indikator halaman.
- **Pengambilan** — `sales/pickup.py` membuat pilihan hari ini dalam WIB setiap 5 menit, mulai dari waktu checkout + 10 menit dibulatkan ke atas hingga 17.30. Batas checkout 17.20 tepat. Jam buka belum diatur. Pilihan paling cepat dihitung ulang setelah login. Waktu khusus yang kedaluwarsa harus dipilih ulang. Checkout baru yang belum dikonfirmasi saat jadwal lewat tidak bisa dibayar atau disetujui. Outlet perlu menindaklanjuti transfer yang terlambat secara manual.
- **Tip dan pembayaran** — `MemberCheckout.total_price` untuk QRIS adalah nominal pembayaran termasuk `tip`. `Order.total_price` hanya subtotal smoothie. Tip tidak menambah stamp. DOKU menagih total termasuk tip. Nominal ini juga menjadi acuan integrasi QRIS dinamis ke depan. Migrasi `sales.0006_member_pickup_tip` mempertahankan checkout lama tanpa jadwal dengan tip nol. Jalankan `python manage.py migrate` saat deploy.
- **Metode pembayaran member** — Pilih QRIS atau Shooties Passport. Passport menukar tepat 1 cup Rp20.000 dengan 5 stamp milik member, tanpa tip atau tambahan QRIS. Checkout menyimpan kartu yang dipilih. Konfirmasi mengunci kartu, menukar sekali, mengurangi stok, dan membuka kartu kosong tanpa stamp baru. Seperti POS, nilai nominal order tetap Rp20.000. Gunakan `amount_due` untuk uang yang harus dibayar, yaitu Rp0 pada Passport.
- **Timer dan pembatalan** — Migrasi `sales.0007_member_payment_window` menambah kolom opsional. Migrasi `sales.0008_qris_activation` memisahkan persiapan QRIS dari pembayaran. Timer 5 menit dimulai sekali lewat POST `action=qris_ready` setelah halaman DOKU atau simulasi dibuka. Tenggat dihitung server. Tanpa pembayaran tepat waktu, status otomatis dibatalkan dan pembayaran diblokir. POST `action=cancel` pada detail checkout hanya untuk pemilik sebelum pembayaran atau kedaluwarsa. Riwayat tetap tersimpan. Konfirmasi Passport langsung menukar hadiah tanpa timer. POST `action=redeem` hanya untuk checkout lama. Jika sudah transfer dan waktu habis, hubungi outlet. Checkout lama tanpa tenggat tetap mengikuti aturan sebelumnya.
- **Cek jadwal dan tip** — Pilih 1 cup Rp20.000 dan tip Rp5.000. Checkout menampilkan Rp25.000, POS menampilkan jadwal, penjualan Rp20.000 dan tip Rp5.000. Uji otomatis di `sales/tests.py` mencakup batas waktu, pilihan kedaluwarsa, nominal kustom dan input salah.
- **Business Rule** — Checkout memakai harga menu dari server dalam rupiah utuh dan menyimpan harga saat checkout dibuat. Pembayaran yang diterima membuat order, item, mutasi stok, dan stamp secara atomik. Checkout belum mereservasi stok. Order member lunas tidak bisa dihapus dari POS. Add-on dan refund belum tersedia di checkout member. Konfirmasi otomatis tersedia lewat DOKU.
- **Data & Relational** — `Customer.user`, `Store.qris_image_url`, `MemberCheckout`, dan `MemberCheckoutItem`. Checkout baru membuat `Order` dan `OrderItem` saat disetujui, memakai `PaymentMethod` QRIS aktif, dan menambah stamp melalui `Customer`.
- **Source code** — [`customers/member_views.py`](customers/member_views.py), [`sales/member_payments.py`](sales/member_payments.py), [`sales/services.py`](sales/services.py), [`sales/models.py`](sales/models.py), [`templates/members/`](templates/members/), dan [`templates/sales/member_payments.html`](templates/sales/member_payments.html).
- **Cara verifikasi** — Di demo lokal, buat checkout 2 cup sebagai member dan tekan **I already paid**. Cek satu order muncul di antrean Blendist, stok berkurang, stamp bertambah, dan status Ready terlihat di akun member. Tekan ulang dan pastikan order tidak ganda.

### D9. Finance Founder

- **Akun** — Setelah migrate, jalankan `python manage.py setup_founders` dan `python manage.py changepassword USERNAME` per akun. Username bentrok memakai awalan founder_. Role aplikasi admin tanpa akses Django Admin. FounderSeat mengikat hak transfer ke akun Bimo. Faris dan Dije otomatis menalangi pengeluaran, Bimo memakai kas bisnis.
- **Pelunasan** — Talangin menyimpan satu transfer eksternal untuk seluruh talangan aktif per nama PIC lintas cabang dan bulan. Catatan lunas terkunci. Periksa ejaan PIC. Perubahan rincian sejak halaman dibuka membatalkan konfirmasi.
- **Tip** — Tip order asli dibagi per hari WIB dan cabang ke staff unik yang check-in. Sisa rupiah diprioritaskan ke penerima dengan akumulasi pembulatan terkecil bulan itu. Tanpa kehadiran, tip menunggu. Mulai tanggal 1 berikutnya Bimo mencatat transfer per orang dan bulan. TipShare mengunci pembagian tiap hari terkait saat pembayaran pertama. Cocokkan penyaluran manual lama sebelum transfer.

- **Success Criteria** — Founder membandingkan arus kas dan profit per cabang, mencatat transaksi dan memantau talangan. Home merangkum hari ini per outlet.
- **Flow & Access** — Masuk sebagai admin → Finance → Catat transaksi → pilih jenis dan kategori → simpan. Pencatat dapat mengedit atau membatalkan transaksi sendiri sebelum lunas. Koreksi menyimpan versi lama melalui Entry.replaces. Analytics memakai satu filter bulan dan cabang. Klik bulan pada grafik untuk melihat rinciannya. Manager tetap melihat Analytics lama.
- **Business Rule** — Pendapatan = penjualan dibayar + pendapatan lain. Profit = pendapatan − biaya operasional − bahan terpakai (COGS). HPP otomatis mencakup cup gratis. COGS manual hanya untuk biaya tambahan yang belum terhitung. Pembelian stok, modal, dan pokok pinjaman hanya memengaruhi kas. Tip terpisah dari kas bisnis dan profit. Biaya talangan dihitung pada tanggal transaksi, kas keluar pada tanggal penggantian. Pembatalan mengeluarkan catatan dari semua periode. Profit bersifat sementara selama biaya belum lengkap. Peringatan menunjukkan bulan dengan cup tanpa HPP tersimpan.
- **Data & Relational** — Baca langsung Order, OrderItem, PaymentMethod dan MemberCheckout menurut tanggal order WIB. Order POS diasumsikan dibayar, Passport Rp0, simulasi dikecualikan. Pembatalan Sales ikut mengubah laporan. Payroll yang ditandai dibayar membuat Entry gaji. Saldo kas dihitung dari `CashOpening`. Entry menyimpan cabang, tanggal, PIC, pencatat, bukti privat hingga 3 MB di database, status penggantian dan pembatalan.
- **Source code** — `analytics/founder.py`, `analytics/forms.py`, `analytics/models.py`, `templates/founder/`, `static/founder.css`. Deploy dengan `python manage.py migrate` dan `python manage.py collectstatic --noinput`. Sertakan bukti dalam kebijakan backup database.
- **Cara verifikasi** — Catat modal Rp100.000, pembelian stok Rp30.000 dan bahan terpakai Rp10.000. Arus kas bersih bertambah Rp70.000 dan profit berkurang Rp10.000. Batalkan ketiganya untuk mengembalikan angka awal. Jalankan `python manage.py test analytics`.

### D10. HPP per cabang

- **Success Criteria** — Founder melihat harga bahan terbaru, biaya per cup dan margin kotor dari resep Stock.
- **Flow & Access** — Finance → Uang keluar → Pembelian stok → Gunakan pembelian ini untuk harga HPP → pilih bahan dan jumlah menurut satuan Stock. Satu catatan per bahan. Buka HPP melalui navigasi desktop atau Lainnya di HP.
- **Business Rule** — Tanggal transaksi terbaru menang. Jika sama, gunakan waktu input terbaru. Pembatalan mengembalikan acuan ke pembelian sebelumnya. Harga satuan = nominal ÷ jumlah. HPP = jumlah biaya seluruh bahan resep. Margin = (harga jual − HPP) ÷ harga jual. Harga yang hilang atau satuan berubah menghalangi perhitungan. Pembelian tidak menambah stok. Biaya diakui saat order masuk Sales.
- **Data & Relational** — Entry menyimpan Ingredient, jumlah dan satuan pembelian. SmoothieIngredient menyediakan takaran. Estimasi mengikuti resep dan harga terkini. Migrasi `sales.0009_order_cost_snapshot` menambah `OrderItem.unit_cost` dan `cost_snapshot`. POS dan konfirmasi member memanggil `analytics.costing.record_costs` dalam transaksi order. Simpan takaran, harga, tanggal dan ID pembelian yang sudah tercatat saat itu. Bulatkan total per cup ke rupiah terdekat sebelum dikalikan jumlah cup. Order lama atau resep tidak lengkap tetap tanpa HPP. Laba kotor order tidak ditampilkan jika ada item tanpa HPP. Biaya add-on belum termasuk. Perubahan harga atau resep tidak menghitung ulang riwayat.
- **Source code** — GET `/hpp/?branch=<id>` → `analytics.founder.hpp` → `templates/founder/hpp.html`. Input melalui `EntryForm`. Jalankan migrasi `analytics.0002_ingredient_purchase`.
- **Cara verifikasi** — Pisang Rp18.900 untuk 500 gram menghasilkan Rp37,80 per gram. Resep 50 gram memakai Rp1.890. Input struk lebih lama dan cek harga tetap.

### D11. Scan nota belanja

- **Scan otomatis** — Unggah dua foto, atau centang Hanya nota untuk satu foto. Progres upload berdasarkan byte, animasi membaca menunggu respons. See more membuka catatan scan. Nama mengikuti barang dan tanggal belanja sampai diedit manual. Nomor di kiri buah lepas Mas Bery adalah kg. Jika total hilang, jumlah baris harus cocok dengan bukti bayar untuk mengisi total.

- **Berat dan harga** — OpenAI membaca berat total tiap baris dalam kg. Katalog dropdown sama dengan HPP, yaitu bahan cabang dan bahan bersama. Bahan gram disimpan dalam gram. Draf dan HPP menampilkan harga/kg. Hanya pembelian terhubung yang disetujui dan paling baru menurut tanggal belanja menjadi acuan. Jika tanggal sama, pencatatan terakhir diprioritaskan.
- **Pemulihan password member** — Memakai pesan WhatsApp masuk, lihat D2. Rencana email lewat Resend tidak dipakai.

- **Nota buah Mas Bery** — Centang sebelum scan lokal atau OpenAI. Total singkat dikali 1.000 jika cocok dengan bukti bayar. Nominal baris dikonversi bila jumlah akhirnya cocok. Berat tidak ikut dikali oleh aturan uang. Berry/Bery merujuk ke Stroberi. Cek bahan dan berat untuk HPP. Penerimaan stok fisik tetap dicatat terpisah.

- **Success Criteria** — Founder mengubah hasil baca foto menjadi satu transaksi dengan banyak bahan dan kategori.
- **Flow & Access** — Finance → Scan nota → pilih cabang → unggah nota dan bukti bayar sekaligus dalam urutan bebas (nota saja juga boleh) → scan otomatis. Sistem mengenali jenis foto dari teks. Jika ambigu, pilih foto nota. Periksa label kedua foto, tukar bila terbalik, lalu cek tanggal, berat dan nominal → Setujui & simpan. Menukar foto mengisi ulang draf. Refresh membuang draf. Jika OCR gagal, pilih Isi sendiri.
- **Business Rule** — Jumlah semua baris harus sama dengan total nota dan nominal bukti jika dilampirkan. Berry dipadankan dengan stroberi. Berat kg dikonversi ke gram untuk bahan dengan satuan gram. Tanggal belanja menentukan acuan harga, tanggal bayar menentukan kas keluar. Tanpa bukti, tanggal bayar mengikuti tanggal belanja. Talangan mengurangi kas saat diganti. Ongkir masuk biaya terpisah. Pembatalan dan penggantian talangan berlaku untuk seluruh nota.
- **Data & Relational** — Bill menyimpan dua foto privat dan total. Entry menyimpan baris. Hanya baris dihitung dalam laporan. Stok fisik dan HPP order lama tidak diubah. Foto nota identik diblokir selama transaksi aktif. Foto ulang atau gambar yang dikompresi bisa lolos pemeriksaan duplikat.
- **Source code** — GET/POST `/finance/nota/` → `analytics.bills.upload`, `templates/founder/upload.html`, `static/bill.js`. GET `/finance/nota/<uuid>/<receipt|proof>/` → `analytics.bills.attachment`. Keduanya khusus Founder. Parser `analytics/receipt_parser.py` memakai aturan untuk nota sederhana dan screenshot Shopee satu produk. Diskon dan ongkir lain perlu diperiksa manual.
- **Pembaca nota opsional** — Founder bisa memilih OpenAI di Finance → Scan nota. Atur `OPENAI_API_KEY` di environment server atau `.env` di samping `manage.py`. OpenAI dipilih jika key tersedia. Dua foto langsung dipindai, satu foto langsung dipindai jika Hanya nota dipilih. `analytics/vision.py` mengirim foto dan katalog bahan cabang ke GPT-5.4 mini melalui Responses API dengan `store=False`. Estimasi biaya memakai token aktual dan tarif standar tanpa diskon cache. Setiap scan baru dapat dikenai biaya. Tidak ada batas anggaran tahunan di aplikasi.
- **Setup** — Jalankan migrate dan collectstatic. Pasang `requirements-ocr.txt` pada Python terpisah dan atur `OCR_PYTHON` ke executable-nya. Demo Windows otomatis memakai `../ocr-test/Scripts/python.exe`. Worker CPU RapidOCR menjalankan PaddleOCR PP-OCRv4 di server aplikasi, tanpa API eksternal. Sediakan waktu proses hingga 90 detik dan batas upload lebih dari 6 MB pada server.
- **Cara verifikasi** — Dua baris stok dan ongkir harus muncul sebagai satu nota. Ubah satu nominal dan pastikan selisih memblokir simpan. Batalkan nota dan pastikan semua baris keluar dari laporan serta acuan HPP.

## E. URL Mapping & File

Founder dapat membuka [HPP per cabang](#d10-hpp-per-cabang) di `/hpp/`.

**Web V1** ada di `/pos/legacy/` dan hanya untuk founder. Halamannya (`/pos/legacy/web/...`, `core/web_v1.py`) memakai logika sekarang dengan template asli di `templates/legacy/v1/`. Payroll dan Manage dibuka di sistem baru.

**Akses** memakai definisi di [bagian B](#b-feature-mapping--role-access). **Staf** berarti ketiga role internal setelah login. **A/M** berarti `admin` atau `manager`. Ganti `<id>`, `<pk>`, dan `<phone>` dengan nilai sebenarnya saat membuka URL. Kolom HTML memakai path relatif terhadap `templates/`.

### Sistem dan portal member

| Metode dan URL | Tujuan | Akses | View | HTML atau respons |
| --- | --- | --- | --- | --- |
| GET `/` | Pesan Smoothie atau Cek Passport | Publik | `customers.views.member_lookup` | `members/home.html` |
| GET/POST `/passport/` atau POST `/` | Cari member dari nomor | Publik | `customers.views.member_lookup` | `customers/member_lookup.html` |
| GET/POST `/register/` | Daftar member | Publik | `customers.views.register_customer` | `customers/register.html` |
| GET `/<phone>/` | Lihat profil, riwayat, dan Passport | Pemilik akun jika profil tertaut, publik untuk profil lama | `customers.views.member_profile` | `customers/member_profile.html` |
| POST `/<phone>/passport/claim/` | Buat atau ambil UUID klaim | Pemilik akun jika profil tertaut, publik untuk profil lama, dengan CSRF | `customers.views.passport_claim` | JSON |
| GET `/member/?branch=<id>` | Home, pilihan cabang, promo Passport dan menu. Tanpa parameter, gunakan cabang terakhir atau cabang pertama. | Publik | `customers.member_views.home` | `members/menu.html` |
| GET `/member/pesanan/` | Order, status dan rincian menu serta jumlah cup per checkout | Member pemilik | `customers.member_views.orders` | `members/orders.html` |
| GET/POST `/member/profil/` | Member, lihat nama dan nomor HP, ubah password dengan password saat ini, akses tombol Keluar | Member pemilik | `customers.member_views.profile`, `PasswordChangeForm` | `members/profile.html` |
| GET/POST `/member/daftar/` | Buat akun Tim Shooties | Publik | `customers.member_views.signup` | `members/account.html` |
| GET/POST `/member/masuk/` | Login member | Publik | Django `LoginView` dengan form member | `members/account.html` |
| GET/POST `/member/lupa-password/` | Minta reset password | Publik | `customers.password_reset.request_reset` | `members/password_reset.html` |
| GET/POST `/member/lupa-password/kirim/` | Kirim kode lewat WhatsApp dan cek status | Browser yang meminta | `customers.password_reset.send_code` | `members/password_reset.html` atau JSON |
| GET/POST `/member/lupa-password/baru/` | Buat password baru | Browser yang meminta, setelah nomor terbukti | `customers.password_reset.new_password` | `members/password_reset.html` |
| GET/POST `/webhooks/whatsapp/` | Pesan masuk WhatsApp | Publik, wajib signature Meta yang valid, tanpa CSRF | `customers.whatsapp.webhook` | `OK`, 400, 401 atau 403 |
| POST `/member/keluar/` | Logout member | Member pada UI | Django `LogoutView` | Redirect ke halaman depan |
| GET/POST `/member/ringkasan/<draft_id>/` | Cek rincian, pilih metode dan tip, konfirmasi setelah harga dan jadwal dicek ulang | Member, draf sesi sendiri | `customers.member_views.review_cart` | `members/review.html` |
| GET/POST `/member/menu/<store_id>/` | Lihat menu dan simpan pilihan | Publik, checkout khusus member | `customers.member_views.create_checkout` | `members/menu.html` |
| GET/POST `/member/pesanan/<checkout_id>/` | Cek status, buka pembayaran DOKU, atau cek status DOKU | Pemilik checkout | `customers.member_views.checkout_detail` | `members/checkout.html` |
| POST `/payments/doku/notify/` | Notifikasi pembayaran DOKU | Publik, wajib signature DOKU yang valid, tanpa CSRF | `sales.doku_views.notification` | `OK` atau 401 |
| GET/POST `/login/` | Login staf | Publik | Django `LoginView` | `login.html` |
| POST `/logout/` | Keluar dan kembali ke login | Staf pada UI | Django `LogoutView` | Redirect |
| GET `/pos/` | Beranda staf | Staf | `core.views.home` | `founder/home.html` untuk admin, `core/home.html` untuk staf lain |
| GET `/no-permission/` | Halaman penolakan | Publik | `core.views.no_permission` | `core/no_permission.html`, HTTP 403 |
| `/admin/` dan subrute | Admin model dan autentikasi Django | Login admin publik, data admin memerlukan izin Django | Django `admin.site.urls` | Template bawaan Django |
| GET `/static/<path>` | Aset CSS, gambar, dan file statis | Publik | Django staticfiles / WhiteNoise | File statis |
| GET `/media/<path>` | File media lokal saat `DEBUG=True` | Publik | Django `static()` | File media |

### Penjualan

| Metode dan URL | Tujuan | Akses | View | HTML atau respons |
| --- | --- | --- | --- | --- |
| GET `/sales/` | Antrean hari ini | Staf, store sesuai role | `sales.views.view_order` | `sales/orders.html`, `sales/partials/order_table.html` |
| POST `/pos/galeri/`, GET `/pos/galeri/<pk>/`, POST `/pos/galeri/<pk>/hapus/` | Upload, tampilkan, dan hapus foto galeri di Home founder. Foto disimpan di database (`core.GalleryPhoto`), diperkecil ke 1280 px, tanpa data lokasi | A | `core.founder_updates.gallery_*` | Redirect atau gambar |
| GET `/sales/member-payments/` | Pembayaran DOKU yang tidak menjadi pesanan | A/M, Manager hanya outlet akun | `sales.member_payments.queue` | `sales/member_payments.html` |
| POST `/sales/member-payments/<checkout_id>/resolve/` | Tandai pembayaran DOKU bermasalah sudah ditindaklanjuti | A/M, Manager hanya outlet akun | `sales.member_payments.resolve_gateway` | Redirect ke daftar verifikasi |
| GET/POST `/sales/create-order` | Form dan simpan order. Rute ini tanpa slash penutup | Staf | `sales.views.create_order` | `sales/create_order.html` |
| GET `/sales/order_list/` | Riwayat order, filter tanggal, total per metode bayar | Staf, store akun. Tautan di UI hanya A/M | `sales.views.order_list` | `sales/order_list.html` |
| POST `/sales/mark-ready/<order_id>/` | Tandai Ready | Staf | `sales.views.mark_ready` | HTTP 204 |
| POST `/sales/mark-served/<order_id>/` | Tandai Served | Staf | `sales.views.mark_served` | HTTP 204 |
| POST `/sales/move-to-pending/<order_id>/` | Kembalikan ke Pending | Staf | `sales.views.move_to_pending` | HTTP 204 |
| POST `/sales/move-to-ready/<order_id>/` | Kembalikan ke Ready | Staf | `sales.views.move_to_ready` | HTTP 204 |
| POST `/sales/cancel-order/<order_id>/` | Batalkan order dengan alasan | Staf sebelum Ready, A/M setelahnya | `sales.views.cancel` | HTTP 204, 409 bila ditolak |
| POST `/sales/online/` | Tutup atau buka pesanan online outlet | Staf | `sales.views.toggle_online` | HTTP 204 |

### Inventori

| Metode dan URL | Tujuan | Akses | View | HTML atau respons |
| --- | --- | --- | --- | --- |
| GET `/inventory/` | Lihat bahan dan saldo store akun | Staf | `inventory.views.inventory_dashboard` | `inventory/dashboard.html` |
| GET/POST `/inventory/add-stock/` | Tambah stok manual | Staf | `inventory.views.add_stock` | `inventory/add_stock.html` |
| GET `/inventory/stock-entries/` | Lihat mutasi bahan | Staf, cashier hanya `manual_add` | `inventory.views.stockentry_list` | `inventory/stockentry_list.html` |
| GET `/inventory/stock-entries/?export=true` | Unduh CSV mutasi dengan data sesuai role | Staf, tombol hanya A/M | `inventory.views.stockentry_list` | CSV |
| GET/POST `/inventory/stock-entries/<pk>/edit/` | Edit mutasi | Staf | `inventory.views.stockentry_edit` | `inventory/stockentry_edit.html` |
| GET/POST `/inventory/stock-entries/<pk>/delete/` | Konfirmasi dan hapus mutasi | Staf | `inventory.views.stockentry_delete` | `inventory/stockentry_delete_confirm.html` |
| GET/POST `/inventory/ingredients/add/` | Tambah bahan | Staf, tombol dari dashboard hanya A/M | `inventory.views.ingredient_create` | `inventory/ingredient_form.html` |
| GET/POST `/inventory/ingredients/<pk>/edit/` | Edit bahan | Staf, tombol dari dashboard hanya A/M | `inventory.views.ingredient_update` | `inventory/ingredient_form.html` |
| GET/POST `/inventory/ingredients/<pk>/delete/` | Konfirmasi dan hapus bahan | Staf, tombol dari dashboard hanya A/M | `inventory.views.ingredient_delete` | `inventory/ingredient_confirm_delete.html` |
| GET `/inventory/smoothies/` | Lihat menu store akun | Staf, tautan dari dashboard hanya A/M | `inventory.views.smoothie_menu_list` | `inventory/smoothie_menu_list.html` |
| GET/POST `/inventory/smoothies/create/` | Buat menu | Staf | `inventory.views.create_smoothie_menu` | `inventory/smoothie_menu_form.html` |
| GET/POST `/inventory/smoothies/<pk>/detail/` | Lihat resep dan edit menu | Staf | `inventory.views.smoothie_detail` | `inventory/smoothie_detail.html` |
| GET/POST `/inventory/smoothies/<pk>/delete/` | Konfirmasi dan hapus menu | Staf | `inventory.views.smoothie_menu_delete` | `inventory/smoothie_menu_confirm_delete.html` |
| GET/POST `/inventory/smoothies/<pk>/add-ingredient/` | Tambah bahan ke resep menu | Staf | `inventory.views.add_smoothie_ingredient` | `inventory/smoothie_ingredient_form.html` |
| GET/POST `/inventory/smoothies/ingredients/<pk>/edit/` | Edit takaran atau bahan pada resep | Staf | `inventory.views.edit_smoothie_ingredient` | `inventory/smoothie_ingredient_form.html` |
| GET/POST `/inventory/smoothies/ingredients/<pk>/delete/` | Konfirmasi dan hapus bahan dari resep | Staf | `inventory.views.delete_smoothie_ingredient` | `inventory/smoothie_ingredient_confirm_delete.html` |

### Pelanggan

| Metode dan URL | Tujuan | Akses | View | HTML atau respons |
| --- | --- | --- | --- | --- |
| GET `/customers/` | Daftar pelanggan | Staf | `customers.views.customer_list` | `customers/customer_list.html` |
| GET/POST `/customers/add/` | Tambah pelanggan | Staf | `customers.views.add_customer` | `customers/add_customer.html` |
| GET `/customers/<pk>/` | Profil staf dan riwayat order pelanggan | Staf | `customers.views.customer_detail` | `customers/customer_detail.html` |
| GET/POST `/customers/<pk>/edit/` | Ubah profil | Staf | `customers.views.edit_customer` | `customers/edit_customer.html` |
| GET `/customers/<pk>/delete/` | Alihkan ke Manage | A | `customers.views.delete_customer` | Redirect |
| GET `/customers/spending/` | Laporan pengeluaran pelanggan | Staf | `customers.views.customer_spending_report` | `customers/customer_spending.html` |
| GET `/customers/check-phone/` | Cari pelanggan dari form POS dengan query `phone` | Staf | `customers.views.check_phone` | JSON |
| POST `/customers/create-ajax/` | Tambah pelanggan dari form POS | Staf | `customers.views.create_customer_ajax` | JSON |
| GET `/customers/passport/lookup/` | Validasi QR klaim dari POS dengan query `uuid` | Staf | `customers.views.passport_lookup` | JSON |

### Absensi, payroll dan analitik

| Metode dan URL | Tujuan | Akses | View | HTML atau respons |
| --- | --- | --- | --- | --- |
| GET `/employee/attendance/` | Absen dan ringkasan sendiri, atau daftar absensi | Staf | `employee.attendance.attendance_list` | `employee/me.html` atau `employee/attendance_list.html` |
| GET/POST `/employee/check-in/` | Absen masuk | Staf dengan akun terhubung | `employee.attendance.check_in` | `employee/check_in.html` |
| GET/POST `/employee/check-out/<attendance_id>/` | Absen pulang | Pemilik absen | `employee.attendance.check_out` | `employee/check_out.html` |
| POST `/employee/attendance/<pk>/forgot/` | Isi jam pulang dan notes karena lupa | Pemilik absen | `employee.attendance.forgot_check_out` | Redirect |
| POST `/employee/attendance/<pk>/review-note/` | Terima atau cabut notes | A/M | `employee.attendance.review_note` | Redirect |
| GET `/employee/attendance/<pk>/` | Detail catatan absensi | Staf, Blendist miliknya sendiri | `employee.attendance.attendance_detail` | `employee/attendance_detail.html` |
| GET `/employee/payrolls/` | Payroll satu baris per bulan dan karyawan. Awalnya semua bulan tahun ini, `?month=2026-12` untuk satu bulan | A/M | `employee.workforce.payroll_dashboard` | `employee/payroll_list.html` |
| GET/POST `/employee/payrolls/<employee_id>/prepare/` | Centang hari dan simpan payroll | A/M | `employee.workforce.prepare_payroll` | `employee/payroll_prepare.html` |
| GET `/employee/payroll/<pk>/` | Rincian payroll per hari | A/M | `employee.workforce.payroll_detail` | `employee/payroll_detail.html` |
| POST `/employee/payroll/<pk>/pay/` | Tandai dibayar dan catat gaji di Finance | A/M | `employee.workforce.pay_salary` | Redirect ke detail payroll |
| GET `/analytics/sales/` | Penjualan: grafik, pie, dan tabel harian. Manager hanya cabangnya | A/M | `analytics.sales_report.sales` | `analytics/sales.html` |
| GET `/analytics/` | Profit Founder. Tombol View cash out pada Cost membuka Cash flow bulan dan cabang yang sama dengan filter uang keluar. Manager dialihkan ke `/analytics/sales/` | A/M | `analytics.views.analytics_dashboard` → `analytics.founder.dashboard` untuk A | `founder/analytics.html` |
| GET/POST `/finance/` | Input manual dengan `?new=` atau `?edit=`. Tanpa itu dialihkan ke Cash flow | A | `analytics.finance.home` | `founder/finance.html` |
| GET/POST `/finance/kas/` | Saldo kas, filter, unduh CSV (`download=1`), isi saldo awal | A, POST Bimo | `analytics.finance.cash` | `founder/cash.html` atau CSV |
| GET/POST `/finance/import/` | Unggah CSV catatan lama, riwayat impor | A | `analytics.imports.upload` | `founder/import.html` |
| GET/POST `/finance/import/<pk>/` | Pratinjau, ubah, simpan atau buang impor | A | `analytics.imports.draft` | `founder/import_draft.html` |
| POST `/finance/import/<pk>/undo/` | Batalkan satu impor | A | `analytics.imports.undo` | Redirect |
| GET/POST `/finance/import/row/<uuid>/` | Ubah atau batalkan satu baris impor | A | `analytics.imports.row` | `founder/import_row.html` |
| GET `/pos/kelola/` dan `/pos/kelola/<section>/` | Manage: accounts, employees, customers, menu, addons, holidays, branches, payments | A | `core.manage.index`, `listing` | `founder/manage.html`, `founder/manage_list.html` |
| GET/POST `/pos/kelola/<section>/new/` dan `/<pk>/` | Tambah atau ubah data | A | `core.manage.edit` | `founder/manage_edit.html` |
| POST `/pos/kelola/<section>/<pk>/state/` | Hapus atau pulihkan | A | `core.manage.state` | Redirect |
| POST `/pos/kelola/accounts/<pk>/reset-link/` | Create reset link | A, akun superuser hanya superuser | `core.manage.create_reset_link` | `founder/reset_link.html` |
| GET/POST `/akun/password/<token>/` | Pemilik akun membuat password | Pemegang tautan, 24 jam, sekali pakai | `core.manage.use_reset_link` | `members/reset_link.html` |
| GET/POST `/finance/transfer/` | Reimburse dan tip | A, POST Bimo | `analytics.finance.transfers` | `founder/transfers.html` |
| POST `/finance/<uuid>/` | Batalkan transaksi sendiri sebelum lunas | A | `analytics.founder.change` | Redirect |
| GET `/finance/<uuid>/bukti/` | Foto bukti privat | A | `analytics.founder.receipt` | Gambar |
| GET `/analytics/operations/` | Dashboard durasi layanan dan snapshot stok | A/M | `analytics.views.operations_dashboard` | `analytics/operations_dashboard.html` |

Sumber daftar rute adalah [`shooties_pos/urls.py`](shooties_pos/urls.py) dan `urls.py` tiap modul. Method GET pada halaman baca menunjukkan cara halaman dipakai. Pembatasan eksplisit seperti `@require_POST` dijelaskan pada aksi terkait. View `customers.views.customer_orders` sudah ada, tetapi belum didaftarkan sebagai URL. Rute internal yang dibuat Django Admin mengikuti model yang didaftarkan di `admin.py`.

## F. Startup System

### Setup lokal Windows PowerShell

Jalankan dari folder repo yang berisi `manage.py`. Jika ini checkout baru, pastikan branch yang dipakai adalah `faris-2`. Setup ini memakai salinan SQLite dan menyimpan konfigurasi preview di `.venv`, yang diabaikan Git. Gunakan Python 3.12 sesuai `.python-version`. Kode DOKU memerlukan Python 3.9 atau lebih baru.

```powershell
git status --short --branch
if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
$previewPython = '.\.venv\Scripts\python.exe'
& $previewPython -m pip install -r requirements.txt

if (-not (Test-Path '.venv\shooties-preview.sqlite3')) {
    Copy-Item -LiteralPath 'db.sqlite3' -Destination '.venv\shooties-preview.sqlite3'
}
@'
from pathlib import Path
from shooties_pos.settings import *

DEBUG = True
ALLOWED_HOSTS = ['127.0.0.1', 'localhost']
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': Path(__file__).with_name('shooties-preview.sqlite3'),
}}
'@ | Set-Content -LiteralPath '.venv\shooties_preview_settings.py' -Encoding UTF8

$env:PYTHONPATH = (Resolve-Path '.venv').Path
$env:DJANGO_SETTINGS_MODULE = 'shooties_preview_settings'
& $previewPython manage.py check
& $previewPython manage.py migrate
```

SQLite bawaan repo sudah berisi data. Salin file itu hanya saat membuat database preview baru. `data.json` adalah fixture dalam repo dan tidak diperlukan untuk startup dari salinan tersebut. Media lokal dibaca dari `media/` kecuali `MEDIA_ROOT` diarahkan ke folder lain melalui settings preview.

### Akun dan data demo

Untuk preview yang pernah disiapkan di workspace ini, member demo memakai nomor `080000000001` dan akun staf lokal bernama `shooties_demo`. Jika memulai dari salinan baru, buat akun sendiri agar bisa menentukan password lokal.

```powershell
& $previewPython manage.py createsuperuser --username shooties_demo
& $previewPython manage.py shell
```

Di shell Python yang terbuka, jalankan blok berikut. `createsuperuser` memberi izin Django Admin, sedangkan blok ini menetapkan role aplikasi dan store.

```python
from core.models import Store, User
from customers.models import Customer

store = Store.objects.order_by('pk').first() or Store.objects.create(name='Demo')
user = User.objects.get(username='shooties_demo')
user.role = 'admin'
user.store = store
user.save(update_fields=['role', 'store'])

member, created = Customer.objects.get_or_create(
    phone='080000000001', defaults={'name': 'Shooties Demo'}
)
if created:
    passport = member.active_passport()
    passport.stamps = 3
    passport.save(update_fields=['stamps'])

exit()
```

Untuk cek per role, buat akun lokal `manager` dan `cashier` dari `/admin/` dan kaitkan ke store yang sama. Untuk uji stok dan payroll, buat bahan, resep, add-on dan karyawan demo yang mudah dibedakan dari data bawaan. Pastikan satu menu demo tersedia di store akun POS.

Untuk menguji checkout, daftar dengan nomor demo baru melalui `/member/daftar/`. Pembayaran di demo lokal hanya simulasi. Uji DOKU memakai kunci sandbox.

```powershell
& $previewPython manage.py runserver 127.0.0.1:8765
```

Buka `http://127.0.0.1:8765/` untuk portal member atau `http://127.0.0.1:8765/login/` untuk staf. Hentikan server dengan `Ctrl+C` di terminal yang menjalankannya.

### Cek singkat setelah perubahan

| Cek | Hasil yang diharapkan |
| --- | --- |
| Setup Django | `manage.py check` lolos dan `manage.py showmigrations` menampilkan migrasi aktif sudah diterapkan. |
| Portal dan login | Halaman depan terbuka, nomor demo menuju profil yang benar, dan akun staf masuk ke `/pos/`. |
| Order | Buat order demo lalu cek harga, add-on, status, timestamp, mutasi stok, dan Passport sesuai metode bayar. |
| Role dan store | Uji tombol yang terlihat serta URL langsung. Pastikan analitik menolak `cashier` dan daftar yang memakai filter store menunjukkan data yang sesuai. |
| Absensi dan payroll | Cek check-in/out, total gaji untuk satu karyawan, dan transisi ke Paid. Uji kondisi tepat di ambang bonus dan satu cup di atasnya ketika aturan gaji diubah. |
| Analitik | Cocokkan total dengan order demo. Jalankan dashboard Operations dengan store yang punya bahan agar perhitungan snapshot benar-benar berjalan. |

### Batasan dan status verifikasi

- Pada preview lokal sebelumnya, login dan halaman utama member, POS, inventory, pelanggan, absensi, payroll, dan analitik mengembalikan HTTP 200 dengan data preview saat itu. Saat menyusun dokumen ini, pengecekan Django dengan database di memori mengonfirmasi akses halaman utama staf untuk ketiga role, penolakan Analytics bagi `cashier`, dan kegagalan Operations ketika store memiliki bahan. Klaim QR sampai tuntas dan seluruh aksi tulis belum diverifikasi.
- Kamera QR, grafik, dan fitur berbagi gambar bergantung pada browser serta CDN. Uji alur tersebut di browser saat fitur terkait diubah. [`sales/tests.py`](sales/tests.py) menguji peran member, pembayaran simulasi, duplikasi, stok, stamp, dan kemunculan di POS. Tes ini tidak mencakup transfer QRIS sungguhan.
- Perubahan order perlu memeriksa stok, Passport, laporan dan payroll secara bersamaan. Sebelum mengubah akses, cek pembatasan role dan store di server serta tombol di UI. Perilaku yang tercatat di sini mengacu pada commit di bagian A.
