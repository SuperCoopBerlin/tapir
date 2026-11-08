from http import HTTPStatus

from django.urls import reverse

from tapir.shifts.models import UserCapabilityValidity
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    ShiftUserDataFactory,
)
from tapir.utils.tests_utils import TapirFactoryTestBase


class UserCapabilityValidityFormAdditionalTest(TapirFactoryTestBase):
    VIEW_NAME = "shifts:validity_create_user_capability"

    def setUp(self):
        self.capability = CapabilityFactory(
            can_expire=True, default_validity=None, translations=["en"]
        )
        self.shift_user_data = ShiftUserDataFactory()
        self.shift_user_data.capabilities.set([self.capability])
        self.shift_user_data.save()
        self.user = self.shift_user_data.user

    def test_clean_normalCase_createsValidityPeriod(self):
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

        self.assertStatusCode(response.status_code, HTTPStatus.FOUND)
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
