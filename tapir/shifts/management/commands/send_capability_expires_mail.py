import time
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from tapir.core.services.send_mail_service import SendMailService
from tapir.settings import EXPIRATION_SOON_WEEKS
from tapir.shifts.emails.capability_expires_email import CapabilityExpiresEmailBuilder
from tapir.shifts.models import UserCapability, UserCapabilityValidity


class Command(BaseCommand):
    help = "Sends reminders that a qualification will expire"

    def handle(self, *args, **options):
        today = timezone.localdate()
        limit = today + timedelta(weeks=EXPIRATION_SOON_WEEKS)

        capabilities = UserCapability.objects.with_actual_end_date().filter(
            actual_end_date__gte=today,
            actual_end_date__lte=limit,
        )

        for capability in capabilities:
            validity = (
                UserCapabilityValidity.objects.currently_valid()
                .filter(
                    shift_user_data_id=capability.shift_user_data_id,
                    capability_id=capability.capability_id,
                    reminder_sent_at__isnull=True,
                )
                .first()
            )
            if validity is not None:
                self.send_capability_expires_reminder_user(validity)

    @staticmethod
    def send_capability_expires_reminder_user(validity: UserCapabilityValidity):

        with transaction.atomic():
            email_builder = CapabilityExpiresEmailBuilder(validity=validity)
            user = validity.shift_user_data.user
            SendMailService.send_to_tapir_user(
                actor=None, recipient=user, email_builder=email_builder
            )
            validity.reminder_sent_at = timezone.now()
            validity.save(update_fields=["reminder_sent_at"])

        time.sleep(0.1)
