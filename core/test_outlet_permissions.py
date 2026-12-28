from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Store
from employee.models import Attendance, Employee, Payroll
from inventory.models import Ingredient, StockEntry, StockCount
from sales.models import Order, PaymentMethod


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage', PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OutletPermissionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Store.objects.create(name='Fictitious A')
        cls.b = Store.objects.create(name='Fictitious B')
        users = get_user_model().objects
        cls.founder = users.create_user(username='audit-founder', role='admin', store=cls.a)
        cls.manager = users.create_user(username='audit-manager', role='manager', store=cls.a)
        cls.blendist = users.create_user(username='audit-blendist', role='cashier', store=cls.a)
        cls.a_stock = Ingredient.objects.create(name='Audit Ingredient A', store=cls.a, quantity_in_stock=10)
        cls.b_stock = Ingredient.objects.create(name='Audit Ingredient B', store=cls.b, quantity_in_stock=10)
        cls.a_entry = StockEntry.objects.create(ingredient=cls.a_stock, quantity=1, reason='manual_add')
        cls.b_entry = StockEntry.objects.create(ingredient=cls.b_stock, quantity=1, reason='manual_add')
        cls.employee = Employee.objects.create(name='Audit employee', daily_salary=100000)
        method = PaymentMethod.objects.first()
        cls.a_order = Order.objects.create(name='Audit A', store=cls.a, payment_method=method, total_price=Decimal('10.00'))
        cls.b_order = Order.objects.create(name='Audit B', store=cls.b, payment_method=method, total_price=Decimal('10.00'))

    def test_blendist_sees_own_stock_and_can_restock_but_not_manage(self):
        self.client.force_login(self.blendist)
        # Blendist sees the daily updates of the own branch. The list of every movement is for manager and founder.
        rows = [dict(name='Audit', unit='gram', before=1, left=1)]
        own, other = [StockCount.objects.create(store=s, created_by=self.founder, rows=rows) for s in (self.a, self.b)]
        result = self.client.get(reverse('stockentry_list'))
        self.assertContains(result, reverse('stock_count_detail', args=[own.pk]))
        self.assertNotContains(result, reverse('stock_count_detail', args=[other.pk]))
        self.assertNotContains(result, self.a_stock.name)
        self.assertRedirects(self.client.get(reverse('stockentry_list')+'?export=true'), reverse('no_permission'), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse('stockentry_edit', args=[self.a_entry.pk])), reverse('no_permission'), fetch_redirect_response=False)
        self.assertEqual(self.client.post(reverse('add_stock'), {'ingredient': self.a_stock.pk, 'quantity': 2}).status_code, 302)
        self.a_stock.refresh_from_db()
        self.assertEqual(self.a_stock.quantity_in_stock, 12)

    def test_order_actions_follow_board_scope(self):
        self.client.force_login(self.blendist)
        url = lambda order: reverse('mark_ready', args=[order.pk])
        self.assertEqual(self.client.post(url(self.a_order)).status_code, 204)
        self.assertEqual(self.client.post(url(self.b_order)).status_code, 404)
        self.b_order.refresh_from_db()
        self.assertFalse(self.b_order.is_ready)
        self.client.force_login(self.founder)
        self.assertEqual(self.client.post(url(self.b_order)).status_code, 204)

    def test_payroll_respects_role_outlet_and_method(self):
        t = timezone.now()
        def fixture(store):
            attendance = Attendance.objects.create(employee=self.employee,store=store,check_in=t-timedelta(hours=6),check_out=t)
            payroll = Payroll.objects.create(employee=self.employee, total_paid=100000, period_start=t.date(), period_end=t.date())
            attendance.payroll=payroll
            attendance.save(update_fields=['payroll'])
            return payroll, attendance
        a, _ = fixture(self.a)
        b, shift = fixture(self.b)
        detail = lambda payroll: reverse('payroll_detail', args=[payroll.pk])
        payment = lambda payroll: reverse('pay_salary', args=[payroll.pk])
        self.client.force_login(self.blendist)
        self.assertRedirects(self.client.get(reverse('payroll_list')),reverse('no_permission'),fetch_redirect_response=False)
        self.assertRedirects(self.client.post(reverse('attendance_list'),{'attendance_ids':[shift.pk]}),reverse('no_permission'),fetch_redirect_response=False)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(detail(a)).status_code, 200)
        self.assertEqual(self.client.get(detail(b)).status_code, 404)
        self.assertEqual(self.client.get(payment(a)).status_code, 405)
        a.refresh_from_db()
        self.assertFalse(a.is_paid)
        self.assertEqual(self.client.post(payment(a)).status_code, 302)
        a.refresh_from_db()
        self.assertTrue(a.is_paid)
        self.client.force_login(self.founder)
        self.assertEqual(self.client.get(detail(b)).status_code, 200)

    def test_operations_page_renders_with_stock(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse('operations_dashboard')), self.a_stock.name)

    def test_founder_sees_every_branch_and_can_filter_one(self):
        self.client.force_login(self.founder)
        for name, a, b in (('inventory_dashboard', 'Audit Ingredient A', 'Audit Ingredient B'),
                           ('stockentry_list', 'Audit Ingredient A', 'Audit Ingredient B'),
                           ('operations_dashboard', 'Audit Ingredient A', 'Audit Ingredient B'),
                           ('order_list', 'Audit A', 'Audit B'), ('view_order', 'Audit A', 'Audit B')):
            page = self.client.get(reverse(name))
            self.assertContains(page, a)
            self.assertContains(page, b)
            page = self.client.get(reverse(name), {'store' if name == 'operations_dashboard' else 'branch': self.b.pk})
            self.assertNotContains(page, a)
            self.assertContains(page, b)

    def test_only_founder_has_queue_actions_behind_the_menu(self):
        ready = f'data-post="{reverse("mark_ready", args=[self.a_order.pk])}"'
        for user in (self.founder, self.manager, self.blendist):
            self.client.force_login(user)
            page = self.client.get(reverse('view_order'), {'branch': self.a.pk})
            self.assertContains(page, ready, count=1)
            before = page.content.decode().split(ready)[0]
            self.assertEqual('<div class="menu"' in before, user == self.founder)

    def test_branch_filter_cannot_widen_what_staff_see(self):
        for user in (self.manager, self.blendist):
            self.client.force_login(user)
            for name in ('inventory_dashboard', 'view_order'):
                self.assertNotContains(self.client.get(reverse(name), {'branch': self.b.pk}), 'Audit B')
                self.assertNotContains(self.client.get(reverse(name), {'branch': self.b.pk}), 'Audit Ingredient B')

    def test_shared_titles_are_english_for_founder_only(self):
        for user, title in ((self.founder, 'Stock'), (self.blendist, 'Stok')):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse('inventory_dashboard')), f'<h1>{title}</h1>')
