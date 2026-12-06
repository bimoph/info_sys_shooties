from django.urls import path
from . import views, workforce

urlpatterns = [
    path('attendance/', views.attendance_list, name='attendance_list'),
    path('check-in/', views.check_in, name='check_in'),
    path('check-out/<int:attendance_id>/', views.check_out, name='check_out'),
    path('attendance/<int:pk>/', views.attendance_detail, name='attendance_detail'),

    path('payrolls/', workforce.payroll_dashboard, name='payroll_list'),
    path('payrolls/<int:employee_id>/prepare/', workforce.prepare_payroll, name='prepare_payroll'),
    path('payrolls/<int:employee_id>/paid/', workforce.mark_employee_paid, name='mark_employee_paid'),
    path('leave/', workforce.leave_requests, name='leave_requests'),
    path('leave/dashboard/', workforce.leave_dashboard, name='leave_dashboard'),
    path('leave/<int:pk>/review/', workforce.review_leave, name='review_leave'),
    path('payroll/<int:pk>/', views.payroll_detail, name='payroll_detail'),
    path('payroll/<int:pk>/pay/', views.pay_salary, name='pay_salary'),

    # path('payroll/', views.payroll_home, name='payroll_home'),
    # path('earned-summary/<int:employee_id>/', views.employee_earned_summary, name='employee_earned_summary'),
    # path('create-payroll-summary/<int:employee_id>/', views.create_payroll_from_summary, name='create_payroll_from_summary'),

    # path('payroll-detail/<int:pk>/', views.payroll_detail, name='payroll_detail'),

]
