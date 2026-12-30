"""План для нового дома. Создаётся сам, когда заявку одобрили."""
from datetime import timedelta

from django.utils import timezone

from .models import FollowUp, Step

# (вид, через сколько дней, текст). Для кошек, собак и остальных отличается только подготовка дома.
HOME = {
    'cat': ('Поставить лоток и закрепить сетки на окнах', 'Приготовить миски, корм и тихое место', 'Убрать ядовитые растения и мелкие предметы'),
    'dog': ('Купить поводок, ошейник с адресником и миски', 'Приготовить лежанку и спокойный угол', 'Спрятать провода, лекарства и мелкие предметы'),
}
HOME_OTHER = ('Приготовить клетку или домик, миски и корм', 'Выбрать спокойное место без сквозняков', 'Убрать опасные предметы')
PLAN = (
    (Step.Kind.ADAPTATION, 1, 'Первый день: дать освоиться, не звать гостей'),
    (Step.Kind.ADAPTATION, 3, 'Первые три дня: кормить привычным кормом по расписанию'),
    (Step.Kind.VISIT, 7, 'Показать питомца ветеринару и сверить прививки'),
    (Step.Kind.REPORT, 7, 'Прислать фото за первую неделю, если хотите'),
    (Step.Kind.ADAPTATION, 14, 'Две недели: постепенно знакомить с семьёй и новыми местами'),
    (Step.Kind.VISIT, 30, 'Связаться с приютом и рассказать, как дела'),
    (Step.Kind.REPORT, 30, 'Прислать фото за первый месяц, если хотите'),
    (Step.Kind.VISIT, 90, 'Повторный осмотр у ветеринара'),
)


def start_followup(application):
    today = timezone.localdate()
    row, created = FollowUp.objects.get_or_create(application=application, defaults={
        'animal': application.animal, 'owner': application.user, 'started_on': today})
    if created:
        foster_days = application.duration_days if application.application_type == 'foster' else None
        steps = [Step(followup=row, kind=Step.Kind.HOME, title=title, due_on=today) for title in HOME.get(application.animal.species, HOME_OTHER)]
        steps += [Step(followup=row, kind=kind, title=title, due_on=today + timedelta(days=days)) for kind, days, title in PLAN
                  if foster_days is None or days <= foster_days]
        Step.objects.bulk_create(steps)
    return row
