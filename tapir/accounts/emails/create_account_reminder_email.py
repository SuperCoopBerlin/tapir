from django.utils.translation import gettext_lazy as _

from tapir import settings
from tapir.coop.config import URL_MEMBER_MANUAL
from tapir.coop.models import ShareOwner
from tapir.core.tapir_email_builder_base import TapirEmailBuilderBase


class CreateAccountReminderEmailBuilder(TapirEmailBuilderBase):
    def __init__(self, share_owner: ShareOwner):
        super().__init__()
        self.share_owner = share_owner

    @classmethod
    def get_unique_id(cls) -> str:
        return "tapir.accounts.create_account_reminder"

    @classmethod
    def get_name(cls) -> str:
        return _("Create account reminder")

    def get_extra_context(self) -> dict:
        return {
            "coop_street": settings.COOP_STREET,
            "coop_place": settings.COOP_PLACE,
            "url_member_manual": URL_MEMBER_MANUAL,
            "EMAIL_ADDRESS_MEMBER_OFFICE": settings.EMAIL_ADDRESS_MEMBER_OFFICE,
        }

    @classmethod
    def get_description(cls) -> str:
        return _(
            "Sent to active member if they haven't created the account 1 month after becoming member."
        )

    def get_subject_templates(self) -> list:
        return [
            "accounts/email/create_account_reminder.subject.html",
        ]

    def get_body_templates(self) -> list:
        return [
            "accounts/email/create_account_reminder.body.html",
        ]

    @classmethod
    def get_dummy_version(cls) -> TapirEmailBuilderBase | None:
        share_owner = ShareOwner.objects.filter(user__isnull=True).order_by("?").first()
        if not share_owner:
            return None
        mail = cls(share_owner=share_owner)
        mail.get_full_context(
            share_owner=share_owner,
            member_infos=share_owner.get_info(),
            tapir_user=share_owner.user,
        )
        return mail

    @staticmethod
    def include_email_body_in_log_entry():
        return True
