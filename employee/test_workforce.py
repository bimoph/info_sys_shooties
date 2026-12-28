from datetime import date, datetime, timedelta
from pytz import timezone as ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.admin.models import LogEntry
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Store
from .models import Attendance, Employee, LeaveRequest, Payroll


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage")
class WorkforceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Store.objects.create(name="Dummy A")
        cls.b = Store.objects.create(name="Dummy B")
        users = get_user_model().objects
        cls.blendie = users.create_user(username="dummy-blendie", role="cashier", store=cls.a)
        cls.peer = users.create_user(username="dummy-peer", role="cashier", store=cls.a)
        cls.manager = users.create_user(username="dummy-manager", role="manager", store=cls.a)
        cls.other_manager = users.create_user(username="dummy-b", role="manager", store=cls.b)
        cls.emp = Employee.objects.create(name="Dummy employee", daily_salary=100000)

    def test_daily_bonus_threshold(self):
        from unittest.mock import patch
        start = ZoneInfo("Asia/Jakarta").localize(datetime(2026, 5, 1, 8))
        shift = Attendance(employee=self.emp, store=self.a, check_in=start, check_out=start+timedelta(hours=9))
        with patch("employee.models.OrderItem.objects.filter") as items:
            for cups, bonus in [(79, 0), (80, 0), (81, 31000), (85, 35000)]:
                items.return_value.aggregate.return_value = {"total": cups}
                self.assertEqual(shift.salary_breakdown(), (100000, bonus))

    def test_blendie_can_submit_sick_leave_and_only_see_own(self):
        url = reverse("leave_requests")
        self.client.force_login(self.blendie)
        self.assertContains(self.client.get(url), "Ajukan izin")
        fields = {"kind": "sick", "start_date": "2026-12-07", "end_date": "2026-12-08", "reason": "Dummy note"}
        self.assertEqual(self.client.post(url, fields).status_code, 302)
        entry = LeaveRequest.objects.get(requester=self.blendie)
        self.assertEqual((entry.kind, entry.store, entry.status), ("sick", self.a, "pending"))
        self.assertContains(self.client.post(url, fields), "bertabrakan")
        self.assertNotContains(self.client.get(reverse("no_permission")), "Dummy note", status_code=403)
        self.client.force_login(self.peer)
        self.assertNotContains(self.client.get(url), "Dummy note")
        self.assertEqual(self.client.get(reverse("leave_dashboard")).status_code, 302)

    def test_manager_review_scoped_and_only_pending(self):
        entry = LeaveRequest.objects.create(requester=self.blendie, store=self.a, kind="sick", start_date=date(2026,12,7), end_date=date(2026,12,7),reason="Dummy note")
        url = reverse("review_leave", args=[entry.pk])
        self.client.force_login(self.other_manager)
        self.assertNotContains(self.client.get(reverse("leave_dashboard")), "Dummy note")
        self.assertEqual(self.client.post(url, {"decision":"approved"}).status_code, 404)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("leave_dashboard")), "Dummy note")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"decision":"approved"}).status_code, 302)
        self.client.post(url, {"decision":"rejected"})
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.reviewed_by), ("approved", self.manager))
        page = self.client.get(reverse("leave_dashboard"))
        self.assertContains(page, "Tidak ada pengajuan yang menunggu")
        self.assertContains(page, "Dummy note")
        self.assertEqual([list(page.context["waiting"]), list(page.context["history"])], [[], [entry]])
        self.assertContains(page, self.manager.username)
        self.client.force_login(self.other_manager)
        self.assertEqual(self.client.post(url, {"decision":"pending"}).status_code, 404)
        self.client.force_login(self.manager)
        self.client.post(url, {"decision":"pending"})
        entry.refresh_from_db()
        self.assertEqual((entry.status, entry.reviewed_by, entry.reviewed_at), ("pending", None, None))
        self.assertTrue(LogEntry.objects.filter(object_id=entry.pk, change_message__contains="Disetujui").exists())
        self.client.force_login(self.other_manager)
        self.assertNotContains(self.client.get(reverse("leave_dashboard")), "Dummy note")

    def test_payroll_lists_every_month_per_employee(self):
        from unittest.mock import patch
        jakarta = ZoneInfo("Asia/Jakarta")
        saved = Payroll.objects.create(employee=self.emp, period_start=date(2026, 12, 1), period_end=date(2026, 12, 26), total_paid=500000, is_paid=True)
        for month, day, payroll in ((11, 30, None), (12, 1, saved)):
            start = jakarta.localize(datetime(2026, month, day, 9))
            Attendance.objects.create(employee=self.emp, store=self.a, check_in=start, check_out=start+timedelta(hours=9), payroll=payroll)
        self.client.force_login(get_user_model().objects.create_user(username="dummy-founder", role="admin"))
        url = reverse("payroll_list")
        real = timezone.localdate
        with patch("employee.workforce.timezone.localdate", side_effect=lambda value=None, timezone=None: real(value, timezone) if value else date(2026, 12, 28)):
            page = self.client.get(url)
            rows = page.context["rows"]
            self.assertEqual([(r["month"].month, r["employee"]) for r in rows], [(m, self.emp) for m in range(12, 0, -1)])
            self.assertEqual([(r["total"], r["todo"], r["day_count"]) for r in rows[:3]], [(500000, 0, 1), (0, 1, 0), (0, 0, 0)])
            self.assertContains(page, "?month=2026-11\"")
            self.assertEqual([r["month"] for r in self.client.get(url, {"month": "2026-11"}).context["rows"]], [date(2026, 11, 1)])
            for odd in ("abc", "2026-99", "1800", "²"):
                self.assertEqual(self.client.get(url, {"month": odd}).status_code, 200)
            # A manager only sees the months worked at the own outlet.
            self.client.force_login(self.manager)
            self.assertEqual([r["month"].month for r in self.client.get(url).context["rows"]], [12, 11])
            self.client.force_login(self.other_manager)
            self.assertEqual(self.client.get(url).context["rows"], [])

    def test_payroll_groups_shifts_and_marks_only_selected_batches_once(self):
        t = ZoneInfo("Asia/Jakarta").localize(datetime(2026,12,7,5,0))
        for day, store in [(0,self.a), (1,self.a), (1,self.a), (2,self.b)]:
            start = t + timedelta(days=day)
            Attendance.objects.create(employee=self.emp,store=store,check_in=start,check_out=start+timedelta(hours=9))
        self.client.force_login(self.manager)
        prepare = reverse("prepare_payroll", args=[self.emp.pk])
        self.assertContains(self.client.get(reverse("payroll_list")+"?month=2026-12"), 'data-label="Days to review" class="num">2')
        page = self.client.get(prepare+"?month=2026-12")
        picked = [d["date"].isoformat() for d in page.context["days"] if d["default"]]
        self.assertEqual(picked, ["2026-12-07", "2026-12-08"])
        data = {"month":"2026-12", "stamp":page.context["stamp"], "paid":picked}
        self.assertEqual(self.client.post(prepare, data).status_code, 302)
        self.client.post(prepare, data)
        batch = Payroll.objects.get()
        self.assertEqual((batch.total_paid,batch.total_bonus,batch.attendances.count()), (200000,0,3))
        page = self.client.get(reverse("payroll_list")+"?month=2026-12")
        self.assertEqual(len(page.context["rows"]), 1)
        self.assertEqual(page.context["rows"][0]["day_count"], 2)
        url = reverse("mark_employee_paid", args=[self.emp.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url, {"month":"2026-11","payroll_ids":[batch.pk]})
        batch.refresh_from_db()
        self.assertFalse(batch.is_paid)
        payload={"month":"2026-12","payroll_ids":[batch.pk]}
        self.client.force_login(self.other_manager)
        self.client.post(url, payload)
        batch.refresh_from_db()
        self.assertFalse(batch.is_paid)
        self.client.force_login(self.manager)
        self.client.post(url, payload)
        batch.refresh_from_db()
        self.assertTrue(batch.is_paid)
        first = batch.paid_at
        self.client.post(url, payload)
        batch.refresh_from_db()
        self.assertEqual(first, batch.paid_at)
