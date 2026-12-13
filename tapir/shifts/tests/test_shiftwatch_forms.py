from django.urls import reverse

from tapir.shifts.models import ShiftWatch, StaffingStatusChoices
from tapir.shifts.tests.factories import ShiftFactory
from tapir.utils.tests_utils import TapirFactoryTestBase


class TestShiftWatchForm(TapirFactoryTestBase):

    def test_shiftWatchForm_shiftWatch_instanceIsCreated(self):
        user = self.login_as_normal_user()
        shift = ShiftFactory.create()

        staffing_status_choices = [
            StaffingStatusChoices.FULL,
            StaffingStatusChoices.UNDERSTAFFED,
        ]
        response = self.client.post(
            reverse(viewname="shifts:watch_shift", args=[shift.id]),
            data={
                "staffing_status": staffing_status_choices,
            },
        )
        self.assertRedirects(
            response,
            shift.get_absolute_url(),
            msg_prefix="The request should redirect to the shift's page.",
        )

        self.assertEqual(
            ShiftWatch.objects.count(),
            1,
        )
        shift_watch_instance = ShiftWatch.objects.first()
        self.assertEqual(shift_watch_instance.user, user)
        self.assertEqual(shift_watch_instance.shift, shift)
        self.assertEqual(
            set(shift_watch_instance.staffing_status), set(staffing_status_choices)
        )

    def test_shiftWatchForm_secondSubmit_redirectsAndDoesNotCreateDuplicate(self):
        user = self.login_as_normal_user()
        shift = ShiftFactory.create()

        staffing_status_choices = [
            StaffingStatusChoices.FULL,
            StaffingStatusChoices.UNDERSTAFFED,
        ]
        post_data = {
            "staffing_status": staffing_status_choices,
        }
        url = reverse(viewname="shifts:watch_shift", args=[shift.id])

        first_response = self.client.post(url, data=post_data)
        second_response = self.client.post(url, data=post_data)

        self.assertRedirects(
            first_response,
            shift.get_absolute_url(),
            msg_prefix="The first request should redirect to the shift's page.",
        )
        self.assertRedirects(
            second_response,
            shift.get_absolute_url(),
            msg_prefix="The second request should redirect instead of failing with a 500.",
        )

        self.assertEqual(
            ShiftWatch.objects.filter(shift=shift, user=user).count(),
            1,
            msg="A second submit must not create a duplicate ShiftWatch.",
        )
