import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class ShelterStaff(models.Model):
    """An administrator links an existing shelter to a shelter-role account."""

    shelter = models.ForeignKey("animals.Shelter", on_delete=models.CASCADE, related_name="volunteer_staff")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shelter_memberships")

    class Position(models.TextChoices):
        MANAGER = "manager", "Менеджер приюта"
        EMPLOYEE = "employee", "Сотрудник"

    position = models.CharField(max_length=10, choices=Position.choices, default=Position.MANAGER)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shelter", "user"], name="unique_volunteer_shelter_staff")]


class VolunteerProfile(models.Model):
    class Skill(models.TextChoices):
        TRANSPORT = "transport", "Автоволонтёр"
        WALKING = "walking", "Выгул"
        PHOTO = "photo", "Фотосъёмка"
        CARE = "care", "Ветобработка"
        FOSTER = "foster", "Передержка"
        OTHER = "other", "Другое"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="volunteer_profile")
    bio = models.TextField(blank=True, max_length=1500)
    skills = models.JSONField(default=list)
    districts = models.JSONField(default=list)
    availability = models.JSONField(default=list)
    has_car = models.BooleanField(default=False)
    has_carrier = models.BooleanField(default=False)


class FosterOffer(models.Model):
    volunteer = models.ForeignKey(VolunteerProfile, on_delete=models.CASCADE, related_name="foster_offers")
    district = models.CharField(max_length=100)
    conditions = models.TextField(max_length=2000)
    starts_on = models.DateField()
    ends_on = models.DateField()
    available_places = models.PositiveSmallIntegerField()
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(ends_on__gte=F("starts_on")), name="volunteer_foster_offer_dates"),
            models.CheckConstraint(condition=Q(available_places__gte=1), name="volunteer_foster_offer_places"),
        ]


class Task(models.Model):
    class Kind(models.TextChoices):
        TRANSPORT = "transport", "Перевозка"
        WALKING = "walking", "Выгул"
        PHOTO = "photo", "Фотосъёмка"
        CARE = "care", "Ветобработка"
        FOSTER = "foster", "Передержка"
        OTHER = "other", "Другое"

    class Urgency(models.TextChoices):
        NORMAL = "normal", "Обычная"
        HIGH = "high", "Срочная"
        CRITICAL = "critical", "Критическая"

    class Status(models.TextChoices):
        OPEN = "open", "Открыто"
        ASSIGNED = "assigned", "Назначено"
        COMPLETED = "completed", "Выполнено"
        CANCELLED = "cancelled", "Отменено"

    shelter = models.ForeignKey("animals.Shelter", on_delete=models.PROTECT, related_name="volunteer_tasks")
    animal = models.ForeignKey("animals.Animal", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="volunteer_tasks")
    title = models.CharField(max_length=150)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    description = models.TextField(max_length=4000)
    urgency = models.CharField(max_length=12, choices=Urgency.choices, default=Urgency.NORMAL)
    district = models.CharField(max_length=100)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    assignee = models.ForeignKey(VolunteerProfile, null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="assigned_tasks")
    pickup = models.CharField(max_length=255, blank=True)
    dropoff = models.CharField(max_length=255, blank=True)
    requires_car = models.BooleanField(default=False)
    requires_carrier = models.BooleanField(default=False)
    foster_conditions = models.TextField(max_length=2000, blank=True)
    foster_places = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["starts_at", "pk"]
        indexes = [models.Index(fields=["status", "starts_at"]), models.Index(fields=["district", "kind"])]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__isnull=True) | Q(ends_at__gt=F("starts_at")),
                                   name="volunteer_task_date_range"),
            models.CheckConstraint(condition=Q(foster_places__isnull=True) | Q(foster_places__gte=1),
                                   name="volunteer_task_positive_places"),
            models.CheckConstraint(condition=(
                Q(status__in=["assigned", "completed"], assignee__isnull=False)
                | Q(status="open", assignee__isnull=True) | Q(status="cancelled")
            ), name="volunteer_task_assignee_state"),
            models.CheckConstraint(condition=(
                Q(status="completed", completed_at__isnull=False)
                | (~Q(status="completed") & Q(completed_at__isnull=True))
            ), name="volunteer_task_completion_date"),
        ]


class Application(models.Model):
    class Status(models.TextChoices):
        APPLIED = "applied", "Подан"
        SELECTED = "selected", "Выбран"
        DECLINED = "declined", "Отклонён"
        WITHDRAWN = "withdrawn", "Отозван"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="applications")
    volunteer = models.ForeignKey(VolunteerProfile, on_delete=models.CASCADE, related_name="applications")
    message = models.TextField(blank=True, max_length=1500)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.APPLIED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["task", "volunteer"], name="unique_volunteer_task_application"),
            models.UniqueConstraint(fields=["task"], condition=Q(status="selected"), name="one_selected_volunteer"),
        ]


class Team(models.Model):
    shelter = models.ForeignKey("animals.Shelter", on_delete=models.PROTECT, related_name="volunteer_teams")
    name = models.CharField(max_length=140)
    district = models.CharField(max_length=100)
    description = models.TextField(max_length=1500, blank=True)
    volunteers = models.ManyToManyField(VolunteerProfile, through="TeamMembership", related_name="teams")

    class Meta:
        ordering = ["district", "name", "pk"]
        constraints = [models.UniqueConstraint(fields=["shelter", "district", "name"], name="unique_volunteer_team")]


class TeamMembership(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
    volunteer = models.ForeignKey(VolunteerProfile, on_delete=models.CASCADE)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["team", "volunteer"], name="unique_volunteer_team_member")]


class Event(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Запланировано"
        CANCELLED = "cancelled", "Отменено"

    shelter = models.ForeignKey("animals.Shelter", on_delete=models.PROTECT, related_name="volunteer_events")
    team = models.ForeignKey(Team, null=True, blank=True, on_delete=models.PROTECT, related_name="events")
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=3000)
    district = models.CharField(max_length=100)
    location = models.CharField(max_length=255)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)

    class Meta:
        ordering = ["starts_at", "pk"]
        indexes = [models.Index(fields=["starts_at", "ends_at"])]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="volunteer_event_dates"),
            models.CheckConstraint(condition=Q(capacity__gte=1), name="volunteer_event_capacity"),
        ]


class Participation(models.Model):
    class Status(models.TextChoices):
        REGISTERED = "registered", "Записан"
        CANCELLED = "cancelled", "Не участвует"
        ATTENDED = "attended", "Участие подтверждено"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="participations")
    volunteer = models.ForeignKey(VolunteerProfile, on_delete=models.CASCADE, related_name="participations")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REGISTERED)
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "volunteer"], name="unique_volunteer_participation")]


class Contribution(models.Model):
    volunteer = models.ForeignKey(VolunteerProfile, on_delete=models.PROTECT, related_name="contributions")
    task = models.OneToOneField(Task, null=True, blank=True, on_delete=models.PROTECT)
    participation = models.OneToOneField(Participation, null=True, blank=True, on_delete=models.PROTECT)
    points = models.PositiveSmallIntegerField()
    confirmed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-confirmed_at", "-pk"]
        constraints = [models.CheckConstraint(condition=(
            Q(task__isnull=False, participation__isnull=True) | Q(task__isnull=True, participation__isnull=False)
        ), name="volunteer_contribution_exactly_one_source")]


class Certificate(models.Model):
    number = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    contribution = models.OneToOneField(Contribution, on_delete=models.PROTECT, related_name="certificate")
    recipient_name = models.CharField(max_length=300)
    activity_title = models.CharField(max_length=150)
    shelter_name = models.CharField(max_length=200)
    issued_at = models.DateTimeField(auto_now_add=True)
