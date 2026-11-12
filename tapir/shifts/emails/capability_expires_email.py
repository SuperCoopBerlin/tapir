from django.utils.translation import gettext_lazy as _

from tapir.coop.models import ShareOwner
from tapir.core.tapir_email_builder_base import TapirEmailBuilderBase
from tapir.shifts.models import UserCapability
from tapir.shifts.services.usercapability import UserCapabilityService


class CapabilityExpiresEmailBuilder(TapirEmailBuilderBase):
    def __init__(self, usercapability: UserCapability):
        super().__init__()
        self.usercapability = usercapability

    @classmethod
    def get_unique_id(cls) -> str:
        return "tapir.shifts.capability_expires"

    @classmethod
    def get_name(cls) -> str:
        return _("Qualification expires")

    @classmethod
    def get_description(cls) -> str:
        return _(
            "Sent to a member 8 weeks before their qualificiation is about to expire"
        )

    def get_subject_templates(self) -> list:
        return [
            "shifts/email/capability_expires.subject.html",
        ]

    def get_body_templates(self) -> list:
        return [
            "shifts/email/capability_expires.body.html",
        ]

    def get_extra_context(self) -> dict:
        return {
            "capability": self.usercapability.capability,
            "end_date": UserCapabilityService.get_effective_end_date(
                self.usercapability
            ),
            "url_member_manual": "https://wiki.supercoop.de/wiki/Qualification",
        }

    @classmethod
    def get_dummy_version(cls) -> TapirEmailBuilderBase | None:
        capability = UserCapability.objects.first()
        if not capability:
            return None
        share_owner = (
            ShareOwner.objects.filter(user__isnull=False).order_by("?").first()
        )
        if not share_owner:
            return None
        mail = cls(usercapability=capability)
        mail.get_full_context(
            share_owner=share_owner,
            member_infos=share_owner.get_info(),
            tapir_user=share_owner.user,
        )
        return mail
