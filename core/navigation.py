"""One place that decides which shell and which menu a signed-in person sees."""
from django.urls import reverse

from core.templatetags.staff import ICONS

# section key, label, icon path, first page
SECTIONS = [
    ('home', 'Home', 'm3 10 9-7 9 7M5 9v12h5v-7h4v7h5V9', 'home'),
    ('analytics', 'Analytics', 'M4 20h16M6 16V9m6 7V4m6 12v-5', 'analytics_dashboard'),
    ('sales', 'Sales & Stock', 'M6 8h12l-1 13H7zM9 8l1-5h4M9 13h6', 'view_order'),
    ('finance', 'Finance', 'M20 7H4V5l14-2v4M4 7v13h16V7m0 5h-5v4h5', 'finance_cash'),
    ('employee', 'Employee', ICONS['employees'], 'payroll_list'),
    ('manage', 'Manage', 'M4 7h10m4 0h2M4 17h2m4 0h10M16 5v4M8 15v4', 'founder_manage'),
    ('legacy', 'Web V1', 'M4 5h16v14H4zM4 9h16M8 13h8', 'legacy_founder_index'),
]
# Longest matching address wins, so /finance/transfer/ is not mistaken for /finance/.
PAGES = {
    'analytics': [('Profit', 'analytics_dashboard'), ('Sales', 'legacy_analytics'), ('Operations', 'operations_dashboard')],
    'sales': [('Queue', 'view_order'), ('Orders', 'order_list'), ('Stock', 'inventory_dashboard')],
    'manage': [(label, 'manage_list', key) if key else (label, 'smoothie_menu_list') for key, label in (
        ('accounts', 'Accounts'), ('employees', 'Employees'), ('customers', 'Customers'), ('menu', 'Menu'),
        ('', 'Recipes'),  # The same page as Stock → Menu & recipes.
        ('addons', 'Add-ons'), ('holidays', 'Holidays'), ('branches', 'Branches'), ('payments', 'Payment Methods'))],
    'finance': [('Cash flow', 'finance_cash'), ('Add transaction', 'finance_upload'), ('Transfers', 'transfers'), ('Import', 'finance_import'), ('HPP', 'hpp')],
    'employee': [('Payroll', 'payroll_list'), ('Attendance', 'attendance_list'), ('Leave', 'leave_dashboard')],
}
PREFIXES = [('/pos/legacy/', 'legacy'), ('/pos/kelola/', 'manage'), ('/customers/', 'manage'), ('/inventory/smoothies/', 'manage'),
            ('/pos/', 'home'), ('/analytics/', 'analytics'), ('/sales/', 'sales'), ('/inventory/', 'sales'), ('/finance/', 'finance'), ('/hpp/', 'finance'),
            ('/employee/', 'employee')]


# Manager sees the founder menu without Finance, Manage and Web V1. Customers has its own menu, because Manage is founder only.
MANAGER_SECTIONS = [s for s in SECTIONS if s[0] in ('home', 'analytics', 'sales', 'employee')] + [('customers', 'Customers', ICONS['customers'], 'customer_list')]
MANAGER_PREFIXES = [('/pos/', 'home'), ('/analytics/', 'analytics'), ('/sales/', 'sales'), ('/inventory/', 'sales'), ('/customers/', 'customers'), ('/employee/', 'employee')]
MANAGER_PAGES = {'analytics': PAGES['analytics'][1:], 'sales': PAGES['sales'], 'employee': PAGES['employee'] + [('My leave', 'leave_requests')]}
# Same order as the rows on templates/core/staff_home.html.
STAFF_SECTIONS = [
    ('home', 'Home', 'home', 'home'), ('sales', 'Pesanan', 'order', 'view_order'), ('attendance', 'Absen', 'clock', 'attendance_list'),
    ('stock', 'Stok', 'stock', 'inventory_dashboard'), ('customers', 'Pelanggan', 'person', 'customer_list'),
]
STAFF_PREFIXES = [('/pos/', 'home'), ('/sales/', 'sales'), ('/inventory/', 'stock'), ('/customers/', 'customers'), ('/employee/', 'attendance')]
STAFF_PAGES = {
    'attendance': [('Absen', 'attendance_list'), ('Izin', 'leave_requests')],
}


def shell(request):
    """Menu for the one shared navbar (templates/navbar.html)."""
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated or user.role not in ('admin', 'manager', 'cashier'):
        return {}
    sections, prefixes, all_pages = {
        'admin': (SECTIONS, PREFIXES, PAGES), 'manager': (MANAGER_SECTIONS, MANAGER_PREFIXES, MANAGER_PAGES),
    }.get(user.role, (STAFF_SECTIONS, STAFF_PREFIXES, STAFF_PAGES))
    section = next((name for prefix, name in prefixes if request.path.startswith(prefix)), '')
    pages = [(label, reverse(name, args=args)) for label, name, *args in all_pages.get(section, [])]
    current = max((url for _, url in pages if request.path.startswith(url)), key=len, default='')
    if request.path.startswith('/employee/payroll/'):
        current = reverse('payroll_list')
    if request.path == '/finance/':  # The form without a photo belongs to Add transaction.
        current = reverse('finance_upload')
    if user.role == 'cashier' and section == 'attendance':
        summary = reverse('attendance_list') + '?tab=ringkasan'
        pages.insert(1, ('Ringkasan', summary))
        if request.GET.get('tab') == 'ringkasan':
            current = summary
    return {
        'section': section, 'subnav_current': current, 'subnav': pages,
        'sections': [dict(key=k, label=l, icon=ICONS.get(i, i), url=reverse(u))
                     for k, l, i, u in sections],
    }
