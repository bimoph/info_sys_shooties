import re
from datetime import timedelta

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from customers.models import Customer
from employee.models import Attendance, Employee, SpecialDay
from inventory.models import AddOn, SmoothieMenu
from sales.models import Order, OrderItem, PaymentMethod
from .manage import SECTIONS
from .models import ResetLink, Store, User
from .templatetags.staff import ICONS


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage',
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ManageTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name='A')
        self.founder = User.objects.create_user('f', password='x', role='admin')
        self.root = User.objects.create_user('root', password='x', role='admin', is_superuser=True)
        self.blendist = User.objects.create_user('b', password='old', role='cashier', store=self.store)
        self.member = User.objects.create_user('m', password='x', role='member')
        self.customer = Customer.objects.create(name='Ayu', phone='081100000001', user=self.member)
        self.client.force_login(self.founder)

    def link(self, user):
        page = self.client.post(reverse('create_reset_link', args=[user.pk]))
        found = re.search(r'value="http://testserver(/akun/password/[^"]+)"', page.content.decode())
        return found and found[1]

    def test_every_section_opens_and_is_founder_only(self):
        rows = {'accounts': self.blendist, 'customers': self.customer, 'branches': self.store,
                'employees': Employee.objects.create(name='E', daily_salary=1), 'menu': SmoothieMenu.objects.create(name='M', price=1),
                'addons': AddOn.objects.create(name='O', price=1), 'payments': PaymentMethod.objects.first(),
                'holidays': SpecialDay.objects.create(date='2027-01-01', name='Tahun baru')}
        self.assertEqual(set(rows), set(SECTIONS))
        self.assertLessEqual(set(SECTIONS), set(ICONS))
        urls = [reverse('founder_manage')]
        for key, row in rows.items():
            urls += [reverse('manage_list', args=[key]), reverse('manage_list', args=[key]) + '?show=deleted&q=a',
                     reverse('manage_create', args=[key]), reverse('manage_edit', args=[key, row.pk])]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.force_login(self.blendist)
        for url in urls:
            self.assertRedirects(self.client.get(url), reverse('no_permission'), fetch_redirect_response=False)
        self.assertRedirects(self.client.post(reverse('create_reset_link', args=[self.member.pk])), reverse('no_permission'), fetch_redirect_response=False)
        self.assertFalse(ResetLink.objects.exists())

    def test_recipes_open_from_manage(self):
        menu = SmoothieMenu.objects.create(name='M', price=1)
        self.assertContains(self.client.get(reverse('founder_manage')), reverse('smoothie_menu_list'))
        page = self.client.get(reverse('smoothie_menu_list') + '?branch=all')
        self.assertEqual((page.context['section'], page.context['subnav_current']), ('manage', reverse('smoothie_menu_list')))
        self.assertContains(page, 'Edit recipe')
        self.assertContains(page, reverse('smoothie_detail', args=[menu.pk]) + '#recipe')
        self.assertContains(page, reverse('manage_edit', args=['menu', menu.pk]))

    def test_reset_link_is_single_use_and_signs_out(self):
        old, new = self.link(self.blendist), self.link(self.blendist)
        phone = Client()
        phone.force_login(self.blendist)
        visitor = Client()
        self.assertEqual(visitor.get(old).status_code, 410)
        self.assertTrue(self.client.login(username='b', password='old'))
        data = {'new_password1': 'Mangga-Segar-91', 'new_password2': 'Mangga-Segar-91'}
        self.assertContains(visitor.post(new, data), 'Password baru tersimpan')
        self.assertEqual(visitor.post(new, dict(data, new_password1='Lain-Lagi-882', new_password2='Lain-Lagi-882')).status_code, 410)
        self.assertEqual(phone.get(reverse('view_order')).status_code, 302)
        self.assertTrue(visitor.login(username='b', password='Mangga-Segar-91'))
        self.assertNotIn(new.split('/')[3], str(list(ResetLink.objects.values())))

    def test_reset_link_expires(self):
        url = self.link(self.member)
        ResetLink.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(Client().get(url).status_code, 410)

    def test_superuser_only_changed_by_superuser(self):
        self.assertIsNone(self.link(self.root))
        self.client.post(reverse('manage_state', args=['accounts', self.root.pk]), {'action': 'delete'})
        self.client.post(reverse('manage_edit', args=['accounts', self.root.pk]), {'username': 'hacked', 'role': 'cashier', 'store': self.store.pk})
        self.root.refresh_from_db()
        self.assertEqual((self.root.is_active, self.root.username), (True, 'root'))
        self.client.force_login(self.root)
        self.assertTrue(self.link(self.root))

    def test_delete_and_restore(self):
        url = reverse('manage_state', args=['customers', self.customer.pk])
        self.client.post(url, {'action': 'delete'})
        self.assertFalse(Customer.objects.exists())
        kept = Customer.all_objects.get()
        self.member.refresh_from_db()
        self.assertEqual((kept.deleted_by, self.member.is_active), (self.founder, False))
        again = self.client.post(reverse('manage_create', args=['customers']), {'name': 'Baru', 'phone': '081100000001'})
        self.assertContains(again, 'data yang dihapus')
        self.client.post(url, {'action': 'restore'})
        self.member.refresh_from_db()
        self.assertTrue(Customer.objects.exists() and self.member.is_active)

    def test_locked_payment_names_and_own_account(self):
        qris = PaymentMethod.objects.get(name='QRIS')
        self.client.post(reverse('manage_edit', args=['payments', qris.pk]), {'name': 'Lain', 'is_active': 'on'})
        self.client.post(reverse('manage_state', args=['payments', qris.pk]), {'action': 'delete'})
        self.client.post(reverse('manage_state', args=['accounts', self.founder.pk]), {'action': 'delete'})
        qris.refresh_from_db()
        self.founder.refresh_from_db()
        self.assertEqual((qris.name, qris.deleted_at, self.founder.is_active), ('QRIS', None, True))

    def test_new_employee_gets_a_login_without_a_password(self):
        page = self.client.post(reverse('founder_employee_create'), {
            'name': 'Sari', 'daily_salary': 90000, 'new_username': 'sari', 'new_store': self.store.pk})
        user = User.objects.get(username='sari')
        self.assertRedirects(page, reverse('manage_edit', args=['accounts', user.pk]))
        self.assertEqual((user.employee.name, user.role, user.has_usable_password()), ('Sari', 'cashier', False))

    def test_home_sums_today_without_cancelled_or_passport_money(self):
        menu = SmoothieMenu.objects.create(name='M', price=20000)
        for method, cancelled in (('QRIS', None), ('Shooties Passport', None), ('QRIS', timezone.now())):
            order = Order.objects.create(name='o', store=self.store, total_price=40000, cancelled_at=cancelled,
                                         payment_method=PaymentMethod.objects.get(name=method))
            OrderItem.objects.create(order=order, smoothie=menu, quantity=1)
            OrderItem.objects.create(order=order, smoothie=menu, quantity=1)
        Attendance.objects.create(employee=Employee.objects.create(name='Sari', daily_salary=1), store=self.store,
                                  check_in=timezone.now(), note='lupa', note_status='pending')
        page = self.client.get(reverse('home'))
        self.assertEqual((page.context['sales'], page.context['cups'], page.context['orders']), (40000, 4, 2))
        self.assertContains(page, 'Masuk: Sari')
        self.assertContains(page, 'notes lupa absen pulang')

    def test_closed_branch_leaves_the_member_page(self):
        SmoothieMenu.objects.create(name='M', price=20000).stores.add(self.store)
        self.assertContains(Client().get(reverse('member_orders')), 'A')
        self.client.post(reverse('manage_state', args=['branches', self.store.pk]), {'action': 'delete'})
        self.assertEqual(Client().get(reverse('member_menu', args=[self.store.pk])).status_code, 404)
        self.assertTrue(Store.all_objects.filter(pk=self.store.pk).exists())

    def test_staff_home_shows_what_is_waiting(self):
        Order.objects.create(name='o', store=self.store, total_price=1)
        self.client.force_login(self.blendist)
        page = self.client.get(reverse('home'))
        self.assertContains(page, 'menunggu dibuat')
        self.assertContains(page, 'shooties_logo')

    def test_web_v1_keeps_its_own_old_templates(self):
        self.client.force_login(self.founder)
        for path in ('', 'inventory/', 'sales/', 'sales/create-order', 'customers/', 'employee/attendance/', 'analytics/sales/'):
            page = self.client.get(f'/pos/legacy/web/{path}')
            self.assertContains(page, 'class="header-title"', msg_prefix=path)
            self.assertNotContains(page, 'f-head', msg_prefix=path)
        self.assertContains(self.client.get('/pos/legacy/web/inventory/'), 'href="/pos/legacy/web/inventory/add-stock/"')
        self.assertContains(self.client.get('/inventory/'), 'f-head')
        self.client.force_login(self.blendist)
        self.assertNotEqual(self.client.get('/pos/legacy/web/').status_code, 200)

    def test_founder_employee_menu_is_apart_from_finance(self):
        page = self.client.get(reverse('leave_dashboard'))
        self.assertEqual((page.context['section'], [label for label, _ in page.context['subnav']]),
                         ('employee', ['Payroll', 'Attendance', 'Leave']))
        self.assertNotIn('Payroll', [label for label, _ in self.client.get(reverse('finance_cash')).context['subnav']])

    def test_reset_page_lets_the_browser_say_where_the_form_came_from(self):
        manager = User.objects.create_user('reset-manager', role='manager', store=Store.objects.first())
        url = self.client.post(reverse('create_reset_link', args=[manager.pk])).context['url']
        page = Client().get(url)
        self.assertEqual(page['Referrer-Policy'], 'same-origin')
        self.assertNotContains(page, 'no-referrer')  # it sends "Origin: null", which Django refuses

    def test_manager_menu_is_like_founder_without_finance(self):
        manager = User.objects.create_user('menu-manager', role='manager', store=Store.objects.first())
        self.client.force_login(manager)
        page = self.client.get(reverse('home'))
        self.assertEqual([item['label'] for item in page.context['sections']], ['Home', 'Analytics', 'Sales & Stock', 'Employee', 'Customers'])
        self.assertContains(page, 'Ready to make smoothies today?')
        for name in ('finance_cash', 'finance_upload', 'finance_import', 'transfers', 'hpp', 'founder_manage'):
            self.assertRedirects(self.client.get(reverse(name)), reverse('no_permission'), target_status_code=403)
        sales = self.client.get(reverse('analytics_dashboard'), follow=True)
        self.assertContains(sales, 'Best sellers')
        self.assertNotContains(sales, 'Profit')

    def test_staff_and_founder_share_one_navbar(self):
        for user in (self.founder, self.blendist):
            self.client.force_login(user)
            self.assertTemplateUsed(self.client.get(reverse('home')), 'navbar.html')
