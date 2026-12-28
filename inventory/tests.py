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


NOTE = """Stock hari ini UI :
23/12/2026
Air : 1/2
Pisang: 5.300 kg
Coklat: 8
Ice cubes: 0
Mangga: 3,1 kg
Oat 800 g : 1
Oat 500 g :  0
Oat 1kg : 8
Strawberry: 4 kg
Yogurt: 5 cup
Protein : 4

Bulan agustus
Uang Minggu 1
. 265.000
Uang terpakai hari ini:
. Uang kas 10.000
(Pake uang minggu 3)"""


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class StockCountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.store = Store.objects.create(name='Demo A')
        cls.far = Store.objects.create(name='Demo B')
        users = get_user_model().objects
        cls.cashier = users.create_user(username='demo_cashier', role='cashier', store=cls.store)
        cls.founder = users.create_user(username='demo_founder', role='admin')
        cls.items = {n: Ingredient.objects.create(name=n, store=cls.store, unit=u, quantity_in_stock=100) for n, u in (
            ('Air', 'ml'), ('Pisang', 'gram'), ('Coklat', 'gram'), ('Es batu', 'gram'), ('Mangga', 'gram'),
            ('Oat', 'gram'), ('Stroberi', 'gram'), ('Yogurt', 'ml'), ('Sedotan', 'pcs'))}
        cls.other = Ingredient.objects.create(name='Pisang', store=cls.far, unit='gram', quantity_in_stock=500)

    def setUp(self):
        self.client.force_login(self.cashier)

    def left(self, name):
        return Ingredient.objects.get(pk=self.items[name].pk).quantity_in_stock

    def save(self, **left):
        return self.client.post(reverse('stock_count'), {'action': 'save', **{f'left_{self.items[n.replace("_", " ")].pk}': v for n, v in left.items()}})

    def test_reads_the_daily_note(self):
        from .counting import read_note
        found, unread = read_note(NOTE, list(self.items.values()))
        amounts = {n: found[i.pk][0] for n, i in self.items.items() if i.pk in found}
        self.assertEqual(amounts, {'Air': 9500, 'Pisang': 5300, 'Coklat': 8000, 'Es batu': 0, 'Mangga': 3100,
                                   'Oat': 8800, 'Stroberi': 4000, 'Yogurt': 5000})
        self.assertEqual(unread, ['Protein : 4'])

    def test_stock_is_shown_in_kg_and_liter(self):
        from core.templatetags.staff import stock
        for value, unit, text in ((5300, 'gram', '5,3 kg'), (9500, 'ml', '9,5 liter'), (20000, 'g', '20 kg'), (400, 'pcs', '400 pcs'),
                                  (1500, 'pcs', '1.500 pcs'), (-150, 'gram', '-0,15 kg'), (0, 'gram', '0 kg'), (3, 'bungkus', '3 bungkus')):
            self.assertEqual(stock(value, unit), text)
        Ingredient.objects.filter(pk=self.items['Pisang'].pk).update(quantity_in_stock=5300)
        for name in ('inventory_dashboard', 'stock_count'):
            self.assertContains(self.client.get(reverse(name)), '5,3 kg')

    def test_unclear_amounts_are_not_guessed(self):
        from .counting import read_note
        items = list(self.items.values())
        for line, value in (('Pisang 5.300 gram', 5300), ('Pisang: 5300', 5300), ('Sedotan: 400', 400), ('Ice cubes: 1/2 plastik', 12500), ('Es batu: 2 kg', 2000), ('Yogurt: 1 1/2 liter', 1500),
                            ('Pisang: 5 liter', None), ('Pisang: 1/0', None), ('Pisang: 5 atau 6', None), ('Pisang: -5 kg', None)):
            found, unread = read_note(line, items)
            self.assertEqual([a for a, _ in found.values()], [] if value is None else [value], line)
            self.assertEqual(unread, [line] if value is None else [], line)

    def test_reading_saves_nothing_and_saving_replaces_the_balance(self):
        from .models import StockCount
        page = self.client.post(reverse('stock_count'), {'action': 'read', 'note': NOTE})
        self.assertContains(page, 'value="5,3"')
        self.assertContains(page, 'Protein : 4')
        self.assertEqual((self.left('Pisang'), StockCount.objects.count()), (100, 0))
        self.assertEqual(self.save(Pisang='5,3005', Es_batu='0', Sedotan='100').status_code, 302)
        self.assertEqual([self.left(n) for n in ('Pisang', 'Es batu', 'Sedotan', 'Mangga')], [5300.5, 0, 100, 100])
        self.assertEqual(dict(StockEntry.objects.values_list('ingredient__name', 'quantity')), {'Pisang': 5200.5, 'Es batu': -100})
        self.assertEqual(len(StockCount.objects.get().rows), 3)

    def test_bad_or_empty_input_changes_nothing(self):
        for value in ('-1', 'abc', 'nan', 'inf', '5300', ''):
            self.assertEqual(self.save(Pisang=value, Mangga='' if value == '' else '5').status_code, 200, value)
        self.assertEqual((self.left('Pisang'), self.left('Mangga'), StockEntry.objects.count()), (100, 100, 0))

    def test_history_has_one_row_per_day_with_the_last_amounts(self):
        from datetime import timedelta
        from .models import StockCount
        self.save(Pisang='0,07')
        StockCount.objects.update(created_at=StockCount.objects.get().created_at - timedelta(days=1))
        self.save(Pisang='0,06', Mangga='0.04')
        self.save(Pisang='0,05')
        page = self.client.get(reverse('stockentry_list'))
        self.assertEqual(len(page.context['counts']), 2)
        self.assertNotContains(page, reverse('add_stock'))
        rows = self.client.get(reverse('stock_count_detail', args=[page.context['counts'][0].pk])).context['parts']
        self.assertEqual([(r['name'], r['left']) for _, group in rows for r in group], [('Mangga', 40), ('Pisang', 50)])

    def test_a_wrong_amount_can_be_corrected_the_same_day(self):
        from datetime import timedelta
        from .models import StockCount
        url = reverse('stock_count')
        self.assertContains(self.client.get(url), 'Isi stok saat mau tutup')
        self.save(Pisang='53', Mangga='3,1')
        self.assertContains(self.client.get(url), 'Stok hari ini sudah diisi')
        self.save(Pisang='5,3')
        self.assertEqual((self.left('Pisang'), self.left('Mangga')), (5300, 3100))
        page = self.client.get(reverse('stock_count_detail', args=[StockCount.objects.latest('pk').pk]))
        self.assertEqual([(r['name'], r['left']) for _, group in page.context['parts'] for r in group], [('Mangga', 3100), ('Pisang', 5300)])
        self.assertContains(page, 'Betulkan stok')
        for count in StockCount.objects.all():
            StockCount.objects.filter(pk=count.pk).update(created_at=count.created_at - timedelta(days=1))
        self.assertContains(self.client.get(url), 'Isi stok saat mau tutup')

    def test_an_earlier_day_can_be_corrected_for_a_week(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import StockCount
        today = timezone.localdate()
        def age(count, days):
            StockCount.objects.filter(pk=count.pk).update(created_at=count.created_at - timedelta(days=days))
        self.save(Pisang='53', Mangga='3')
        first = StockCount.objects.get()
        age(first, 7)
        self.save(Mangga='2')
        age(StockCount.objects.latest('pk'), 1)
        url = f'{reverse("stock_count")}?day={today - timedelta(days=7)}'
        page = self.client.get(url)
        self.assertEqual([r['item'].name for _, group in page.context['parts'] for r in group], ['Mangga', 'Pisang'])
        fields = {'action': 'save', f'left_{self.items["Pisang"].pk}': '5,3', f'left_{self.items["Mangga"].pk}': '4', f'left_{self.items["Air"].pk}': '9'}
        self.assertRedirects(self.client.post(url, fields), reverse('stock_count_detail', args=[first.pk]))
        # Mangga was counted again later, so only its history changes.
        self.assertEqual((self.left('Pisang'), self.left('Mangga'), self.left('Air')), (5300, 2000, 100))
        self.assertEqual(sorted(StockEntry.objects.filter(ingredient=self.items['Mangga']).values_list('quantity', flat=True)), [-1000, -1000, 1000, 2900])
        page = self.client.get(reverse('stock_count_detail', args=[first.pk]))
        self.assertEqual({r['name']: r['left'] for _, group in page.context['parts'] for r in group}, {'Mangga': 4000, 'Pisang': 5300})
        self.assertContains(page, 'dibetulkan')
        self.assertContains(page, 'Betulkan stok')
        self.assertEqual(len(self.client.get(reverse('stockentry_list')).context['counts']), 2)
        # Another branch's day and a day older than a week stay closed.
        self.client.force_login(get_user_model().objects.create_user(username='demo_far', role='cashier', store=self.far))
        self.assertEqual(self.client.post(url, fields).status_code, 302)
        self.client.force_login(self.cashier)
        for count in StockCount.objects.filter(created_at__lt=timezone.now() - timedelta(days=5)):
            age(count, 1)
        old = f'{reverse("stock_count")}?day={today - timedelta(days=8)}'
        self.client.post(old, {'action': 'save', f'left_{self.items["Pisang"].pk}': '1'})
        self.assertEqual((self.left('Pisang'), StockCount.objects.count()), (5300, 3))
        self.assertNotContains(self.client.get(reverse('stock_count_detail', args=[first.pk])), 'Betulkan stok')
        self.assertEqual(self.client.get(reverse('stock_count') + '?day=abc').status_code, 404)

    def test_ingredients_are_listed_in_counting_order(self):
        for name, unit in (('Vanila', 'gram'), ('Creamer', 'gram'), ('Protein', 'gram'), ('Gula', 'gram'), ('Packaging', 'pcs'), ('Madu', 'ml')):
            Ingredient.objects.create(name=name, store=self.store, unit=unit)
        order = [('Buah', ['Mangga', 'Stroberi', 'Pisang']), ('Bubuk', ['Coklat', 'Creamer', 'Vanila', 'Oat', 'Protein', 'Gula']),
                 ('Cairan', ['Yogurt', 'Air', 'Es batu']), ('Kemasan', ['Packaging', 'Sedotan']), ('Lainnya', ['Madu'])]
        page = self.client.get(reverse('stock_count'))
        self.assertEqual([(part, [r['item'].name for r in rows]) for part, rows in page.context['parts']], order)
        page = self.client.get(reverse('inventory_dashboard'))
        self.assertEqual([(part, [i.name for i in rows]) for part, rows in page.context['parts']], order)
        self.client.force_login(self.founder)
        page = self.client.get(reverse('hpp'), {'branch': self.store.pk})
        self.assertEqual([(part, [r['ingredient'].name for r in rows]) for part, rows in page.context['parts']], order)

    def test_note_entered_afterwards_shows_no_time(self):
        from django.utils import timezone
        from .models import StockCount
        count = StockCount.objects.create(store=self.store, created_by=self.cashier, rows=[])
        self.assertTrue(count.has_time)
        StockCount.objects.update(created_at=timezone.make_aware(timezone.datetime(2026, 12, 21)))
        self.assertFalse(StockCount.objects.get().has_time)
        self.assertContains(self.client.get(reverse('stockentry_list')), '<td>–</td>')
        self.assertNotContains(self.client.get(reverse('stock_count_detail', args=[count.pk])), '00.00')

    def test_branches_stay_apart(self):
        from .models import StockCount
        url = reverse('stock_count') + f'?branch={self.far.pk}'
        self.client.post(url, {'action': 'save', f'left_{self.other.pk}': '0,005'})
        self.other.refresh_from_db()
        self.assertEqual(self.other.quantity_in_stock, 500)
        self.client.force_login(self.founder)
        self.client.post(url, {'action': 'save', f'left_{self.other.pk}': '0,005'})
        self.other.refresh_from_db()
        self.assertEqual(self.other.quantity_in_stock, 5)
        self.client.force_login(self.cashier)
        self.assertEqual(self.client.get(reverse('stock_count_detail', args=[StockCount.objects.get().pk])).status_code, 404)
