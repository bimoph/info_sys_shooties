from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Store
from .models import Ingredient, StockEntry


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class StockCorrectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.local = Store.objects.create(name='Demo A')
        cls.remote = Store.objects.create(name='Demo B')
        cls.manager = get_user_model().objects.create_user(username='demo_manager', role='manager', store=cls.local)
        cls.cashier = get_user_model().objects.create_user(username='demo_cashier', role='cashier', store=cls.local)
        cls.berry = Ingredient.objects.create(name='Berry', store=cls.local, unit='g', quantity_in_stock=1000)
        cls.mango = Ingredient.objects.create(name='Mango', store=cls.local, unit='g', quantity_in_stock=500)
        cls.other = Ingredient.objects.create(name='Other', store=cls.remote, unit='g', quantity_in_stock=500)

    def setUp(self):
        self.client.force_login(self.manager)

    def balance(self, ingredient):
        ingredient.refresh_from_db()
        return ingredient.quantity_in_stock

    def receive(self, ingredient, quantity):
        response = self.client.post(reverse('add_stock'), {'ingredient': ingredient.pk, 'quantity': quantity})
        self.assertRedirects(response, reverse('inventory_dashboard'), fetch_redirect_response=False)
        return StockEntry.objects.get(ingredient=ingredient, reason='manual_add')

    def test_correct_and_void_receipt_preserves_other_movements(self):
        receipt = self.receive(self.berry, 400)
        self.berry.quantity_in_stock = 1160
        self.berry.save(update_fields=['quantity_in_stock'])
        sale = StockEntry.objects.create(ingredient=self.berry, quantity=-240, reason='sale_deduct')

        response = self.client.post(reverse('stockentry_edit', args=[receipt.pk]),
                                    {'ingredient': self.berry.pk, 'quantity': 300})
        self.assertRedirects(response, reverse('stockentry_list'), fetch_redirect_response=False)
        self.assertEqual(self.balance(self.berry), 1060)
        receipt.refresh_from_db()
        self.assertEqual(receipt.quantity, 300)
        url = reverse('stockentry_delete', args=[receipt.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.balance(self.berry), 1060)
        self.assertRedirects(self.client.post(url), reverse('stockentry_list'), fetch_redirect_response=False)
        self.assertEqual(self.balance(self.berry), 760)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertEqual(self.balance(self.berry), 760)
        self.assertEqual(self.balance(self.other), 500)
        self.assertTrue(StockEntry.objects.filter(pk=sale.pk).exists())

    def test_reassign_same_unit_within_outlet(self):
        receipt = self.receive(self.berry, 400)
        response = self.client.post(reverse('stockentry_edit', args=[receipt.pk]),
                                    {'ingredient': self.mango.pk, 'quantity': 300})
        self.assertRedirects(response, reverse('stockentry_list'), fetch_redirect_response=False)
        receipt.refresh_from_db()
        self.assertEqual(receipt.ingredient_id, self.mango.pk)
        self.assertEqual(self.balance(self.berry), 1000)
        self.assertEqual(self.balance(self.mango), 800)

    def test_sales_log_is_read_only_and_manual_edits_are_scoped(self):
        receipt = self.receive(self.berry, 400)
        sale = StockEntry.objects.create(ingredient=self.berry, quantity=-240, reason='sale_deduct')
        other = StockEntry.objects.create(ingredient=self.other, quantity=10, reason='manual_add')
        payload = {'ingredient': self.other.pk, 'quantity': 300}
        for entry in [other, sale]:
            self.assertEqual(self.client.post(reverse('stockentry_edit', args=[entry.pk]), payload).status_code, 404)
            self.assertEqual(self.client.post(reverse('stockentry_delete', args=[entry.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('stockentry_edit', args=[receipt.pk]), payload).status_code, 200)
        self.client.force_login(self.cashier)
        self.assertRedirects(self.client.post(reverse('stockentry_delete', args=[receipt.pk])),
                             reverse('no_permission'), fetch_redirect_response=False)
        self.assertEqual(self.balance(self.berry), 1400)
        self.assertEqual(self.balance(self.other), 500)

    def test_reject_manual_receipt_with_nonpositive_amount(self):
        for quantity in ('-1', '0', 'nan', 'inf'):
            self.assertEqual(self.client.post(reverse('add_stock'), {
                'ingredient': self.berry.pk, 'quantity': quantity,
            }).status_code, 200)
        self.assertFalse(StockEntry.objects.exists())
        self.assertEqual(self.balance(self.berry), 1000)

    def test_correct_negative_manual_deduction_and_reverse_it(self):
        Ingredient.objects.filter(pk=self.berry.pk).update(quantity_in_stock=900)
        entry = StockEntry.objects.create(ingredient=self.berry, quantity=-100, reason='manual_deduct')
        self.assertRedirects(self.client.post(reverse('stockentry_edit', args=[entry.pk]), {
            'ingredient': self.berry.pk, 'quantity': -40,
        }), reverse('stockentry_list'), fetch_redirect_response=False)
        self.assertEqual(self.balance(self.berry), 960)
        self.assertRedirects(self.client.post(reverse('stockentry_delete', args=[entry.pk])),
                             reverse('stockentry_list'), fetch_redirect_response=False)
        self.assertEqual(self.balance(self.berry), 1000)
