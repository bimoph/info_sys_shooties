import json
import uuid
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Store, User
from customers.models import Customer
from inventory.models import AddOn, Ingredient, SmoothieIngredient, SmoothieMenu, StockEntry
from .models import MemberCheckout, Order, OrderItem, OrderItemAddOn, PaymentMethod


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage',
                   MEMBER_PAYMENT_PLACEHOLDER=False, DOKU_CLIENT_ID='', DOKU_SECRET_KEY='')
class PosOrderTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name='A')
        self.other = Store.objects.create(name='B')
        self.menu = SmoothieMenu.objects.create(name='Mango', price=20000)
        self.menu.stores.add(self.store, self.other)
        self.here = Ingredient.objects.create(name='Mangga', store=self.store, quantity_in_stock=10, unit='gram')
        self.there = Ingredient.objects.create(name='Mangga', store=self.other, quantity_in_stock=10, unit='gram')
        for ingredient in (self.here, self.there):
            SmoothieIngredient.objects.create(smoothie=self.menu, ingredient=ingredient, amount=2)
        self.addon = AddOn.objects.create(name='Oat', price=5000)
        self.addon.menus.add(self.menu)
        self.blendist = User.objects.create_user('b', password='x', role='cashier', store=self.store)
        self.manager = User.objects.create_user('m', password='x', role='manager', store=self.store)
        self.qris = PaymentMethod.objects.get(name='QRIS')
        self.passport = PaymentMethod.objects.get(name='Shooties Passport')
        self.customer = Customer.objects.create(name='Ayu', phone='0811')
        self.client.force_login(self.blendist)

    def buy(self, qty=1, method=None, **extra):
        cart = [{'smoothie_id': self.menu.pk, 'qty': qty, 'addon_ids': extra.pop('addons', [])}] if qty else []
        return self.client.post(reverse('create_order'), {
            'name': 'Ayu', 'payment_method': (method or self.qris).pk, 'cart_json': json.dumps(cart), **extra})

    def cancel(self, order, reason='Salah input'):
        return self.client.post(reverse('cancel_order', args=[order.pk]), {'reason': reason})

    def stock(self):
        self.here.refresh_from_db()
        self.there.refresh_from_db()
        return self.here.quantity_in_stock, self.there.quantity_in_stock

    def test_sale_records_prices_and_only_touches_own_outlet(self):
        self.assertEqual(self.buy(2, addons=[self.addon.pk]).status_code, 302)
        order = Order.objects.get()
        self.assertEqual(order.total_price, 50000)
        self.assertEqual(self.stock(), (6, 10))
        self.addon.price = 9000
        self.addon.save()
        self.assertEqual(OrderItem.objects.get().unit_price, 20000)
        self.assertEqual(OrderItemAddOn.objects.get().unit_price, 5000)

    def test_empty_or_broken_cart_is_rejected(self):
        self.assertContains(self.buy(0), 'Pilih minimal satu menu')
        self.client.post(reverse('create_order'), {'name': 'A', 'payment_method': self.qris.pk, 'cart_json': '[1, null, {"smoothie_id": "x"}]'})
        self.assertFalse(Order.all_objects.exists())

    def test_cancel_restores_once_and_keeps_history(self):
        self.buy(2, selected_customer_id=self.customer.pk)
        order = Order.objects.get()
        self.assertEqual(self.customer.active_passport().stamps, 2)
        self.assertEqual(self.cancel(order, ' ').status_code, 409)
        self.assertEqual(self.cancel(order).status_code, 204)
        self.assertIn(self.cancel(order).status_code, (404, 409))
        self.assertEqual(self.stock(), (10, 10))
        self.assertEqual(self.customer.active_passport().stamps, 0)
        self.assertEqual(StockEntry.objects.filter(reason='sale_cancellation').count(), 1)
        self.assertFalse(Order.objects.exists())
        kept = Order.all_objects.get()
        self.assertEqual((kept.cancelled_by, kept.cancel_reason), (self.blendist, 'Salah input'))

    def test_only_management_cancels_after_ready(self):
        self.buy()
        order = Order.objects.get()
        self.client.post(reverse('mark_ready', args=[order.pk]))
        self.client.post(reverse('move_to_pending', args=[order.pk]))
        self.assertEqual(self.cancel(order).status_code, 409)
        self.client.force_login(self.manager)
        self.assertEqual(self.cancel(order).status_code, 204)

    def test_passport_needs_the_customers_own_unused_claim(self):
        self.customer.add_stamps(5)
        card = self.customer.active_passport()
        claim = str(card.generate_claim_uuid())
        other = Customer.objects.create(name='Budi', phone='0822')
        base = {'method': self.passport, 'selected_customer_id': self.customer.pk}
        self.buy(**base)
        self.buy(**base, passport_claim_uuid=str(uuid.uuid4()))
        self.buy(method=self.passport, selected_customer_id=other.pk, passport_claim_uuid=claim)
        self.assertFalse(Order.objects.exists())
        self.assertEqual(self.buy(**base, passport_claim_uuid=claim).status_code, 302)
        self.buy(**base, passport_claim_uuid=claim)
        order = Order.objects.get()
        self.cancel(order)
        card.refresh_from_db()
        self.assertTrue(card.can_claim)
        self.assertEqual(self.customer.passports.filter(free_claimed=False).count(), 1)

    def test_closed_online_blocks_new_checkouts_until_tomorrow(self):
        member = User.objects.create_user('ayu', password='x', role='member')
        self.customer.user = member
        self.customer.save()
        self.client.post(reverse('toggle_online'), {'state': 'closed'})
        self.store.refresh_from_db()
        self.other.refresh_from_db()
        self.assertTrue(self.store.online_closed)
        self.assertFalse(self.other.online_closed)
        self.assertContains(self.client.get(reverse('view_order')), 'Pesanan online sedang tutup')
        self.client.force_login(member)
        url = reverse('member_menu', args=[self.store.pk])
        self.assertContains(self.client.get(url), 'Lagi ramai pesanan nih')
        self.assertEqual(self.client.post(url, {f'menu_{self.menu.pk}': 1}).status_code, 200)
        self.assertNotIn('smoothie_cart', self.client.session)
        self.assertEqual(self.client.post(reverse('toggle_online'), {'state': 'open'}).status_code, 302)
        self.assertTrue(self.client.get(reverse('member_online_status', args=[self.store.pk])).json()['closed'])
        Store.objects.filter(pk=self.store.pk).update(online_closed_at=timezone.now() - timedelta(days=1))
        self.assertFalse(self.client.get(reverse('member_online_status', args=[self.store.pk])).json()['closed'])
        self.assertFalse(MemberCheckout.objects.exists())

    def test_deleted_menu_leaves_the_shop_but_not_history(self):
        self.buy()
        self.menu.delete()
        self.assertFalse(SmoothieMenu.objects.exists())
        self.assertEqual(OrderItem.objects.get().smoothie.name, 'Mango')
        self.assertContains(self.client.get(reverse('view_order')), 'Mango')
        self.assertFalse(self.store.smoothie_menus.exists())

    def test_order_history_shows_cancelled_orders_without_counting_them(self):
        self.buy()
        self.buy()
        self.cancel(Order.objects.order_by('pk').first(), 'Pelanggan batal')
        self.client.force_login(self.manager)
        page = self.client.get(reverse('order_list'))
        self.assertContains(page, 'Pelanggan batal')
        self.assertEqual(sum(row['total_amount'] for row in page.context['payment_totals']), 20000)
