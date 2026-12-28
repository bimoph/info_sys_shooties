from django import template
from django.template.defaultfilters import date as date_format
from django.utils import translation
from django.utils.html import format_html
from django.utils import timezone

from inventory.units import shown_number, shown_unit

register = template.Library()
# One set of line icons, drawn like the Member dock and the founder menu.
ICONS = {
    'home': 'm3 10 9-7 9 7M5 9v12h5v-7h4v7h5V9', 'order': 'M5 3h14v18l-4-2-3 2-3-2-4 2zM9 8h6M9 12h4',
    'stock': 'm3 7 9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10', 'person': 'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21a8 8 0 0 1 16 0',
    'clock': 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2', 'plus': 'M12 5v14M5 12h14', 'check': 'm5 12 5 5 9-10', 'checks': 'm2 12 5 5 9-10M12 16l1 1 9-10',
    'cup': 'M6 8h12l-1.5 13h-9zM5 8l1-3h12l1 3M13 5l1-3h3', 'bag': 'M5 8h14l1 13H4zM9 8V6a3 3 0 0 1 6 0v2',
    'bell': 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4', 'bell-off': 'M6 16V11a6 6 0 0 1 9-5.2M18 11v5l2 2H8M10 21h4M4 4l16 16',
    'pause': 'M9 5v14M15 5v14', 'play': 'M7 4v16l13-8z', 'history': 'M4 5v5h5M4.5 10A8 8 0 1 1 4 14M12 8v5l3 2',
    'search': 'M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0M16 16l5 5', 'qr': 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h3v3h-3zM20 14v6h-6',
    'camera': 'M3 7h4l2-3h6l2 3h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0', 'calendar': 'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4',
    'money': 'M20 7H4V5l14-2v4M4 7v13h16V7m0 5h-5v4h5', 'chart': 'M4 20h16M6 16V9m6 7V4m6 12v-5', 'close': 'M6 6l12 12M18 6 6 18',
    'edit': 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4', 'trash': 'M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6',
    'download': 'M12 4v11M7 11l5 5 5-5M4 20h16', 'upload': 'M12 16V4M7 9l5-5 5 5M4 20h16', 'filter': 'M4 6h16M7 12h10M10 18h4', 'back': 'M15 5l-7 7 7 7', 'next': 'm9 5 7 7-7 7', 'cart': 'M3 4h3l2 11h10l2-8H7M10 20h.01M17 20h.01',
    'undo': 'M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3', 'login': 'M14 4h6v16h-6M4 12h11M11 8l4 4-4 4', 'logout': 'M10 4H4v16h6M9 12h11M16 8l4 4-4 4',
}
# Manage sections, by their key in core.manage.SECTIONS.
ICONS.update({
    'accounts': 'M12 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 21a6.5 6.5 0 0 1 11-5M22 14.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M17.7 16.3 14 20l2 2',
    'employees': 'M4 7h16v14H4zM9 7V3h6v4M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0M8 18a4 4 0 0 1 8 0',
    'customers': 'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 21a7 7 0 0 1 14 0M16 4.5a4 4 0 0 1 0 7M18.5 15a7 7 0 0 1 3.5 6',
    'menu': ICONS['cup'], 'recipes': 'M6 4h12v17H6zM9 4V2h6v2M9 10h6M9 14h6M9 18h3', 'addons': 'M4 4h16v16H4zM12 8v8M8 12h8', 'holidays': ICONS['calendar'],
    'branches': 'M4 10v11h16V10M3 10l2-7h14l2 7zM10 21v-6h4v6', 'payments': 'M3 6h18v13H3zM3 10h18M7 15h4',
})
LABELS = {'name': 'Nama', 'phone': 'Nomor HP', 'unit': 'Satuan', 'quantity_in_stock': 'Sisa stok',
          'low_stock_threshold': 'Batas menipis', 'price': 'Harga (Rp)', 'ingredient': 'Bahan',
          'amount': 'Jumlah per cup', 'quantity': 'Jumlah'}

# Pages shared with Blendist: founder and manager read these titles and labels in English.
FOUNDER_EN = {
    'Lepas member': 'Remove member',
    'Lihat keranjang': 'View cart',
    'Pakai gratis 1 cup': 'Use 1 free cup',
    'Pakai member ini': 'Use this member',
    'Scan QR member': 'Scan member QR',
    'Scan lagi': 'Scan again',
    'Tanpa add-on': 'No add-ons',
    'Tutup': 'Close',
    'Tutup kamera': 'Close camera',
    'Antrean pesanan': 'Queue',
    'Detail absen': 'Attendance detail',
    'Catatan (opsional)': 'Notes (optional)',
    'Jenis izin': 'Leave type',
    'Tanggal mulai': 'Start date',
    'Tanggal selesai': 'End date',
    'Izin saya': 'My leave',
    'Riwayat izin': 'Leave history',
    'Ajukan izin': 'Request leave',
    'Hai': 'Hi',
    'Siap bikin smoothies hari ini?': 'Ready to make smoothies today?',
    'menunggu dibuat': 'waiting to be made',
    'Tidak ada yang menunggu': 'Nothing waiting',
    'Online tutup': 'Online paused',
    'bahan menipis': 'ingredients low',
    'Tidak ada bahan yang menipis': 'No ingredients running low',
    'Cari atau tambah pelanggan': 'Find or add customers',
    'Akunmu belum terhubung ke outlet': 'Your account has no branch yet',
    'Izin lainnya': 'Other',
    'Diajukan': 'Requested',
    'Ditinjau oleh': 'Reviewed by',
    'Batalkan': 'Undo',
    'Batalkan keputusan': 'Undo decision',
    'Menunggu persetujuan': 'Waiting for approval',
    'Jenis': 'Type',
    'Tanggal izin': 'Leave date',
    'Ditinjau': 'Reviewed',
    'Sebelumnya': 'Previous',
    'Berikutnya': 'Next',
    'Ambil foto': 'Take photo',
    'Foto ulang': 'Retake',
    'Coba lagi': 'Try again',
    'Nama pelanggan': 'Customer name',
    'Pilih member': 'Choose member',
    'Keranjang': 'Cart',
    'Buat pesanan': 'Create order',
    'Stok': 'Stock', 'Bahan': 'Ingredient', 'Sisa': 'Left', 'Batas menipis': 'Low at', 'Menipis': 'Low', 'Aman': 'OK', 'Aksi': 'Action',
    'Menu dan resep': 'Menu & recipes', 'Bahan baru': 'New ingredient', 'Riwayat stok': 'Stock history', 'Betulkan stok': 'Correct stock', 'dibetulkan': 'corrected', 'Sisa yang benar': 'Correct amount', 'Buah': 'Fruit', 'Bubuk': 'Powder', 'Cairan': 'Liquid', 'Kemasan': 'Packaging', 'Lainnya': 'Other', 'Update stok': 'Update stock', 'Simpan stok': 'Save stock', 'Tercatat': 'Recorded', 'Sisa sekarang': 'Left now',
    'Tempel catatan': 'Paste a note', 'Catatan stok hari ini': 'Stock note', 'Baca catatan': 'Read note', 'Jam update': 'Updated at', 'Oleh': 'By', 'oleh': 'by', 'Semua perubahan stok': 'All stock changes', 'Tambah stok': 'Add stock',
    'Unduh CSV': 'Download CSV', 'Waktu': 'Time', 'Jumlah': 'Quantity', 'Alasan': 'Reason', 'Otomatis': 'Automatic',
    'Resep per cup': 'Recipe per cup', 'Tambah bahan': 'Add ingredient', 'Harga': 'Price', 'Resep': 'Recipe', 'Ubah resep': 'Edit recipe', 'Ubah menu': 'Edit menu', 'Menu baru': 'New menu',
    'Ubah catatan stok': 'Edit stock record', 'Hapus catatan stok': 'Delete stock record', 'Hapus bahan': 'Delete ingredient',
    'Hapus menu': 'Delete menu', 'Hapus bahan dari resep': 'Remove ingredient from recipe', 'Hapus': 'Delete', 'Ubah': 'Edit', 'Batal': 'Cancel',
    'Simpan': 'Save', 'Kembali': 'Back', 'Cabang': 'Branch', 'Outlet': 'Branch', 'Kosongkan': 'Clear', 'Kurangi': 'Less', 'Tambah': 'Add',
    'Tutup pesanan online?': 'Pause online orders?', 'Buka pesanan online lagi?': 'Reopen online orders?',
    'Ya, tutup': 'Yes, pause', 'Ya, buka': 'Yes, reopen',
    'Pesanan': 'Orders', 'Pesanan baru': 'New order', 'Tutup pesanan online': 'Pause online orders', 'Buka lagi': 'Reopen',
    'Alasan pembatalan': 'Cancellation reason', 'Salah input': 'Wrong input', 'Pelanggan batal': 'Customer cancelled', 'Bahan habis': 'Out of stock',
    'Batalkan pesanan': 'Cancel order', 'Masuk': 'In', 'Nama': 'Name', 'Ambil': 'Pickup', 'Langsung': 'Walk-in', 'Baru': 'New',
    'Isi pesanan': 'Items', 'Belum lengkap': 'Incomplete', 'Kembalikan ke Ready': 'Back to Ready', 'Kembalikan ke Pending': 'Back to Pending',
    'Riwayat pesanan': 'Order history', 'Dari': 'From', 'Sampai': 'To', 'sampai': 'to', 'Tampilkan': 'Show',
    'Total per metode bayar': 'Total per payment method', 'Metode bayar': 'Payment method', 'Belum dicatat': 'Not recorded',
    'Dibatalkan': 'Cancelled', 'Pelanggan': 'Customers', 'Pelanggan baru': 'New customer', 'Total belanja': 'Total spent',
    'Total belanja pelanggan': 'Customer spending', 'Nomor HP': 'Phone', 'Bergabung': 'Joined', 'Cari nama atau nomor': 'Search name or number',
    'Tanggal': 'Date', 'Pembayaran': 'Payment', 'Satuan': 'Unit', 'Sisa stok': 'Stock left', 'Harga (Rp)': 'Price (Rp)',
    'Jumlah per cup': 'Amount per cup', 'Absen': 'Attendance', 'Absen untuk karyawan': 'Check in for employee', 'Semua karyawan': 'All employees',
    'Semua outlet': 'All branches', 'Karyawan': 'Employee', 'Pulang': 'Out', 'Absen masuk': 'Check in', 'Absen pulang': 'Check out',
    'Belum ada': 'Missing', 'Tersimpan': 'Saved', 'Belum': 'Not yet', 'Menunggu': 'Waiting', 'Diterima': 'Accepted', 'Dicabut': 'Revoked',
    'Disetujui': 'Approved', 'Ditolak': 'Rejected', 'Sakit': 'Sick', 'Kirim absen masuk': 'Submit check-in', 'Kirim absen pulang': 'Submit check-out',
    'Izin tim': 'Leave', 'Semua': 'All', 'Setujui': 'Approve', 'Tolak': 'Reject', 'Bulan': 'Month', 'Semua bulan': 'All months', 'Total tersimpan': 'Total saved',
    'Periode': 'Period', 'Hari dibayar': 'Paid days', 'Belum direkap': 'Not reviewed', 'Hari belum direkap': 'Days to review',
    'Tidak tercatat': 'Not recorded', 'Dibayar sebagian': 'Partly paid', 'Belum dibayar': 'Unpaid', 'Sudah dibayar': 'Paid',
    'Cek hari kerja': 'Review days', 'Tandai dibayar': 'Mark as paid', 'Total gaji': 'Total salary', 'Gaji': 'Salary', 'Tidak dibayar': 'Unpaid day',
    'Tidak ada absen': 'No attendance', 'Jam': 'Hours', 'Riwayat': 'History', 'Sudah dicatat di Finance': 'Already recorded in Finance',
    'Simpan payroll': 'Save payroll', 'Jam pulang yang benar': 'Correct check-out time', 'Alasan mencabut': 'Reason for revoking', 'Terima': 'Accept',
    'Cabut dan ganti jam': 'Revoke and change time',
}


@register.filter
def label_id(field):
    """Indonesian label for the current screens. Web V1 shows the form's own English label."""
    return LABELS.get(field.name, field.label)


@register.filter
def hours_so_far(shift):
    """Web V1 attendance table."""
    return round(((shift.check_out or timezone.now()) - shift.check_in).total_seconds() / 3600, 2)


@register.filter
def shift_salary(shift):
    """Web V1 attendance detail."""
    return sum(shift.salary_breakdown())


@register.simple_tag
def icon(name, extra=''):
    return format_html('<svg class="i {}" viewBox="0 0 24 24" aria-hidden="true"><path d="{}"/></svg>', extra, ICONS[name])


@register.filter
def stock(value, unit):
    """An amount of stock the way people say it: 5,3 kg, 9,5 liter, 400 pcs."""
    return f'{shown_number(value or 0, unit)} {shown_unit(unit)[0]}'


@register.filter
def stock_unit(unit):
    return shown_unit(unit)[0]


@register.filter(expects_localtime=True)
def edate(value, fmt):
    """Date with English month and day names, for founder pages."""
    with translation.override('en'):
        return date_format(value, fmt)


def in_english(context):
    return getattr(context.get('user'), 'role', '') in ('admin', 'manager')


@register.simple_tag(takes_context=True)
def say(context, text):
    """A title or label: English for founder and manager, Indonesian for Blendist."""
    return FOUNDER_EN.get(str(text), text) if in_english(context) else text


@register.simple_tag(takes_context=True)
def when(context, value, fmt):
    """A date in the same language as the labels around it."""
    value = timezone.template_localtime(value)
    return edate(value, fmt) if in_english(context) else date_format(value, fmt)
