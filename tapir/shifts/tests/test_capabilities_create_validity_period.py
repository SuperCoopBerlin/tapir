from datetime import date

from django.core.exceptions import ValidationError
from django.urls import reverse

from tapir.shifts.forms import UserCapabilityValidityForm
from tapir.shifts.models import UserCapabilityValidity
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    ShiftUserDataFactory,
    UserCapabilityFactory,
    UserCapabilityValidityPeriodFactory,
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

    # Fehlerfälle: aktuell sollten diese Tests fehlschlagen

    def test_clean_userMissing_returnsValidationErrorInsteadOfException(self):
        form = UserCapabilityValidityForm(
            data=self._data("2026-03-01", "2026-03-31", user_pk="")
        )

        self.assertFalse(form.is_valid())

    def test_clean_capabilityMissing_returnsValidationErrorInsteadOfException(self):
        form = UserCapabilityValidityForm(
            data=self._data("2026-03-01", "2026-03-31", capability_pk="")
        )

        self.assertFalse(form.is_valid())

    def test_init_userWithoutShiftUserData_doesNotRaise(self):
        user_without_shift_data = TapirUserFactory()

        form = UserCapabilityValidityForm(
            initial={
                "user": user_without_shift_data.pk,
                "capability": self.capability.pk,
            }
        )

        self.assertIsNotNone(form)

    def test_clean_openEndedValidityOverlapsExisting_isInvalid(self):
        user_capability = UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityPeriodFactory.create(
            user_capability=user_capability,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 6, 30),
        )

        form = UserCapabilityValidityForm(data=self._data("2026-03-01"))

        self.assertFalse(form.is_valid())

    # Regressionstests: diese Fälle funktionieren bereits und sollen es bleiben

    def test_clean_defaultValidityOverlapsExisting_isInvalid(self):
        CapabilityTranslationFactory.create(
            capability=self.capability,
            language="de",
            name="A",
            description="A",
        )
        self.capability.default_validity = 12
        self.capability.save()
        user_capability = UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityPeriodFactory(
            user_capability=user_capability,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 6, 30),
        )

        form = UserCapabilityValidityForm(data=self._data("2026-03-01"))

        self.assertFalse(form.is_valid())

    def test_clean_startAfterEnd_isInvalid(self):
        form = UserCapabilityValidityForm(data=self._data("2026-05-01", "2026-04-01"))

        self.assertFalse(form.is_valid())

    def test_save_newCapability_createsUserCapability(self):
        form = UserCapabilityValidityForm(data=self._data("2026-03-01", "2026-03-31"))
        self.assertTrue(form.is_valid(), form.errors)

        validity = form.save()

        self.assertIsNotNone(validity.user_capability.pk)
        self.assertEqual(validity.user_capability.shift_user_data, self.shift_user_data)
        self.assertEqual(UserCapabilityValidity.objects.count(), 1)
