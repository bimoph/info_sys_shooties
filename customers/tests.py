from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import User
from .models import Customer


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class PassportSignupTests(TestCase):
    def test_existing_passport_links_without_losing_stamps_and_logs_in_by_phone(self):
        customer = Customer.objects.create(name='Member lama', phone='0812 345 6789')
        passport = customer.active_passport()
        passport.stamps = 4
        passport.save()
        profile = self.client.get(reverse('member_profile', args=[customer.phone]))
        self.assertNotContains(profile, 'Order History')
        self.assertNotContains(profile, 'Register a new member')
        token = profile.context['signup_token']
        url = reverse('member_signup') + '?profile=' + token
        form = self.client.get(url).context['form']
        self.assertEqual(form['name'].value(), customer.name)
        self.assertEqual(form['phone'].value(), customer.phone)
        self.assertNotIn('username', form.fields)
        response = self.client.post(url, {'password1': 'Berry-Test-456!', 'password2': 'Berry-Test-456!'})
        self.assertRedirects(response, reverse('member_orders'))
        customer.refresh_from_db()
        self.assertIsNotNone(customer.user_id)
        self.assertEqual(Customer.objects.count(), 1)
        passport.refresh_from_db()
        self.assertEqual(passport.stamps, 4)
        self.client.logout()
        self.assertRedirects(self.client.post(reverse('member_login'), {
            'username': '08123456789', 'password': 'Berry-Test-456!',
        }), reverse('member_orders'))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_forged_link_cannot_attach_account(self):
        self.assertEqual(self.client.post(reverse('member_signup') + '?profile=invalid', {
            'password1': 'Berry-Test-456!', 'password2': 'Berry-Test-456!',
        }).status_code, 400)
        self.assertEqual(User.objects.count(), 0)
