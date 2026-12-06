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


class ShareownerDeletedLogEntry(LogEntry):
    template_name = "coop/log/shareowner_anonymized_log_entry.html"

    def populate(self, actor: TapirUser, share_owner):
        self.date_of_anonymization = timezone.localdate()
        return super().populate_base(actor=actor, share_owner=share_owner)


class AnonymizationService:

    def __init__(self, person: TapirUser | ShareOwner):
        self.person = person.get_info()

    def anonymize(self):
        if self.person.is_anonymized:
            return

        if isinstance(self.person, ShareOwner):
            ShareOwnerAnonymizationService(self.person).anonymize()
        elif isinstance(self.person, TapirUser):
            UserAnonymizationService(self.person).anonymize()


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


class BaseAnonymizationService:
    CLEARED_FIELDS: dict = {}

    def __init__(self, instance):
        self.instance = instance

    def is_already_anonymized(self) -> bool:
        return bool(getattr(self.instance, "anonymized_at", None))

    def get_update_fields(self) -> dict:
        return {**self.CLEARED_FIELDS, "anonymized_at": timezone.now()}

    # Hooks für Unterklassen
    def before_anonymize(self):
        pass

    def after_anonymize(self):
        pass

    def anonymize(self):
        if self.is_already_anonymized():
            return

        with transaction.atomic():
            self.before_anonymize()
            type(self.instance).objects.filter(pk=self.instance.pk).update(
                **self.get_update_fields()
            )

        self.instance.refresh_from_db()
        self.after_anonymize()


class ShareOwnerAnonymizationService(BaseAnonymizationService):
    CLEARED_FIELDS = {
        **PERSONAL_FIELDS,
        "company_name": "",
    }


class UserAnonymizationService(BaseAnonymizationService):
    CLEARED_FIELDS = {
        **PERSONAL_FIELDS,
        "co_purchaser": "",
        "co_purchaser_mail": "",
        "co_purchaser_2": "",
        "co_purchaser_2_mail": "",
        "allows_purchase_tracking": False,
        "last_login": None,
    }

    def is_already_anonymized(self) -> bool:
        return self.instance.is_anonymized

    def get_update_fields(self) -> dict:
        return {
            **super().get_update_fields(),
            "username": f"deleted_{self.instance.pk}",
            "password": make_password(None),
            "is_active": False,
        }

    def before_anonymize(self):
        user = self.instance
        # DN und LDAP-Status müssen vor dem Umbenennen (username) ermittelt werden
        self._old_dn = user.build_ldap_dn()
        ldap_user = user.get_ldap_user()

        if ldap_user is not None:
            transaction.on_commit(lambda: self._delete_ldap_entry(self._old_dn))

    def after_anonymize(self):
        user = self.instance
        share_owner = ShareOwner.objects.filter(user=user).first()
        if share_owner is not None:
            ShareOwnerAnonymizationService(share_owner).anonymize()
        LogEntry.objects.filter(user=user).delete()
        user.ldap_user = None

    def _delete_ldap_entry(self, dn):
        connection = get_admin_ldap_connection()
        try:
            connection.delete_s(dn)
        except ldap.NO_SUCH_OBJECT:
            logger.info("LDAP-entry %s does not exist.", dn)
        except ldap.LDAPError:
            logger.exception("LDAP entry %s could not be deleted.", dn)
