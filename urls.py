from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    # Auth
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),

    # Dashboard
    path('', views.dashboard, name='dashboard'),

    # Products
    path('products/', views.product_list, name='product_list'),
    path('products/add/', views.add_product, name='add_product'),
    path('products/<int:pk>/edit/', views.edit_product, name='edit_product'),
    path('products/<int:pk>/delete/', views.delete_product, name='delete_product'),
    path('products/<int:pk>/info/', views.get_product_info, name='get_product_info'),

    # Sales
    path('sell/', views.sell_product, name='sell_product'),
    path('sell/<int:pk>/', views.sell_product, name='sell_product_pk'),
    path('sales/', views.sales_list, name='sales_list'),
    path('sales/<int:pk>/invoice/', views.invoice_detail, name='invoice_detail'),
    path('sales/<int:pk>/invoice/pdf/', views.invoice_pdf, name='invoice_pdf'),

    # Profit & Loss
    path('profit-loss/', views.profit_loss, name='profit_loss'),

    # Reports
    path('reports/', views.reports, name='reports'),
    path('reports/pdf/<str:report_type>/', views.download_report_pdf, name='download_report_pdf'),
]
