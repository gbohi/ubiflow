from django.db import transaction
from rest_framework import serializers

from demandes.models import TypeDemande

from .models import CompteurAbsence, MajorationCompteur, ParametresAbsence, TypeAbsence


class CategorieAbsenceSerializer(serializers.ModelSerializer):
    """Catégorie d'absence = type de demande de la famille « absence » (son circuit se règle dans Workflows)."""
    couleur = serializers.CharField(required=False, allow_blank=True, max_length=9)
    nombre_types = serializers.SerializerMethodField()
    circuit_publie = serializers.SerializerMethodField()

    class Meta:
        model = TypeDemande
        fields = ['id', 'code', 'libelle', 'description', 'icone', 'ordre', 'actif', 'prefixe_reference', 'couleur',
                  'nombre_types', 'nombre_types_demande', 'circuit_publie', 'annulation_demandeur']
        extra_kwargs = {'prefixe_reference': {'required': False}, 'annulation_demandeur': {'required': False}}

    def get_nombre_types(self, obj):
        return obj.types_absence.count()

    nombre_types_demande = serializers.SerializerMethodField()

    def get_nombre_types_demande(self, obj):
        return obj.types_absence.filter(actif=True, mode_saisie='demande').count()

    def get_circuit_publie(self, obj):
        from workflow import moteur
        v = moteur.version_publiee(obj)
        return {'id': v.pk, 'numero': v.numero} if v else None

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data['couleur'] = (obj.parametres or {}).get('couleur', '')
        return data

    def validate_code(self, v):
        v = (v or '').strip().upper()
        qs = TypeDemande.objects.filter(code=v)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('Ce code est déjà utilisé par un type de demande.')
        return v

    def _completer(self, attrs):
        couleur = attrs.pop('couleur', None)
        if couleur is not None:
            parametres = dict(getattr(self.instance, 'parametres', None) or {})
            parametres['couleur'] = couleur
            attrs['parametres'] = parametres
        return attrs

    def create(self, attrs):
        attrs = self._completer(attrs)
        attrs.setdefault('prefixe_reference', attrs['code'][:10])
        attrs.setdefault('annulation_demandeur', ['en_validation', 'a_corriger'])
        return TypeDemande.objects.create(famille='absence', avec_montant=False, paiement_fractionne_autorise=False,
                                          mode_cloture='automatique', **attrs)

    def update(self, instance, attrs):
        return super().update(instance, self._completer(attrs))


class TypeAbsenceSerializer(serializers.ModelSerializer):
    categorie_libelle = serializers.CharField(source='categorie.libelle', read_only=True)
    compteur_libelle = serializers.CharField(source='compteur.libelle', read_only=True, default='')
    type_piece_libelle = serializers.CharField(source='type_piece.libelle', read_only=True, default='')
    unite_libelle = serializers.CharField(source='get_unite_display', read_only=True)
    remuneration_libelle = serializers.CharField(source='get_remuneration_display', read_only=True)
    mode_duree_libelle = serializers.CharField(source='get_mode_duree_display', read_only=True)
    justificatif_libelle = serializers.CharField(source='get_justificatif_display', read_only=True)
    public_libelle = serializers.CharField(source='get_public_display', read_only=True)
    mode_saisie_libelle = serializers.CharField(source='get_mode_saisie_display', read_only=True)

    class Meta:
        model = TypeAbsence
        fields = '__all__'

    def validate_code(self, v):
        return (v or '').strip().lower()

    def validate_categorie(self, v):
        if v.famille != 'absence':
            raise serializers.ValidationError("Choisissez une catégorie d'absence.")
        return v

    def validate(self, attrs):
        get = lambda k: attrs.get(k, getattr(self.instance, k, None))
        if get('mode_duree') in ('plafond', 'fixe') and not get('duree'):
            raise serializers.ValidationError({'duree': 'Indiquez la durée (maximale ou accordée).'})
        if get('remuneration') == 'partielle' and get('taux_remuneration') is None:
            raise serializers.ValidationError({'taux_remuneration': 'Indiquez le pourcentage maintenu.'})
        if get('remuneration') != 'partielle':
            attrs['taux_remuneration'] = None
        if get('justificatif') == 'aucun':
            attrs['type_piece'] = None
        if not get('a_posteriori'):
            attrs['delai_a_posteriori_jours'] = None
        if get('mode_saisie') != 'constat':
            attrs['regularisable'] = False
        return attrs


class MajorationSerializer(serializers.ModelSerializer):
    class Meta:
        model = MajorationCompteur
        fields = ['anciennete_annees', 'jours']


class CompteurAbsenceSerializer(serializers.ModelSerializer):
    majorations = MajorationSerializer(many=True, required=False)
    mode_libelle = serializers.CharField(source='get_mode_display', read_only=True)
    periode_libelle = serializers.CharField(source='get_periode_display', read_only=True)
    unite_libelle = serializers.CharField(source='get_unite_display', read_only=True)
    types_libelles = serializers.SerializerMethodField()

    class Meta:
        model = CompteurAbsence
        fields = '__all__'

    def get_types_libelles(self, obj):
        return [t.libelle for t in obj.types.all()]

    def validate_code(self, v):
        return (v or '').strip().lower()

    def validate_mois_debut(self, v):
        if not 1 <= v <= 12:
            raise serializers.ValidationError('Mois entre 1 et 12.')
        return v

    @transaction.atomic
    def create(self, attrs):
        majorations = attrs.pop('majorations', [])
        c = CompteurAbsence.objects.create(**attrs)
        for m in majorations:
            MajorationCompteur.objects.create(compteur=c, **m)
        return c

    @transaction.atomic
    def update(self, instance, attrs):
        majorations = attrs.pop('majorations', None)
        instance = super().update(instance, attrs)
        if majorations is not None:
            instance.majorations.all().delete()
            for m in majorations:
                MajorationCompteur.objects.create(compteur=instance, **m)
        return instance


class ParametresAbsenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ParametresAbsence
        fields = ['module_actif', 'soldes_actifs', 'jours_ouvrables', 'jours_ouvres', 'demi_journees', 'responsabilites_rh', 'constat_par_n_plus_1',
                  'responsabilites_constat', 'calendrier_visibilite', 'calendrier_en_attente',
                  'relance_justificatif_jours', 'alerte_rh_justificatif', 'updated_at']

    def _jours(self, v):
        if not isinstance(v, list) or any(not isinstance(x, int) or not 0 <= x <= 6 for x in v):
            raise serializers.ValidationError('Jours de 0 (lundi) à 6 (dimanche).')
        if not v:
            raise serializers.ValidationError('Au moins un jour.')
        return sorted(set(v))

    validate_jours_ouvrables = _jours
    validate_jours_ouvres = _jours


class MouvementSerializer(serializers.Serializer):
    def to_representation(self, m):
        return {'id': m.pk, 'compteur': m.compteur.code, 'compteur_libelle': m.compteur.libelle,
                'periode': m.periode.isoformat(), 'date': m.date.isoformat(), 'nature': m.nature,
                'nature_libelle': m.get_nature_display(), 'jours': str(m.jours), 'motif': m.motif,
                'demande': m.demande_id, 'demande_reference': getattr(m.demande, 'reference', None),
                'auteur_nom': f"{m.auteur.prenom} {m.auteur.nom}".strip() if m.auteur else '',
                'cree_le': m.cree_le.isoformat()}
