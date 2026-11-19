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


class UserAnonymizationService:
    CLEARED_FIELDS = {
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
        "co_purchaser": "",
        "co_purchaser_mail": "",
        "co_purchaser_2": "",
        "co_purchaser_2_mail": "",
        "allows_purchase_tracking": False,
        "last_login": None,
    }

    def __init__(self, user: TapirUser):
        self.user = user

    def anonymize(self):
        if self.user.is_anonymized:
            return

        # store dn before deleting
        old_dn = self.user.build_ldap_dn()
        has_ldap_entry = self.user.get_ldap_user() is not None

        with transaction.atomic():
            self._anonymize_database()
            if has_ldap_entry:
                transaction.on_commit(lambda: self._delete_ldap_entry(old_dn))

        self.user.refresh_from_db()
        share_owner = ShareOwner.objects.filter(user=self.user).first()
        if share_owner is not None:
            ShareOwnerAnonymizationService(share_owner).anonymize()
        LogEntry.objects.filter(user=self.user).delete()
        self.user.ldap_user = None

    def _anonymize_database(self):
        user = self.user
        user.groups.clear()
        user.user_permissions.clear()

        type(user).objects.filter(pk=user.pk).update(
            username=f"deleted_{user.pk}",
            password=make_password(None),
            is_active=False,
            anonymized_at=timezone.now(),
            **self.CLEARED_FIELDS,
        )

    def _delete_ldap_entry(self, dn):
        connection = get_admin_ldap_connection()
        try:
            connection.delete_s(dn)
        except ldap.NO_SUCH_OBJECT:
            logger.info("LDAP-entry %s does not exist.", dn)
        except ldap.LDAPError:
            logger.exception("LDAP entry %s could not be deleted.", dn)


class ShareOwnerAnonymizationService:
    CLEARED_FIELDS = {
        "company_name": "",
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

    def __init__(self, share_owner: ShareOwner):
        self.share_owner = share_owner

    def anonymize(self):
        share_owner = self.share_owner
        if getattr(share_owner, "anonymized_at", None):
            return

        with transaction.atomic():
            if share_owner.user_id is not None:
                UserAnonymizationService(share_owner.user).anonymize()

            type(share_owner).objects.filter(pk=share_owner.pk).update(
                **self.CLEARED_FIELDS,
                anonymized_at=timezone.now(),
            )

        share_owner.refresh_from_db()
