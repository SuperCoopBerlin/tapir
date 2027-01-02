from altcha_django.contrib.rest_framework import AltchaField
from django_countries.serializer_fields import CountryField
from rest_framework import serializers

from tapir.accounts.models import TapirUser
from tapir.utils.models import PREFERRED_LANGUAGES


class TapirUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = TapirUser
        fields = "__all__"

    country = serializers.CharField()


class MemberRegistrationRequestSerializer(serializers.Serializer):
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    is_company = serializers.BooleanField()
    is_investing = serializers.BooleanField()
    num_shares = serializers.IntegerField()
    ratenzahlung = serializers.BooleanField()
    company_name = serializers.CharField(required=False)
    usage_name = serializers.CharField(required=False, allow_blank=True)
    pronouns = serializers.CharField(required=False, allow_blank=True)
    birthdate = serializers.DateField()
    preferred_language = serializers.ChoiceField(
        required=True, choices=PREFERRED_LANGUAGES
    )
    street = serializers.CharField()
    city = serializers.CharField()
    postcode = serializers.CharField()
    country = CountryField()
    email = serializers.EmailField()
    phone = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    altcha = AltchaField()
