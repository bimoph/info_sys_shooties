from django.urls import path
from . import member_payments, views

urlpatterns = [
    path('member-payments/', member_payments.queue, name='member_payment_queue'),
    path('member-payments/<uuid:checkout_id>/resolve/', member_payments.resolve_gateway, name='resolve_gateway_payment'),
    path('', views.view_order, name='view_order'),
    path('order_list/', views.order_list, name='order_list'),
    path('create-order', views.create_order, name='create_order'),
    path('mark-ready/<int:order_id>/', views.mark_ready, name='mark_ready'),
    path('mark-served/<int:order_id>/', views.mark_served, name='mark_served'),
    path('move-to-pending/<int:order_id>/', views.move_to_pending, name='move_to_pending'),
    path('move-to-ready/<int:order_id>/', views.move_to_ready, name='move_to_ready'),
    path('cancel-order/<int:order_id>/', views.cancel, name='cancel_order'),
    path('online/', views.toggle_online, name='toggle_online'),
]
