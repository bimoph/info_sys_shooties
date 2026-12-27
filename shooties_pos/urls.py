"""
URL configuration for shooties_pos project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from core.views import StaffAuthenticationForm, home, no_permission
from core import founder_updates, founder_tools, manage, web_v1
from customers import views as views_customers
from customers import member_views, password_reset, whatsapp
from analytics import founder, bills
from customers.forms import MemberAuthenticationForm
from sales import doku_views
from django.conf import settings
from django.conf.urls.static import static


from analytics import finance, imports

urlpatterns = [
    path('', views_customers.member_lookup, name='member_lookup'),
    path('pos/', home, name='home'),
    path('pos/kelola/', manage.index, name='founder_manage'),
    path('pos/kelola/karyawan/baru/', manage.edit, {'section': 'employees'}, name='founder_employee_create'),
    path('pos/kelola/karyawan/<int:pk>/', manage.edit, {'section': 'employees'}, name='founder_employee_edit'),
    path('pos/kelola/menu/baru/', manage.edit, {'section': 'menu'}, name='founder_menu_create'),
    path('pos/kelola/menu/<int:pk>/', manage.edit, {'section': 'menu'}, name='founder_menu_edit'),
    path('pos/kelola/accounts/<int:pk>/reset-link/', manage.create_reset_link, name='create_reset_link'),
    path('pos/kelola/<slug:section>/', manage.listing, name='manage_list'),
    path('pos/kelola/<slug:section>/new/', manage.edit, name='manage_create'),
    path('pos/kelola/<slug:section>/<int:pk>/', manage.edit, name='manage_edit'),
    path('pos/kelola/<slug:section>/<int:pk>/state/', manage.state, name='manage_state'),
    path('akun/password/<str:token>/', manage.use_reset_link, name='reset_link'),
    path('pos/legacy/', founder_tools.legacy_index, name='legacy_founder_index'),
    path('pos/legacy/web/', web_v1.page, name='legacy_founder_home'),
    path('pos/legacy/web/<path:path>', web_v1.page, name='web_v1'),
    path('pos/legacy/payroll/', web_v1.old_look(founder_tools.legacy_payroll), name='legacy_founder_payroll'),
    path('pos/legacy/member/<slug:screen>/', founder_tools.legacy_member_view, name='legacy_founder_member'),
    path('pos/galeri/', founder_updates.gallery_add, name='gallery_add'),
    path('pos/galeri/<int:pk>/', founder_updates.gallery_photo, name='gallery_photo'),
    path('pos/galeri/<int:pk>/hapus/', founder_updates.gallery_delete, name='gallery_delete'),
    path('pos/kabar/baru/', founder_updates.edit, name='founder_post_create'),
    path('pos/kabar/<int:pk>/edit/', founder_updates.edit, name='founder_post_edit'),
    path('pos/kabar/<int:pk>/hapus/', founder_updates.delete, name='founder_post_delete'),
    path('finance/', finance.home, name='finance'),
    path('finance/kas/', finance.cash, name='finance_cash'),
    path('finance/import/', imports.upload, name='finance_import'),
    path('finance/import/<int:pk>/', imports.draft, name='import_draft'),
    path('finance/import/<int:pk>/undo/', imports.undo, name='import_undo'),
    path('finance/import/row/<uuid:pk>/', imports.row, name='import_row'),
    path('finance/transfer/', finance.transfers, name='transfers'),
    path('finance/nota/', bills.upload, name='finance_upload'),
    path('finance/nota/<uuid:pk>/<str:kind>/', bills.attachment, name='bill_attachment'),
    path('hpp/', founder.hpp, name='hpp'),
    path('finance/<uuid:pk>/', founder.change, name='finance_change'),
    path('finance/<uuid:pk>/bukti/', founder.receipt, name='finance_receipt'),
    path('no-permission/', no_permission, name='no_permission'),
    path("admin/", admin.site.urls),
    path('login/', auth_views.LoginView.as_view(template_name='login.html', authentication_form=StaffAuthenticationForm), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),
    path('inventory/', include('inventory.urls')),
    path('customers/', include('customers.urls')),
    path('employee/', include('employee.urls')),
    path('sales/', include('sales.urls')),
    path('analytics/', include('analytics.urls')),
    path('member/', member_views.home, name='member_orders'),
    path('member/pesanan/', member_views.orders, name='member_history'),
    path('member/ringkasan/<uuid:draft_id>/', member_views.review_cart, name='member_review'),
    path('member/profil/', member_views.profile, name='member_account'),
    path('member/daftar/', member_views.signup, name='member_signup'),
    path('passport/', views_customers.member_lookup, name='passport_lookup_page'),
    path('member/lupa-password/', password_reset.request_reset, name='member_reset'),
    path('member/lupa-password/kirim/', password_reset.send_code, name='member_reset_send'),
    path('member/lupa-password/baru/', password_reset.new_password, name='member_reset_password'),
    path('webhooks/whatsapp/', whatsapp.webhook, name='whatsapp_webhook'),
    path('member/masuk/', member_views.MemberLoginView.as_view(
        template_name='members/account.html', authentication_form=MemberAuthenticationForm,
        next_page='member_orders', extra_context={'title': 'Masuk Tim Shooties'},
    ), name='member_login'),
    path('member/keluar/', auth_views.LogoutView.as_view(next_page='member_lookup'), name='member_logout'),
    path('member/menu/<int:store_id>/', member_views.create_checkout, name='member_menu'),
    path('member/menu/<int:store_id>/status/', member_views.online_status, name='member_online_status'),
    path('member/pesanan/<uuid:checkout_id>/', member_views.checkout_detail, name='member_checkout'),
    path('payments/doku/notify/', doku_views.notification, name='doku_notification'),
    path('register/', views_customers.register_customer, name='customer_register'),
    path('<str:phone>/passport/claim/', views_customers.passport_claim, name='passport_claim'),
    path('<str:phone>/', views_customers.member_profile, name='member_profile'),
    

]





urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
