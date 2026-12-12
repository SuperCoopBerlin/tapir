from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from tapir import settings
from tapir.accounts.tests.factories.factories import TapirUserFactory
from tapir.coop.models import ShareownerAnonymizedLogEntry
from tapir.utils.tests_utils import PermissionTestMixin, TapirFactoryTestBase


class AnonymizeViewTests(PermissionTestMixin, TapirFactoryTestBase):
    VIEW_NAME_CANCEL_SHIFT = "shifts:cancel_shift"
    A_CANCELLATION_REASON = "A cancellation reason"

    def get_allowed_groups(self):
        return [
            settings.GROUP_VORSTAND,
            settings.GROUP_EMPLOYEES,
            settings.GROUP_MEMBER_OFFICE,
        ]

    def do_request(self):
        user = TapirUserFactory.create()
        return self.client.get(
            reverse("coop:member_anonymize", kwargs={"pk": user.share_owner.pk})
        )

    def test_get_own_record_is_forbidden(self):
        user = self.login_as_member_office_user()
        response = self.client.get(
            reverse("coop:member_anonymize", kwargs={"pk": user.share_owner.pk})
        )

        self.assertEqual(response.status_code, 403)
        user.refresh_from_db()
        self.assertIsNone(user.share_owner.anonymized_at)

    def test_already_anonymized_owner_shows_info_and_does_nothing_more(self):
        other_user = TapirUserFactory.create()
        other_user.share_owner.anonymized_at = timezone.now()
        other_user.share_owner.save()
        log_count = ShareownerAnonymizedLogEntry.objects.count()
        self.login_as_member_office_user()
        url = reverse("coop:member_anonymize", kwargs={"pk": other_user.share_owner.pk})
        response = self.client.post(url, {"confirm": "yes"})

        self.assertEqual(ShareownerAnonymizedLogEntry.objects.count(), log_count)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("Already anonymised", messages)

    def test_unknown_owner_returns_404(self):
        self.login_as_member_office_user()
        response = self.client.post(
            reverse("coop:member_anonymize", kwargs={"pk": 999999}), {"confirm": "yes"}
        )

        self.assertEqual(response.status_code, 404)
