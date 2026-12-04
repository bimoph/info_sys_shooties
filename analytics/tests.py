import uuid
from datetime import timedelta
from io import BytesIO
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from core.models import User, Store
from sales.models import Order, PaymentMethod, MemberCheckout
from .models import Entry
from .founder import report


@override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
class FounderTests(TestCase):
    def setUp(self):
        self.store = Store.objects.create(name='UI')
        self.admin = User.objects.create_user(username='founder',role='admin')
        self.client.force_login(self.admin)
        self.today = timezone.localdate()
        self.month = self.today.replace(day=1)
        self.data = dict(token=uuid.uuid4(),name='Kios',pic='Faris',category='rent',kind='out',
                         amount=25000,store=self.store.pk,date=self.today)

    def test_access_and_private_receipt(self):
        image = BytesIO()
        Image.new('RGB',(2,2)).save(image,format='PNG')
        self.client.post('/finance/',dict(self.data,photo=SimpleUploadedFile('proof.png',image.getvalue())))
        entry = Entry.objects.get()
        url = reverse('finance_receipt',args=[entry.pk])
        self.assertEqual(self.client.get(url).content,image.getvalue())
        for path in ('/pos/','/analytics/','/finance/'):
            self.assertContains(self.client.get(path),'Navigasi Founder')
        for role in ('manager','cashier','member'):
            self.client.force_login(User.objects.create_user(username=role,role=role,store=self.store))
            self.assertEqual(self.client.get(url).status_code,302)
            self.assertEqual(self.client.get('/finance/').status_code,302)
            self.client.post(reverse('finance_change',args=[entry.pk]),{'action':'void'})
        entry.refresh_from_db()
        self.assertIsNone(entry.voided_at)

    def test_advance_and_void(self):
        earlier = self.month-timedelta(days=1)
        for _ in range(2):
            self.client.post('/finance/',dict(self.data,advanced=True,date=earlier))
        entry = Entry.objects.get()
        change = reverse('finance_change',args=[entry.pk])
        self.client.post(change,{'action':'settle'})
        previous = report(earlier.replace(day=1),None)['selected']
        current = report(self.month,None)['selected']
        self.assertEqual((previous['profit'],previous['net']),(-25000,0))
        self.assertEqual((current['profit'],current['net']),(0,-25000))
        self.client.post(change,{'action':'void'})
        self.assertEqual(report(self.month,None)['selected']['outflow'],0)

    def test_cash_and_profit(self):
        for method,demo in [('QRIS',False),('QRIS',True),('Shooties Passport',False)]:
            order = Order.objects.create(store=self.store,total_price=20000,name='Demo',
                payment_method=PaymentMethod.objects.get(name=method))
            if method=='QRIS':
                MemberCheckout.objects.create(store=self.store,member=self.admin,order=order,
                    payment_reference=str(order.pk),total_price=25000,tip=5000,is_simulated=demo)
        for category,amount in [('stock',10000),('cogs',6000),('capital',30000),('income',1000)]:
            Entry.objects.create(store=self.store,created_by=self.admin,amount=amount,category=category)
        stats=report(self.month,self.store)['selected']
        self.assertEqual((stats['count'],stats['sales'],stats['tips'],stats['gifts']),(2,20000,5000,1))
        self.assertEqual((stats['net'],stats['profit']),(46000,15000))
        self.assertFalse(report(self.month,Store.objects.create(name='Other'))['has_data'])
        self.assertContains(self.client.get('/analytics/'),'Rp 15.000')

    def test_invalid_records(self):
        for change in ({'amount':0},{'kind':'in'},{'date':self.today+timedelta(days=1)}):
            self.assertEqual(self.client.post('/finance/',dict(self.data,**change)).status_code,200)
        self.assertFalse(Entry.objects.exists())

    def test_latest_purchase_and_recipe(self):
        from inventory.models import Ingredient, SmoothieMenu, SmoothieIngredient
        ingredient = Ingredient.objects.create(store=self.store,name='Pisang',unit='gram')
        menu = SmoothieMenu.objects.create(name='Demo',price=20000)
        menu.stores.add(self.store)
        SmoothieIngredient.objects.create(smoothie=menu,ingredient=ingredient,amount=50)
        data = dict(self.data, category='stock',price_source=True,ingredient=ingredient.pk,
                    purchased_qty=500,amount=18900)
        self.client.post('/finance/',dict(data,purchased_qty=0))
        other = Store.objects.create(name='ZZ')
        self.client.post('/finance/',dict(data,store=other.pk))
        self.assertFalse(Entry.objects.exists())
        self.client.post('/finance/',data)
        latest = Entry.objects.get()
        self.client.post('/finance/',dict(data,token=uuid.uuid4(),date=self.today-timedelta(days=1),amount=10000))
        page = self.client.get('/hpp/')
        self.assertContains(page,'Rp 37,8')
        self.assertContains(page,'Rp 1.890')
        self.assertEqual(page.context['recipes'][0]['total'],1890)
        self.client.post(reverse('finance_change',args=[latest.pk]),{'action':'void'})
        self.assertEqual(self.client.get('/hpp/').context['recipes'][0]['total'],1000)
        self.client.force_login(User.objects.create_user(username='manager',role='manager'))
        self.assertEqual(self.client.get('/hpp/').status_code,302)

    def test_order_costs_frozen_across_channels(self):
        import json
        from inventory.models import Ingredient, SmoothieMenu, SmoothieIngredient
        from customers.models import Customer
        from sales.models import MemberCheckoutItem
        from sales.services import complete_member_checkout
        ingredient = Ingredient.objects.create(store=self.store,name='Pisang',unit='gram')
        menu = SmoothieMenu.objects.create(name='Demo',price=20000)
        menu.stores.add(self.store)
        recipe = SmoothieIngredient.objects.create(smoothie=menu,ingredient=ingredient,amount=50)
        self.admin.store = self.store
        self.admin.save()
        def pos():
            self.client.post(reverse('create_order'),dict(name='Demo',
                payment_method=PaymentMethod.objects.get(name='QRIS').pk,
                cart_json=json.dumps([dict(smoothie_id=menu.pk,qty=2)])))
            return Order.objects.latest('pk')
        incomplete = pos()
        self.assertIsNone(incomplete.gross_profit)
        data = dict(self.data,category='stock',price_source=True,ingredient=ingredient.pk,purchased_qty=500,amount=18900)
        self.client.post('/finance/',data)
        first = pos()
        self.assertEqual(first.gross_profit,40000-3780)
        self.client.post('/finance/',dict(data,token=uuid.uuid4(),amount=20000))
        member = User.objects.create_user(username='buyer',role='member')
        customer = Customer.objects.create(user=member,name='Buyer',phone='080000000123')
        customer.add_stamps(5)
        checkout = MemberCheckout.objects.create(member=member,store=self.store,total_price=20000,
                                                passport=customer.active_passport())
        MemberCheckoutItem.objects.create(checkout=checkout,smoothie=menu,unit_price=20000,quantity=1)
        gift = complete_member_checkout(checkout,redeem=True)
        self.assertEqual(gift.gross_profit,-2000)
        recipe.amount = 100
        recipe.save()
        Entry.objects.update(voided_at=timezone.now())
        self.assertEqual(first.orderitem_set.get().unit_cost,1890)
        self.assertEqual(first.gross_profit,36220)
        stats = report(self.month,self.store)['selected']
        self.assertEqual((stats['auto'],stats['unknown'],stats['profit']),(5780,2,74220))
        self.assertContains(self.client.get('/analytics/'),'Rp 36.220')
