import datetime
import json
from http import HTTPStatus

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from tapir import settings
from tapir.shifts.models import UserCapabilityValidity
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    ShiftUserDataFactory,
    UserCapabilityFactory,
    UserCapabilityValidityFactory,
)
from tapir.utils.tests_utils import (
    PermissionTestMixin,
    TapirFactoryTestBase,
    mock_timezone_now,
)


class UserCapabilityValidityFormAdditionalTest(
    PermissionTestMixin, TapirFactoryTestBase
):
    VIEW_NAME = "shifts:validity_create_user_capability"

    NOW = datetime.datetime(year=2026, month=2, day=1)

    def setUp(self):
        self.NOW = mock_timezone_now(self, self.NOW)

        self.capability = CapabilityFactory(
            expiring=True, translations=["en"], default_validity=None
        )
        self.capability_with_validity = CapabilityFactory(
            expiring=True, default_validity=12, translations=["en"]
        )
        self.shift_user_data = ShiftUserDataFactory()

        self.user = self.shift_user_data.user

    def get_allowed_groups(self):
        return [
            settings.GROUP_VORSTAND,
            settings.GROUP_EMPLOYEES,
            settings.GROUP_MEMBER_OFFICE,
            settings.GROUP_SHIFT_MANAGER,
        ]

    def do_request(self):
        return self.client.get(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": self.capability.pk},
            )
        )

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
        UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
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

        UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )

        UserCapabilityValidityFactory.create(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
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
        UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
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

    def test_init_capabilityWithDefaultValidity_addsValidityToEndDateWidget(self):
        self.login_as_member_office_user()

        response = self.client.get(
            reverse(
                self.VIEW_NAME,
                kwargs={
                    "user_pk": self.user.pk,
                    "capability_pk": self.capability_with_validity.pk,
                },
            ),
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        validities = json.loads(
            form.fields["end_date"].widget.attrs["data-default-validities"]
        )
        self.assertEqual(
            validities[str(self.capability_with_validity.pk)],
            12,
            "The default validity should be passed to the end date widget",
        )

    def test_init_capabilityWithoutDefaultValidity_omitsCapabilityInWidget(self):
        self.login_as_member_office_user()

        response = self.client.get(
            reverse(
                self.VIEW_NAME,
                kwargs={
                    "user_pk": self.user.pk,
                    "capability_pk": self.capability.pk,
                },
            ),
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        validities = json.loads(
            form.fields["end_date"].widget.attrs["data-default-validities"]
        )
        self.assertNotIn(
            str(self.capability.pk),
            validities,
            "A capability without default validity should not be in the widget data",
        )

    def test_init_capabilityWithoutDefaultValidity_doesNotPrefillEndDate(self):
        self.login_as_member_office_user()

        response = self.client.get(
            reverse(
                self.VIEW_NAME,
                kwargs={
                    "user_pk": self.user.pk,
                    "capability_pk": self.capability.pk,
                },
            ),
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertIsNone(
            form.initial.get("end_date"),
            "Without default validity, the end date should not be prefilled",
        )

    def test_clean_withoutEndDate_showsFormError(self):
        self.shift_user_data.capabilities.set([self.capability])
        self.shift_user_data.save()
        self.login_as_member_office_user()

        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={
                    "user_pk": self.user.pk,
                    "capability_pk": self.capability.pk,
                },
            ),
            data={
                "user": self.user.pk,
                "capability": self.capability.pk,
                "start_date": "2026-03-01",
            },
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertIn("end_date", form.errors)
        self.assertEqual(
            UserCapabilityValidity.objects.all().count(),
            0,
            "No Validity Period should have been created",
        )

    def test_clean_adjacentToExistingPeriod_createsValidityPeriod(self):
        UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
            start_date=datetime.date(2026, 1, 1),
            end_date=datetime.date(2026, 5, 31),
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
                "start_date": "2026-06-01",
                "end_date": "2026-12-31",
            },
        )

        self.assertStatusCode(response, HTTPStatus.FOUND)
        self.assertEqual(
            UserCapabilityValidity.objects.all().count(),
            2,
            "The directly following Validity Period should have been created",
        )

    def test_clean_newPeriodContainsExisting_isInvalid(self):
        UserCapabilityFactory(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=self.shift_user_data,
            capability=self.capability,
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
                "end_date": "2026-04-30",
            },
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertIn(
            "This time period overlaps with an existing assignment.",
            form.errors["__all__"],
        )
        self.assertEqual(UserCapabilityValidity.objects.all().count(), 1)

    def test_clean_manualEndDateWithDefaultValidity_createsValidityPeriod(self):
        self.shift_user_data.capabilities.set([self.capability_with_validity])
        self.shift_user_data.save()
        self.login_as_member_office_user()

        response = self.client.post(
            reverse(
                self.VIEW_NAME,
                kwargs={
                    "user_pk": self.user.pk,
                    "capability_pk": self.capability_with_validity.pk,
                },
            ),
            data={
                "user": self.user.pk,
                "capability": self.capability_with_validity.pk,
                "start_date": "2026-03-01",
                "end_date": "2027-01-31",
            },
        )

        self.assertStatusCode(response, HTTPStatus.FOUND)
        validity = UserCapabilityValidity.objects.get()
        self.assertEqual(validity.end_date, datetime.date(2027, 1, 31))

    def test_clean_withoutStartDate_showsFormError(self):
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
                "end_date": "2027-03-31",
            },
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertIn("start_date", form.errors)
        self.assertEqual(UserCapabilityValidity.objects.all().count(), 0)

    def test_init_withoutExistingPeriod_suggestsToday(self):
        self.login_as_member_office_user()

        response = self.client.get(
            reverse(
                self.VIEW_NAME,
                kwargs={
                    "user_pk": self.user.pk,
                    "capability_pk": self.capability_with_validity.pk,
                },
            ),
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        self.assertEqual(form.initial["start_date"], datetime.date(2026, 2, 1))

    def test_init_capabilityWithoutTranslation_omitsCapabilityInWidget(self):
        capability = CapabilityFactory(
            expiring=True, default_validity=12, translations=[]
        )
        self.login_as_member_office_user()

        response = self.client.get(
            reverse(
                self.VIEW_NAME,
                kwargs={"user_pk": self.user.pk, "capability_pk": capability.pk},
            ),
        )

        self.assertStatusCode(response, HTTPStatus.OK)
        form = response.context["form"]
        validities = json.loads(
            form.fields["end_date"].widget.attrs["data-default-validities"]
        )
        self.assertNotIn(
            str(capability.pk),
            validities,
            "A capability without translation should not be in the widget data",
        )
