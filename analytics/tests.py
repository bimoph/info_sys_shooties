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
    def test_tip_transfer(self):
        from .finance import tip_plan
        from .models import FounderSeat, TipShare
        from employee.models import Employee, Attendance
        from django.core.management import call_command
        call_command('setup_founders')
        call_command('setup_founders')
        bimo = FounderSeat.objects.get(name='Bimo').user
        self.assertFalse(bimo.is_staff or bimo.is_superuser or bimo.has_usable_password())
        day = timezone.now()-timedelta(days=35)
        order = Order.objects.create(store=self.store,total_price=20000,name='Demo',
                payment_method=PaymentMethod.objects.get(name='QRIS'))
        Order.objects.filter(pk=order.pk).update(created_at=day)
        MemberCheckout.objects.create(store=self.store,member=self.admin,order=order,
            payment_reference=str(order.pk),total_price=25001,tip=5001,is_simulated=False)
        self.assertEqual(len(tip_plan()[1]),1)
        for name in ('A','B'):
            staff = Employee.objects.create(name=name,daily_salary=50000)
            Attendance.objects.create(employee=staff,store=self.store,check_in=day)
        groups,_ = tip_plan()
        self.assertEqual(sorted(g['total'] for g in groups),[2500,2501])
        self.client.force_login(bimo)
        for g in groups:
            payload = dict(stamp=g['stamp'],paid=self.today)
            self.assertEqual(self.client.post('/finance/transfer/',payload).status_code,302)
            self.assertEqual(self.client.post('/finance/transfer/',payload).status_code,409)
        self.assertEqual(TipShare.objects.filter(by=bimo).count(),2)
        self.assertFalse(tip_plan()[0])

    def test_bery_amounts(self):
        from .receipt_parser import bery_amounts
        for total,paid,amounts,expected in [
            (538,538000,[518,20],[518000,20000]),
            (None,538000,[518000,20],[518000,20000]),
            (538000,538000,[518000,20],[518000,20000]),
            (538,538000,[518000,20000],[518000,20000]),
            (538,539000,[518,20],[518,20]),
            (538,None,[518,20],[518,20]),
        ]:
            rows = [dict(amount=a,qty=13) for a in amounts]
            self.assertEqual(bery_amounts(total,paid,rows,[]),538000 if paid==538000 else total)
            self.assertEqual([r['amount'] for r in rows],expected)
            self.assertEqual(rows[0]['qty'],13)

    def test_mixed_bill(self):
        import json
        from inventory.models import Ingredient
        from .models import Bill
        from unittest.mock import patch
        i = Ingredient.objects.create(store=self.store,name='Stroberi',unit='gram')
        image = BytesIO()
        Image.new('RGB',(2,2)).save(image,format='PNG')
        data = dict(branch=self.store.pk,date=self.today,paid_on=self.today,paid=230000,total=230000,
            action='approve',checked='on',token=uuid.uuid4(),pic='Founder',name='Buah',
            lines=json.dumps([dict(name='Berry',category='stock',ingredient=i.pk,unit='gram',qty=7000,amount=210000),
                              dict(name='Ongkir',category='delivery',amount=20000)]))
        def send(**changes):
            return self.client.post('/finance/nota/',dict(data,**changes,
                receipt=SimpleUploadedFile('r.png',image.getvalue()),proof=SimpleUploadedFile('p.png',image.getvalue())))
        self.assertContains(self.client.get('/finance/nota/'),'Read & fill in')
        with patch('analytics.bills.scan',return_value=[[[0,10,10,'7 Bery',1],[90,10,10,'210',1],
                [0,30,10,'Ongkir',1],[90,30,10,'20',1],[90,50,10,'230',1]],[[0,0,10,'IDR230,000.00',1]]]):
            self.assertEqual(send(action='scan').json()['total'],230)
            draft = send(action='scan',supplier='bery').json()
            self.assertEqual(draft['total'],230000)
            self.assertEqual(draft['lines'][0]['ingredient'],i.pk)
            self.assertEqual(draft['lines'][1]['amount'],20000)
            self.assertEqual(draft['lines'][0]['qty'],'7000')
            self.assertEqual(draft['lines'][1]['category'],'delivery')
        for changes in ({'checked':''},{'paid':220000},{'total':1,'paid':1}):
            self.assertEqual(send(**changes).status_code,400)
        self.assertFalse(Bill.objects.exists())
        receipt = BytesIO()
        Image.new('RGB',(2,2),'red').save(receipt,format='PNG')
        def unified(**changes):
            return self.client.post('/finance/nota/',dict(data,**changes,photos=[
                SimpleUploadedFile('a.png',image.getvalue()),
                SimpleUploadedFile('b.png',receipt.getvalue())]))
        proof = [[0,10,10,'Transfer Successful',1]]
        with patch('analytics.bills.scan',return_value=[proof,[]]):
            self.assertEqual(unified(action='scan').json()['receipt_index'],1)
        with patch('analytics.bills.scan',return_value=[proof,proof]):
            self.assertIsNone(unified(action='scan').json()['receipt_index'])
        self.assertEqual(unified().status_code,400)
        with patch('analytics.vision.api_key',return_value=''), patch('analytics.vision.urlopen') as api:
            self.assertEqual(unified(action='scan',reader='openai').status_code,503)
            api.assert_not_called()
        documents = [dict(kind=k,name='Buah',date='',total=230000,warnings=[],
                           lines=json.loads(data['lines']) if k=='receipt' else [])
                     for k in ('proof','receipt')]
        documents[1]['lines'][0].update(weight_kg=7,qty=7)
        response = dict(status='completed',usage=dict(input_tokens=6000,output_tokens=1000),
                        output=[dict(content=[dict(type='output_text',text=json.dumps(dict(documents=documents)))])])
        with patch('analytics.vision.api_key',return_value='test'), patch(
                'analytics.vision.urlopen',return_value=BytesIO(json.dumps(response).encode())) as api:
            result = unified(action='scan',reader='openai').json()
            self.assertEqual(result['receipt_index'],1)
            self.assertEqual(result['drafts'][1]['lines'][0]['qty'],'7000')
            self.assertIn('0.00900',result['drafts'][1]['warnings'][0])
            self.assertFalse(json.loads(api.call_args[0][0].data)['store'])
            self.assertFalse(Bill.objects.exists())
        self.assertEqual(unified(receipt_index=1).status_code,200)
        self.assertEqual(unified(receipt_index=1,token=uuid.uuid4()).status_code,409)
        summary=report(self.month,self.store)
        self.assertEqual(len(summary['records']),1)
        self.assertEqual((summary['selected']['outflow'],summary['selected']['cost']),(230000,20000))
        self.assertContains(self.client.get('/finance/nota/'),'2 rows')
        self.assertContains(self.client.get('/hpp/'),'Rp 30 / gram')
        self.assertContains(self.client.get('/hpp/'),'Rp 30.000 / kg')
        url=reverse('bill_attachment',args=[Bill.objects.get().pk,'proof'])
        self.assertEqual(self.client.get(url).content,image.getvalue())
        old = Entry.objects.first()
        edit = '/finance/nota/?edit='+str(old.pk)
        self.assertContains(self.client.get(edit),'Edit receipt')
        self.assertEqual(self.client.post(edit,dict(data,receipt_index=0,token=uuid.uuid4())).status_code,200)
        new = Entry.objects.filter(replaces=old).first()
        self.assertEqual(report(self.month,self.store)['selected']['outflow'],230000)
        self.client.post(reverse('finance_change',args=[new.pk]),{'action':'void'})
        self.assertEqual(report(self.month,self.store)['selected']['outflow'],0)
        self.assertFalse(Entry.objects.filter(voided_at__isnull=True).exists())
        self.client.force_login(User.objects.create_user(username='manager',role='manager'))
        self.assertEqual(self.client.get(url).status_code,302)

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
            self.assertContains(self.client.get(path,follow=True),'Main menu')
        self.assertRedirects(self.client.get(f'/finance/?branch={self.store.pk}'),f'/finance/kas/?branch={self.store.pk}')
        self.assertContains(self.client.get('/finance/?new=manual'),'Add transaction</h1>')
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
        from .models import FounderSeat
        from .finance import advances
        self.assertEqual(self.client.post(change,{'action':'settle'}).status_code,403)
        payload = dict(stamp=advances()[0]['stamp'],paid=self.today)
        self.assertEqual(self.client.post('/finance/transfer/',payload).status_code,403)
        FounderSeat.objects.create(name='Bimo',user=self.admin)
        self.assertEqual(self.client.post('/finance/transfer/',payload).status_code,302)
        self.assertEqual(self.client.post('/finance/transfer/',payload).status_code,409)
        self.assertContains(self.client.get('/finance/kas/?q=Kios'),'Kios')
        self.assertContains(self.client.get('/finance/transfer/'),'Faris')
        previous = report(earlier.replace(day=1),None)['selected']
        current = report(self.month,None)['selected']
        self.assertEqual((previous['profit'],previous['net']),(-25000,0))
        self.assertEqual((current['profit'],current['net']),(0,-25000))
        self.assertEqual(self.client.post(change,{'action':'void'}).status_code,403)
        self.assertEqual(report(self.month,None)['selected']['outflow'],25000)

    def test_cost_links_to_cash_out(self):
        link = f'/finance/kas/?period=2026-11&amp;branch={self.store.pk}&amp;flow=out'
        self.assertContains(self.client.get('/analytics/', {'period': '2026-11', 'branch': self.store.pk}), link)
        for amount, category in ((50000, 'operation'), (70000, 'income')):
            Entry.objects.create(store=self.store, date='2026-11-03', name=f'Catatan {category}', category=category,
                                 amount=amount, pic='Faris', created_by=self.admin)
        page = self.client.get(link.replace('&amp;', '&'))
        self.assertContains(page, 'Catatan operation')
        self.assertNotContains(page, 'Catatan income')
        self.assertNotContains(self.client.get('/analytics/', {'year': '2026', 'month': ''}), 'flow=out')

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
        self.assertEqual((stats['net'],stats['profit']),(41000,15000))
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
            self.client.post(reverse('create_order')+f'?branch={self.store.pk}',dict(name='Demo',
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
