import hashlib
import hmac
import json
from datetime import timedelta

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import User
from . import password_reset
from .models import Customer, PasswordReset

WHATSAPP = dict(WHATSAPP_NUMBER='6281100000000', WHATSAPP_PHONE_NUMBER_ID='111', WHATSAPP_APP_SECRET='app-secret',
                WHATSAPP_VERIFY_TOKEN='verify-me', WHATSAPP_DEMO=False,
                STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
OLD, NEW = 'old-Smoothie-77', 'new-Smoothie-88'


@override_settings(**WHATSAPP)
class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('member_x', password=OLD, role='member')
        self.customer = Customer.objects.create(user=self.user, name='Budi', phone='081234567890')
        self.customer.add_stamps(3)

    def ask(self, phone='081234567890', client=None):
        client = client or self.client
        response = client.post(reverse('member_reset'), {'phone': phone})
        self.assertRedirects(response, reverse('member_reset_send'))
        return client.session[password_reset.SESSION_KEY]['code']

    def message(self, code, sender='6281234567890', number_id='111', secret='app-secret', **fields):
        message = {'from': sender, 'id': 'wamid.1', 'type': 'text',
                   'text': {'body': password_reset.message_text(code)}, **fields}
        body = json.dumps({'object': 'whatsapp_business_account', 'entry': [{'changes': [{
            'field': 'messages', 'value': {'metadata': {'phone_number_id': number_id}, 'messages': [message]}}]}]})
        signature = 'sha256=' + hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        return Client().post(reverse('whatsapp_webhook'), body, content_type='application/json',
                             HTTP_X_HUB_SIGNATURE_256=signature)

    def status(self, client=None):
        return (client or self.client).get(reverse('member_reset_send') + '?status=1').json()['status']

    def save(self, password=NEW, client=None):
        return (client or self.client).post(reverse('member_reset_password'),
                                            {'new_password1': password, 'new_password2': password})

    def test_member_resets_and_keeps_profile(self):
        self.assertContains(self.client.get(reverse('member_login')), reverse('member_reset'))
        elsewhere = Client()
        elsewhere.force_login(self.user)
        code = self.ask()
        page = self.client.get(reverse('member_reset_send'))
        self.assertContains(page, 'https://wa.me/6281100000000?text=')
        self.assertContains(page, f'SHOOTIES-{code}')
        self.assertEqual(self.status(), 'waiting')
        self.assertRedirects(self.client.get(reverse('member_reset_password')), reverse('member_reset_send'))
        self.assertEqual(self.message(code).status_code, 200)
        self.assertEqual(self.status(), 'verified')
        form = self.client.get(reverse('member_reset_password'))
        self.assertContains(form, 'Kata sandi')
        self.assertNotContains(form, 'Your password')
        saved = self.client.post(reverse('member_reset_password'),
                                 {'new_password1': NEW, 'new_password2': NEW}, follow=True)
        self.assertRedirects(saved, reverse('member_login'))
        self.assertContains(saved, 'Password berhasil diganti')
        self.assertContains(saved, 'value="081234567890"')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertNotContains(self.client.get(reverse('member_login')), 'Password berhasil diganti')
        self.assertRedirects(self.client.post(reverse('member_login'), {'username': '081234567890', 'password': NEW}),
                             reverse('member_orders'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW))
        self.assertFalse(self.user.check_password(OLD))
        self.assertEqual(Customer.objects.get().active_passport().stamps, 3)
        self.assertEqual(elsewhere.get(reverse('member_account')).status_code, 302)

    def test_number_formats_match(self):
        for phone in ('+62 812-3456-7890', '6281234567890', '0812 3456 7890'):
            client = Client()
            self.message(self.ask(phone, client))
            self.assertEqual(self.status(client), 'verified')
            self.assertEqual(client.get(reverse('member_reset_password')).status_code, 200)

    def test_rejects_other_sender_number_signature_and_hidden_number(self):
        code = self.ask()
        self.assertEqual(self.message(code, sender='6289999999999').status_code, 200)
        self.assertEqual(self.message(code, number_id='222').status_code, 200)
        self.assertEqual(self.message(code, sender='').status_code, 200)
        self.assertEqual(self.message('ABCDEFGH').status_code, 200)
        self.assertEqual(self.message(code, secret='wrong').status_code, 401)
        self.assertEqual(self.status(), 'waiting')
        self.assertEqual(self.save().status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))

    def test_malformed_webhook_body(self):
        for body in (b'x', b'[]', b'{"entry": [1]}'):
            signature = 'sha256=' + hmac.new(b'app-secret', body, hashlib.sha256).hexdigest()
            response = self.client.post(reverse('whatsapp_webhook'), body, content_type='application/json',
                                        HTTP_X_HUB_SIGNATURE_256=signature)
            self.assertEqual(response.status_code, 400)

    def test_code_expires(self):
        code = self.ask()
        PasswordReset.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.message(code)
        self.assertIsNone(PasswordReset.objects.get().verified_at)
        self.assertEqual(self.status(), 'expired')
        self.assertRedirects(self.save(), reverse('member_reset') + '?kedaluwarsa=1')

    def test_code_works_once_and_cancels_older_codes(self):
        other = Client()
        older = self.ask(client=other)
        code = self.ask()
        self.message(code)
        self.message(older)
        self.save()
        self.message(code)
        self.assertRedirects(self.save('another-Pass-99', other), reverse('member_reset') + '?kedaluwarsa=1')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW))

    def test_only_the_browser_that_asked_can_continue(self):
        self.message(self.ask())
        self.assertRedirects(self.save(client=Client()), reverse('member_reset') + '?kedaluwarsa=1')

    def test_unknown_number_looks_the_same_and_requests_are_limited(self):
        for phone in ('081234567890', '089999999999'):
            for _ in range(password_reset.MAX_REQUESTS):
                self.ask(phone, Client())
            response = Client().post(reverse('member_reset'), {'phone': '+62' + phone[1:]})
            self.assertContains(response, 'Terlalu banyak permintaan')

    def test_staff_and_unlinked_numbers_cannot_reset(self):
        staff = User.objects.create_user('kasir', password=OLD, role='cashier')
        Customer.objects.create(user=staff, name='Kasir', phone='081111111111')
        Customer.objects.create(name='Tanpa akun', phone='082222222222')
        for phone in ('081111111111', '082222222222'):
            client = Client()
            self.message(self.ask(phone, client), sender='62' + phone[1:])
            self.assertContains(client.get(reverse('member_reset_password')), 'belum punya akun')
            self.save(client=client)
        staff.refresh_from_db()
        self.assertTrue(staff.check_password(OLD))

    def test_weak_password_is_rejected_in_indonesian(self):
        self.message(self.ask())
        self.assertContains(self.save('12345678'), 'Kata sandi')
        self.assertIsNone(PasswordReset.objects.get().used_at)

    def test_webhook_verification(self):
        query = {'hub.mode': 'subscribe', 'hub.verify_token': 'verify-me', 'hub.challenge': '42'}
        self.assertEqual(self.client.get(reverse('whatsapp_webhook'), query).content, b'42')
        self.assertEqual(self.client.get(reverse('whatsapp_webhook'),
                                         {**query, 'hub.verify_token': 'x'}).status_code, 403)

    def test_simulation_needs_local_demo(self):
        self.ask()
        self.client.post(reverse('member_reset_send'))
        self.assertEqual(self.status(), 'waiting')
        off = dict(WHATSAPP, WHATSAPP_APP_SECRET='', DEBUG=True)
        with override_settings(**off):
            self.assertContains(self.client.get(reverse('member_reset')), 'belum aktif')
        with override_settings(**{**off, 'WHATSAPP_DEMO': True}):
            remote = self.client.post(reverse('member_reset_send'), REMOTE_ADDR='10.0.0.5')
            self.assertEqual(remote.status_code, 200)
            self.assertEqual(self.status(), 'waiting')
            self.assertRedirects(self.client.post(reverse('member_reset_send')), reverse('member_reset_password'))
