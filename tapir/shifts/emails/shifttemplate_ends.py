from django.utils.translation import gettext_lazy as _

from tapir import settings
from tapir.coop.models import ShareOwner
from tapir.core.mail_option import MailOption
from tapir.core.tapir_email_builder_base import TapirEmailBuilderBase
from tapir.shifts.models import ShiftTemplate


class ShiftTemplateEndMail(TapirEmailBuilderBase):
    option = MailOption.OPTIONAL_ENABLED

    def __init__(self, shifttemplate, cancellation_reason):
        super().__init__()
        self.shifttemplate = shifttemplate
        self.cancellation_reason = cancellation_reason

    @classmethod
    def get_unique_id(cls) -> str:
        return "tapir.shifts.shifttemplate_ends"

    @classmethod
    def get_name(cls) -> str:
        return _("ABCD-Shift will end")

    @classmethod
    def get_description(cls) -> str:
        return _(
            "Sent to a member when an end date has been set on an ABCD-Shift they are registered to."
        )

    def get_subject_templates(self) -> list:
        return [
            "shifts/email/shifttemplate_ends.subject.html",
        ]

    def get_body_templates(self) -> list:
        return [
            "shifts/email/shifttemplate_ends.body.html",
        ]

    def get_extra_context(self) -> dict:
        return {
            "shifttemplate": self.shifttemplate,
            "contact_email_address": settings.EMAIL_ADDRESS_MEMBER_OFFICE,
            "cancellation_reason": self.cancellation_reason,
        }

    @classmethod
    def get_dummy_version(cls) -> TapirEmailBuilderBase | None:
        share_owner = (
            ShareOwner.objects.filter(user__isnull=False).order_by("?").first()
        )
        shifttemplate = ShiftTemplate.objects.order_by("?").first()
        if not shifttemplate or not share_owner:
            return None

        mail = cls(shifttemplate=shifttemplate, cancellation_reason="not needed")
        mail.get_full_context(
            share_owner=share_owner,
            member_infos=share_owner.get_info(),
            tapir_user=share_owner.user,
        )
        return mail
