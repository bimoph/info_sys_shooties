from django.test import TestCase, override_settings
from django.urls import reverse
from unittest.mock import patch
from . import pickup
from datetime import timedelta
from django.utils import timezone

from core.models import Store, User
from customers.models import Customer
from inventory.models import Ingredient, SmoothieIngredient, SmoothieMenu, StockEntry
from .models import MemberCheckout, Order


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage', MEMBER_PAYMENT_PLACEHOLDER=False,
                   DOKU_CLIENT_ID='', DOKU_SECRET_KEY='')
class MemberOrderTests(TestCase):
    def confirm(self, review, data=None):
        self.assertContains(self.client.get(review.url), 'otomatis dibatalkan')
        result = self.client.post(review.url, {'method':'QRIS', **(data or {})})
        if result.status_code == 302:
            checkout = MemberCheckout.objects.latest('created_at')
            self.assertIsNone(checkout.payment_deadline)
            if not checkout.passport_id:
                self.client.post(result.url, {'action':'qris_ready'})
        return result

    def place(self, url, data):
        response = self.client.post(url, data)
        return self.confirm(response, data) if response.status_code == 302 else response

    @override_settings(DEBUG=True, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_review_and_activation(self):
        self.client.force_login(self.member)
        url = reverse('member_menu', args=[self.store.pk])
        draft = self.client.post(url, {f'menu_{self.menu.pk}':1}).url
        self.assertContains(self.client.get(draft), 'Ubah pesanan')
        self.assertContains(self.client.get(draft), '<option value="QRIS" selected>')
        self.assertContains(self.client.get(draft), '<option value="Shooties Passport" disabled>')
        self.assertFalse(MemberCheckout.objects.exists())
        self.menu.price = 18000
        self.menu.save()
        self.assertContains(self.client.post(draft, {'method':'QRIS'}), 'harga berubah')
        draft = self.client.post(url, {f'menu_{self.menu.pk}':1}).url
        detail = self.client.post(draft, {'method':'QRIS'}).url
        checkout = MemberCheckout.objects.get()
        self.assertIsNone(checkout.payment_deadline)
        self.assertFalse(checkout.payment_reference)
        self.client.post(detail, {'action':'qris_ready'})
        checkout.refresh_from_db()
        self.client.post(detail, {'action':'qris_ready'})
        self.assertEqual(checkout.payment_deadline, MemberCheckout.objects.get().payment_deadline)

    @override_settings(DEBUG=True, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_passport_payment_once(self):
        self.client.force_login(self.member)
        url = reverse('member_menu', args=[self.store.pk])
        data = {f'menu_{self.menu.pk}':1, 'method':'Shooties Passport'}
        self.place(url, data)
        self.menu.price = 20000
        self.menu.save()
        self.place(url, data)
        self.customer.add_stamps(5)
        reward = self.customer.active_passport()
        for bad in ({'tip':1}, {f'menu_{self.menu.pk}':2}, {'method':['QRIS','Shooties Passport']}):
            self.place(url, {**data, **bad})
        self.assertFalse(MemberCheckout.objects.exists())
        draft = self.client.post(url, data)
        self.assertContains(self.client.get(draft.url), '<option value="Shooties Passport">')
        first = self.confirm(draft, data).url
        self.assertEqual(Order.objects.count(), 1)
        self.assertNotContains(self.client.get(first), 'id="countdown"')
        self.assertEqual(self.client.post(draft.url, data).url, first)
        self.place(url, data)
        reward.refresh_from_db()
        self.assertEqual(reward.claim_order, Order.objects.get())
        self.assertEqual(reward.claim_order.member_checkout.amount_due, 0)
        self.assertEqual(self.customer.active_passport().stamps, 0)
        self.assertEqual(StockEntry.objects.count(), 1)

    def test_order_history_shows_ten_per_page(self):
        self.client.force_login(self.member)
        MemberCheckout.objects.bulk_create(MemberCheckout(member=self.member, store=self.store, total_price=20000) for _ in range(11))
        first, second = (self.client.get(reverse('member_history'), {'page': page}) for page in (1, 2))
        self.assertEqual([len(first.context['checkouts']), len(second.context['checkouts'])], [10, 1])
        self.assertContains(first, '?page=2')
        self.assertContains(second, '?page=1')

    @override_settings(DEBUG=True, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_cancel_and_expiry_block_payment(self):
        self.client.force_login(self.member)
        for cancel in (True, False):
            detail = self.place(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}':1}).url
            checkout = MemberCheckout.objects.latest('created_at')
            self.assertAlmostEqual((checkout.payment_deadline-checkout.created_at).total_seconds(),300,delta=1)
            self.assertContains(self.client.get(detail), 'id="countdown"')
            if cancel:
                self.client.post(detail, {'action':'cancel'})
            else:
                MemberCheckout.objects.filter(pk=checkout.pk).update(payment_deadline=timezone.now())
            self.client.post(detail, {'action':'check_payment'})
            self.assertContains(self.client.get(detail), 'Pesanan dibatalkan' if cancel else 'Waktu pembayaran habis')
            self.assertContains(self.client.get(reverse('member_history')), 'class="status missed"' if cancel else 'class="status expired"')
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockEntry.objects.exists())

    def setUp(self):
        self.morning = pickup.now().replace(hour=9, minute=2, second=0, microsecond=0)
        clock = patch('sales.pickup.now', return_value=self.morning)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    @override_settings(DEBUG=True, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_tip_and_default_pickup(self):
        self.client.force_login(self.member)
        self.place(reverse('member_menu', args=[self.store.pk]),
                         {f'menu_{self.menu.pk}': 2, 'tip': 3456, 'total_price': 1})
        checkout = MemberCheckout.objects.get()
        self.assertEqual(checkout.pickup_at, self.morning.replace(minute=15))
        self.assertEqual(checkout.total_price, 33456)
        self.client.post(reverse('member_checkout', args=[checkout.pk]), {'action':'check_payment'})
        self.assertEqual(Order.objects.get().total_price, 30000)
        self.assertEqual(self.customer.active_passport().stamps, 2)

    @override_settings(DEBUG=True, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_pickup_cutoff_and_invalid_inputs(self):
        self.client.force_login(self.member)
        url = reverse('member_menu', args=[self.store.pk])
        cart = {f'menu_{self.menu.pk}': 1}
        for invalid in ({'pickup_time':'09:10'}, {'pickup_time':'10:02'}, {'pickup_time':'17:35'},
                        {'pickup_day':'2099-01-01'}, {'tip':'-5'}, {'tip':'1.5'}):
            self.place(url, {**cart, **invalid})
        self.assertFalse(MemberCheckout.objects.exists())
        self.clock.return_value = self.morning.replace(hour=17, minute=20)
        self.place(url, cart)
        checkout = MemberCheckout.objects.get()
        self.assertEqual(checkout.pickup_at, self.morning.replace(hour=17, minute=30))
        self.clock.return_value = self.morning.replace(hour=17, minute=20, second=1)
        self.assertContains(self.client.post(url, cart), 'ditutup')
        self.assertEqual(MemberCheckout.objects.count(), 1)
        self.clock.return_value = self.morning.replace(hour=17, minute=31)
        self.client.post(reverse('member_checkout', args=[checkout.pk]), {'action':'check_payment'})
        self.assertFalse(Order.objects.exists())

    def test_guest_stale_slot_requires_confirmation(self):
        self.client.post(reverse('member_menu', args=[self.store.pk]),
                         {f'menu_{self.menu.pk}':1, 'pickup_time':'09:15', 'tip':5000})
        self.clock.return_value = self.morning.replace(minute=6)
        response = self.client.post(reverse('member_signup'), {'name':'Demo','phone':'080000000444',
            'password1':'Random-test-pass-743!', 'password2':'Random-test-pass-743!'})
        self.assertContains(response, 'Pilih waktu baru')
        self.assertContains(response, 'value="1"')
        self.assertFalse(MemberCheckout.objects.exists())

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
        self.place(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}': 2})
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

    @override_settings(DEBUG=True, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_guest_login_resumes_checkout(self):
        self.member.set_password('Random-test-pass-743!')
        self.member.save()
        self.guest_cart()
        response = self.client.post(reverse('member_login'), {'username': self.customer.phone, 'password': 'Random-test-pass-743!'})
        response = self.confirm(response)
        checkout = MemberCheckout.objects.get(member=self.member)
        detail = reverse('member_checkout', args=[checkout.pk])
        self.assertRedirects(response, detail)
        self.assertEqual(checkout.total_price, 30000)
        self.assertEqual(self.client.get(detail+'?status=1').json()['status'], 'Menunggu pembayaran')

    def test_guest_signup_resumes_checkout(self):
        self.guest_cart()
        response = self.client.post(reverse('member_signup'), {'name':'Demo', 'phone':'080000000444',
            'password1':'Random-test-pass-743!', 'password2':'Random-test-pass-743!'})
        response = self.confirm(response)
        self.assertRedirects(response, reverse('member_checkout', args=[MemberCheckout.objects.get().pk]))
        self.assertNotIn('smoothie_cart', self.client.session)

    def submit_checkout(self):
        self.client.force_login(self.member)
        response = self.place(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}': 2})
        checkout = MemberCheckout.objects.latest('created_at')
        detail = reverse('member_checkout', args=[checkout.pk])
        self.assertRedirects(response, detail)
        return checkout, detail

    @override_settings(DOKU_CLIENT_ID='', DOKU_SECRET_KEY='')
    def test_manual_qris_payment_is_gone(self):
        checkout, detail = self.submit_checkout()
        self.client.post(detail, {'action': 'qris_ready', 'manual': '1'})
        self.client.post(detail, {'reference': 'QREF001'})
        checkout.refresh_from_db()
        self.assertEqual((checkout.payment_reference, checkout.payment_deadline), ('', None))
        self.assertContains(self.client.get(detail), 'Pembayaran online belum tersedia')
        self.client.force_login(self.manager)
        self.assertEqual(self.client.post(f'/sales/member-payments/{checkout.pk}/review/', {'decision': 'approve'}).status_code, 404)
        self.assertNotContains(self.client.get(reverse('view_order')), 'QRIS')
        self.assertFalse(Order.objects.exists())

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
        self.place(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}': 2})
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
        order = Order.objects.get()
        self.assertEqual((order.total_price, order.store, order.orderitem_set.get().quantity), (30000, self.store, 2))
        self.assertContains(self.client.get(reverse('view_order')), f'data-id="{order.pk}"', count=1)
        self.assertEqual(self.client.post(reverse('cancel_order', args=[order.pk]), {'reason':'x'}).status_code, 409)
        self.assertEqual(self.client.post(reverse('mark_ready', args=[order.pk])).status_code, 204)
        self.client.force_login(self.member)
        self.assertContains(self.client.get(detail), 'Pesanan siap diambil.')
        self.assertEqual(self.client.get(detail+'?status=1').json()['status'], 'Siap diambil')

    @override_settings(DEBUG=False, MEMBER_PAYMENT_PLACEHOLDER=True)
    def test_production_does_not_accept_simulated_payment(self):
        checkout, detail = self.submit_checkout()
        self.assertNotContains(self.client.get(detail), 'I already paid')
        self.client.post(detail, {'action': 'check_payment'})
        self.assertFalse(Order.objects.exists())
