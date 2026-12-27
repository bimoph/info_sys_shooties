from io import BytesIO

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from django.urls import reverse

from core.models import Store, User
from employee.models import Employee
from inventory.models import SmoothieMenu
from sales.models import Order, PaymentMethod


@override_settings(STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage", PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FounderToolsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a=Store.objects.create(name="Dummy Outlet A")
        cls.b=Store.objects.create(name="Dummy Outlet B")
        cls.founder=User.objects.create_user(username="dummy-founder",role="admin")
        cls.manager=User.objects.create_user(username="dummy-manager",role="manager",store=cls.a)
        cls.blendie=User.objects.create_user(username="dummy-blendie",role="cashier",store=cls.a)
        cls.employee=Employee.objects.create(name="Dummy Employee",daily_salary=50000)
        cls.menu=SmoothieMenu.objects.create(name="Dummy Smoothie",price=25000)
        cls.menu.stores.add(cls.a)
        method=PaymentMethod.objects.get(name="QRIS")
        for store, amount in [(cls.a,28000),(cls.b,69000)]:
            Order.objects.create(name="Dummy Order",store=store,total_price=amount,payment_method=method)

    def login_founder(self):
        self.client.force_login(self.founder)

    def test_founder_updates_employee_without_django_admin(self):
        self.login_founder()
        self.assertFalse(self.founder.is_staff)
        self.assertContains(self.client.get(reverse("manage_list",args=["employees"])),"Dummy Employee")
        url=reverse("founder_employee_edit",args=[self.employee.pk])
        self.assertEqual(self.client.post(url,{"name":"Updated Demo","daily_salary":"55000"}).status_code,302)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.name,self.employee.daily_salary),("Updated Demo",55000))

    def test_founder_normalizes_menu_photo_and_preserves_existing_on_price_change(self):
        self.login_founder()
        url=reverse("founder_menu_edit",args=[self.menu.pk])
        file=BytesIO()
        Image.new("RGB",(50,50),"green").save(file,format="PNG")
        fields={"name":"Demo Menu","price":"29000","stores":[self.b.pk]}
        invalid=self.client.post(url,{**fields,"picture":SimpleUploadedFile("bad.png",b"not an image",content_type="image/png")})
        self.assertEqual(invalid.status_code,200)
        self.assertIn("picture",invalid.context["form"].errors)
        photo=SimpleUploadedFile("demo.png",file.getvalue(),content_type="image/png")
        self.assertEqual(self.client.post(url,{**fields,"picture":photo}).status_code,302)
        self.menu.refresh_from_db()
        original=self.menu.picture.name
        self.assertTrue(original.endswith(".jpg"))
        with self.menu.picture.open("rb") as fp:
            self.assertEqual(Image.open(fp).format,"JPEG")
        self.assertEqual(list(self.menu.stores.all()),[self.b])
        self.assertEqual(self.client.post(url,dict(fields,price="32000")).status_code,302)
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.picture.name,original)
        self.assertEqual(self.menu.price,32000)

    def test_management_and_legacy_nav_is_founder_only_and_passport_read_only(self):
        url=reverse("legacy_founder_member",args=["profile"])
        for user in [self.manager,self.blendie]:
            self.client.force_login(user)
            self.assertRedirects(self.client.get(reverse("founder_manage")),reverse("no_permission"),fetch_redirect_response=False)
            self.assertRedirects(self.client.get(url),reverse("no_permission"),fetch_redirect_response=False)
        self.login_founder()
        self.assertContains(self.client.get(reverse("home")),"Web V1")
        self.assertContains(self.client.get(reverse("legacy_founder_index")),"Tabel payroll lama")
        self.assertContains(self.client.get(reverse("legacy_founder_home")),"Kembali ke sistem baru")
        self.assertEqual(self.client.get(reverse("legacy_founder_payroll")).status_code,200)
        for screen in ["profile","lookup","register"]:
            view=reverse("legacy_founder_member",args=[screen])
            page=self.client.get(view)
            self.assertContains(page,"Preview tampilan lama")
            self.assertNotContains(page,"<form")
            self.assertNotContains(page,"<script")
            self.assertIn("form-action 'none'",page["Content-Security-Policy"])
            self.assertEqual(self.client.post(view,{}).status_code,405)

    def test_old_analytics_manager_stays_in_own_outlet(self):
        url=reverse("legacy_analytics")
        self.client.force_login(self.manager)
        page=self.client.get(url)
        self.assertEqual(page.context["totals"]["sales"],28000)
        self.assertEqual(list(page.context["stores"]),[self.a])
        self.assertEqual(self.client.get(url+"?branch="+str(self.b.pk)).status_code,404)
        self.login_founder()
        self.assertEqual(self.client.get(url).context["totals"]["sales"],97000)

    def test_sales_page_agrees_with_profit_and_shows_chart_numbers(self):
        self.login_founder()
        sales=self.client.get(reverse("legacy_analytics"))
        profit=self.client.get(reverse("analytics_dashboard"))
        self.assertEqual(sales.context["totals"]["sales"],profit.context["selected"]["sales"])
        self.assertEqual(sum(row["sales"] for row in sales.context["table"]),97000)
        self.assertContains(sales,"Rp 97.000")
        # All orders are from today, so the average is today's sales. Empty days do not count.
        self.assertEqual((sales.context["average_sales"],profit.context["average"],profit.context["median"]),(97000,97000,97000))
        self.assertContains(sales,"data-tip=")
        self.assertEqual([label for label,_ in sales.context["subnav"]],["Profit","Sales","Operations"])
        year=self.client.get(reverse("legacy_analytics")+"?year="+str(timezone.localdate().year)+"&month=")
        self.assertEqual(year.context["totals"]["sales"],97000)
        self.assertEqual(self.client.get(reverse("legacy_analytics")+"?menu=x").status_code,400)
