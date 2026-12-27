from django.urls import path
from . import attendance, workforce

urlpatterns = [
    path('attendance/', attendance.attendance_list, name='attendance_list'),
    path('check-in/', attendance.check_in, name='check_in'),
    path('check-out/<int:attendance_id>/', attendance.check_out, name='check_out'),
    path('attendance/<int:pk>/', attendance.attendance_detail, name='attendance_detail'),
    path('attendance/<int:pk>/forgot/', attendance.forgot_check_out, name='forgot_check_out'),
    path('attendance/<int:pk>/review-note/', attendance.review_note, name='review_note'),
    path('attendance/<int:pk>/photo/<str:side>/', attendance.photo, name='attendance_photo'),

    path('payrolls/', workforce.payroll_dashboard, name='payroll_list'),
    path('payrolls/<int:employee_id>/prepare/', workforce.prepare_payroll, name='prepare_payroll'),
    path('payrolls/<int:employee_id>/paid/', workforce.mark_employee_paid, name='mark_employee_paid'),
    path('leave/', workforce.leave_requests, name='leave_requests'),
    path('leave/dashboard/', workforce.leave_dashboard, name='leave_dashboard'),
    path('leave/<int:pk>/review/', workforce.review_leave, name='review_leave'),
    path('payroll/<int:pk>/', workforce.payroll_detail, name='payroll_detail'),
    path('payroll/<int:pk>/pay/', workforce.pay_salary, name='pay_salary'),
]
