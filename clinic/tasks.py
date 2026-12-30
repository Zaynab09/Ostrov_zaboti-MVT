from celery import shared_task
from django.core.mail import send_mail
from django.utils import timezone

from .models import FoundReport


@shared_task(autoretry_for=(OSError,), retry_backoff=True, retry_kwargs={"max_retries": 5})
def notify_found(report_id):
    report = FoundReport.objects.select_related("pet__owner").filter(pk=report_id).first()
    if not report or report.notified_at or not report.pet.owner.email:
        return
    map_url = (f"https://www.openstreetmap.org/?mlat={report.latitude}&mlon={report.longitude}"
               f"#map=17/{report.latitude}/{report.longitude}") if report.latitude is not None else ""
    body = f"Питомец: {report.pet.name}\nТелефон: {report.phone}\nСообщение: {report.message}\n{map_url}"
    if send_mail("Сообщение о питомце", body, None, [report.pet.owner.email]):
        FoundReport.objects.filter(pk=report_id).update(notified_at=timezone.now())

