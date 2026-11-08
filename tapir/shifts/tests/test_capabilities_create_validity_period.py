import datetime
from http import HTTPStatus

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from tapir.shifts.models import UserCapabilityValidity
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    ShiftUserDataFactory,
    UserCapabilityFactory,
    UserCapabilityValidityPeriodFactory,
)
from tapir.utils.tests_utils import TapirFactoryTestBase, mock_timezone_now


class UserCapabilityValidityFormAdditionalTest(TapirFactoryTestBase):
    VIEW_NAME = "shifts:validity_create_user_capability"

    NOW = datetime.datetime(year=2026, month=2, day=1)

    def setUp(self):
        self.NOW = mock_timezone_now(self, self.NOW)

        self.capability = CapabilityFactory(expiring=True, translations=["en"])
        self.shift_user_data = ShiftUserDataFactory()

        self.user = self.shift_user_data.user

    def test_clean_normalCase_createsValidityPeriod(self):
        self.shift_user_data.capabilities.set([self.capability])
        self.shift_user_data.save()
        self.login_as_member_office_user()
        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": self.capability.pk},
            ),
            data={
                "user": self.user.pk,
                "capability": self.capability.pk,
                "start_date": "2026-03-01",
                "end_date": "2027-03-31",
            },
        )

        self.assertStatusCode(response, HTTPStatus.FOUND)
        self.assertEqual(
            UserCapabilityValidity.objects.all().count(),
            1,
            "One Validity Period should have been created",
        )

    def test_clean_userwithoutThisUserCapability_createsNewUserCapability(self):
        self.shift_user_data.capabilities.set([])
        self.shift_user_data.save()
        self.assertEqual(self.shift_user_data.capabilities.all().count(), 0)
        self.login_as_member_office_user()
        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": self.capability.pk},
            ),
            data={
                "user": self.user.pk,
                "capability": self.capability.pk,
                "start_date": "2026-03-01",
                "end_date": "2027-03-31",
            },
        )

        self.assertStatusCode(response, HTTPStatus.FOUND)
        self.assertEqual(
            UserCapabilityValidity.objects.all().count(),
            1,
            "One Validity Period should have been created",
        )
        self.assertEqual(self.shift_user_data.capabilities.all().count(), 1)

    # Errors

    def test_clean_capabilityWithoutCanExpire_showsFormError(self):
        self.shift_user_data.capabilities.set([self.capability])
        self.shift_user_data.save()
        capability = CapabilityFactory(
            can_expire=False, default_validity=None, translations=["en"]
        )
        self.login_as_member_office_user()

        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": capability.pk},
            ),
            data={
                "user": self.user.pk,
                "capability": capability.pk,
                "start_date": "2026-03-01",
                "end_date": "2027-03-31",
            },
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertIn("capability", form.errors)
        self.assertEqual(
            UserCapabilityValidity.objects.all().count(),
            0,
            "No Validity Period should have been created",
        )

    def test_clean_endDateEqualsExistingStart_isInvalid(self):
        user_capability = UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityPeriodFactory.create(
            user_capability=user_capability,
            start_date=datetime.date(2026, 3, 1),
            end_date=datetime.date(2026, 3, 31),
        )

        self.login_as_member_office_user()

        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": self.capability.pk},
            ),
            data={
                "user": self.user.pk,
                "capability": self.capability.pk,
                "start_date": "2026-02-01",
                "end_date": "2026-03-01",
            },
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]

        self.assertIn(
            "This time period overlaps with an existing assignment.",
            form.errors["__all__"],
        )
        self.assertEqual(
            UserCapabilityValidity.objects.all().count(),
            1,
            "No other than the existing Validity Period should have been created",
        )

    def test_init_existingPeriod_suggestsDayAfterEnd(self):

        user_capability = UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )

        UserCapabilityValidityPeriodFactory.create(
            user_capability=user_capability,
            start_date=datetime.date(2026, 1, 1),
            end_date=datetime.date(2026, 5, 31),
        )

        self.login_as_member_office_user()

        response = self.client.get(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": self.capability.pk},
            ),
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertEqual(form.initial["start_date"], datetime.date(2026, 6, 1))

    def test_clean_defaultValidityOverlapsExisting_isInvalid(self):
        user_capability = UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityPeriodFactory.create(
            user_capability=user_capability,
            start_date=datetime.date(2026, 1, 1),
            end_date=datetime.date(2026, 6, 30),
        )

        self.login_as_member_office_user()

        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": self.capability.pk},
            ),
            data={
                "user": self.user.pk,
                "capability": self.capability.pk,
                "start_date": "2026-03-01",
                "end_date": "2026-12-01",
            },
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]

        self.assertIn(
            "This time period overlaps with an existing assignment.",
            form.errors["__all__"],
        )
        self.assertEqual(
            UserCapabilityValidity.objects.all().count(),
            1,
            "No other than the existing Validity Period should have been created",
        )

    def test_clean_startAfterEnd_isInvalid(self):
        self.shift_user_data.capabilities.set([self.capability])
        self.shift_user_data.save()
        self.login_as_member_office_user()
        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": self.capability.pk},
            ),
            data={
                "user": self.user.pk,
                "capability": self.capability.pk,
                "start_date": "2026-05-01",
                "end_date": "2026-04-01",
            },
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertIn(
            _("Start date must be prior to end date"),
            form.errors["__all__"],
        )
