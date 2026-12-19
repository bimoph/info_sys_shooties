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
| Tim Shooties (member) | `core.User.role = member` dan `customers.Customer.user` | Masuk ke `/member/`, pesan smoothie, kirim referensi pembayaran QRIS, dan lihat status sendiri. Akun member tidak punya akses modul staf. |
| Pengunjung | Sesi tanpa login | Bisa membuka halaman depan dan halaman pendaftaran/masuk. Profil Passport lama tanpa akun masih dapat dibuka memakai nomor. Profil yang sudah terhubung memerlukan sesi pemilik akun. |
| Akses Django Admin | Flag `is_active`, `is_staff`, `is_superuser` dan izin model | Masuk `/admin/` memerlukan akun aktif dengan `is_staff=True`. Akses tiap model mengikuti izin Django. Role `admin` dan flag Django ini diatur terpisah. |

**Staf login** di dokumen ini mencakup `admin`, `manager`, dan `cashier`. **Store** berarti outlet yang terhubung ke akun, order, bahan, atau absensi. Filter daftar berdasarkan store hanya berlaku di view yang menerapkannya. Tombol tersembunyi di HTML tidak membatasi akses langsung ke URL.

Nama outlet untuk Tim Shooties memakai `Store.member_name`, yang membaca `display_name` dan memakai `name` jika nama tampilan kosong atau hanya berisi spasi. `display_name` bersifat opsional dan dapat diedit lewat Django Admin → Stores. Nama tampilan digunakan pada pilihan outlet, menu, pembayaran, judul halaman, dan riwayat pesanan member. Migrasi `core.0003_store_display_name` menambahkan kolom dengan nilai awal kosong serta mengisi outlet bernama `UI` menjadi **Kantin FMIPA UI (Dallas)**. Jalankan `python manage.py migrate` saat deploy untuk menerapkannya pada database yang sudah ada. Migrasi mempertahankan ID outlet beserta data dan relasinya.

| Fitur | Kegunaan | Akses yang diterapkan dan tampilan menu | Detail |
| --- | --- | --- | --- |
| Login, dashboard staf, Django Admin | Masuk ke POS dan mengelola data konfigurasi | Login publik, POS untuk staf login, Django Admin mengikuti izin Django. Navigasi umum menampilkan Analytics untuk `admin`/`manager` saat template menerima `role`. Tombol Analytics di beranda POS khusus `admin`. | [D1](#d1-login-dan-dashboard-staf) |
| Portal member dan Passport | Daftar, lihat riwayat dan stamp, buat QR klaim | Profil dan QR untuk member dengan akun hanya tersedia bagi pemilik akun. Profil lama tanpa akun tetap memakai nomor. Validasi QR di POS memerlukan staf login. | [D2](#d2-portal-member-dan-passport) |
| Order dan pembayaran member | Pilih outlet dan menu, bayar QRIS, pantau pesanan | Member hanya melihat checkout sendiri. Founder memverifikasi lintas outlet dan Manager memverifikasi outlet akun. Blendist menerima order lunas di POS. | [D8](#d8-order-dan-pembayaran-member) |
| Penjualan dan antrean | Buat order, kelola status, lihat riwayat pembayaran | Semua staf login. Tombol Order List disembunyikan untuk `cashier`, tetapi URL riwayat tetap tersedia. Aksi status dan hapus belum memeriksa role atau store order. | [D3](#d3-penjualan-dan-antrean) |
| Inventori, menu, resep, add-on | Kelola stok, menu per outlet, dan resep | Semua staf login pada rute inventori. Tombol kelola bahan/menu dan export CSV disembunyikan untuk `cashier`, tetapi server tetap menerima akses URL terkait. Konfigurasi add-on melalui Django Admin dengan izin model. | [D4](#d4-inventori-menu-dan-add-on) |
| Manajemen pelanggan | Kelola profil pelanggan, cek nomor, lihat pengeluaran | Semua staf login. Daftar, detail, dan laporan pelanggan tidak dibatasi per store. | [D5](#d5-manajemen-pelanggan) |
| Absensi dan payroll | Catat jam kerja, susun gaji, tandai pembayaran | Semua staf login. UI absensi menyembunyikan tautan daftar payroll, pilihan absensi, dan tombol Do Payroll dari `cashier`. View pembentukan dan pembayaran payroll hanya mewajibkan login. | [D6](#d6-absensi-dan-payroll) |
| Finance dan profit | Buku kas, talangan, biaya dan profit per cabang | Founder saja, termasuk akses foto bukti | [D9](#d9-finance-founder) |
| Analitik penjualan dan operasional | Lihat cup, nominal penjualan, kecepatan layanan, dan snapshot stok | `admin` dan `manager` saja. Server mengarahkan `cashier` ke halaman 403. | [D7](#d7-analitik) |

## C. Flow System

### Saat ini

1. **Order dan stok.** Staf memilih menu yang tersedia di store akun, jumlah cup, add-on, metode pembayaran, dan member jika ada. Sistem menyimpan order serta itemnya, lalu mengurangi stok bahan sesuai resep dan mencatat mutasinya. Order masuk ke antrean **Pending**, lalu staf dapat memindahkan ke **Ready** dan **Served**.
2. **Order dan Passport.** Untuk transaksi tanpa metode Passport yang terhubung ke pelanggan, jumlah cup menambah stamp sampai 5. Setelah 5 stamp, member dapat membuat QR. Saat staf menggunakan klaim yang valid pada order Passport dengan satu cup, sistem menandai hadiah terpakai dan membuka kartu baru.
3. **Absensi dan gaji.** Staf mencatat check-in dan check-out. Absensi dapat dipilih per karyawan untuk dibuatkan payroll. Sistem sudah menjumlahkan gaji berdasarkan durasi kerja dan bonus berdasarkan cup yang dilayani di store pada hari absensi. Ambang bonus sekarang **lebih dari 80 cup**. Aksi bayar hanya menandai payroll dibayar di aplikasi.
4. **Order Tim Shooties.** Member memilih outlet dan jumlah cup, membayar via QRIS, lalu mengirim nomor referensi. Founder/Manager mencocokkan transaksi masuk. Konfirmasi membuat order POS, mutasi stok, dan stamp dalam satu transaksi database. Blendist melihat order setelah transaksi tersebut berhasil.

### Ingin ditambahkan

| Perubahan | Hubungan dengan sistem saat ini |
| --- | --- |
| Setiap order mencatat revenue & cost COGS dari form expense terbaru. | Order sudah menyimpan `total_price`. OrderItem menyimpan HPP per cup saat penjualan. Lihat D10. |
| Menambahkan Expense, untuk bisa mencatat inflow dan outflow kas bisnis. | Pencatatan penjualan dan status pembayaran payroll sudah ada. Finance membaca Sales otomatis dan mencatat uang masuk serta keluar. Gaji dicatat manual. |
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

### D3. Penjualan dan antrean

- **Success Criteria** — Blendist bisa memasukkan order guest atau member, melihat cup yang harus dibuat, memindahkan status, dan membuka riwayat order.
- **Flow & Access** — `/sales/` → New Order → pilih menu, cup, add-on, pelanggan opsional, dan metode bayar → simpan. Papan memuat Pending, Ready, Served, dan ringkasan cup pending per menu. `admin` melihat order hari ini lintas store. `manager` dan `cashier` melihat store sendiri. `/sales/order_list/` selalu mengikuti store akun, termasuk untuk `admin`.
- **Business Rule** — Form memakai metode pembayaran aktif dan memilih QRIS sebagai default jika tersedia. Order mengambil menu dari store akun dan menghitung nominal dari harga menu serta add-on aktif yang terhubung, dikali jumlah cup. Penukaran Passport mensyaratkan satu cup, dan order tetap menyimpan harga nominal. Validitas UUID menentukan apakah kartu ditandai terpakai. View saat ini masih bisa menyimpan order metode Passport tanpa klaim valid. Aksi hapus mengembalikan stok berdasarkan resep yang tersedia saat penghapusan, tanpa membalik stamp atau status penukaran. Perpindahan status menyimpan atau mereset timestamp terkait.
- **Data & Relational** — `Order` punya `Store`, `PaymentMethod`, pelanggan opsional, nominal, dan status. `OrderItem` menyimpan menu dan kuantitas. `OrderItemAddOn` menghubungkan item dengan `AddOn`. Resep `SmoothieIngredient` memicu mutasi `StockEntry`, sedangkan `Customer` dan `Passport` menerima perubahan loyalti.
- **Source code** — [`sales/urls.py`](sales/urls.py), [`sales/views.py`](sales/views.py), [`sales/models.py`](sales/models.py), [`sales/forms.py`](sales/forms.py), [`templates/sales/create_order.html`](templates/sales/create_order.html), [`templates/sales/orders.html`](templates/sales/orders.html), [`templates/sales/partials/order_table.html`](templates/sales/partials/order_table.html), [`templates/sales/order_list.html`](templates/sales/order_list.html). JavaScript keranjang, validasi UI, scan, dan panggilan aksi berada di template.
- **Cara verifikasi** — Siapkan satu menu dengan resep dan add-on aktif. Buat order demo dengan 2 cup. Cek nominal, baris add-on, stok yang berkurang sesuai resep, lalu pindahkan Pending → Ready → Served. Cek order di riwayat store dan nominalnya di laporan pembayaran. Uji hapus di data demo terpisah dan cek saldo stok serta mutasi pembatalan.

### D4. Inventori, menu dan add-on

- **Success Criteria** — Staf bisa melihat saldo dan mutasi bahan. Founder/Manager menemukan menu pengelolaan resep di UI, dan akun dengan izin Django dapat mengatur add-on.
- **Flow & Access** — `/inventory/` menampilkan bahan store akun. Dari sana staf bisa tambah stok dan lihat riwayat. Halaman smoothie menampilkan menu store akun, detailnya mengubah nama/harga dan resep. Add-on dikelola lewat admin. Tautan pengelolaan dan CSV yang dibatasi tampilan dijelaskan di [bagian B](#b-feature-mapping--role-access).
- **Business Rule** — Tambah stok membuat `manual_add` dan menaikkan saldo. Pemakaian resep saat penjualan membuat `sale_deduct`; pembatalan membuat `sale_cancellation`. Edit atau hapus entri yang sudah ada mengubah histori tanpa menghitung ulang saldo bahan. Daftar mutasi untuk `cashier` hanya memuat `manual_add`. Daftar mutasi tidak memfilter store untuk ketiga role. Satu bahan hanya muncul sekali per resep. Add-on aktif dapat dipakai pada menu yang ditautkan. Pengurangan stok di POS mengikuti resep smoothie, sementara add-on belum punya relasi resep bahan.
- **Data & Relational** — `Ingredient` menyimpan satuan, saldo, ambang stok rendah, dan store. `StockEntry` menyimpan kuantitas, waktu dan jenis mutasi. `SmoothieMenu` bisa tersedia di beberapa store. `SmoothieIngredient` menghubungkan menu dan bahan. `AddOn` bisa ditautkan ke beberapa menu.
- **Source code** — [`inventory/urls.py`](inventory/urls.py), [`inventory/views.py`](inventory/views.py), [`inventory/models.py`](inventory/models.py), [`inventory/forms.py`](inventory/forms.py), [`inventory/admin.py`](inventory/admin.py), dan [`templates/inventory/`](templates/inventory/).
- **Cara verifikasi** — Tambah bahan demo dan catat stok masuk. Cek saldo serta riwayat, lalu kaitkan bahan ke satu resep dan buat order uji. Bandingkan riwayat Admin dan Cashier, termasuk hasil CSV dengan filter role yang sama. Gunakan bahan demo tersendiri untuk memeriksa efek edit dan hapus histori.

### D5. Manajemen pelanggan

- **Success Criteria** — Staf dapat mencari data pelanggan dari daftar atau saat membuat order, melihat detail dan riwayat, serta mengelola profil dan melihat peringkat pengeluaran.
- **Flow & Access** — Semua staf login dapat membuka `/customers/`, menambah, mengubah atau menghapus profil, serta membuka laporan pengeluaran. Form POS memanggil endpoint cek nomor, buat pelanggan, dan validasi Passport.
- **Business Rule** — Model mengharuskan nomor unik sesuai nilai yang tersimpan. Pencarian nomor untuk portal dan endpoint POS membandingkan digit. Endpoint tambah cepat mengembalikan pelanggan yang sudah ada jika nomornya cocok dan mengembalikan 400 jika nama atau nomor kosong. Laporan menjumlahkan `Order.total_price`, bisa difilter tanggal, dan mengurutkan nominal tertinggi dahulu. Menghapus pelanggan memutus kaitan `customer` dari order dan menghapus Passport miliknya.
- **Data & Relational** — `Customer`, `Order`, `OrderItem`, dan `Passport`. Riwayat pelanggan membaca order yang terhubung dengan profilnya.
- **Source code** — [`customers/urls.py`](customers/urls.py), [`customers/views.py`](customers/views.py), [`customers/models.py`](customers/models.py), [`customers/forms.py`](customers/forms.py), [`customers/utils.py`](customers/utils.py), dan [`templates/customers/`](templates/customers/).
- **Cara verifikasi** — Buat profil demo, cari dengan variasi spasi pada nomor di POS, dan cek hasil mengarah ke profil yang sama. Buat satu order untuk profil itu lalu cek riwayat dan laporan. Uji penghapusan hanya pada profil demo yang terpisah.

### D6. Absensi dan payroll

- **Success Criteria** — Blendist bisa mencatat jam masuk dan keluar. Founder/Manager dapat menyusun payroll untuk satu karyawan dan menandai bahwa gajinya sudah dibayar.
- **Flow & Access** — Pilih karyawan saat check-in, lalu buka absensi yang sama untuk check-out. Foto bisa disertakan. `cashier` melihat absensi hari ini di store akun. Role lain bisa memfilter lintas store. Dari daftar absensi pilih beberapa record untuk satu karyawan dan klik **Do Payroll**. Kontrol ini tampil untuk `admin`/`manager`, sementara POST dan halaman payroll hanya mewajibkan login. Model `Employee` dan akun login tidak dipasangkan lewat FK.
- **Business Rule** — Gaji dasar memakai durasi check-in sampai check-out. Durasi ≥9 jam mendapat gaji harian penuh, ≥8,5 dan <9 jam mendapat gaji harian dikurangi Rp10.000, ≥5 dan <8,5 jam mendapat setengah gaji harian, dan <5 jam mendapat Rp0. Bonus untuk **lebih dari 80 cup** adalah Rp30.000 ditambah Rp1.000 per cup di atas 80. Perhitungan memakai kuantitas item pada order dengan `served_at` di tanggal check-in dan store absensi. Payroll mengaitkan absensi yang belum punya payroll, mengambil rentang tanggal dari absensi terpilih, dan menyimpan jumlah gaji saat dibuat. Pembayaran menyimpan `is_paid` dan `paid_at`.
- **Data & Relational** — `Employee.daily_salary`, `Attendance` → `Employee`, `Store`, dan `Payroll`; gaji membaca `Order` dan `OrderItem`. Foto lokal memakai penyimpanan media Django.
- **Source code** — [`employee/urls.py`](employee/urls.py), [`employee/views.py`](employee/views.py), [`employee/models.py`](employee/models.py) (`Attendance.salary_earned`), [`employee/forms.py`](employee/forms.py), dan [`templates/employee/`](templates/employee/).
- **Cara verifikasi** — Untuk karyawan demo dengan gaji harian Rp100.000, siapkan absensi 9 jam dan 81 cup Served pada store dan tanggal yang sama. Buat payroll dan cek Rp131.000, lalu tandai dibayar. Untuk perubahan bonus, uji tepat di batas dan satu cup di atas batas. Cocokkan tanggal saat menguji absensi atau order di sekitar tengah malam.

### D7. Analitik

- **Success Criteria** — Founder dan Manager bisa melihat volume dan nominal penjualan, metode bayar, menu dan add-on populer, durasi layanan, serta ringkasan stok historis.
- **Flow & Access** — Buka `/analytics/` atau `/analytics/operations/` sebagai `admin` atau `manager`. Filter order memakai tanggal, store, menu, dan pembagian waktu. Tanggal snapshot stok di dashboard operasional bisa dipilih terpisah.
- **Business Rule** — Penjualan menjumlahkan `Order.total_price` dan kuantitas `OrderItem`. Filter menu memilih order yang punya menu terpilih, lalu agregasi membaca seluruh item dalam order tersebut. Nominal add-on pada laporan dihitung dari harga add-on saat laporan dibuka. Durasi layanan memakai selisih antara created, ready, dan served ketika timestamp tersedia. Snapshot stok ditujukan untuk pukul 23.00 Jakarta di store akun. Pengujian dengan satu bahan di store akun mengonfirmasi bahwa halaman gagal dengan `FieldError` karena view memfilter `StockEntry.store`, sementara model menghubungkan store lewat `ingredient`. Log penjualan juga menyimpan angka negatif sementara rumus snapshot mengasumsikan jumlah mutasi positif.
- **Data & Relational** — Analitik membaca `Order`, `OrderItem`, `OrderItemAddOn`, `SmoothieMenu`, `Store`, `Ingredient`, dan `StockEntry`. Perhitungan dilakukan di view, dengan Chart.js di template.
- **Source code** — [`analytics/urls.py`](analytics/urls.py), [`analytics/views.py`](analytics/views.py), [`templates/analytics/dashboard.html`](templates/analytics/dashboard.html), dan [`templates/analytics/operations_dashboard.html`](templates/analytics/operations_dashboard.html).
- **Cara verifikasi** — Dengan order demo berstatus Served, cek filter tanggal/store, total rupiah, cup, dan waktu layanan. Uji juga store dengan minimal satu bahan untuk memeriksa snapshot dan store kosong untuk melihat keadaan tanpa data. Cek `cashier` diarahkan ke `/no-permission/`.

### D8. Order dan pembayaran member

Pada preview development, pembayaran memakai **placeholder QRIS** dan tombol **I already paid**. POST dengan `action=check_payment` mensimulasikan pembayaran berhasil, lalu membuat order POS, mutasi stok, dan stamp melalui `sales.services.complete_member_checkout`. Pemanggilan ulang mengembalikan order yang sama. Checkout menyimpan `is_simulated=True` dan referensi `DEMO-…`, dan POS memberi label **Simulasi**. Data demo tersebut ikut masuk ke stok, Passport, dan laporan lokal.

Mode ini aktif bila `DEBUG=True` dan `MEMBER_PAYMENT_PLACEHOLDER=True`. Setting placeholder secara default mengikuti `DEBUG` dan dapat dimatikan lewat environment `MEMBER_PAYMENT_PLACEHOLDER=False`. Dengan `DEBUG=False`, tombol simulasi dan proses konfirmasi demo dinonaktifkan. Jalankan `python manage.py migrate` untuk menambahkan kolom `is_simulated`, termasuk saat deploy. Alur verifikasi manual yang dijelaskan berikut tetap tersedia ketika placeholder mati.

**DOKU Checkout (QRIS).** Aktif bila environment `DOKU_CLIENT_ID` dan `DOKU_SECRET_KEY` terisi. `DOKU_ENV` bernilai `sandbox` (bawaan) atau `production`. Tanpa kunci, alur placeholder/manual di atas tetap berlaku. Kode ada di [`sales/doku.py`](sales/doku.py), [`sales/doku_views.py`](sales/doku_views.py), dan `settle_gateway_payment` di [`sales/services.py`](sales/services.py).

- **Alur** — Tombol **Bayar dengan QRIS** mengirim `action=qris_ready`. Server membuat invoice 30 karakter, memanggil `POST /checkout/v1/payment` dengan `payment_method_types=["QRIS"]` dan `payment_due_date` 5 menit, menyimpan `gateway_invoice` serta `gateway_url`, memulai tenggat 5 menit, lalu mengarahkan member ke halaman DOKU. DOKU mengembalikan member ke detail checkout.
- **Konfirmasi otomatis** — DOKU mengirim HTTP Notification ke `POST /payments/doku/notify/`. Signature HMAC-SHA256 (Client-Id, Request-Id, Request-Timestamp, Request-Target = path URL, Digest body) diverifikasi dengan Secret Key. Hanya `transaction.status = SUCCESS` yang diproses. Pembayaran dicatat di `gateway_paid_at`/`gateway_amount`, lalu `complete_member_checkout` membuat order POS, mutasi stok, dan stamp. Notifikasi ulang tidak membuat order ganda. Referensi tersimpan sebagai `DOKU-<invoice>`.
- **Cek manual** — Tombol **Saya sudah bayar · Cek pembayaran** memanggil `GET /orders/v1/status/<invoice>`. Pembayaran yang `transaction.date`-nya sebelum tenggat tetap diterima walau notifikasi atau pengecekan datang setelah waktu habis. Pembatalan oleh member juga mengecek status DOKU lebih dulu.
- **Tindak lanjut** — Pembayaran DOKU yang nominalnya berbeda, terlambat, atau masuk setelah pesanan dibatalkan tidak membuat order. Daftarnya tampil di **Verifikasi QRIS Member** sebagai *Pembayaran DOKU perlu tindak lanjut*. Founder/Manager menghubungi pelanggan untuk refund atau pesanan manual, lalu menandai sudah ditindaklanjuti (`gateway_resolved_at`). Refund lewat API DOKU belum dibuat.
- **Sandbox** — Pembayaran dengan `DOKU_ENV=sandbox` ditandai `is_simulated=True` sehingga POS memberi label **Simulasi**. Pastikan `DOKU_ENV=production` dengan kunci produksi sebelum menerima transaksi sungguhan.
- **Cadangan manual** — Jika DOKU gagal dibuka, halaman menawarkan **Bayar manual via QRIS outlet**, yang memakai alur referensi dan verifikasi staf.
- **Setup** — Isi Notification URL di DOKU Back Office dengan `https://<domain>/payments/doku/notify/`. URL harus publik dan HTTPS. Untuk uji lokal gunakan tunnel seperti localhost.run (ngrok tidak didukung DOKU), atau gunakan tombol cek pembayaran. Jalankan `python manage.py migrate` untuk migrasi `sales.0009_member_doku_gateway`.

Pendaftaran dari tombol **Daftar Tim Shooties** pada profil Passport memakai tautan bertanda tangan dengan masa berlaku satu jam. Form mengisi nama dan nomor telepon dari Customer yang sama dan meminta password beserta konfirmasinya. Akun terhubung ke profil lama sehingga stamp serta riwayat order tetap mengikuti Customer tersebut. Login member memakai nomor telepon dan password. Username internal dibuat otomatis. Profil lama masih terbuka berdasarkan nomor tanpa OTP, sehingga pendaftaran dari profil tersebut mengikuti akses publik yang sudah ada.

- **Success Criteria** — Tim Shooties bisa daftar/masuk, memilih outlet dan menu, mengirim referensi QRIS, serta melihat status pesanan sendiri. Blendist melihat pesanan setelah pembayaran dikonfirmasi dan order berhasil dibuat.
- **Flow & Access** — Tamu membuka `/member/` → pilih cabang, menu dan jumlah cup serta jam ambil → Cek pesanan → masuk atau daftar → ringkasan, metode dan konfirmasi. Sesi `smoothie_cart` menyimpan pilihan. Sistem mengecek ulang menu dan harga sebelum membuka checkout. Detail checkout membaca `?status=1` setiap 8 detik selama tab aktif sampai pesanan diambil. Hanya pemilik yang bisa membaca status. Demo lokal memakai **I already paid**. **Cek pembayaran** membaca status tersimpan. Bila DOKU aktif, member membayar di halaman QRIS DOKU dan order dibuat otomatis. Dalam mode manual, member membayar via QRIS outlet lalu mengirim referensi. Founder atau Manager membuka **Verifikasi QRIS Member** di POS untuk mencocokkan nominal dan referensi dengan catatan transaksi resmi. Manager hanya memverifikasi outletnya. Setelah disetujui, order masuk Pending dan Blendist bisa menandai Ready atau Served di outletnya. Profil lama dihubungkan melalui tombol daftar pada halaman Passport.
- **Foto menu Home** — `inventory/catalog.py` mencocokkan nama menu dengan empat foto bawaan di `static/menu/` memakai `slugify`. Menu lain memakai ilustrasi cup. Menu andalan tanpa harga valid atau relasi ke cabang terpilih tampil sebagai **Belum tersedia** tanpa tombol pesan. Saat mengganti nama, cek kembali pemetaan foto. Deploy aset dengan `python manage.py collectstatic --noinput`.
- **Foto khusus** — Django Admin → Smoothie menus → Picture. Foto unggahan didahulukan. Kosongkan untuk memakai gambar bawaan. Jalankan `python manage.py migrate` untuk menambah kolom opsional. Produksi perlu penyimpanan media persisten dan akses baca melalui `MEDIA_URL`. Unggahan tidak ikut `collectstatic`.
- **Promo Passport** — Beli 5 cup berbayar untuk membuka 1 cup gratis. Banner mengarah ke profil member atau pencarian Passport untuk tamu. Tambahkan tautan promo di `.promo-track` pada `templates/members/promos.html` untuk mengaktifkan geser horizontal dan indikator halaman.
- **Pengambilan** — `sales/pickup.py` membuat pilihan hari ini dalam WIB setiap 5 menit, mulai dari waktu checkout + 10 menit dibulatkan ke atas hingga 17.30. Batas checkout 17.20 tepat. Jam buka belum diatur. Pilihan paling cepat dihitung ulang setelah login. Waktu khusus yang kedaluwarsa harus dipilih ulang. Checkout baru yang belum dikonfirmasi saat jadwal lewat tidak bisa dibayar atau disetujui. Outlet perlu menindaklanjuti transfer yang terlambat secara manual.
- **Tip dan pembayaran** — `MemberCheckout.total_price` untuk QRIS adalah nominal pembayaran termasuk `tip`. `Order.total_price` hanya subtotal smoothie. Tip tidak menambah stamp. Verifikasi manual mencocokkan total termasuk tip. Nominal ini juga menjadi acuan integrasi QRIS dinamis ke depan. Migrasi `sales.0006_member_pickup_tip` mempertahankan checkout lama tanpa jadwal dengan tip nol. Jalankan `python manage.py migrate` saat deploy.
- **Metode pembayaran member** — Pilih QRIS atau Shooties Passport. Passport menukar tepat 1 cup Rp20.000 dengan 5 stamp milik member, tanpa tip atau tambahan QRIS. Checkout menyimpan kartu yang dipilih. Konfirmasi mengunci kartu, menukar sekali, mengurangi stok, dan membuka kartu kosong tanpa stamp baru. Seperti POS, nilai nominal order tetap Rp20.000. Gunakan `amount_due` untuk uang yang harus dibayar, yaitu Rp0 pada Passport.
- **Timer dan pembatalan** — Migrasi `sales.0007_member_payment_window` menambah kolom opsional. Migrasi `sales.0008_qris_activation` memisahkan persiapan QRIS dari pembayaran. Timer 5 menit dimulai sekali lewat POST `action=qris_ready` setelah gambar QRIS dimuat, simulasi dibuka, atau pelanggan mengonfirmasi kode outlet tersedia. Tenggat dihitung server. Tanpa pembayaran atau referensi tepat waktu, status otomatis dibatalkan dan pembayaran diblokir. POST `action=cancel` pada detail checkout hanya untuk pemilik sebelum pembayaran, pengiriman referensi, atau kedaluwarsa. Riwayat tetap tersimpan. Konfirmasi Passport langsung menukar hadiah tanpa timer. POST `action=redeem` hanya untuk checkout lama. Referensi QRIS yang masuk tepat waktu boleh diverifikasi sampai jam ambil. Koreksi tetap mengikuti tenggat awal. Jika sudah transfer dan waktu habis, hubungi outlet. Checkout lama tanpa tenggat tetap mengikuti aturan sebelumnya.
- **Cek jadwal dan tip** — Pilih 1 cup Rp20.000 dan tip Rp5.000. Checkout menampilkan Rp25.000, POS menampilkan jadwal, penjualan Rp20.000 dan tip Rp5.000. Uji otomatis di `sales/tests.py` mencakup batas waktu, pilihan kedaluwarsa, nominal kustom dan input salah.
- **Business Rule** — Checkout memakai harga menu dari server dalam rupiah utuh dan menyimpan harga saat checkout dibuat. Kiriman referensi belum menandai pembayaran lunas. Founder/Manager bisa meminta koreksi. Satu referensi hanya bisa disetujui sekali per outlet. Persetujuan membuat order, item, mutasi stok, dan stamp secara atomik. Checkout belum mereservasi stok. Order member lunas tidak bisa dihapus dari POS. Add-on dan refund belum tersedia di checkout member. Konfirmasi otomatis tersedia lewat DOKU.
- **Data & Relational** — `Customer.user`, `Store.qris_image_url`, `MemberCheckout`, dan `MemberCheckoutItem`. Checkout baru membuat `Order` dan `OrderItem` saat disetujui, memakai `PaymentMethod` QRIS aktif, dan menambah stamp melalui `Customer`.
- **Source code** — [`customers/member_views.py`](customers/member_views.py), [`sales/member_payments.py`](sales/member_payments.py), [`sales/services.py`](sales/services.py), [`sales/models.py`](sales/models.py), [`templates/members/`](templates/members/), dan [`templates/sales/member_payments.html`](templates/sales/member_payments.html).
- **Cara verifikasi** — Buat checkout demo 2 cup sebagai member. Cek order belum muncul di POS setelah referensi dikirim. Coba nominal salah sebagai Manager, lalu nominal tepat. Cek satu order muncul sebagai **Tim Shooties · Lunas** di POS Blendist, stok berkurang, stamp bertambah, dan status Ready terlihat di akun member.

### D9. Finance Founder

- **Akun** — Setelah migrate, jalankan `python manage.py setup_founders` dan `python manage.py changepassword USERNAME` per akun. Username bentrok memakai awalan founder_. Role aplikasi admin tanpa akses Django Admin. FounderSeat mengikat hak transfer ke akun Bimo. Faris dan Dije otomatis menalangi pengeluaran, Bimo memakai kas bisnis.
- **Pelunasan** — Talangin menyimpan satu transfer eksternal untuk seluruh talangan aktif per nama PIC lintas cabang dan bulan. Catatan lunas terkunci. Periksa ejaan PIC. Perubahan rincian sejak halaman dibuka membatalkan konfirmasi.
- **Tip** — Tip order asli dibagi per hari WIB dan cabang ke staff unik yang check-in. Sisa rupiah diprioritaskan ke penerima dengan akumulasi pembulatan terkecil bulan itu. Tanpa kehadiran, tip menunggu. Mulai tanggal 1 berikutnya Bimo mencatat transfer per orang dan bulan. TipShare mengunci pembagian tiap hari terkait saat pembayaran pertama. Cocokkan penyaluran manual lama sebelum transfer.

- **Success Criteria** — Founder membandingkan arus kas dan profit per cabang, mencatat transaksi dan memantau talangan. Home masih placeholder.
- **Flow & Access** — Masuk sebagai admin → Finance → Catat transaksi → pilih jenis dan kategori → simpan. Pencatat dapat mengedit atau membatalkan transaksi sendiri sebelum lunas. Koreksi menyimpan versi lama melalui Entry.replaces. Analytics memakai satu filter bulan dan cabang. Klik bulan pada grafik untuk melihat rinciannya. Manager tetap melihat Analytics lama.
- **Business Rule** — Pendapatan = penjualan dibayar + pendapatan lain. Profit = pendapatan − biaya operasional − bahan terpakai (COGS). HPP otomatis mencakup cup gratis. COGS manual hanya untuk biaya tambahan yang belum terhitung. Pembelian stok, modal, dan pokok pinjaman hanya memengaruhi kas. Tip terpisah dari kas bisnis dan profit. Biaya talangan dihitung pada tanggal transaksi, kas keluar pada tanggal penggantian. Pembatalan mengeluarkan catatan dari semua periode. Profit bersifat sementara selama biaya belum lengkap. Peringatan menunjukkan bulan dengan cup tanpa HPP tersimpan.
- **Data & Relational** — Baca langsung Order, OrderItem, PaymentMethod dan MemberCheckout menurut tanggal order WIB. Order POS diasumsikan dibayar, Passport Rp0, simulasi dikecualikan. Penghapusan atau perubahan Sales ikut mengubah laporan. Tidak ada sinkronisasi otomatis Payroll. Entry menyimpan cabang, tanggal, PIC, pencatat, bukti privat hingga 3 MB di database, status penggantian dan pembatalan.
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
- **Diskusi terpisah berikutnya** — Pertimbangkan Resend untuk pemulihan password member melalui email terverifikasi. Belum diimplementasikan.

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
| POST `/member/keluar/` | Logout member | Member pada UI | Django `LogoutView` | Redirect ke halaman depan |
| GET/POST `/member/ringkasan/<draft_id>/` | Cek rincian, pilih metode dan tip, konfirmasi setelah harga dan jadwal dicek ulang | Member, draf sesi sendiri | `customers.member_views.review_cart` | `members/review.html` |
| GET/POST `/member/menu/<store_id>/` | Lihat menu dan simpan pilihan | Publik, checkout khusus member | `customers.member_views.create_checkout` | `members/menu.html` |
| GET/POST `/member/pesanan/<checkout_id>/` | Cek status, buka pembayaran DOKU, cek status DOKU, atau kirim referensi QRIS manual | Pemilik checkout | `customers.member_views.checkout_detail` | `members/checkout.html` |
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
| GET `/sales/member-payments/` | Daftar pembayaran member menunggu verifikasi | A/M, Manager hanya outlet akun | `sales.member_payments.queue` | `sales/member_payments.html` |
| POST `/sales/member-payments/<checkout_id>/review/` | Setujui nominal QRIS atau minta koreksi | A/M, Manager hanya outlet akun | `sales.member_payments.review` | Redirect ke daftar verifikasi |
| POST `/sales/member-payments/<checkout_id>/resolve/` | Tandai pembayaran DOKU bermasalah sudah ditindaklanjuti | A/M, Manager hanya outlet akun | `sales.member_payments.resolve_gateway` | Redirect ke daftar verifikasi |
| GET/POST `/sales/create-order` | Form dan simpan order. Rute ini tanpa slash penutup | Staf | `sales.views.create_order` | `sales/create_order.html` |
| GET `/sales/order_list/` | Riwayat order, filter tanggal, total per metode bayar | Staf, store akun. Tautan di UI hanya A/M | `sales.views.order_list` | `sales/order_list.html` |
| POST `/sales/mark-ready/<order_id>/` | Tandai Ready | Staf | `sales.views.mark_ready` | HTTP 204 |
| POST `/sales/mark-served/<order_id>/` | Tandai Served | Staf | `sales.views.mark_served` | HTTP 204 |
| POST `/sales/move-to-pending/<order_id>/` | Kembalikan ke Pending | Staf | `sales.views.move_to_pending` | HTTP 204 |
| POST `/sales/move-to-ready/<order_id>/` | Kembalikan ke Ready | Staf | `sales.views.move_to_ready` | HTTP 204 |
| POST `/sales/delete-order/<order_id>/` | Hapus order dan kembalikan bahan | Staf | `sales.views.delete_order` | HTTP 204 |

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
| GET/POST `/customers/<pk>/delete/` | Konfirmasi dan hapus profil | Staf | `customers.views.delete_customer` | `customers/customer_confirm_delete.html` |
| GET `/customers/spending/` | Laporan pengeluaran pelanggan | Staf | `customers.views.customer_spending_report` | `customers/customer_spending.html` |
| GET `/customers/check-phone/` | Cari pelanggan dari form POS dengan query `phone` | Staf | `customers.views.check_phone` | JSON |
| POST `/customers/create-ajax/` | Tambah pelanggan dari form POS | Staf | `customers.views.create_customer_ajax` | JSON |
| GET `/customers/passport/lookup/` | Validasi QR klaim dari POS dengan query `uuid` | Staf | `customers.views.passport_lookup` | JSON |

### Absensi, payroll dan analitik

| Metode dan URL | Tujuan | Akses | View | HTML atau respons |
| --- | --- | --- | --- | --- |
| GET/POST `/employee/attendance/` | Daftar absensi, buat payroll dari pilihan | Staf, kontrol buat payroll di UI hanya A/M | `employee.views.attendance_list` | `employee/attendance_list.html` |
| GET/POST `/employee/check-in/` | Form dan pencatatan jam masuk | Staf | `employee.views.check_in` | `employee/check_in.html` |
| GET/POST `/employee/check-out/<attendance_id>/` | Form dan pencatatan jam keluar | Staf | `employee.views.check_out` | `employee/check_out.html` |
| GET `/employee/attendance/<pk>/` | Detail catatan absensi | Staf | `employee.views.attendance_detail` | `employee/attendance_detail.html` |
| GET `/employee/payrolls/` | Daftar payroll | Staf, tautan dari absensi hanya A/M | `employee.views.payroll_list` | `employee/payroll_list.html` |
| GET `/employee/payroll/<pk>/` | Rincian payroll dan absensi terkait | Staf | `employee.views.payroll_detail` | `employee/payroll_detail.html` |
| POST `/employee/payroll/<pk>/pay/` | Tandai gaji dibayar | Staf. UI mengirim POST, tetapi view juga memproses GET | `employee.views.pay_salary` | Redirect ke detail payroll |
| GET `/analytics/` | Profit Founder atau penjualan Manager | A/M | `analytics.views.analytics_dashboard` → `analytics.founder.dashboard` untuk A | `founder/analytics.html` atau `analytics/dashboard.html` |
| GET `/analytics/sales/` | Laporan Sales lama | A/M | `analytics.views.analytics_dashboard` | `analytics/dashboard.html` |
| GET/POST `/finance/` | Menu dan input manual | A | `analytics.finance.home` | `founder/finance.html` |
| GET `/finance/kas/` | Filter, cari dan paginasi | A | `analytics.finance.cash` | `founder/cash.html` |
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

Untuk menguji checkout, daftar dengan nomor demo baru melalui `/member/daftar/`. Founder dapat mengisi **QRIS image URL** dengan URL gambar QRIS resmi outlet lewat Django Admin → Stores. Pada demo lokal, gunakan referensi dummy untuk menguji verifikasi tanpa transfer sungguhan. Lakukan uji transaksi QRIS sungguhan hanya setelah outlet mengonfirmasi metode dan QR resminya.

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
- Kamera QR, grafik, dan fitur berbagi gambar bergantung pada browser serta CDN. Uji alur tersebut di browser saat fitur terkait diubah. [`sales/tests.py`](sales/tests.py) menguji peran member, verifikasi pembayaran lokal, duplikasi, stok, stamp, dan kemunculan di POS. Verifikasi ini tidak mencakup transfer QRIS sungguhan.
- Perubahan order perlu memeriksa stok, Passport, laporan dan payroll secara bersamaan. Sebelum mengubah akses, cek pembatasan role dan store di server serta tombol di UI. Perilaku yang tercatat di sini mengacu pada commit di bagian A.
