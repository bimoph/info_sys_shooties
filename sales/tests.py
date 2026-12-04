from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Store, User
from customers.models import Customer
from inventory.models import Ingredient, SmoothieIngredient, SmoothieMenu, StockEntry
from .models import MemberCheckout, Order


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage', MEMBER_PAYMENT_PLACEHOLDER=False)
class MemberOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.store = Store.objects.create(name='Shooties UI')
        cls.other_store = Store.objects.create(name='Outlet lain')
        cls.menu = SmoothieMenu.objects.create(name='Berry Go!', price=15000)
        cls.menu.stores.add(cls.store)
        cls.ingredient = Ingredient.objects.create(name='Berry', store=cls.store, quantity_in_stock=10)
        SmoothieIngredient.objects.create(smoothie=cls.menu, ingredient=cls.ingredient, amount=2)
        cls.member = User.objects.create_user(username='member', role='member')
        cls.customer = Customer.objects.create(user=cls.member, name='Member demo', phone='080000000333')
        cls.other_member = User.objects.create_user(username='other', role='member')
        cls.cashier = User.objects.create_user(username='cashier', role='cashier', store=cls.store)
        cls.manager = User.objects.create_user(username='manager', role='manager', store=cls.store)
        cls.other_manager = User.objects.create_user(username='other-manager', role='manager', store=cls.other_store)

    def test_passport_navigation(self):
        lookup = reverse('passport_lookup_page')
        guest = self.client.get(lookup)
        self.assertContains(guest, '</svg>Home')
        self.assertNotContains(guest, reverse('member_logout'))
        self.client.force_login(self.member)
        for url in (lookup, reverse('member_profile', args=[self.customer.phone])):
            page = self.client.get(url)
            self.assertContains(page, 'aria-current="location"')
            self.assertContains(page, reverse('member_history'))
            self.assertContains(page, reverse('member_account'))

    def test_signature_photos_do_not_make_unassigned_menus_orderable(self):
        fav = SmoothieMenu.objects.create(name="Jeyas Fav", price=20000)
        fav.stores.add(self.store)
        missing = SmoothieMenu.objects.create(name="Sun Blast!", price=20000)
        page = self.client.get(reverse('member_orders'))
        for key in ('berry-go', 'jeyas-fav', 'sun-blast', 'choco-peel'):
            self.assertContains(page, f'menu/{key}.jpg', count=1)
        self.assertContains(page, 'Belum tersedia', count=2)
        self.assertNotContains(page, f'name="menu_{missing.pk}"')
        self.assertEqual(SmoothieMenu.objects.count(), 3)

    def test_picture_override_and_passport_promo(self):
        self.menu.picture = 'smoothies/test.jpg'
        self.menu.save()
        home = reverse('member_orders')
        page = self.client.get(home)
        self.assertContains(page, f'src="{self.menu.picture.url}"')
        self.assertContains(page, 'menu/berry-go.jpg')
        self.assertContains(page, 'class="passport-ticket" href="' + reverse('passport_lookup_page'))
        self.client.force_login(self.member)
        self.assertContains(self.client.get(home), 'class="passport-ticket" href="' + reverse('member_profile', args=[self.customer.phone]))

    def test_mobile_tabs(self):
        self.menu.stores.add(self.other_store)
        home = self.client.get(reverse('member_orders'), {'branch': self.other_store.pk})
        self.assertEqual(home.context['store'], self.other_store)
        for page in ('member_history', 'member_account'):
            self.assertEqual(self.client.get(reverse(page)).status_code, 302)
        self.client.force_login(self.member)
        self.client.post(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}': 2})
        history = self.client.get(reverse('member_history'))
        self.assertContains(history, 'Berry Go!')
        self.assertContains(history, '2 cup')
        self.client.force_login(self.other_member)
        self.assertNotContains(self.client.get(reverse('member_history')), 'Berry Go!')

    def test_profile_password_change(self):
        self.member.set_password('Old-test-pass-743!')
        self.member.save()
        self.client.force_login(self.member)
        url = reverse('member_account')
        self.assertContains(self.client.get(url), self.customer.phone)
        data = dict(old_password='wrong', new_password1='New-test-pass-472!', new_password2='New-test-pass-472!')
        self.assertTrue(self.client.post(url, data).context['form'].errors)
        data['old_password'] = 'Old-test-pass-743!'
        self.assertRedirects(self.client.post(url, data), url)
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password(data['new_password1']))

    def guest_cart(self):
        url = reverse('member_menu', args=[self.store.pk])
        self.assertContains(self.client.get(url), 'Berry Go!')
        self.assertRedirects(self.client.post(url, {f'menu_{self.menu.pk}': 2}), reverse('member_login'))
        self.assertFalse(MemberCheckout.objects.exists())

    def test_guest_login_resumes_checkout(self):
        self.member.set_password('Random-test-pass-743!')
        self.member.save()
        self.guest_cart()
        response = self.client.post(reverse('member_login'), {'username': self.customer.phone, 'password': 'Random-test-pass-743!'})
        checkout = MemberCheckout.objects.get(member=self.member)
        detail = reverse('member_checkout', args=[checkout.pk])
        self.assertRedirects(response, detail)
        self.assertEqual(checkout.total_price, 30000)
        self.assertEqual(self.client.get(detail+'?status=1').json()['status'], 'Menunggu pembayaran')

    def test_guest_signup_resumes_checkout(self):
        self.guest_cart()
        response = self.client.post(reverse('member_signup'), {'name':'Demo', 'phone':'080000000444',
            'password1':'Random-test-pass-743!', 'password2':'Random-test-pass-743!'})
        self.assertRedirects(response, reverse('member_checkout', args=[MemberCheckout.objects.get().pk]))
        self.assertNotIn('smoothie_cart', self.client.session)

    def submit_checkout(self, reference='QREF001'):
        self.client.force_login(self.member)
        response = self.client.post(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}': 2})
        checkout = MemberCheckout.objects.latest('created_at')
        detail = reverse('member_checkout', args=[checkout.pk])
        self.assertRedirects(response, detail)
        self.assertContains(self.client.get(detail), 'Bayar via QRIS')
        self.assertRedirects(self.client.post(detail, {'reference': reference}), detail)
        return checkout, detail

    def test_paid_member_order_appears_once_and_only_after_review(self):
        checkout, detail = self.submit_checkout()
        self.assertContains(self.client.get(detail), 'Menunggu verifikasi')
        self.assertFalse(Order.objects.exists())
        review_url = reverse('review_member_payment', args=[checkout.pk])
        approval = {'decision': 'approve', 'reference': 'QREF001', 'amount': 30000}

        self.client.force_login(self.cashier)
        self.assertNotContains(self.client.get(reverse('view_order')), 'Tim Shooties · Lunas')
        self.assertRedirects(self.client.post(review_url, approval), reverse('no_permission'), target_status_code=403)
        self.client.force_login(self.other_manager)
        self.assertEqual(self.client.post(review_url, approval).status_code, 404)

        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse('member_payment_queue')), 'QREF001')
        self.client.post(review_url, {**approval, 'amount': 20000})
        self.assertFalse(Order.objects.exists())
        self.assertRedirects(self.client.post(review_url, approval), reverse('member_payment_queue'))
        self.assertEqual(self.client.post(review_url, approval).status_code, 404)

        checkout.refresh_from_db()
        order = checkout.order
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(order.total_price, 30000)
        self.assertEqual(order.store, self.store)
        self.assertEqual(order.orderitem_set.get().quantity, 2)
        self.assertEqual(self.customer.active_passport().stamps, 2)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity_in_stock, 6)
        self.assertEqual(StockEntry.objects.count(), 1)

        duplicate, _ = self.submit_checkout(' qref001 ')
        self.client.force_login(self.manager)
        self.client.post(reverse('review_member_payment', args=[duplicate.pk]), approval)
        duplicate.refresh_from_db()
        self.assertIsNone(duplicate.order_id)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(StockEntry.objects.count(), 1)

        self.client.force_login(self.cashier)
        self.assertContains(self.client.get(reverse('view_order')), 'Tim Shooties · Lunas')
        self.assertEqual(self.client.post(reverse('delete_order', args=[order.pk])).status_code, 409)
        self.assertEqual(self.client.post(reverse('mark_ready', args=[order.pk])).status_code, 204)
        self.client.force_login(self.member)
        self.assertContains(self.client.get(detail), 'Pesanan siap diambil.')
        self.assertEqual(self.client.get(detail+'?status=1').json()['status'], 'Siap diambil')

    def test_member_signup_and_staff_access_are_separate(self):
        signup = reverse('member_signup')
        data = {'name': 'Member baru', 'phone': self.customer.phone,
                'password1': 'Random-test-pass-743!', 'password2': 'Random-test-pass-743!'}
        response = self.client.post(signup, data)
        self.assertContains(response, 'Nomor sudah terdaftar')
        self.assertFalse(Customer.objects.filter(phone='080000000444').exists())
        self.assertRedirects(self.client.post(signup, {**data, 'phone': '080000000444'}), reverse('member_orders'))
        user = Customer.objects.get(phone='080000000444').user
        self.assertEqual(user.role, 'member')
        self.assertEqual(user.member_profile.phone, '080000000444')
        for path in ('/pos/', '/sales/', '/customers/', '/inventory/', '/employee/attendance/', '/analytics/'):
            self.assertRedirects(self.client.get(path), reverse('no_permission'), target_status_code=403)

    def test_other_member_cannot_see_checkout_or_linked_profile(self):
        _, detail = self.submit_checkout()
        self.client.force_login(self.other_member)
        self.assertEqual(self.client.get(detail).status_code, 404)
        profile = reverse('member_profile', args=[self.customer.phone])
        self.assertEqual(self.client.get(profile).status_code, 403)
        self.client.logout()
        self.assertRedirects(self.client.get(profile), f"{reverse('member_login')}?next={profile}")

    @override_settings(DEBUG=True, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_placeholder_payment_creates_one_pos_order_and_deducts_stock_once(self):
        self.client.force_login(self.member)
        self.client.post(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}': 2})
        checkout = MemberCheckout.objects.get()
        detail = reverse('member_checkout', args=[checkout.pk])
        self.assertContains(self.client.get(detail), 'I already paid')
        self.assertFalse(Order.objects.exists())
        self.client.force_login(self.other_member)
        self.assertEqual(self.client.post(detail, {'action': 'check_payment'}).status_code, 404)
        self.client.force_login(self.member)
        self.assertRedirects(self.client.post(detail, {'action': 'check_payment'}), detail)
        self.assertRedirects(self.client.post(detail, {'action': 'check_payment'}), detail)
        checkout.refresh_from_db()
        self.assertTrue(checkout.is_simulated)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(StockEntry.objects.count(), 1)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity_in_stock, 6)
        self.assertEqual(self.customer.active_passport().stamps, 2)
        self.client.force_login(self.cashier)
        self.assertContains(self.client.get(reverse('view_order')), 'Tim Shooties · Lunas · Simulasi')

    @override_settings(DEBUG=False, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_production_does_not_accept_simulated_payment(self):
        checkout, detail = self.submit_checkout()
        self.assertNotContains(self.client.get(detail), 'I already paid')
        self.client.post(detail, {'action': 'check_payment'})
        self.assertFalse(Order.objects.exists())
