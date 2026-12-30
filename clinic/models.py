from uuid import uuid4
from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator



class Pet(models.Model):
    class Species(models.TextChoices):
        DOG = 'dog', 'Собака'
        CAT = 'cat', 'Кошка'
        BIRD = 'bird', 'Птица'
        RODENT = 'rodent', 'Грызун'
        OTHER = 'other', 'Другое'

    class Gender(models.TextChoices):
        MALE = 'male', 'Самец'
        FEMALE = 'female', 'Самка'


    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='pets')
    public_slug = models.UUIDField(default=uuid4, unique=True, editable=False)
    name = models.CharField(max_length=100)
    species = models.CharField(max_length=20, choices=Species.choices, default=Species.DOG)
    breed = models.CharField(max_length=100, blank=True, null=True)
    age_months = models.PositiveSmallIntegerField(default=0)
    photo = models.ImageField(upload_to='pets/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    weight_kg = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True, null=True)

    def __str__(self):
        return f'{self.name} ({self.get_species_display()}) — {self.owner.username}'


from animals.geography import Located, osm_link


class DoctorProfile(Located):
    phone = models.CharField(max_length=40, blank=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='doctor_profile')
    specialization = models.CharField(max_length=150)
    experience_years = models.PositiveSmallIntegerField(default=1)
    consultation_price = models.DecimalField(max_digits=10, decimal_places=2)
    bio = models.TextField(blank=True, null=True)
    photo = models.ImageField(upload_to='doctors/', blank=True, null=True)
    is_available = models.BooleanField(default=True)
    clinic_address = models.CharField(max_length=255, blank=True, null=True)
    home_visit = models.BooleanField(default=False)

    def __str__(self):
        return f'Д-р {self.user.username} ({self.specialization})'


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Ожидает подтверждения'
        CONFIRMED = 'confirmed', 'Подтверждена'
        COMPLETED = 'completed', 'Завершена'
        CANCELLED = 'cancelled', 'Отменена'

    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='appointments')
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name='appointments')
    doctor = models.ForeignKey(DoctorProfile, on_delete=models.CASCADE, related_name='appointments')
    appointment_date = models.DateTimeField()
    complaint = models.TextField()
    doctor_notes = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-appointment_date']

    def __str__(self):
        return f'Запись #{self.id}: {self.pet.name} к {self.doctor}'

class DoctorReview(models.Model):
    doctor = models.ForeignKey(DoctorProfile, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='doctor_reviews')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('doctor', 'user')
        ordering = ['-created_at']

    def __str__(self):
        return f'Отзыв на {self.doctor} — {self.rating}★ ({self.user.username})'

class DoctorSchedule(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, 'Понедельник'
        TUESDAY = 1, 'Вторник'
        WEDNESDAY = 2, 'Среда'
        THURSDAY = 3, 'Четверг'
        FRIDAY = 4, 'Пятница'
        SATURDAY = 5, 'Суббота'
        SUNDAY = 6, 'Воскресенье'

    doctor = models.ForeignKey(DoctorProfile, on_delete=models.CASCADE, related_name='schedules')
    day_of_week = models.IntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        unique_together = ('doctor', 'day_of_week')
        ordering = ['day_of_week', 'start_time']

    @property
    def short_day(self):
        return ('Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс')[self.day_of_week]

    def __str__(self):
        return f'{self.doctor} — {self.get_day_of_week_display()} ({self.start_time}-{self.end_time})'


class Vaccination(models.Model):
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name='vaccinations')
    vaccine_name = models.CharField(max_length=150)
    date_given = models.DateField()
    next_due_date = models.DateField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['-date_given']

    def __str__(self):
        return f'{self.pet.name} — {self.vaccine_name} ({self.date_given})'


class PetPrivacySettings(models.Model):
    pet = models.OneToOneField(Pet, on_delete=models.CASCADE, related_name="privacy")
    published = models.BooleanField(default=False)
    show_photo = models.BooleanField(default=False)
    show_details = models.BooleanField(default=False)
    identifying_marks = models.TextField(max_length=600, blank=True)
    microchip = models.CharField(max_length=40, blank=True)
    show_microchip = models.BooleanField(default=False)
    phone = models.CharField(max_length=30, blank=True)
    show_phone = models.BooleanField(default=False)
    accept_reports = models.BooleanField(default=True)
    missing = models.BooleanField(default=False)
    missing_since = models.DateField(null=True, blank=True)
    missing_area = models.CharField(max_length=150, blank=True)
    missing_comment = models.TextField(max_length=600, blank=True)
    reward = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                 validators=[MinValueValidator(0)])


class MedicalRecord(models.Model):
    class Kind(models.TextChoices):
        ALLERGY = "allergy", "Аллергия"
        CHRONIC = "chronic", "Хроническое заболевание"
        EXAM = "exam", "Осмотр"
        ANALYSIS = "analysis", "Анализы"
        PRESCRIPTION = "prescription", "Назначение врача"
        SURGERY = "surgery", "Операция"
        CERTIFICATE = "certificate", "Справка"
        DOCUMENT = "document", "Документ"
        NOTE = "note", "Заметка"

    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="medical_records")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=160)
    notes = models.TextField(max_length=3000, blank=True)
    document = models.FileField(upload_to="private_pet_records/%Y/%m/", blank=True)
    happened_on = models.DateField(null=True, blank=True)
    remind_on = models.DateField(null=True, blank=True)
    # Кто сделал запись: владелец или врач с доступом.
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class WeightRecord(models.Model):
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="weights")
    weight_kg = models.DecimalField(max_digits=5, decimal_places=2, validators=[MinValueValidator(0.01)])
    measured_on = models.DateField()

    class Meta:
        ordering = ["-measured_on", "-pk"]


class PetAccessGrant(models.Model):
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="access_grants")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()
    can_write = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("pet", "user"), name="unique_pet_access_grant")]


class FoundReport(models.Model):
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="found_reports")
    phone = models.CharField(max_length=30, blank=True)
    message = models.TextField(max_length=600, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    notified_at = models.DateTimeField(null=True)

    @property
    def map_link(self):
        return osm_link(self.latitude, self.longitude) if self.latitude is not None else ''


class PassportReportLimit(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    window_started = models.DateTimeField()
    count = models.PositiveIntegerField(default=0)
