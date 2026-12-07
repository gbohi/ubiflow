from rest_framework import serializers

from django.utils.text import slugify

from .models import Distance, LigneCalcul, MoyenTransport, Pays, RubriqueFrais, Ville


class PaysSerializer(serializers.ModelSerializer):
    nb_villes = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Pays
        fields = '__all__'

    def validate_code_iso(self, v):
        v = (v or '').strip().upper()
        if len(v) != 2 or not v.isalpha():
            raise serializers.ValidationError('Code ISO sur 2 lettres (ex. CI, FR).')
        return v

    def validate_devise_usuelle(self, v):
        return (v or '').strip().upper()


class VilleSerializer(serializers.ModelSerializer):
    pays_libelle = serializers.ReadOnlyField(source='pays.libelle')
    pays_code = serializers.ReadOnlyField(source='pays.code_iso')

    class Meta:
        model = Ville
        fields = '__all__'
        validators = []

    def validate(self, attrs):
        libelle = attrs.get('libelle', getattr(self.instance, 'libelle', '')).strip()
        pays = attrs.get('pays', getattr(self.instance, 'pays', None))
        doublon = Ville.objects.filter(libelle__iexact=libelle, pays=pays)
        if self.instance is not None:
            doublon = doublon.exclude(pk=self.instance.pk)
        if doublon.exists():
            raise serializers.ValidationError({'libelle': 'Cette ville existe déjà pour ce pays.'})
        attrs['libelle'] = libelle
        return attrs


class DistanceSerializer(serializers.ModelSerializer):
    ville_a_libelle = serializers.ReadOnlyField(source='ville_a.libelle')
    ville_b_libelle = serializers.ReadOnlyField(source='ville_b.libelle')

    class Meta:
        model = Distance
        fields = '__all__'
        validators = []

    def validate(self, attrs):
        a = attrs.get('ville_a', getattr(self.instance, 'ville_a', None))
        b = attrs.get('ville_b', getattr(self.instance, 'ville_b', None))
        if a == b:
            raise serializers.ValidationError({'ville_b': 'Choisissez deux villes différentes.'})
        if a.pays_id != b.pays_id:
            raise serializers.ValidationError({'ville_b': 'Les distances concernent des villes du même pays.'})
        if attrs.get('km', getattr(self.instance, 'km', 0)) <= 0:
            raise serializers.ValidationError({'km': 'Distance positive attendue.'})
        existante = Distance.entre(a, b)
        if existante and (self.instance is None or existante.pk != self.instance.pk):
            raise serializers.ValidationError({'ville_b': 'La distance entre ces deux villes existe déjà.'})
        return attrs


class LigneCalculSerializer(serializers.ModelSerializer):
    rubrique_libelle = serializers.SerializerMethodField()

    class Meta:
        model = LigneCalcul
        exclude = ['demande']

    def get_rubrique_libelle(self, obj):
        from .calcul import libelle_rubrique
        return libelle_rubrique(obj.rubrique)


class _ParametrageCodeMixin:
    """Code technique dérivé du libellé à la création, puis figé (les demandes l'enregistrent)."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is not None:
            attrs.pop('code', None)
        else:
            code = slugify(attrs.get('code') or attrs.get('libelle') or '').replace('-', '_')[:30]
            if not code:
                raise serializers.ValidationError({'libelle': 'Le libellé est obligatoire.'})
            base, n = code, 2
            while self.Meta.model.objects.filter(code=code).exists():
                code = f"{base[:27]}_{n}"
                n += 1
            attrs['code'] = code
        return attrs


class RubriqueFraisSerializer(_ParametrageCodeMixin, serializers.ModelSerializer):
    mode_montant_libelle = serializers.CharField(source='get_mode_montant_display', read_only=True)
    missions_libelle = serializers.CharField(source='get_missions_display', read_only=True)
    classement_note_libelle = serializers.CharField(source='get_classement_note_display', read_only=True)
    rattachees_libelles = serializers.SerializerMethodField()
    tarif = serializers.SerializerMethodField()

    class Meta:
        model = RubriqueFrais
        fields = '__all__'
        extra_kwargs = {'code': {'required': False}}

    def get_rattachees_libelles(self, obj):
        return [r.libelle for r in obj.rattachees.all()]

    def get_tarif(self, obj):
        """Forfait en vigueur aujourd'hui (rubriques au forfait), pour l'affichage."""
        if obj.mode_montant == 'saisi':
            return None
        from django.utils import timezone
        from baremes import services
        return services.tarif_rubrique(obj, timezone.localdate())

    def validate_rattachees(self, rattachees):
        if self.instance is not None and any(r.pk == self.instance.pk for r in rattachees):
            raise serializers.ValidationError("Une rubrique ne peut pas être rattachée à elle-même.")
        return rattachees

    def validate(self, attrs):
        # Un montant saisi n'a pas de forfait à ajuster
        mode = attrs.get('mode_montant', getattr(self.instance, 'mode_montant', 'saisi'))
        if mode == 'saisi':
            attrs['ajustable'] = False
        return super().validate(attrs)


class MoyenTransportSerializer(_ParametrageCodeMixin, serializers.ModelSerializer):
    mode_calcul_libelle = serializers.CharField(source='get_mode_calcul_display', read_only=True)
    missions_libelle = serializers.CharField(source='get_missions_display', read_only=True)
    rattachees_libelles = serializers.SerializerMethodField()

    class Meta:
        model = MoyenTransport
        fields = '__all__'
        extra_kwargs = {'code': {'required': False}}

    def get_rattachees_libelles(self, obj):
        return [r.libelle for r in obj.rattachees.all()]
