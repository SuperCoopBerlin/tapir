import datetime
from unittest import mock

from django.core import mail
from django.core.management import call_command

from tapir.core.services.send_mail_service import SendMailService
from tapir.shifts.models import UserCapability
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    ShiftUserDataFactory,
    UserCapabilityFactory,
    UserCapabilityValidityFactory,
)
from tapir.utils.tests_utils import TapirFactoryTestBase, mock_timezone_now


class SendCapabilityExpiresReminderCommandTest(TapirFactoryTestBase):
    COMMAND_NAME = "send_capability_expires_mail"

    NOW = datetime.datetime(year=2026, month=2, day=1)

    def setUp(self):
        self.NOW = mock_timezone_now(self, self.NOW)

        self.today = self.NOW.date()

        self.capability_expiring_1 = CapabilityFactory(
            expiring=True, translations=["en"]
        )
        self.capability_expiring_2 = CapabilityFactory(
            expiring=True, translations=["en"]
        )
        self.capability_not_expiring_soon = CapabilityFactory(
            expiring=True, translations=["en"]
        )

        self.user_1_data = ShiftUserDataFactory()
        self.user_1 = self.user_1_data.user
        self.user_2_data = ShiftUserDataFactory()
        self.user_2 = self.user_2_data.user

    def _create_capability_ending_in(self, shift_user_data, capability, days):
        UserCapabilityFactory(
            shift_user_data=shift_user_data,
            capability=capability,
        )
        validityperiod = UserCapabilityValidityFactory.create(
            shift_user_data=shift_user_data,
            capability=capability,
            start_date=self.today - datetime.timedelta(days=30),
            end_date=self.today + datetime.timedelta(days=days),
        )
        return validityperiod

    def _get_capability_name(self, capability):
        return capability.get_current_translation().name

    def test_commandSendReminder_capabilityExpiresInWindow_mailSent(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(1, len(mail.outbox))
        self.assertEqual([self.user_1.email], mail.outbox[0].to)

    def test_commandSendReminder_mailContainsCapabilityName(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )

        call_command(self.COMMAND_NAME)

        mail_content = mail.outbox[0].body
        self.assertIn(
            self._get_capability_name(self.capability_expiring_1),
            mail_content,
        )

    def test_commandSendReminder_multipleCapabilitiesExpire_oneMailPerUser(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_2, days=56
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(2, len(mail.outbox))

    def test_commandSendReminder_multipleCapabilitiesExpire_eachMailContainsOnlyOwnCapabilities(
        self,
    ):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )
        self._create_capability_ending_in(
            self.user_2_data, self.capability_expiring_2, days=56
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(2, len(mail.outbox))

        mails_by_recipient = {tuple(m.to): m.body for m in mail.outbox}
        body_user_1 = mails_by_recipient[(self.user_1.email,)]
        body_user_2 = mails_by_recipient[(self.user_2.email,)]

        self.assertIn(
            self._get_capability_name(self.capability_expiring_1), body_user_1
        )
        self.assertNotIn(
            self._get_capability_name(self.capability_expiring_2), body_user_1
        )

        self.assertIn(
            self._get_capability_name(self.capability_expiring_2), body_user_2
        )
        self.assertNotIn(
            self._get_capability_name(self.capability_expiring_1), body_user_2
        )

    def test_commandSendReminder_capabilityExpiresFarInFuture_noMailSent(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=200
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(0, len(mail.outbox))

    def test_commandSendReminder_capabilityAlreadyExpired_noMailSent(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=-10
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(0, len(mail.outbox))

    def test_commandSendReminder_capabilityRemovedButValidityStillExists_mailSent(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )

        call_command(self.COMMAND_NAME)
        self.assertEqual(1, len(mail.outbox))

        UserCapability.objects.filter(
            shift_user_data=self.user_1_data, capability=self.capability_expiring_1
        ).delete()
        call_command(self.COMMAND_NAME)
        self.assertEqual(1, len(mail.outbox))

    def test_commandSendReminder_revokedCapability_mailSent(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )
        UserCapability.objects.filter(
            shift_user_data=self.user_1_data, capability=self.capability_expiring_1
        ).delete()

        with mock.patch.object(SendMailService, "send_to_tapir_user") as send_mail:
            call_command(self.COMMAND_NAME)

        send_mail.assert_not_called()
        self.assertEqual(0, len(mail.outbox))

    def test_commandSendReminder_gapToNextValidityPeriod_mailSent(self):
        VALIDY_DAYS_END = 14
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=VALIDY_DAYS_END
        )

        # create period with gap between start-date and end-date of current
        start_date_next_period = self.today + datetime.timedelta(days=VALIDY_DAYS_END)
        UserCapabilityValidityFactory.create(
            shift_user_data=self.user_1_data,
            capability=self.capability_expiring_1,
            start_date=start_date_next_period,
            end_date=start_date_next_period + datetime.timedelta(days=VALIDY_DAYS_END),
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(1, len(mail.outbox))
        self.assertEqual([self.user_1.email], mail.outbox[0].to)

    def test_commandSendReminder_noGapToNextValidityPeriod_noMailSent(self):
        VALIDY_DAYS_END = 14
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=VALIDY_DAYS_END
        )

        # create period without gap between start-date and end-date of current
        start_date_next_period = self.today + datetime.timedelta(
            days=VALIDY_DAYS_END + 1
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=self.user_1_data,
            capability=self.capability_expiring_1,
            start_date=start_date_next_period,
            end_date=start_date_next_period + datetime.timedelta(days=200),
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(0, len(mail.outbox))

    def test_commandSendReminder_setsReminderSentAt(self):
        validityperiod = self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )

        call_command(self.COMMAND_NAME)

        validityperiod.refresh_from_db()
        self.assertIsNotNone(validityperiod.reminder_sent_at)
        self.assertEqual(1, len(mail.outbox))

    def test_commandSendReminder_doesNotSendDuplicateReminder_mailNotSentTwice(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )

        call_command(self.COMMAND_NAME)
        self.assertEqual(1, len(mail.outbox))

        call_command(self.COMMAND_NAME)
        self.assertEqual(1, len(mail.outbox))

    def test_commandSendReminder_skipsValidityPeriodAlreadyReminded_mailNotSent(self):
        validityperiod = self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=56
        )
        validityperiod.reminder_sent_at = self.NOW - datetime.timedelta(days=1)
        validityperiod.save(update_fields=["reminder_sent_at"])

        call_command(self.COMMAND_NAME)

        self.assertEqual([], mail.outbox)

    def test_commandSendReminder_parallelCapabilities_bothMailsSent(self):
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=20
        )
        self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_2, days=14
        )

        call_command(self.COMMAND_NAME)

        self.assertEqual(2, len(mail.outbox))

        bodies = [email.body for email in mail.outbox]

        name_1 = self._get_capability_name(self.capability_expiring_1)
        name_2 = self._get_capability_name(self.capability_expiring_2)

        for body in bodies:
            names_in_body = [name for name in (name_1, name_2) if name in body]
            self.assertEqual(1, len(names_in_body))

        self.assertEqual(1, sum(name_1 in body for body in bodies))
        self.assertEqual(1, sum(name_2 in body for body in bodies))

    def test_commandSendReminder_parallelCapabiltiesButOneWasSentAlready_onlyOneMailSent(
        self,
    ):
        validityperiod_1 = self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_1, days=20
        )
        validityperiod_2 = self._create_capability_ending_in(
            self.user_1_data, self.capability_expiring_2, days=14
        )
        validityperiod_1.reminder_sent_at = self.NOW - datetime.timedelta(days=1)
        validityperiod_1.save(update_fields=["reminder_sent_at"])

        call_command(self.COMMAND_NAME)

        self.assertEqual(1, len(mail.outbox))

        body = mail.outbox[0].body
        self.assertIn(self._get_capability_name(self.capability_expiring_2), body)
        self.assertNotIn(self._get_capability_name(self.capability_expiring_1), body)

        validityperiod_1.refresh_from_db()
        validityperiod_2.refresh_from_db()

        self.assertIsNotNone(validityperiod_1.reminder_sent_at)
        self.assertIsNotNone(validityperiod_2.reminder_sent_at)
