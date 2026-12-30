from django.contrib import admin
from .models import Category, Product, Cart, CartItem, Order, OrderItem, PromoCode, StockMove

admin.site.register([CartItem, Cart, Category, Product, OrderItem, Order, PromoCode, StockMove])
