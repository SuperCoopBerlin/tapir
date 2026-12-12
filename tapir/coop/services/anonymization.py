import logging

import ldap
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone

from tapir.accounts.models import TapirUser
from tapir.coop.models import ShareOwner
from tapir.log.models import LogEntry
from tapir.utils.shortcuts import get_admin_ldap_connection

logger = logging.getLogger(__name__)


PERSONAL_FIELDS = {
    "first_name": "",
    "last_name": "",
    "email": "",
    "usage_name": "",
    "pronouns": "",
    "phone_number": "",
    "birthdate": None,
    "street": "",
    "street_2": "",
    "postcode": "",
    "city": "",
    "country": "",
}


class AnonymizationService:
    @classmethod
    def anonymize(cls, person: TapirUser | ShareOwner):
        person = person.get_info()
        if person.is_anonymized:
            return

        if isinstance(person, ShareOwner):
            cls.anonymize_share_owner(person)
        elif isinstance(person, TapirUser):
            cls.anonymize_user(person)
        else:
            raise ValueError("Type of person not known")

    @staticmethod
    @transaction.atomic
    def anonymize_share_owner(share_owner: ShareOwner):
        ShareOwner.objects.filter(pk=share_owner.pk).update(
            **PERSONAL_FIELDS,
            company_name="",
            anonymized_at=timezone.now(),
        )
        share_owner.refresh_from_db()

    @classmethod
    @transaction.atomic
    def anonymize_user(cls, user: TapirUser):
        if user.get_ldap_user() is not None:
            dn = user.build_ldap_dn()
            transaction.on_commit(lambda: cls._delete_ldap_entry(dn))

        TapirUser.objects.filter(pk=user.pk).update(
            **PERSONAL_FIELDS,
            co_purchaser="",
            co_purchaser_mail="",
            co_purchaser_2="",
            co_purchaser_2_mail="",
            allows_purchase_tracking=False,
            last_login=None,
            username=f"deleted_{user.pk}",
            password=make_password(None),
            is_active=False,
            anonymized_at=timezone.now(),
        )

        share_owner = user.share_owner
        if share_owner is not None:
            cls.anonymize_share_owner(share_owner)
        LogEntry.objects.filter(user=user).delete()

        user.refresh_from_db()
        user.ldap_user = None

    @staticmethod
    def _delete_ldap_entry(dn: str):
        connection = get_admin_ldap_connection()
        try:
            connection.delete_s(dn)
        except ldap.NO_SUCH_OBJECT:
            logger.info("LDAP-entry %s does not exist.", dn)
        except ldap.LDAPError:
            logger.exception("LDAP entry %s could not be deleted.", dn)
