import datetime
from http import HTTPStatus

from django.urls import reverse

from tapir.accounts.tests.factories.factories import TapirUserFactory
from tapir.shifts.tests.factories import (
    CapabilityFactory,
    UserCapabilityFactory,
    UserCapabilityValidityFactory,
)
from tapir.utils.tests_utils import TapirFactoryTestBase, mock_timezone_now


class TestUserCapabilityView(TapirFactoryTestBase):

    VIEW_NAME_USERCAPABILITY = "shifts:usercapability_overview"
    VIEW_NAME_VALIDITYPERIODS = "shifts:usercapabilityvalidity_list"
    NOW = datetime.datetime(year=2026, month=2, day=1)

    def setUp(self):
        self.NOW = mock_timezone_now(self, self.NOW)

    def test_normal_member_can_only_see_own_usercapabilities(self):
        other_user = TapirUserFactory.create()
        capability = CapabilityFactory.create(expiring=True)
        UserCapabilityFactory(
            shift_user_data=other_user.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )
        logged_in_user = self.login_as_normal_user()
        UserCapabilityFactory(
            shift_user_data=logged_in_user.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=logged_in_user.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )

        response = self.client.get(reverse(self.VIEW_NAME_USERCAPABILITY))
        self.assertStatusCode(response, HTTPStatus.OK)
        response_content = response.content.decode()
        self.assertNotIn(other_user.last_name, response_content)
        self.assertIn(logged_in_user.last_name, response_content)

    def test_member_office_can_see_all_usercapabilities(self):
        other_user_1 = TapirUserFactory.create()
        capability = CapabilityFactory.create(expiring=True)
        UserCapabilityFactory(
            shift_user_data=other_user_1.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user_1.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )
        other_user_2 = TapirUserFactory.create()
        UserCapabilityFactory(
            shift_user_data=other_user_2.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user_2.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )

        self.login_as_member_office_user()
        response = self.client.get(reverse(self.VIEW_NAME_USERCAPABILITY))
        self.assertStatusCode(response, HTTPStatus.OK)
        response_content = response.content.decode()
        self.assertIn(other_user_1.last_name, response_content)
        self.assertIn(other_user_2.last_name, response_content)

    def test_normal_member_can_only_see_own_usercapabilityperiods(self):
        other_user = TapirUserFactory.create()
        capability = CapabilityFactory.create(expiring=True)
        UserCapabilityFactory(
            shift_user_data=other_user.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )
        logged_in_user = self.login_as_normal_user()
        UserCapabilityFactory(
            shift_user_data=logged_in_user.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=logged_in_user.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )

        response = self.client.get(reverse(self.VIEW_NAME_VALIDITYPERIODS))
        self.assertStatusCode(response, HTTPStatus.OK)
        response_content = response.content.decode()
        self.assertNotIn(other_user.last_name, response_content)
        self.assertIn(logged_in_user.last_name, response_content)

    def test_member_office_can_see_all_usercapabilityperiods(self):
        other_user_1 = TapirUserFactory.create()
        capability = CapabilityFactory.create(expiring=True)
        UserCapabilityFactory(
            shift_user_data=other_user_1.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user_1.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )
        other_user_2 = TapirUserFactory.create()
        UserCapabilityFactory(
            shift_user_data=other_user_2.shift_user_data, capability=capability
        )
        UserCapabilityValidityFactory.create(
            shift_user_data=other_user_2.shift_user_data,
            capability=capability,
            start_date=datetime.date(year=2026, month=1, day=1),
            end_date=datetime.date(year=2026, month=12, day=31),
        )

        self.login_as_member_office_user()
        response = self.client.get(reverse(self.VIEW_NAME_VALIDITYPERIODS))
        self.assertStatusCode(response, HTTPStatus.OK)
        response_content = response.content.decode()
        self.assertIn(other_user_1.last_name, response_content)
        self.assertIn(other_user_2.last_name, response_content)
