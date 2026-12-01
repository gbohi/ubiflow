"""
Contrôle avant la connexion insensible à la casse : liste les matricules qui ne
diffèrent que par la casse (ex. « com10 » et « COM10 »). Ils doivent être fusionnés
ou renommés, sinon ni l'un ni l'autre ne pourra se connecter sans saisie exacte.

    python manage.py verifier_matricules
"""
from django.core.management.base import BaseCommand
from django.db.models import Count
from django.db.models.functions import Lower

from api.models import User


class Command(BaseCommand):
    help = 'Liste les matricules en double à la casse près.'

    def handle(self, *args, **options):
        doublons = (User.objects.annotate(m=Lower('username')).values('m').annotate(n=Count('id'))
                    .filter(n__gt=1).order_by('m'))
        if not doublons:
            self.stdout.write(self.style.SUCCESS('Aucun doublon : la connexion insensible à la casse peut être activée.'))
            return
        self.stdout.write(self.style.WARNING(f'{len(doublons)} matricule(s) en double à la casse près :'))
        for d in doublons:
            comptes = User.objects.filter(username__iexact=d['m']).order_by('id')
            self.stdout.write('  ' + ', '.join(f"{u.username} (id {u.pk}, {'actif' if u.is_active else 'inactif'})"
                                               for u in comptes))
