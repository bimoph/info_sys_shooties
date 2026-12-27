from datetime import datetime, time, timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from core.models import Store, User
from .days import duration_label, month_days, open_days
from .models import Attendance, Employee, LeaveRequest, Payroll, PayrollDay, SpecialDay

NOW = timezone.make_aware(datetime(2026, 12, 16, 18, 0))  # Wednesday


def picture():
    data = BytesIO()
    Image.new('RGB', (20, 20)).save(data, 'JPEG')
    return SimpleUploadedFile('a.jpg', data.getvalue(), 'image/jpeg')


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage',
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   DEFAULT_FILE_STORAGE='django.core.files.storage.InMemoryStorage')
class AttendanceTests(TestCase):
    def setUp(self):
        clock = patch('django.utils.timezone.now', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        photos = patch('django.core.files.storage.FileSystemStorage._save', side_effect=lambda name, content: name)
        photos.start()
        self.addCleanup(photos.stop)
        self.store = Store.objects.create(name='A')
        self.user = User.objects.create_user('b', password='x', role='cashier', store=self.store)
        self.peer = User.objects.create_user('p', password='x', role='cashier', store=self.store)
        self.founder = User.objects.create_user('f', password='x', role='admin')
        self.me = Employee.objects.create(name='Ayu', daily_salary=100000, user=self.user)
        self.other = Employee.objects.create(name='Budi', daily_salary=90000, user=self.peer)
        self.client.force_login(self.user)

    def shift(self, day, start=9, out=17, who=None):
        at = lambda h: timezone.make_aware(datetime(2026, 12, day, h))
        return Attendance.objects.create(employee=who or self.me, store=self.store, check_in=at(start), check_out=at(out) if out else None)

    def test_one_shift_a_day_under_own_name(self):
        for _ in range(2):
            self.client.post(reverse('check_in'), {'check_in_photo': picture(), 'employee': self.other.pk})
        shift = Attendance.objects.get()
        self.assertEqual(shift.employee, self.me)
        out = reverse('check_out', args=[shift.pk])
        self.client.post(out, {'check_out_photo': picture()})
        shift.refresh_from_db()
        first = shift.check_out
        with patch('django.utils.timezone.now', return_value=NOW + timedelta(hours=1)):
            self.client.post(out, {'check_out_photo': picture()})
        shift.refresh_from_db()
        self.assertEqual(shift.check_out, first)

    def test_punch_needs_a_camera_photo(self):
        page = self.client.get(reverse('check_in'))
        self.assertContains(page, 'getUserMedia')
        self.assertNotContains(page, 'accept="image')
        self.assertContains(self.client.post(reverse('check_in'), {'check_in_photo': ''}), 'Ambil foto dulu.')
        self.assertFalse(Attendance.objects.exists())

    def test_only_own_attendance_is_visible(self):
        theirs = self.shift(15, who=self.other)
        for url in (reverse('attendance_detail', args=[theirs.pk]), reverse('attendance_photo', args=[theirs.pk, 'in']),
                    reverse('check_out', args=[theirs.pk])):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(reverse('forgot_check_out', args=[theirs.pk])).status_code, 404)
        page = self.client.get(reverse('attendance_list') + '?tab=ringkasan')
        self.assertNotContains(page, 'Budi')

    def test_unlinked_account_is_told_what_to_do(self):
        self.client.force_login(User.objects.create_user('n', password='x', role='cashier', store=self.store))
        self.assertContains(self.client.get(reverse('attendance_list')), 'belum terhubung ke data karyawan')
        self.client.post(reverse('check_in'), {'check_in_photo': picture()})
        self.assertFalse(Attendance.objects.exists())

    def test_forgotten_check_out_note_then_revoked(self):
        shift = self.shift(15, out=None)
        self.assertContains(self.client.get(reverse('attendance_list')), 'belum ada absen pulang')
        note = reverse('forgot_check_out', args=[shift.pk])
        self.client.post(note, {'time': '08:00', 'reason': 'lupa'})
        shift.refresh_from_db()
        self.assertIsNone(shift.check_out)
        self.client.post(note, {'time': '20:00', 'reason': 'HP mati'})
        self.client.post(note, {'time': '21:00', 'reason': 'ganti'})
        shift.refresh_from_db()
        self.assertEqual((shift.note, shift.note_status, timezone.localtime(shift.check_out).hour), ('HP mati', 'pending', 20))
        day = [d for d in month_days([self.me], NOW.date().replace(day=1), NOW.date() + timedelta(days=1))[self.me.pk] if d['shifts']][0]
        self.assertTrue(day['default'])
        review = reverse('review_note', args=[shift.pk])
        self.assertEqual(self.client.post(review, {'decision': 'accepted'}).url, reverse('no_permission'))
        self.client.force_login(self.founder)
        self.client.post(review, {'decision': 'revoked', 'time': '15:00', 'reason': 'CCTV'})
        shift.refresh_from_db()
        self.assertEqual((shift.note_status, timezone.localtime(shift.check_out).hour, timezone.localtime(shift.note_out).hour), ('revoked', 15, 20))
        self.assertTrue(LogEntry.objects.filter(change_message__contains='CCTV', user=self.founder).exists())

    def test_payroll_ticks_pay_full_days_and_lock(self):
        self.shift(7, 9, 11)            # short day still earns a full day
        self.shift(13)                  # Sunday
        self.shift(14)                  # holiday
        self.shift(15)
        SpecialDay.objects.create(date='2026-12-14', name='Libur uji')
        LeaveRequest.objects.create(requester=self.user, store=self.store, kind='sick', start_date='2026-12-08', end_date='2026-12-08', reason='Demam')
        self.client.force_login(self.founder)
        url = reverse('prepare_payroll', args=[self.me.pk])
        page = self.client.get(url + '?month=2026-12')
        self.assertContains(page, '2 jam / 9 jam')
        self.assertContains(page, 'Demam')
        self.assertContains(page, 'Libur uji')
        self.assertEqual([d['date'].day for d in page.context['days'] if d['default']], [7, 15])
        data = {'month': '2026-12', 'stamp': page.context['stamp'], 'paid': ['2026-12-07', '2026-12-08', '2026-12-13']}
        self.shift(9)
        self.client.post(url, data)
        self.assertFalse(Payroll.objects.exists())
        data['stamp'] = self.client.get(url + '?month=2026-12').context['stamp']
        self.client.post(url, data)
        payroll = Payroll.objects.get()
        self.assertEqual((payroll.total_paid, payroll.saved_by), (300000, self.founder))
        self.assertEqual(PayrollDay.objects.filter(paid=True).count(), 3)
        self.me.daily_salary = 500000
        self.me.save()
        self.assertContains(self.client.get(reverse('payroll_detail', args=[payroll.pk])), 'Rp 300.000')
        days = month_days([self.me], NOW.date().replace(day=1), NOW.date() + timedelta(days=1))[self.me.pk]
        self.assertEqual(open_days(days), [])

    def test_sunday_can_become_a_work_day(self):
        self.shift(13)
        SpecialDay.objects.create(date='2026-12-13', name='Tetap buka', day_off=False)
        days = month_days([self.me], NOW.date().replace(day=1), NOW.date() + timedelta(days=1))[self.me.pk]
        self.assertEqual([d['date'].day for d in days if d['default']], [13])

    def test_summary_estimates_only_own_pay(self):
        self.shift(14)
        self.shift(15)
        self.shift(15, who=self.other)
        page = self.client.get(reverse('attendance_list') + '?tab=ringkasan')
        self.assertEqual((page.context['pay'], page.context['total_days'], page.context['estimate']), (200000, 2, True))
        self.assertContains(page, 'Perkiraan gaji')

    def test_duration(self):
        self.assertEqual([duration_label(h) for h in (0, .5, 1.5, 2)], ['0 jam', '30 menit', '1 jam 30 menit', '2 jam'])
