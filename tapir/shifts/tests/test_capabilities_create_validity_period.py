from datetime import date

from django.test import TestCase

from tapir.accounts.tests.factories.factories import TapirUserFactory
from tapir.shifts.forms import UserCapabilityValidityForm
from tapir.shifts.models import UserCapabilityValidity
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    CapabilityTranslationFactory,
    ShiftUserDataFactory,
    UserCapabilityFactory,
    UserCapabilityValidityPeriodFactory,
)


class UserCapabilityValidityFormTest(TestCase):
    def setUp(self):
        self.shift_user_data = ShiftUserDataFactory()
        self.user = self.shift_user_data.user
        self.capability = CapabilityFactory(
            can_expire=True, default_validity=None, translations=["en"]
        )

    def _data(self, start, end=None, user_pk=None, capability_pk=None):
        return {
            "user": user_pk if user_pk is not None else self.user.pk,
            "capability": (
                capability_pk if capability_pk is not None else self.capability.pk
            ),
            "start_date": start,
            "end_date": end or "",
        }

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
