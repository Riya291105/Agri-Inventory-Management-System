from django.contrib import admin
from .models import Product, Sale

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'quantity', 'price', 'expiry_date', 'is_low_stock', 'is_expired']
    list_filter = ['category']
    search_fields = ['name']

@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ['invoice_number', 'product', 'quantity_sold', 'sale_price', 'total_amount', 'profit', 'sale_date']
    list_filter = ['sale_date', 'product__category']
    search_fields = ['invoice_number', 'product__name', 'customer_name']
