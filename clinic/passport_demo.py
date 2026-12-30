from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from .models import Appointment, MedicalRecord, Pet, PetPrivacySettings


DEMO_PETS = {
    "Мурка": "Полосатая кошка со светлой грудкой. К незнакомым подходит осторожно.",
    "Бруно": "Рыжий пёс с белой полосой на мордочке и висячими ушами.",
    "Луна": "Чёрно-белая кошка с белой грудкой. Предпочитает тихие места.",
}
DEMO_FAMILY = "clinic-family@example.invalid"


def demo_pets():
    return Pet.objects.filter(owner__email=DEMO_FAMILY, owner__is_active=False,
                              name__in=[name + " · демо" for name in DEMO_PETS])


def seed_demo_passports():
    for pet in demo_pets():
        name = pet.name.removesuffix(" · демо")
        defaults = {
            "published": True,
            "show_photo": True,
            "show_details": True,
            "identifying_marks": DEMO_PETS[name],
            "accept_reports": False,
        }
        if name == "Луна":
            defaults.update(missing=True, missing_since=timezone.localdate() - timedelta(days=1),
                            missing_area="Сино", missing_comment="Демонстрация режима «Пропал».")
        PetPrivacySettings.objects.get_or_create(pet=pet, defaults=defaults)
        MedicalRecord.objects.get_or_create(pet=pet, kind=MedicalRecord.Kind.NOTE,
                                            title="Плановый осмотр", defaults={
                                                "notes": "Демонстрационная запись. Проверены вес, зубы и шерсть.",
                                            })


def demo_passport_cards(*, include_summary=False):
    chips = {"Бруно": "DEMO-001", "Луна": "DEMO-002", "Мурка": "DEMO-003"}
    for pet in demo_pets().filter(privacy__published=True).select_related("privacy").order_by("name"):
        name = pet.name.removesuffix(" · демо")

        card = {
            "name": name,
            "url": reverse("pet-passport-page", args=[pet.public_slug]),
            "photo": reverse("pet-passport-photo", args=[pet.public_slug]) if pet.privacy.show_photo and pet.photo else None,
        }
        if include_summary:
            pet_visits = pet.appointments.filter(status=Appointment.Status.COMPLETED).order_by("-appointment_date")
            card.update(species=pet.get_species_display(), breed=pet.breed, age_months=pet.age_months,
                        vaccination="recorded" if pet.vaccinations.exists() else "unknown",
                        last_visit=pet_visits.values_list("appointment_date", flat=True).first(),
                        microchip=chips[name])
        yield card
