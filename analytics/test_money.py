import json
from datetime import date, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Store, User
from employee.models import Employee, Payroll, PayrollDay
from sales.models import Order, PaymentMethod
from .finance import balance
from .founder import report
from .imports import read_amount, read_date
from .models import CashOpening, Entry, FounderSeat, ImportBatch

FIXED = '''Date,Category,Description,Amount (IDR),Store
4/1/2025,Store Renovation,Meja,"Rp5,000,000",UI
4/2/2025,Salary,,750000,Entah
,Rent,Tanpa tanggal,"Rp1,000",UI
'''
REVENUE = 'Date,Description,Amount (IDR)\n4/1/2025,QRIS,"Rp200,000"\n4/1/2025,Cash,"Rp50,000"\n'


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class MoneyTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name='UI')
        call_command('setup_founders', verbosity=0)
        self.bimo, self.faris = [FounderSeat.objects.get(name=n).user for n in ('Bimo', 'Faris')]
        self.today = timezone.localdate()
        self.client.force_login(self.bimo)

    def entry(self, amount, category='operation', **extra):
        return Entry.objects.create(store=self.store, name='x', amount=amount, category=category, pic='p', created_by=self.bimo, **extra)

    def opening(self, days=10, amount=1000000):
        return self.client.post(reverse('finance_cash'), {'amount': amount, 'date': (self.today - timedelta(days=days)).isoformat()})

    def upload(self, text, kind='out', name='a.csv'):
        return self.client.post(reverse('finance_import'), {'kind': kind, 'file': SimpleUploadedFile(name, text.encode())})

    def save(self, batch, rows):
        return self.client.post(reverse('import_draft', args=[batch.pk]), {'action': 'save', 'rows': json.dumps(rows)})

    def test_balance_counts_each_movement_once(self):
        self.client.force_login(self.faris)
        self.assertEqual(self.opening().status_code, 403)
        self.client.force_login(self.bimo)
        self.assertIsNone(balance())
        self.opening()
        old = self.today - timedelta(days=30)
        self.entry(100000)
        self.entry(7, date=old)
        self.entry(50000, 'capital')
        self.entry(9, 'tips')
        self.entry(11, 'cogs')
        self.entry(13, voided_at=timezone.now())
        self.entry(20000, advanced=True)
        self.entry(30000, advanced=True, date=old, settled=self.today)
        for name, amount in (('QRIS', 40000), ('Shooties Passport', 20000)):
            Order.objects.create(name='o', store=self.store, total_price=amount, payment_method=PaymentMethod.objects.get(name=name))
        cancelled = Order.objects.create(name='o', store=self.store, total_price=999)
        cancelled.cancelled_at = timezone.now()
        cancelled.save()
        self.assertEqual(balance(), 1000000 - 100000 + 50000 - 30000 + 40000)
        self.assertContains(self.client.get(reverse('finance_cash')), 'Rp 960.000')

    def test_paid_payroll_becomes_one_salary_expense(self):
        self.opening()
        employee = Employee.objects.create(name='Ayu', daily_salary=100000)
        def payroll():
            p = Payroll.objects.create(employee=employee, period_start=self.today, period_end=self.today, total_paid=300000, total_bonus=0, saved_by=self.bimo)
            for n, store in enumerate((self.store, self.store, None)):
                PayrollDay.objects.create(payroll=p, date=self.today - timedelta(days=n), store=store, paid=True, salary=100000)
            return p
        first = payroll()
        for _ in range(2):
            self.client.post(reverse('pay_salary', args=[first.pk]))
        self.client.post(reverse('mark_employee_paid', args=[employee.pk]), {'month': f'{self.today:%Y-%m}', 'payroll_ids': [first.pk]})
        entry = Entry.objects.get()
        self.assertEqual((entry.amount, entry.category, entry.store, balance()), (300000, 'salary', self.store, 700000))
        self.assertEqual(self.client.post(reverse('finance_change', args=[entry.pk]), {'action': 'void'}).status_code, 403)
        self.client.post(reverse('pay_salary', args=[payroll().pk]), {'recorded': 'on'})
        self.assertEqual(Entry.objects.count(), 1)

    def test_download_is_safe_for_spreadsheets(self):
        e = self.entry(5000)
        Entry.objects.filter(pk=e.pk).update(name='=HYPERLINK("x")')
        page = self.client.get(reverse('finance_cash') + '?download=1')
        self.assertIn('attachment', page['Content-Disposition'])
        self.assertIn("'=HYPERLINK", page.content.decode('utf-8-sig'))

    def test_import_fix_save_edit_and_undo(self):
        self.upload(FIXED)
        batch = ImportBatch.objects.get()
        rows = batch.rows
        self.assertEqual([(r['date'], r['amount'], r['category'], r['store']) for r in rows],
                         [('2025-04-01', 5000000, 'operation', self.store.pk), ('2025-04-02', 750000, 'salary', None), ('', 1000, 'rent', self.store.pk)])
        self.assertEqual(self.client.get(reverse('import_draft', args=[batch.pk])).status_code, 200)
        self.save(batch, rows)
        self.assertFalse(Entry.objects.exists())
        rows[2]['date'] = '2025-04-03'
        self.save(batch, rows)
        self.assertEqual(Entry.objects.count(), 3)
        self.assertFalse(Entry.objects.filter(advanced=True).exists())
        self.upload(FIXED)
        self.assertEqual(ImportBatch.objects.count(), 1)
        loose = Entry.objects.get(store=None)
        self.assertTrue(loose.incomplete)
        self.assertEqual(report(date(2025, 4, 1), None)['selected']['cost'], 5751000)
        self.assertEqual(report(date(2025, 4, 1), self.store)['selected']['cost'], 5001000)
        self.assertContains(self.client.get(reverse('finance_cash') + '?period=2025-04'), 'Incomplete')
        self.client.force_login(self.faris)
        self.client.post(reverse('import_row', args=[loose.pk]), {
            'date': '2025-04-02', 'name': 'Gaji April', 'amount': 800000, 'category': 'salary', 'store': self.store.pk})
        loose.refresh_from_db()
        self.assertEqual((loose.incomplete, loose.amount), (False, 800000))
        self.assertContains(self.client.get(reverse('import_row', args=[loose.pk])), '750000')
        self.client.post(reverse('import_undo', args=[batch.pk]))
        self.assertFalse(Entry.objects.filter(voided_at=None).exists())
        self.upload(FIXED)
        self.assertEqual(ImportBatch.objects.count(), 2)

    def test_old_revenue_counts_in_reports_but_not_in_balance(self):
        self.opening()
        self.upload(REVENUE, 'in')
        batch = ImportBatch.objects.get()
        self.save(batch, batch.rows)
        self.assertEqual(report(date(2025, 4, 1), None)['selected']['sales'], 250000)
        self.assertEqual(balance(), 1000000)

    def test_rows_after_the_move_date_and_known_sales_are_flagged(self):
        order = Order.objects.create(name='o', store=self.store, total_price=1)
        Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(days=20))
        self.opening(days=10)
        day = lambda n: f'{self.today - timedelta(days=n):%m/%d/%Y}'
        self.upload(f'Date,Description,Amount (IDR)\n{day(20)},QRIS,1000\n{day(5)},QRIS,2000\n', 'in')
        batch = ImportBatch.objects.get()
        self.assertEqual([r['keep'] for r in batch.rows], [False, True])
        self.save(batch, batch.rows)
        self.assertFalse(Entry.objects.exists())

    def test_bad_files_are_explained(self):
        for text in ('halo', 'Name,Total\na,b\n', '', '\x00\x01'):
            page = self.client.post(reverse('finance_import'), {'kind': 'out', 'file': SimpleUploadedFile('a.csv', text.encode() or b' ')}, follow=True)
            self.assertContains(page, 'role="alert"')
        self.assertFalse(ImportBatch.objects.exists())

    def test_reading_values(self):
        self.assertEqual([read_amount(v) for v in ('Rp5,000,000', 'Rp 5.000.000', '5000000', '1,500.00', '-5000', '(5,000)', '', '12,5', 750000)],
                         [5000000, 5000000, 5000000, 1500, None, None, None, None, 750000])
        self.assertEqual(read_date('8/14/2025'), date(2025, 8, 14))
        self.assertIsNone(read_date('14/8/2025'))
