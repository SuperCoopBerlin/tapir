import datetime

from django.core import mail
from django.urls import reverse
from django.utils import timezone

from tapir.accounts.tests.factories.factories import TapirUserFactory
from tapir.shifts.emails.shifttemplate_ends import ShiftTemplateEndMail
from tapir.shifts.models import ShiftAttendance
from tapir.shifts.tests.factories import ShiftTemplateFactory
from tapir.shifts.tests.utils import register_user_to_shift_template
from tapir.utils.tests_utils import TapirEmailTestMixin, TapirFactoryTestBase


class TestShiftTemplateEndView(TapirFactoryTestBase, TapirEmailTestMixin):

    def setUp(self):
        super().setUp()
        self.shift_template = ShiftTemplateFactory.create(
            start_date=timezone.now().date(), weekday=0
        )
        self.url = reverse(
            "shifts:shift_template_set_end_date", kwargs={"pk": self.shift_template.pk}
        )

    def test_shiftTemplateSetEndDateView_setEndDate_endDateSet(self):
        self.login_as_employee()
        end_date = timezone.now().date() + datetime.timedelta(days=14)
        cancellation_reason = "Shift Template ended"

        response = self.client.post(
            self.url,
            {
                "end_date": end_date.strftime("%Y-%m-%d"),
                "cancellation_reason": cancellation_reason,
            },
        )
        self.assertRedirects(
            response,
            reverse(
                "shifts:shift_template_detail", kwargs={"pk": self.shift_template.pk}
            ),
        )
        self.shift_template.refresh_from_db()
        self.assertEqual(self.shift_template.end_date, end_date)

    def test_shiftTemplateSetEndDateView_setEndDateInBetween_futureShiftsAfterEndDateAreCancelled(
        self,
    ):
        self.login_as_employee()

        user = TapirUserFactory.create(is_in_member_office=False)
        register_user_to_shift_template(self.client, user, self.shift_template)

        today = timezone.now().date()
        shift_1 = self.shift_template.create_shift_if_necessary(
            today + datetime.timedelta(days=7)
        )
        shift_2 = self.shift_template.create_shift_if_necessary(
            today + datetime.timedelta(days=14)
        )
        shift_3 = self.shift_template.create_shift_if_necessary(
            today + datetime.timedelta(days=21)
        )

        end_date = today + datetime.timedelta(days=14)
        cancellation_reason = "Shift Template ended"

        self.client.post(
            self.url,
            {
                "end_date": end_date.strftime("%Y-%m-%d"),
                "cancellation_reason": cancellation_reason,
            },
        )

        self.shift_template.refresh_from_db()
        shift_1.refresh_from_db()
        shift_2.refresh_from_db()
        shift_3.refresh_from_db()

        self.assertEqual(self.shift_template.end_date, end_date)

        self.assertFalse(shift_1.cancelled)
        self.assertFalse(shift_2.cancelled)

        self.assertTrue(shift_3.cancelled)
        self.assertEqual(shift_3.cancelled_reason, cancellation_reason)

    def test_shiftTemplateSetEndDateView_setEndDateAfterAllShifts_noShiftIsCancelled(
        self,
    ):
        self.login_as_employee()
        today = timezone.now().date()
        end_date = today + datetime.timedelta(days=365)
        cancellation_reason = "Shift Template ended"
        shift = self.shift_template.create_shift_if_necessary(
            today + datetime.timedelta(days=7)
        )

        self.client.post(
            self.url,
            {
                "end_date": end_date.strftime("%Y-%m-%d"),
                "cancellation_reason": cancellation_reason,
            },
        )

        self.shift_template.refresh_from_db()
        shift.refresh_from_db()
        self.assertEqual(self.shift_template.end_date, end_date)

        self.assertFalse(shift.cancelled)

    def test_shiftTemplateSetEndDateView_endDateBeforeStartDate_showsValidationError(
        self,
    ):
        self.login_as_employee()

        end_date = self.shift_template.start_date - datetime.timedelta(days=7)

        response = self.client.post(
            self.url,
            {
                "end_date": end_date.strftime("%Y-%m-%d"),
                "cancellation_reason": "Test",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("end_date", response.context["form"].errors)

        self.shift_template.refresh_from_db()
        self.assertIsNone(self.shift_template.end_date)

    def test_shiftTemplateSetEndDateView_someShiftsGetCancelled_shiftBalanceShouldBeSame(
        self,
    ):
        self.login_as_employee()

        user = TapirUserFactory.create(is_in_member_office=False)
        register_user_to_shift_template(self.client, user, self.shift_template)
        shift_1 = self.shift_template.create_shift_if_necessary(
            timezone.now().date() + datetime.timedelta(days=7)
        )
        self.assertEqual(
            ShiftAttendance.objects.get(user=user, slot__shift=shift_1).state,
            ShiftAttendance.State.PENDING,
            "User should be registered to shift with pending state",
        )
        self.assertEqual(
            user.shift_user_data.get_account_balance(),
            0,
            "Making sure the user's account starts at 0",
        )
        end_date = timezone.now().date() + datetime.timedelta(days=1)
        cancellation_reason = "Shift Template ended"
        self.client.post(
            self.url,
            {
                "end_date": end_date.strftime("%Y-%m-%d"),
                "cancellation_reason": cancellation_reason,
            },
        )

        self.shift_template.refresh_from_db()
        self.assertEqual(self.shift_template.end_date, end_date)

        self.assertEqual(
            user.shift_user_data.get_account_balance(),
            0,
            "After cancelling ABCD-shifts, the user's balance should be the same.",
        )
        self.assertEqual(
            ShiftAttendance.objects.get(user=user, slot__shift=shift_1).state,
            ShiftAttendance.State.CANCELLED,
            "Attendances after the end date should be cancelled (not excused)",
        )

    def test_shiftTemplateSetEndDateView_setEndDate_ShiftCancelledEmailSent(self):
        self.login_as_employee()
        today = timezone.now().date()
        tapir_user = TapirUserFactory.create(is_in_member_office=False)
        register_user_to_shift_template(self.client, tapir_user, self.shift_template)
        self.shift_template.create_shift_if_necessary(
            today + datetime.timedelta(days=7)
        )
        self.shift_template.create_shift_if_necessary(
            today + datetime.timedelta(days=14)
        )
        end_date = timezone.now().date() + datetime.timedelta(days=8)
        cancellation_reason = "Shift Template ended"

        self.client.post(
            self.url,
            {
                "end_date": end_date.strftime("%Y-%m-%d"),
                "cancellation_reason": cancellation_reason,
            },
        )

        self.assertEqual(1, len(mail.outbox))
        sent_mail = mail.outbox[0]
        self.assertEmailOfClass_GotSentTo(
            ShiftTemplateEndMail,
            tapir_user.email,
            sent_mail,
        )
        self.assertIn(cancellation_reason, sent_mail.body)
