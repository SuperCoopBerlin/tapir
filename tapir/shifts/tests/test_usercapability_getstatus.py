import datetime

from tapir.accounts.tests.factories.factories import TapirUserFactory
from tapir.shifts.models import CapabilityStatus, UserCapability, UserCapabilityValidity
from tapir.shifts.services.usercapability import UserCapabilityService
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    CapabilityTranslationFactory,
    ShiftUserDataFactory,
    UserCapabilityFactory,
    UserCapabilityValidityFactory,
)
from tapir.utils.tests_utils import TapirFactoryTestBase, mock_timezone_now


class TestUserCapabilityGetStatus(TapirFactoryTestBase):
    NOW = datetime.datetime(year=2024, month=6, day=15)

    def setUp(self) -> None:
        mock_timezone_now(self, self.NOW)

    def test_getStatus_activeValidityPeriod_returnsActive(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(capability=capability, language="de")
        user = TapirUserFactory()
        user_capability = UserCapabilityFactory(
            shift_user_data=user.shift_user_data, capability=capability
        )

        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user.shift_user_data,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_noValidityPeriod_returnsExpired(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(capability=capability, language="de")

        user_capability = UserCapabilityFactory.create(capability=capability)

        self.assertEqual(
            CapabilityStatus.EXPIRED, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_futureValidityPeriod_returnsNotStarted(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=9, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )

        self.assertEqual(
            CapabilityStatus.NOT_STARTED,
            UserCapabilityService.get_status(user_capability),
        )

    def test_getStatus_noValidityPeriodAndCapabilityCannotExpire_returnsActive(self):
        capability = CapabilityFactory.create(expiring=False)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_ValidityPeriodJustStarted_returnsActive(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(capability=capability, language="de")
        user = TapirUserFactory()
        user_capability = UserCapabilityFactory(
            shift_user_data=user.shift_user_data, capability=capability
        )

        UserCapabilityValidityFactory.create(
            shift_user_data=user.shift_user_data,
            capability=capability,
            start_date=self.NOW,
            end_date=datetime.date(year=2024, month=12, day=31),
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_expiresVeryShortly_returnsExpiresSoon(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=datetime.date(year=2024, month=6, day=18),
        )

        self.assertEqual(
            CapabilityStatus.EXPIRES_SOON,
            UserCapabilityService.get_status(user_capability),
        )

    def test_getStatus_expiresAfter8Weeks_returnsActive(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=datetime.date(year=2024, month=8, day=11),
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_multipleValidityPeriodsAndCurrentIsActive_returnsActive(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        # expired
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2023, month=1, day=1),
            end_date=datetime.date(year=2024, month=1, day=1),
        )
        # current
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=6, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )
        # future
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2025, month=1, day=1),
            end_date=datetime.date(year=2025, month=12, day=31),
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_multipleValidityPeriodsWithGap_returnsActive(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        # current
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=6, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )
        # future
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2025, month=3, day=15),
            end_date=datetime.date(year=2025, month=12, day=31),
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_expiredAndFutureValidityPeriods_returnsNotStarted(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        # expired
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2023, month=1, day=1),
            end_date=datetime.date(year=2024, month=1, day=1),
        )
        # future
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=9, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )

        self.assertEqual(
            CapabilityStatus.NOT_STARTED,
            UserCapabilityService.get_status(user_capability),
        )

    def test_getStatus_boundaryCaseExactlyExpiring_returnsActive(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=self.NOW,
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_boundaryCaseStartingToday_returnsActive(self):
        capability = CapabilityFactory.create(expiring=True)
        CapabilityTranslationFactory.create(
            capability=capability,
            language="de",
        )

        user_capability = UserCapabilityFactory.create(capability=capability)
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=6, day=15),
            end_date=datetime.date(year=2024, month=12, day=31),
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )

    def test_getStatus_validityOfOtherUser_isIgnored(self):
        capability = CapabilityFactory.create(expiring=True)
        user_data = ShiftUserDataFactory.create()
        other_user_data = ShiftUserDataFactory.create()
        user_capability = UserCapabilityFactory.create(
            capability=capability, shift_user_data=user_data
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user_data,
            capability=capability,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )
        self.assertEqual(
            CapabilityStatus.EXPIRED, UserCapabilityService.get_status(user_capability)
        )

    def test_getEffectiveEndDate_multipleValidies_returnsEnddateOfLastValidity(self):
        capability = CapabilityFactory.create(expiring=True, translations=["en"])

        user_capability = UserCapabilityFactory.create(capability=capability)
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2024, month=6, day=15),
            end_date=datetime.date(year=2024, month=12, day=31),
        )
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2025, month=1, day=1),
            end_date=datetime.date(year=2025, month=5, day=31),
        )
        UserCapabilityValidityFactory.create(
            capability=capability,
            shift_user_data=user_capability.shift_user_data,
            start_date=datetime.date(year=2025, month=6, day=1),
            end_date=datetime.date(year=2025, month=12, day=31),
        )

        self.assertEqual(
            datetime.date(year=2025, month=12, day=31),
            UserCapabilityService.get_effective_end_date(user_capability),
        )

    def test_getEffectiveEndDate_ValidityOfOtherUsers_ignored(self):
        capability = CapabilityFactory.create(expiring=True)
        user_data = ShiftUserDataFactory.create()
        other_user_data = ShiftUserDataFactory.create()
        user_capability = UserCapabilityFactory.create(
            shift_user_data=user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=user_data,
            capability=capability,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=datetime.date(year=2024, month=6, day=30),
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user_data,
            capability=capability,
            start_date=datetime.date(year=2024, month=7, day=1),
            end_date=datetime.date(year=2025, month=12, day=31),
        )
        self.assertEqual(
            datetime.date(year=2024, month=6, day=30),
            UserCapabilityService.get_effective_end_date(user_capability),
        )

    def test_getStatus_revokedCapability_keepsValidityPeriods(self):
        capability = CapabilityFactory.create(expiring=True)
        shift_user_data = ShiftUserDataFactory.create()
        user_capability = UserCapabilityFactory.create(
            shift_user_data=shift_user_data, capability=capability
        )
        validity = UserCapabilityValidityFactory.create(
            shift_user_data=shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )

        user_capability.delete()

        self.assertFalse(shift_user_data.capabilities.filter(pk=capability.pk).exists())
        self.assertTrue(UserCapabilityValidity.objects.filter(pk=validity.pk).exists())
        with self.assertRaises(ValueError):
            UserCapabilityService.get_status(user_capability)

    def test_getStatus_storedCapability_StatusActive(self):
        capability = CapabilityFactory.create(expiring=True)
        shift_user_data = ShiftUserDataFactory.create()
        UserCapabilityFactory.create(
            shift_user_data=shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2024, month=1, day=1),
            end_date=datetime.date(year=2024, month=12, day=31),
        )

        UserCapability.objects.filter(
            shift_user_data=shift_user_data, capability=capability
        ).delete()

        user_capability = UserCapabilityFactory.create(
            shift_user_data=shift_user_data, capability=capability
        )

        self.assertEqual(
            CapabilityStatus.ACTIVE, UserCapabilityService.get_status(user_capability)
        )
