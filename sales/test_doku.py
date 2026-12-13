import base64
import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Store, User
from customers.models import Customer
from inventory.models import Ingredient, SmoothieIngredient, SmoothieMenu
from . import doku, pickup
from .models import MemberCheckout, MemberCheckoutItem, Order

SECRET = 'SK-test-secret'
CLIENT = 'BRN-0000-TEST'
DOKU = dict(DOKU_CLIENT_ID=CLIENT, DOKU_SECRET_KEY=SECRET, DOKU_ENV='sandbox', MEMBER_PAYMENT_PLACEHOLDER=False,
            STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')


def signed_notification(client, body, signature=None, path=doku.NOTIFICATION_PATH):
    raw = json.dumps(body).encode()
    headers = {'Client-Id': CLIENT, 'Request-Id': 'req-1', 'Request-Timestamp': '2026-12-05T02:00:00Z'}
    headers['Signature'] = signature or doku.signature(CLIENT, 'req-1', headers['Request-Timestamp'], path, raw, SECRET)
    return client.post(path, raw, content_type='application/json',
                       **{'HTTP_' + k.upper().replace('-', '_'): v for k, v in headers.items()})


def qris_success(invoice, amount, paid_at=None):
    return {'service': {'id': 'QRIS'}, 'order': {'invoice_number': invoice, 'amount': f'{amount}.00'},
            'transaction': {'status': 'SUCCESS',
                            'date': (paid_at or timezone.now()).strftime('%Y-%m-%dT%H:%M:%SZ')}}


class SignatureTests(TestCase):
    def test_matches_doku_component_format(self):
        body = b'{"order":{"amount":20000}}'
        digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
        component = (f'Client-Id:{CLIENT}\nRequest-Id:r1\nRequest-Timestamp:2020-08-11T08:45:42Z\n'
                     f'Request-Target:/checkout/v1/payment\nDigest:{digest}')
        expected = base64.b64encode(hmac.new(SECRET.encode(), component.encode(), hashlib.sha256).digest()).decode()
        got = doku.signature(CLIENT, 'r1', '2020-08-11T08:45:42Z', '/checkout/v1/payment', body, SECRET)
        self.assertEqual(got, 'HMACSHA256=' + expected)
        # GET requests (status check) carry no Digest line.
        self.assertNotEqual(got, doku.signature(CLIENT, 'r1', '2020-08-11T08:45:42Z', '/checkout/v1/payment', None, SECRET))

    @override_settings(DOKU_CLIENT_ID=CLIENT, DOKU_SECRET_KEY=SECRET)
    def test_notification_accepts_missing_padding_only_for_valid_signature(self):
        body = b'{}'
        sig = doku.signature(CLIENT, 'r1', 't', '/payments/doku/notify/', body)
        headers = {'Client-Id': CLIENT, 'Request-Id': 'r1', 'Request-Timestamp': 't'}
        self.assertTrue(doku.valid_notification({**headers, 'Signature': sig.rstrip('=')}, '/payments/doku/notify/', body))
        self.assertFalse(doku.valid_notification({**headers, 'Signature': sig}, '/other/', body))
        self.assertFalse(doku.valid_notification({**headers, 'Signature': sig, 'Client-Id': 'X'}, '/payments/doku/notify/', body))
        self.assertFalse(doku.valid_notification({**headers, 'Signature': sig}, '/payments/doku/notify/', b'{"x":1}'))


@override_settings(**DOKU)
class DokuCheckoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.store = Store.objects.create(name='Shooties UI', qris_image_url='https://example.com/qris.png')
        cls.menu = SmoothieMenu.objects.create(name='Berry Go!', price=15000)
        cls.menu.stores.add(cls.store)
        cls.ingredient = Ingredient.objects.create(name='Berry', store=cls.store, quantity_in_stock=10)
        SmoothieIngredient.objects.create(smoothie=cls.menu, ingredient=cls.ingredient, amount=2)
        cls.member = User.objects.create_user(username='member', role='member')
        cls.customer = Customer.objects.create(user=cls.member, name='Member demo', phone='080000000333')
        cls.manager = User.objects.create_user(username='manager', role='manager', store=cls.store)

    def setUp(self):
        self.client.force_login(self.member)

    def checkout(self, **fields):
        checkout = MemberCheckout.objects.create(
            member=self.member, store=self.store, total_price=30500, tip=500,
            pickup_at=timezone.now() + timedelta(hours=2), **fields)
        MemberCheckoutItem.objects.create(checkout=checkout, smoothie=self.menu, unit_price=15000, quantity=2)
        return checkout

    def gateway_checkout(self, **fields):
        return self.checkout(gateway_invoice='SHTINV1', gateway_url='https://sandbox.doku.com/checkout-link-v2/x',
                             payment_deadline=timezone.now() + timedelta(minutes=5), **fields)

    def detail(self, checkout):
        return reverse('member_checkout', args=[checkout.pk])

    def test_review_opens_doku_payment_page(self):
        morning = pickup.now().replace(hour=9, minute=2, second=0, microsecond=0)
        with patch('sales.pickup.now', return_value=morning):
            draft = self.client.post(reverse('member_menu', args=[self.store.pk]), {f'menu_{self.menu.pk}': 2}).url
            detail = self.client.post(draft, {'method': 'QRIS', 'tip': 500}).url
            self.assertContains(self.client.get(detail), 'Bayar dengan QRIS')
            response = {'response': {'payment': {'url': 'https://sandbox.doku.com/checkout-link-v2/abc'}}}
            with patch('sales.doku._send', return_value=response) as send:
                result = self.client.post(detail, {'action': 'qris_ready'})
            page = self.client.get(detail)
            self.client.post(detail, {'reference': 'SNEAKY'})
        self.assertRedirects(result, 'https://sandbox.doku.com/checkout-link-v2/abc', fetch_redirect_response=False)
        method, target, payload = send.call_args.args
        self.assertEqual((method, target), ('POST', '/checkout/v1/payment'))
        self.assertEqual(payload['order']['amount'], 30500)
        self.assertEqual(payload['payment'], {'payment_due_date': 5, 'payment_method_types': ['QRIS']})
        checkout = MemberCheckout.objects.get()
        self.assertEqual(payload['order']['invoice_number'], checkout.gateway_invoice)
        self.assertEqual(len(checkout.gateway_invoice), 30)
        self.assertFalse(checkout.waiting_qris)
        self.assertIsNotNone(checkout.payment_deadline)
        self.assertContains(page, 'Lanjutkan pembayaran')
        self.assertNotContains(page, 'Nomor referensi QRIS')
        self.assertEqual(MemberCheckout.objects.get().payment_reference, '')

    def test_doku_outage_offers_manual_qris(self):
        checkout = self.checkout(waiting_qris=True)
        with patch('sales.doku._send', side_effect=doku.DokuError('down')):
            page = self.client.post(self.detail(checkout), {'action': 'qris_ready'})
        self.assertContains(page, 'belum bisa dibuka')
        self.assertContains(page, 'Bayar manual via QRIS outlet')
        checkout.refresh_from_db()
        self.assertTrue(checkout.waiting_qris)
        self.client.post(self.detail(checkout), {'action': 'qris_ready', 'manual': '1'})
        checkout.refresh_from_db()
        self.assertFalse(checkout.waiting_qris)
        self.assertEqual(checkout.gateway_invoice, '')
        self.assertContains(self.client.get(self.detail(checkout)), 'Nomor referensi QRIS')

    def test_notification_creates_order_once(self):
        checkout = self.gateway_checkout()
        self.client.logout()
        for _ in range(2):
            self.assertEqual(signed_notification(self.client, qris_success('SHTINV1', 30500)).status_code, 200)
        checkout.refresh_from_db()
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(checkout.order.total_price, 30000)
        self.assertEqual(checkout.payment_reference, 'DOKU-SHTINV1')
        self.assertTrue(checkout.is_simulated)  # sandbox payments are labelled Simulasi in POS
        self.assertEqual(self.customer.active_passport().stamps, 2)
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.quantity_in_stock, 6)

    @override_settings(DOKU_ENV='production')
    def test_production_payment_is_not_simulated(self):
        checkout = self.gateway_checkout()
        signed_notification(self.client, qris_success('SHTINV1', 30500))
        checkout.refresh_from_db()
        self.assertFalse(checkout.is_simulated)

    def test_bad_signature_and_failed_status_are_ignored(self):
        self.gateway_checkout()
        self.assertEqual(signed_notification(self.client, qris_success('SHTINV1', 30500),
                                             signature='HMACSHA256=AAAA').status_code, 401)
        failed = qris_success('SHTINV1', 30500)
        failed['transaction']['status'] = 'FAILED'
        self.assertEqual(signed_notification(self.client, failed).status_code, 200)
        self.assertEqual(signed_notification(self.client, qris_success('UNKNOWN', 30500)).status_code, 200)
        self.assertFalse(Order.objects.exists())
        self.assertIsNone(MemberCheckout.objects.get().gateway_paid_at)

    def test_wrong_amount_and_payment_after_cancel_need_staff_followup(self):
        wrong = self.gateway_checkout()
        cancelled = self.gateway_checkout(cancelled_at=timezone.now())
        cancelled.gateway_invoice = 'SHTINV2'
        cancelled.save()
        signed_notification(self.client, qris_success('SHTINV1', 1000))
        signed_notification(self.client, qris_success('SHTINV2', 30500))
        self.assertFalse(Order.objects.exists())
        self.assertContains(self.client.get(self.detail(cancelled)), 'sudah diterima DOKU')
        self.assertEqual(MemberCheckout.objects.get(pk=wrong.pk).member_status, 'Pembayaran diterima · Hubungi outlet')

        self.client.force_login(self.manager)
        queue = self.client.get(reverse('member_payment_queue'))
        self.assertContains(queue, 'Nominal tidak sama')
        self.assertContains(queue, 'setelah pesanan dibatalkan')
        self.client.post(reverse('resolve_gateway_payment', args=[wrong.pk]))
        self.assertNotContains(self.client.get(reverse('member_payment_queue')), 'SHTINV1')

    def test_status_check_settles_payment_made_before_deadline(self):
        checkout = self.gateway_checkout()
        paid_at = timezone.now()
        MemberCheckout.objects.filter(pk=checkout.pk).update(payment_deadline=paid_at + timedelta(seconds=1))
        status = {'order': {'invoice_number': 'SHTINV1', 'amount': 30500},
                  'transaction': {'status': 'SUCCESS', 'date': paid_at.strftime('%Y-%m-%dT%H:%M:%SZ')}}
        later = timezone.now() + timedelta(minutes=10)
        with patch('django.utils.timezone.now', return_value=later), \
                patch('sales.doku._send', return_value=status) as send:
            self.assertContains(self.client.get(self.detail(checkout)), 'Cek pembayaran DOKU')
            self.client.post(self.detail(checkout), {'action': 'check_payment'})
        self.assertEqual(send.call_args.args[:2], ('GET', '/orders/v1/status/SHTINV1'))
        checkout.refresh_from_db()
        self.assertIsNotNone(checkout.order_id)

    def test_cancel_checks_doku_first(self):
        checkout = self.gateway_checkout()
        with patch('sales.doku._send', return_value=qris_success('SHTINV1', 30500)):
            self.client.post(self.detail(checkout), {'action': 'cancel'})
        checkout.refresh_from_db()
        self.assertIsNone(checkout.cancelled_at)
        self.assertIsNotNone(checkout.order_id)

        unpaid = self.gateway_checkout()
        unpaid.gateway_invoice = 'SHTINV3'
        unpaid.save()
        with patch('sales.doku._send', side_effect=doku.DokuError('down')):
            self.assertContains(self.client.post(self.detail(unpaid), {'action': 'cancel'}), 'Belum bisa memastikan')
        with patch('sales.doku._send', return_value=None):
            self.client.post(self.detail(unpaid), {'action': 'cancel'})
        unpaid.refresh_from_db()
        self.assertIsNotNone(unpaid.cancelled_at)

    def test_unpaid_check_shows_notice(self):
        checkout = self.gateway_checkout()
        pending = {'order': {'invoice_number': 'SHTINV1'}, 'transaction': {'status': 'PENDING'}}
        with patch('sales.doku._send', return_value=pending):
            page = self.client.post(self.detail(checkout), {'action': 'check_payment'}, follow=True)
        self.assertContains(page, 'Pembayaran belum diterima')
        self.assertFalse(Order.objects.exists())
