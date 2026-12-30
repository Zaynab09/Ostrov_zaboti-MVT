import csv
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Q, Sum
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.i18n import tr
from core.images import file_response, photo_response
from core.pdf import pdf_response
from core.utils import admin_required, form_page, is_admin, post_action
from market.models import Order
from notifications.models import Category
from notifications.service import notify_many, notify_user, site_admins
from volunteers.access import can_manage
from . import service
from .forms import DonateForm, FundFilter, FundForm, FundReviewForm, RefundForm, ReportForm
from .models import Fund, Payment, RecurringDonation, Refund
from .providers import PROVIDERS, ProviderError, current, demo_allowed

logger = logging.getLogger(__name__)


# --- Сборы ---

def fund_editor(user, fund):
    shelter = service.fund_shelter(fund)
    return user.is_authenticated and (is_admin(user) or fund.author_id == user.pk or bool(shelter and can_manage(user, shelter.pk)))


def visible_fund(request, pk):
    row = get_object_or_404(Fund.objects.select_related('animal__shelter', 'shelter', 'author'), pk=pk)
    if row.status in (Fund.Status.REVIEW, Fund.Status.REJECTED) and not fund_editor(request.user, row):
        raise Http404
    return row


def funds(request):
    params = request.GET
    status = Fund.Status.CLOSED if params.get('status') == 'closed' else Fund.Status.ACTIVE
    rows = Fund.objects.filter(status=status)
    if params.get('kind') in Fund.Kind.values:
        rows = rows.filter(kind=params['kind'])
    page = Paginator(rows, 12).get_page(params.get('page'))
    mine = request.user.funds.all() if request.user.is_authenticated else []
    return render(request, 'payments/funds.html', {
        'funds': page, 'page_obj': page, 'filter': FundFilter(params), 'mine': mine,
        'waiting': Fund.objects.filter(status=Fund.Status.REVIEW) if is_admin(request.user) else []})


def fund(request, pk):
    row = visible_fund(request, pk)
    return render(request, 'payments/fund.html', {
        'fund': row, 'can_edit': fund_editor(request.user, row), 'form': DonateForm(user=request.user), 'can_pay': bool(current()),
        'gifts': row.paid.select_related('user').order_by('-paid_at')[:10], 'reports': row.reports.all(), 'review_form': FundReviewForm()})


@login_required
def fund_form(request):
    initial = {'animal': request.GET.get('animal'), 'shelter': request.GET.get('shelter'), 'kind': request.GET.get('kind') or 'treatment'}
    form = FundForm(request.POST or None, request.FILES or None, user=request.user, initial=initial)
    if request.method == 'POST' and form.is_valid():
        form.instance.author = request.user
        row = form.save()
        notify_many(site_admins(), Category.FUNDS, 'Новый сбор на проверке', row.title, reverse('fund', args=[row.pk]))
        messages.success(request, tr('Сбор отправлен на проверку'))
        return redirect('fund', row.pk)
    return form_page(request, form, 'Открыть сбор', 'funds', submit='Отправить на проверку',
                     intro='Администратор проверит сбор и документы. После этого можно будет принимать пожертвования.')


@require_POST
@admin_required
def fund_review(request, pk):
    form = FundReviewForm(request.POST)
    row = get_object_or_404(Fund, pk=pk, status=Fund.Status.REVIEW)
    if form.is_valid():
        row.status, row.review_comment, row.reviewed_by = form.cleaned_data['decision'], form.cleaned_data['comment'], request.user
        row.save(update_fields=['status', 'review_comment', 'reviewed_by'])
        notify_user(row.author, Category.FUNDS, 'Решение по вашему сбору', f'{row.title} · {row.get_status_display()}\n{row.review_comment}'.strip(),
                    reverse('fund', args=[row.pk]))
        messages.success(request, tr('Решение сохранено'))
    return redirect('fund', pk)


@post_action
def fund_close(request, pk):
    row = visible_fund(request, pk)
    if not fund_editor(request.user, row):
        raise PermissionDenied
    if row.status == Fund.Status.ACTIVE:
        row.status = Fund.Status.CLOSED
        row.save(update_fields=['status'])
        row.recurring.update(is_active=False)
        messages.success(request, tr('Сбор завершён'))
    return redirect('fund', pk)


@admin_required
def fund_proof(request, pk):
    row = get_object_or_404(Fund.objects.exclude(proof=''), pk=pk)
    return file_response(row.proof, f'fund-{pk}')


@login_required
def report_form(request, pk):
    row = visible_fund(request, pk)
    if not fund_editor(request.user, row):
        raise PermissionDenied
    form = ReportForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        form.instance.fund = row
        form.save()
        donors = {payment.user for payment in row.paid.select_related('user') if payment.user}
        notify_many(donors, Category.FUNDS, 'Новый отчёт по сбору', f'{row.title} · {form.instance.title}', reverse('fund', args=[pk]))
        messages.success(request, tr('Отчёт опубликован'))
        return redirect('fund', pk)
    return form_page(request, form, 'Отчёт по сбору', 'fund', pk, submit='Опубликовать')


def report_file(request, pk, item_id, kind):
    row = get_object_or_404(visible_fund(request, pk).reports, pk=item_id)
    if kind == 'photo' and row.photo:
        return photo_response(row.photo)
    if kind == 'document' and row.document:
        return file_response(row.document, f'report-{item_id}')
    raise Http404


# --- Пожертвования ---

def start(request, payment):
    """Отправить человека на страницу оплаты."""
    remember(request, payment)
    try:
        return redirect(PROVIDERS[payment.provider].start(payment, request))
    except ProviderError as error:
        logger.warning('Оплата %s не началась: %s', payment.pk, error)
        messages.error(request, tr('Платёжная система сейчас не отвечает. Попробуйте позже.'))
        return redirect('payment', payment.pk)


def remember(request, payment):
    """Гость увидит свой платёж по отметке в сессии."""
    if not request.user.is_authenticated:
        request.session['payments'] = [*request.session.get('payments', [])[-19:], str(payment.pk)]


@require_POST
def donate(request, pk):
    row = get_object_or_404(Fund, pk=pk, status=Fund.Status.ACTIVE)
    form = DonateForm(request.POST, user=request.user)
    if not form.is_valid():
        messages.error(request, tr('Укажите корректную сумму.'))
        return redirect('fund', pk)
    data, plan = form.cleaned_data, None
    if current() is None:
        messages.error(request, tr('Онлайн-оплата пока не подключена.'))
        return redirect('fund', pk)
    if data.get('repeat'):
        today = timezone.localdate()
        plan, _ = RecurringDonation.objects.update_or_create(user=request.user, fund=row, defaults={
            'amount': data['amount'], 'interval': data['repeat'], 'is_active': True,
            'next_on': service.next_date(today, data['repeat'], today)})
    return start(request, service.create_payment(request.user, data['amount'], row.title, fund=row, recurring=plan,
                                                 hide_name=data.get('hide_name', False)))


@login_required
def recurring_pay(request, pk):
    """Страница из напоминания: подтвердить очередное пожертвование."""
    row = get_object_or_404(RecurringDonation.objects.select_related('fund'), pk=pk, user=request.user, is_active=True)
    if request.method == 'POST' and row.fund.status == Fund.Status.ACTIVE and current():
        return start(request, service.create_payment(request.user, row.amount, row.fund.title, fund=row.fund, recurring=row))
    return render(request, 'payments/recurring.html', {'item': row})


@post_action
def recurring_stop(request, pk):
    row = get_object_or_404(RecurringDonation, pk=pk, user=request.user)
    row.is_active = False
    row.save(update_fields=['is_active'])
    messages.success(request, tr('Регулярное пожертвование остановлено'))
    return redirect('payments')


# --- Платежи ---

def own_payment(request, pk):
    row = get_object_or_404(Payment.objects.select_related('fund', 'order', 'gift'), pk=pk)
    mine = row.user_id and row.user_id == request.user.pk
    guest = not row.user_id and str(row.pk) in request.session.get('payments', [])
    if not (mine or guest or is_admin(request.user)):
        raise Http404
    return row


@login_required
def payments(request):
    page = Paginator(request.user.payments.select_related('refund'), 15).get_page(request.GET.get('page'))
    return render(request, 'payments/payments.html', {
        'payments': page, 'page_obj': page, 'recurring': request.user.recurring_donations.filter(is_active=True).select_related('fund')})


def payment(request, pk):
    row = own_payment(request, pk)
    return render(request, 'payments/payment.html', {
        'payment': row, 'refund': getattr(row, 'refund', None), 'form': RefundForm(),
        'can_refund': request.user.is_authenticated and row.user_id == request.user.pk and service.can_refund(row)})


def receipt(request, pk):
    row = own_payment(request, pk)
    if row.status not in (Payment.Status.PAID, Payment.Status.REFUNDED):
        raise Http404
    rows = [('Назначение', row.title), ('Сумма', f'{row.amount} сомони'), ('Статус', row.get_status_display()),
            ('Дата оплаты', timezone.localtime(row.paid_at).strftime('%d.%m.%Y %H:%M')),
            ('Платёжная система', PROVIDERS[row.provider].title), ('Номер операции', row.reference), ('Номер платежа', row.pk)]
    return pdf_response(f'payment-{row.pk}.pdf', 'Подтверждение оплаты', [('', rows)],
                        'Учебная оплата: деньги не списывались.' if row.is_demo else '')


@post_action
def payment_refund(request, pk):
    row = get_object_or_404(Payment, pk=pk, user=request.user)
    form = RefundForm(request.POST)
    if form.is_valid() and service.can_refund(row):
        service.request_refund(row, form.cleaned_data['reason'])
        messages.success(request, tr('Запрос на возврат отправлен'))
    else:
        messages.error(request, tr('Этот платёж вернуть нельзя.'))
    return redirect('payment', pk)


def payment_demo(request, pk):
    """Учебная страница оплаты. Кнопка отправляет такой же подписанный ответ, как настоящая система."""
    row = own_payment(request, pk)
    if not demo_allowed() or not row.is_demo:
        raise Http404
    if request.method == 'POST':
        if is_admin(request.user) and row.user_id != request.user.pk:
            raise PermissionDenied
        status = 'paid' if request.POST.get('result') == 'paid' else 'failed'
        if row.status == Payment.Status.NEW:
            service.receive('demo', PROVIDERS['demo'].make(row, status))
        return redirect('payment', pk)
    return render(request, 'payments/demo.html', {'payment': row})


@csrf_exempt
@require_POST
def webhook(request, provider):
    """Сюда платёжная система сообщает результат. Без верной подписи ответ отклоняется."""
    if provider not in PROVIDERS or len(request.body) > 20000 or (provider == 'demo' and not demo_allowed()) or (
            provider == 'alif' and not (settings.ALIF_TERMINAL_ID and settings.ALIF_PASSWORD)):
        raise Http404
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
        service.receive(provider, data)
    except (ValueError, KeyError):
        return HttpResponseBadRequest()
    except ProviderError as error:
        # Не 200: система пришлёт ответ ещё раз.
        logger.warning('Ответ %s отклонён: %s', provider, type(error).__name__)
        return HttpResponseBadRequest()
    return JsonResponse({'ok': True})


# --- Сверка для администратора ---

def totals():
    return Payment.objects.values('provider', 'status').annotate(total=Sum('amount'), number=Count('pk')).order_by('provider', 'status')


@admin_required
def payments_check(request):
    paid = Payment.objects.filter(status=Payment.Status.PAID)
    lost = Order.objects.filter(status=Order.Status.PAID, total_price__gt=0).exclude(payment_method='cash').exclude(payments__in=paid)
    rows = [{**row, 'label': Payment.Status(row['status']).label, 'system': PROVIDERS[row['provider']].title} for row in totals()]
    return render(request, 'payments/check.html', {
        'totals': rows, 'refunds': Refund.objects.filter(status=Refund.Status.REQUESTED).select_related('payment__user'),
        'waiting': service.waiting_payments()[:50], 'orders': lost[:50],
        'wrong': Payment.objects.filter(events__note__gt='').distinct()[:50],
        'funds': Fund.objects.annotate(sum_paid=Sum('payments__amount', filter=Q(payments__status='paid'))).filter(sum_paid__gt=0).order_by(
            F('sum_paid').desc())[:20]})


@require_POST
@admin_required
def payment_check(request, pk):
    row = get_object_or_404(Payment, pk=pk)
    try:
        row = service.reconcile(row)
        messages.success(request, f"{tr('Статус платежа:')} {tr(row.get_status_display())}")
    except ProviderError:
        messages.error(request, tr('Платёжная система сейчас не отвечает. Попробуйте позже.'))
    return redirect('payments-check')


@require_POST
@admin_required
def refund_review(request, pk):
    row = get_object_or_404(Refund, pk=pk)
    if request.POST.get('decision') == 'approve':
        try:
            service.approve_refund(pk, request.user)
            messages.success(request, tr('Возврат отправлен'))
        except ProviderError:
            messages.error(request, tr('Возврат не прошёл. Попробуйте позже.'))
    elif row.status == Refund.Status.REQUESTED:
        row.status, row.reviewed_by = Refund.Status.REJECTED, request.user
        row.save(update_fields=['status', 'reviewed_by'])
        notify_user(row.payment.user, Category.FUNDS, 'Возврат отклонён', row.payment.title, reverse('payment', args=[row.payment_id]))
        messages.success(request, tr('Решение сохранено'))
    return redirect('payments-check')


def safe_cell(value):
    """Таблица не должна принять текст за формулу."""
    text = str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t') else text


@admin_required
def payments_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8', headers={'Content-Disposition': 'attachment; filename="payments.csv"'})
    response.write('\ufeff')
    table = csv.writer(response, delimiter=';')
    table.writerow(['Дата', 'Платёж', 'Назначение', 'Сумма', 'Статус', 'Система', 'Номер операции'])
    for row in Payment.objects.iterator():
        table.writerow([timezone.localtime(row.created_at).strftime('%d.%m.%Y %H:%M'), row.pk, safe_cell(row.title), row.amount,
                        row.get_status_display(), PROVIDERS[row.provider].title, row.reference])
    return response
