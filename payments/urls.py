from django.urls import path

from . import views

urlpatterns = [
    path('funds/', views.funds, name='funds'),
    path('funds/add/', views.fund_form, name='fund-add'),
    path('funds/<int:pk>/', views.fund, name='fund'),
    path('funds/<int:pk>/donate/', views.donate, name='fund-donate'),
    path('funds/<int:pk>/review/', views.fund_review, name='fund-review'),
    path('funds/<int:pk>/close/', views.fund_close, name='fund-close'),
    path('funds/<int:pk>/proof/', views.fund_proof, name='fund-proof'),
    path('funds/<int:pk>/reports/add/', views.report_form, name='fund-report-add'),
    path('funds/<int:pk>/reports/<int:item_id>/<str:kind>/', views.report_file, name='fund-report-file'),
    path('payments/', views.payments, name='payments'),
    path('payments/check/', views.payments_check, name='payments-check'),
    path('payments/check/export.csv', views.payments_csv, name='payments-csv'),
    path('payments/recurring/<int:pk>/', views.recurring_pay, name='recurring-pay'),
    path('payments/recurring/<int:pk>/stop/', views.recurring_stop, name='recurring-stop'),
    path('payments/refunds/<int:pk>/', views.refund_review, name='refund-review'),
    path('payments/webhook/<str:provider>/', views.webhook, name='payment-webhook'),
    path('payments/<uuid:pk>/', views.payment, name='payment'),
    path('payments/<uuid:pk>/receipt.pdf', views.receipt, name='payment-receipt'),
    path('payments/<uuid:pk>/refund/', views.payment_refund, name='payment-refund'),
    path('payments/<uuid:pk>/demo/', views.payment_demo, name='payment-demo'),
    path('payments/<uuid:pk>/check/', views.payment_check, name='payment-check'),
]
