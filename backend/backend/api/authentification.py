"""
Connexion par matricule insensible à la casse : « com10 », « COM10 » et « Com10 »
désignent le même compte. Utilisé par la connexion JWT et par l'administration Django.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


def compte_par_matricule(saisi, **filtres):
    """Compte dont le matricule correspond sans tenir compte de la casse (correspondance exacte prioritaire)."""
    saisi = str(saisi or '').strip()
    if not saisi:
        return None
    comptes = list(get_user_model()._default_manager.filter(username__iexact=saisi, **filtres)[:5])
    if len(comptes) == 1:
        return comptes[0]
    return next((u for u in comptes if u.username == saisi), None)


def matricule_canonique(saisi):
    """Matricule tel qu'enregistré (sinon la saisie en majuscules) : clé stable pour les codes et limites."""
    compte = compte_par_matricule(saisi)
    return compte.username if compte else str(saisi or '').strip().upper()


class MatriculeInsensibleCasse(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None
        user = compte_par_matricule(username)
        if user is None:
            # Même coût qu'un vrai contrôle : ne révèle pas l'existence du matricule par le temps de réponse
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
