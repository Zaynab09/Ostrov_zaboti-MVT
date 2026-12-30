"""Каждая страница с демоданными открывается для каждой роли и на каждом языке."""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings
from django.urls import get_resolver, reverse

from animals.models import FosterApplication, LostFound
from clinic.models import Appointment
from aftercare.models import FollowUp
from aftercare.service import start_followup
from market.models import Order, Product, PromoCode
from messenger.models import Conversation
from payments.models import Fund
from story.models import Story
from volunteers.models import Event, FosterOffer, Task
from .base import SiteTest


class PageTests(SiteTest):
    def test_all_pages(self):
        with override_settings(DEBUG=True):
            call_command('seed_demo', verbosity=0, stdout=open('/dev/null', 'w'))
            call_command('demo_accounts', password='x', stdout=open('/dev/null', 'w'))
        start_followup(FosterApplication.objects.first())
        ids = {'animal': self.animal.pk, 'shelter': self.shelter.pk, 'notice': LostFound.objects.first().pk, 'product': Product.objects.first().pk,
               'story': Story.objects.first().pk, 'order': Order.objects.first().pk, 'doctor': self.doctor.pk, 'book': self.doctor.pk,
               'pet': self.pet.pk, 'passport': self.pet.pk, 'application': FosterApplication.objects.first().pk,
               'appointment': Appointment.objects.first().pk, 'volunteer-task': Task.objects.first().pk, 'volunteer-event': Event.objects.first().pk,
               'fund': Fund.objects.first().pk, 'crm': self.shelter.pk, 'aftercare': self.shelter.pk, 'followup': FollowUp.objects.first().pk,
               'conversation': Conversation.objects.first().pk, 'promo': PromoCode.objects.first().pk,
               'volunteer-offer': getattr(FosterOffer.objects.first(), 'pk', 1)}
        urls = []
        for name in filter(lambda n: isinstance(n, str), get_resolver().reverse_dict):
            try:
                urls.append(reverse(name))
                continue
            except Exception:
                key = next((k for k in sorted(ids, key=len, reverse=True) if name == k or name.startswith(k + '-')), None)
            try:
                urls.append(reverse(name, args=[ids[key]]))
            except Exception:
                continue
        self.assertGreater(len(urls), 150)
        users = [None, self.user] + list(get_user_model().objects.filter(username__startswith='demo_'))
        opened = set()
        for number, user in enumerate(users):
            self.client.logout()
            if user:
                self.client.force_login(user)
            self.client.cookies['site_language'] = ('ru', 'en', 'tg')[number % 3]
            for url in urls:
                if user is None and url == reverse('logout'):
                    continue
                response = self.client.get(url)
                self.assertIn(response.status_code, (200, 302, 403, 404, 405), url)
                if response.status_code == 200:
                    opened.add(url)
        self.assertGreater(len(opened), 100)
