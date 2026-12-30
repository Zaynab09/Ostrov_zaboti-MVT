import logging

from celery import shared_task

from . import service
from .providers import ProviderError

logger = logging.getLogger(__name__)


@shared_task
def reconcile():
    """Проверить платежи, по которым не пришёл ответ."""
    for payment in service.waiting_payments().exclude(provider='demo'):
        try:
            service.reconcile(payment)
        except ProviderError as error:
            logger.warning('Платёж %s не сверен: %s', payment.pk, error)
