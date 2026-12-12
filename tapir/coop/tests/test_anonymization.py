from unittest.mock import MagicMock, patch

import ldap
from django.utils import timezone

from tapir.accounts.models import TapirUser
from tapir.accounts.tests.factories.factories import TapirUserFactory
from tapir.coop.models import ShareOwner
from tapir.coop.services.anonymization import AnonymizationService
from tapir.coop.tests.factories import ShareOwnerFactory
from tapir.log.models import LogEntry
from tapir.utils.tests_utils import TapirFactoryTestBase

MODULE = "tapir.coop.services.anonymization"
TEST_DN = "uid=alice,ou=users,dc=example,dc=org"


class LdapMockedTestBase(TapirFactoryTestBase):
    """
    Simulates all LDAP connections so that no actual server is contacted.
    If a real LDAP server were used, the LDAP user would no longer exist after the first test.
    """

    def setUp(self):
        # note to myself:
        # When creating the user, the factory calls `set_password`, and this method calls `get_ldap_user()`.
        # Because the mocked LDAP server does not return an entry, `get_ldap_user()` returns `None`,
        # and `ldap_user.connection` fails.
        set_password_patcher = patch.object(TapirUser, "set_password")
        set_password_patcher.start()
        self.addCleanup(set_password_patcher.stop)

        self.ldap_connection = MagicMock()

        connection_patcher = patch(
            "tapir.coop.services.anonymization.get_admin_ldap_connection"
        )
        self.get_connection = connection_patcher.start()
        self.addCleanup(connection_patcher.stop)
        self.get_connection.return_value = self.ldap_connection

        ldap_patcher = patch("ldap.initialize")
        ldap_patcher.start()
        self.addCleanup(ldap_patcher.stop)

        super().setUp()


class AnonymizationServiceTest(LdapMockedTestBase):

    def setUp(self):
        super().setUp()
        self.user = TapirUserFactory.create(is_active=True)

    def _anonymize(self, ldap_entry=None, person=None):
        """Helper method: perform anonymization with optional ldap entry."""
        if person is None:
            person = self.user
        with (
            patch.object(TapirUser, "build_ldap_dn", return_value=TEST_DN),
            patch.object(TapirUser, "get_ldap_user", return_value=ldap_entry),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                AnonymizationService().anonymize(person)

    def test_anonymize_TapirUser_deletesLdapEntryOnCommit(self):
        self._anonymize(ldap_entry=MagicMock())

        self.ldap_connection.delete_s.assert_called_once_with(TEST_DN)

    def test_anonymize_TapirUser_ldapErrorIsLogged(self):
        self.ldap_connection.delete_s.side_effect = ldap.LDAPError("boom")

        with self.assertLogs(MODULE, level="ERROR") as logs:
            self._anonymize(ldap_entry=MagicMock())

        self.assertIn("could not be deleted", logs.output[0])

    def test_anonymize_TapirUser_skipsAlreadyAnonymizedUser(self):
        TapirUser.objects.filter(pk=self.user.pk).update(anonymized_at=timezone.now())
        self.user.refresh_from_db()

        with self.assertNumQueries(0):
            AnonymizationService().anonymize(self.user)

        self.ldap_connection.delete_s.assert_not_called()

    def test_anonymize_TapirUser_clearsPersonalDataAndDeactivatesUser(self):
        self._anonymize(ldap_entry=None)

        self.user.refresh_from_db()
        self.assertEqual(self.user.username, f"deleted_{self.user.pk}")
        self.assertEqual(self.user.first_name, "")
        self.assertEqual(self.user.last_name, "")
        self.assertEqual(self.user.email, "")
        self.assertEqual(self.user.usage_name, "")
        self.assertEqual(self.user.pronouns, "")
        self.assertEqual(self.user.phone_number, "")
        self.assertIsNone(self.user.birthdate)
        self.assertEqual(self.user.street, "")
        self.assertEqual(self.user.street_2, "")
        self.assertEqual(self.user.postcode, "")
        self.assertEqual(self.user.city, "")
        self.assertEqual(self.user.country, "")
        self.assertEqual(self.user.co_purchaser, "")
        self.assertEqual(self.user.co_purchaser_mail, "")
        self.assertFalse(self.user.allows_purchase_tracking)
        self.assertIsNone(self.user.last_login)
        self.assertFalse(self.user.is_active)
        self.assertIsNotNone(self.user.anonymized_at)
        self.assertFalse(self.user.has_usable_password())

    def test_anonymize_TapirUser_doesNotTouchLdapWithoutExistingEntry(self):
        self._anonymize(ldap_entry=None)

        self.ldap_connection.delete_s.assert_not_called()

    def ttest_anonymize_TapirUser_ldapNoSuchObjectIsLoggedNotRaised(self):
        self.ldap_connection.delete_s.side_effect = ldap.NO_SUCH_OBJECT()

        with self.assertLogs(MODULE, level="INFO") as logs:
            self._anonymize(ldap_entry=MagicMock())

        self.assertIn("does not exist", logs.output[0])

    def test_anonymize_TapirUser_deletesLogEntries(self):
        LogEntry.objects.create(user=self.user)
        self.assertTrue(LogEntry.objects.filter(user=self.user).exists())

        self._anonymize(ldap_entry=None)

        self.assertFalse(LogEntry.objects.filter(user_id=self.user.pk).exists())

    def test_anonymize_TapirUser_setsLdapUserToNoneOnInstance(self):
        self._anonymize(ldap_entry=None)

        self.assertIsNone(self.user.ldap_user)

    def test_anonymize_TapirUser_anonymizesLinkedShareowner(self):
        share_owner = ShareOwner.objects.get(user=self.user)
        share_owner.first_name = "Alice"
        share_owner.company_name = "ACME"
        share_owner.save()

        self._anonymize(ldap_entry=None)

        share_owner.refresh_from_db()
        self.assertEqual(share_owner.first_name, "")
        self.assertEqual(share_owner.company_name, "")
        self.assertIsNotNone(share_owner.anonymized_at)

    def test_anonymize_ShareOwner_clearsFieldsAndSetsAnonymizedAt(self):
        share_owner = ShareOwnerFactory.create()

        AnonymizationService().anonymize(share_owner)

        share_owner.refresh_from_db()
        self.assertEqual(share_owner.company_name, "")
        self.assertEqual(share_owner.first_name, "")
        self.assertEqual(share_owner.last_name, "")
        self.assertEqual(share_owner.email, "")
        self.assertEqual(share_owner.street, "")
        self.assertEqual(share_owner.postcode, "")
        self.assertEqual(share_owner.city, "")
        self.assertEqual(share_owner.country, "")
        self.assertIsNone(share_owner.birthdate)
        self.assertIsNotNone(share_owner.anonymized_at)

    def test_anonymize_alreadyAnonymizedShareOwner_skipsAnonymization(self):
        share_owner = ShareOwnerFactory.create()
        ShareOwner.objects.filter(pk=share_owner.pk).update(
            anonymized_at=timezone.now()
        )
        share_owner.refresh_from_db()

        with self.assertNumQueries(0):
            AnonymizationService().anonymize(share_owner)

    def test_anonymize_ShareOwner_anonymizesShareOwnerAndUser(self):
        user = TapirUserFactory.create()
        share_owner = user.share_owner

        self._anonymize(ldap_entry=None, person=share_owner)

        self.assertEqual(share_owner.first_name, "")
        self.assertEqual(user.first_name, "")
        self.assertIsNotNone(share_owner.anonymized_at)
        self.assertIsNotNone(user.anonymized_at)
