import logging
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseRedirect
from django.shortcuts import render, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .context import is_admin
from .i18n import tr

logger = logging.getLogger(__name__)


def go_back(request, fallback, *args):
    """Вернуться на страницу из поля next, если она принадлежит этому сайту."""
    target = request.POST.get('next') or request.GET.get('next') or ''
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return HttpResponseRedirect(target)
    return HttpResponseRedirect(resolve_url(fallback, *args))


def post_action(view):
    """Действие по кнопке: только POST и только для вошедших."""
    return require_POST(login_required(view))


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_admin(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def notify(task, *args):
    """Отправить письмо после сохранения. Сбой почты или Redis не ломает страницу."""
    def send():
        try:
            if settings.CELERY_BROKER_URL:
                task.apply_async(args=args, retry=False)
            else:
                task.run(*args)
        except Exception:
            logger.warning('Уведомление %s не отправлено', task.name, exc_info=True)
    transaction.on_commit(send)


def form_page(request, form, title, back, *args, **extra):
    """Показать форму на общей странице form_page.html. back: имя страницы для ссылки «Назад»."""
    return render(request, 'form_page.html', {'form': form, 'title': title, 'back': resolve_url(back, *args), **extra})


class FormPageMixin(LoginRequiredMixin):
    """Общая страница с одной формой."""
    template_name = 'form_page.html'
    title = ''
    submit = 'Сохранить'
    back = None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(title=self.title, submit=self.submit, back=self.get_back())
        return context

    def get_back(self):
        return resolve_url(self.back) if self.back else None


class OwnerMixin:
    """Менять запись может автор или администратор."""
    owner_field = 'author'
    allow_admin = True

    def get_queryset(self):
        rows = super().get_queryset()
        if self.allow_admin and is_admin(self.request.user):
            return rows
        return rows.filter(**{self.owner_field: self.request.user})


class DeletePageMixin(LoginRequiredMixin):
    template_name = 'confirm_delete.html'
    back = None

    def get_context_data(self, **kwargs):
        return super().get_context_data(back=resolve_url(self.back) if self.back else None, **kwargs)


__all__ = ['go_back', 'post_action', 'admin_required', 'notify', 'form_page', 'FormPageMixin', 'OwnerMixin', 'DeletePageMixin',
           'is_admin', 'tr']
