from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from tapir.coop.models import ShareOwner
from tapir.core.tapir_email_builder_base import TapirEmailBuilderBase
from tapir.settings import EXPIRATION_SOON_WEEKS
from tapir.shifts.models import UserCapabilityValidity


class CapabilityExpiresEmailBuilder(TapirEmailBuilderBase):
    def __init__(self, validity: UserCapabilityValidity):
        super().__init__()
        self.validity = validity

    @classmethod
    def get_unique_id(cls) -> str:
        return "tapir.shifts.capability_expires"

    @classmethod
    def get_name(cls) -> str:
        return _("Qualification expires")

    @classmethod
    def get_description(cls) -> str:
        return _(
            "Sent to a member %(weeks)s weeks before their qualification is about to expire. "
            "Only if member currently has this Capability."
        ) % {"weeks": EXPIRATION_SOON_WEEKS}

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
            "capability": self.validity.capability,
            "end_date": self.validity.end_date,
            "url_member_manual": "https://wiki.supercoop.de/wiki/Qualification",
        }

    @classmethod
    def get_dummy_version(cls) -> TapirEmailBuilderBase | None:
        validity = UserCapabilityValidity.objects.filter(
            end_date__gt=timezone.now()
        ).first()
        if not validity:
            return None
        share_owner = (
            ShareOwner.objects.filter(user__isnull=False).order_by("?").first()
        )
        if not share_owner:
            return None
        mail = cls(validity=validity)
        mail.get_full_context(
            share_owner=share_owner,
            member_infos=share_owner.get_info(),
            tapir_user=share_owner.user,
        )
        return mail
