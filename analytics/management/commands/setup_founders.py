from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from core.models import User, Store
from analytics.models import FounderSeat


class Command(BaseCommand):
    help = 'Provision Founder accounts. Activate privately with changepassword.'

    @transaction.atomic
    def handle(self, **options):
        for name in ('Faris','Dije','Bimo'):
            if FounderSeat.objects.filter(pk=name).exists():
                continue
            username = name.lower()
            if User.objects.filter(username__iexact=username).exists():
                username = 'founder_'+username
            if User.objects.filter(username__iexact=username).exists():
                raise CommandError('Username sudah dipakai: '+username)
            user = User.objects.create_user(username=username,first_name=name,
                role='admin',store=Store.objects.order_by('pk').first(),password=None)
            FounderSeat.objects.create(name=name,user=user)
            self.stdout.write('Aktifkan dengan changepassword '+user.username)
