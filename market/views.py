from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.i18n import tr
from core.pdf import pdf_response
from core.utils import form_page, go_back, is_admin, post_action
from payments.providers import current as online_payment
from . import orders as rules
from .forms import (CategoryForm, CheckoutForm, GiftForm, ProductFilter, ProductForm, ProductReviewForm, PromoForm, QuantityForm,
                    RegularForm, StatusForm, StockForm)
from .models import Cart, CartItem, Category, Favorite, GiftCard, Order, OrderItem, Product, PromoCode, RegularDelivery


def is_manager(user):
    return user.is_authenticated and (is_admin(user) or user.role == 'shopmanager')


def manager_required(view):
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_manager(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def decimal(value):
    try:
        number = Decimal(value or '')
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def visible_products(user):
    rows = Product.objects.select_related('category')
    return rows if is_manager(user) else rows.filter(is_active=True)


def favorite_ids(user):
    return set(user.favorites.values_list('product_id', flat=True)) if user.is_authenticated else set()


# --- Каталог ---

def shop(request):
    params, favorites = request.GET, favorite_ids(request.user)
    rows = visible_products(request.user).annotate(rating=Avg('reviews__rating'), reviews_total=Count('reviews'))
    if params.get('category', '').isdecimal():
        rows = rows.filter(category_id=params['category'])
    if (low := decimal(params.get('min_price'))) is not None:
        rows = rows.filter(price__gte=low)
    if (high := decimal(params.get('max_price'))) is not None:
        rows = rows.filter(price__lte=high)
    if params.get('favorites'):
        rows = rows.filter(pk__in=favorites)
    rows = rows.order_by({'price': 'price', '-price': '-price'}.get(params.get('order'), '-created_at'), '-pk')
    if query := params.get('q', '').strip().casefold():
        rows = [p for p in rows if query in f'{p.title} {p.description or ""}'.casefold()]
    page = Paginator(rows, 12).get_page(params.get('page'))
    return render(request, 'market/shop.html', {'products': page, 'page_obj': page, 'categories': Category.objects.all(),
                                                'filter': ProductFilter(params), 'favorites': favorites, 'is_manager': is_manager(request.user)})


def product(request, pk):
    row = get_object_or_404(visible_products(request.user), pk=pk)
    user = request.user
    can_review = user.is_authenticated and not row.reviews.filter(user=user).exists()
    form = ProductReviewForm(request.POST if can_review and request.method == 'POST' else None)
    if request.method == 'POST':
        if not can_review:
            raise PermissionDenied
        if form.is_valid():
            form.instance.product, form.instance.user = row, user
            form.save()
            messages.success(request, tr('Спасибо за отзыв!'))
            return redirect('product', pk)
    return render(request, 'market/product.html', {
        'product': row, 'reviews': row.reviews.select_related('user'), 'form': form, 'can_review': can_review,
        'rating': row.reviews.aggregate(value=Avg('rating'))['value'], 'favorites': favorite_ids(user),
        'is_manager': is_manager(user), 'compared': pk in request.session.get('compare', [])})


@post_action
def favorite(request, pk):
    row, created = Favorite.objects.get_or_create(user=request.user, product=get_object_or_404(visible_products(request.user), pk=pk))
    if not created:
        row.delete()
    return go_back(request, 'product', pk)


@manager_required
def product_form(request, pk=None):
    row = get_object_or_404(Product, pk=pk) if pk else None
    form = ProductForm(request.POST or None, request.FILES or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        if not pk:
            form.instance.owner = request.user
        old = Product.objects.get(pk=pk).stock if pk else None
        saved = form.save()
        if saved.stock is not None and saved.stock != old:
            saved.moves.create(change=saved.stock - (old or 0), comment='Правка карточки', user=request.user)
        return redirect('product', saved.pk)
    return render(request, 'form_page.html', {'form': form, 'title': 'Редактировать товар' if pk else 'Добавить товар',
                                              'back': reverse('shop')})


@manager_required
def category_form(request):
    form = CategoryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Категория добавлена'))
        return redirect('shop')
    return render(request, 'form_page.html', {'form': form, 'title': 'Добавить категорию', 'back': reverse('shop')})


@require_POST
@manager_required
def delete_product(request, pk):
    row = get_object_or_404(Product, pk=pk)
    if OrderItem.objects.filter(product=row).exists():
        # Удаление стёрло бы товар из уже оформленных заказов.
        row.is_active = False
        row.save(update_fields=['is_active'])
        messages.info(request, tr('Товар есть в заказах, поэтому он снят с продажи.'))
    else:
        row.delete()
        messages.success(request, tr('Запись удалена'))
    return redirect('shop')


# --- Корзина ---

def locked_cart(user):
    return Cart.objects.select_for_update().get_or_create(user=user)[0]


@login_required
def cart(request):
    row, _ = Cart.objects.get_or_create(user=request.user)
    items = list(row.items.select_related('product').order_by('pk'))
    return render(request, 'market/cart.html', {'items': items, 'total': sum(i.subtotal for i in items)})


@post_action
@transaction.atomic
def add_to_cart(request, pk):
    row = get_object_or_404(Product, pk=pk, is_active=True)
    form = QuantityForm(request.POST if 'quantity' in request.POST else {'quantity': 1})
    if not form.is_valid() or not form.cleaned_data['quantity']:
        messages.error(request, tr('Укажите корректное количество.'))
        return go_back(request, 'product', pk)
    item, created = CartItem.objects.get_or_create(cart=locked_cart(request.user), product=row,
                                                   defaults={'quantity': form.cleaned_data['quantity']})
    if not created:
        item.quantity = min(1000, item.quantity + form.cleaned_data['quantity'])
        item.save(update_fields=['quantity'])
    messages.success(request, tr('Товар в корзине'))
    return go_back(request, 'cart')


@post_action
@transaction.atomic
def update_cart(request, pk):
    item = get_object_or_404(CartItem, pk=pk, cart=locked_cart(request.user))
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, tr('Укажите корректное количество.'))
    elif form.cleaned_data['quantity']:
        item.quantity = form.cleaned_data['quantity']
        item.save(update_fields=['quantity'])
    else:
        item.delete()
    return redirect('cart')


@post_action
@transaction.atomic
def clear_cart(request):
    locked_cart(request.user).items.all().delete()
    return redirect('cart')


# --- Заказы ---

@login_required
def checkout(request):
    row, _ = Cart.objects.get_or_create(user=request.user)
    items = [(item.product, item.quantity) for item in row.items.select_related('product').order_by('pk')]
    if not items:
        messages.info(request, tr('Ваша корзина пуста.'))
        return redirect('cart')
    form = CheckoutForm(request.POST or None, online=bool(online_payment()), points=rules.points_balance(request.user))
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        form.instance.user, form.instance.address = request.user, data['address']
        try:
            with transaction.atomic():
                # Корзина заблокирована: двойное нажатие не создаст второй заказ.
                cart_row = locked_cart(request.user)
                items = [(item.product, item.quantity) for item in cart_row.items.select_related('product').order_by('pk')]
                if not items:
                    return redirect('orders')
                order = rules.place_order(form.save(commit=False), items, promo_code=data['promo_code'].strip(),
                                          use_points=data.get('use_points', False), gift_code=data['gift_code'].strip())
                cart_row.items.all().delete()
        except rules.OrderError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, tr('Заказ оформлен'))
            return redirect('order', order.pk)
    lines = [{'product': product, 'quantity': number, 'subtotal': product.price * number} for product, number in items]
    return render(request, 'market/checkout.html', {'form': form, 'items': lines, 'total': sum(line['subtotal'] for line in lines)})


def user_orders(user):
    rows = Order.objects.select_related('user').prefetch_related('items__product').order_by('-created_at')
    return rows if is_manager(user) else rows.filter(user=user)


@login_required
def orders(request):
    page = Paginator(user_orders(request.user), 15).get_page(request.GET.get('page'))
    return render(request, 'market/orders.html', {'orders': page, 'page_obj': page, 'is_manager': is_manager(request.user)})


@login_required
def order(request, pk):
    row = get_object_or_404(user_orders(request.user), pk=pk)
    mine, waiting = row.user_id == request.user.pk, row.status == Order.Status.PENDING
    allowed = [row.status, *rules.NEXT[row.status]]
    status_form = StatusForm(initial={'status': row.status, 'tracking_number': row.tracking_number}) if is_manager(request.user) else None
    if status_form:
        status_form.fields['status'].choices = [choice for choice in status_form.fields['status'].choices if choice[0] in allowed]
    return render(request, 'market/order.html', {
        'order': row, 'mine': mine, 'can_cancel': mine and waiting, 'events': row.events.all(), 'status_form': status_form,
        'can_pay': mine and waiting and bool(online_payment()), 'regular': getattr(row, 'regular', None), 'regular_form': RegularForm()})


@post_action
def pay_order(request, pk):
    """Создать платёж и перейти на страницу оплаты. Оплаченным заказ станет после ответа платёжной системы."""
    from payments.service import create_payment
    from payments.views import start
    row = get_object_or_404(Order, pk=pk, user=request.user)
    if not online_payment():
        raise PermissionDenied
    if row.status != Order.Status.PENDING:
        messages.error(request, tr('Этот заказ уже закрыт для оплаты.'))
        return redirect('order', pk)
    return start(request, create_payment(request.user, row.total_price, f'Заказ №{row.pk}', order=row))


@post_action
def cancel_order(request, pk):
    row = get_object_or_404(Order, pk=pk, user=request.user)
    if row.status == Order.Status.PENDING:
        rules.change_status(pk, Order.Status.CANCELLED)
        messages.success(request, tr('Заказ отменён'))
    else:
        messages.error(request, tr('Этот заказ уже нельзя отменить.'))
    return redirect('order', pk)


@require_POST
@manager_required
def order_status(request, pk):
    get_object_or_404(Order, pk=pk)
    form = StatusForm(request.POST)
    if form.is_valid():
        data = form.cleaned_data
        try:
            rules.change_status(pk, data['status'], data['comment'], data['tracking_number'])
            messages.success(request, tr('Статус обновлён'))
        except rules.OrderError as error:
            messages.error(request, str(error))
    return redirect('order', pk)


@post_action
@transaction.atomic
def repeat_order(request, pk):
    """Положить товары прошлого заказа в корзину."""
    row = get_object_or_404(Order, pk=pk, user=request.user)
    cart_row, missing = locked_cart(request.user), []
    for item in row.items.select_related('product'):
        if not item.product.is_active or not item.product.in_stock:
            missing.append(item.product.title)
            continue
        CartItem.objects.update_or_create(cart=cart_row, product=item.product, defaults={'quantity': item.quantity})
    if missing:
        messages.info(request, f"{tr('Сейчас нет в продаже:')} {', '.join(missing)}")
    return redirect('cart')


# --- Регулярная доставка ---

@post_action
def regular_add(request, pk):
    row = get_object_or_404(Order, pk=pk, user=request.user)
    form = RegularForm(request.POST)
    if form.is_valid():
        interval = form.cleaned_data['interval']
        RegularDelivery.objects.update_or_create(order=row, defaults={
            'user': request.user, 'interval': interval, 'is_active': True, 'next_on': timezone.localdate() + timedelta(days=interval)})
        messages.success(request, tr('Регулярная доставка включена'))
    return redirect('order', pk)


@post_action
def regular_stop(request, pk):
    RegularDelivery.objects.filter(order_id=pk, user=request.user).update(is_active=False)
    messages.success(request, tr('Регулярная доставка остановлена'))
    return redirect('order', pk)


# --- Баллы и подарочные сертификаты ---

@login_required
def bonuses(request):
    form = GiftForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        from payments.service import create_payment
        from payments.views import start
        if not online_payment():
            messages.error(request, tr('Онлайн-оплата пока не подключена.'))
            return redirect('bonuses')
        form.instance.buyer = request.user
        gift = form.save()
        return start(request, create_payment(request.user, gift.amount, 'Подарочный сертификат', gift=gift))
    return render(request, 'market/bonuses.html', {
        'form': form, 'points': rules.points_balance(request.user), 'moves': request.user.loyalty.all()[:20],
        'gifts': request.user.gift_cards.exclude(status=GiftCard.Status.NEW)})


@login_required
def gift(request, pk):
    return render(request, 'market/gift.html', {'gift': get_object_or_404(GiftCard, pk=pk, buyer=request.user)})


@login_required
def gift_pdf(request, pk):
    row = get_object_or_404(GiftCard, pk=pk, buyer=request.user, status=GiftCard.Status.ACTIVE)
    return pdf_response(f'gift-{row.pk}.pdf', 'Подарочный сертификат', [('', [
        ('Код', row.code), ('Сумма', f'{row.amount} сомони'), ('Пожелание', row.message)])],
        'Введите код при оформлении заказа в магазине «Островок Заботы».')


# --- Сравнение ---

@require_POST
def compare_toggle(request, pk):
    get_object_or_404(visible_products(request.user), pk=pk)
    chosen = request.session.get('compare', [])
    if pk in chosen:
        chosen = [item for item in chosen if item != pk]
    elif len(chosen) >= 4:
        messages.error(request, tr('Можно сравнить не больше четырёх товаров.'))
    else:
        chosen = [*chosen, pk]
    request.session['compare'] = chosen
    return go_back(request, 'compare')


def compare(request):
    rows = visible_products(request.user).filter(pk__in=request.session.get('compare', [])).annotate(
        rating=Avg('reviews__rating'), reviews_total=Count('reviews'))
    return render(request, 'market/compare.html', {'products': rows})


# --- Склад и промокоды ---

@manager_required
def warehouse(request):
    rows = Product.objects.select_related('category').order_by('stock', 'title')
    return render(request, 'market/warehouse.html', {'products': rows, 'promos': PromoCode.objects.all()})


@manager_required
def stock_form(request, pk):
    row = get_object_or_404(Product, pk=pk)
    form = StockForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            Product.objects.filter(pk=pk, stock=None).update(stock=0)
            done = rules.move_stock(pk, data['change'], data['comment'] or 'Правка остатка', request.user)
            if not done:
                transaction.set_rollback(True)
        if done:
            messages.success(request, tr('Остаток обновлён'))
            return redirect('warehouse')
        form.add_error('change', tr('На складе нет столько товара.'))
    return render(request, 'market/stock.html', {'product': row, 'form': form, 'moves': row.moves.select_related('user')[:30]})


@manager_required
def promo_form(request, pk=None):
    row = get_object_or_404(PromoCode, pk=pk) if pk else None
    form = PromoForm(request.POST or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Промокод сохранён'))
        return redirect('warehouse')
    return form_page(request, form, 'Промокод', 'warehouse')
