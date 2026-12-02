from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, MagicMock

import frappe
from onechat.calling import invitation_route as r, invitation_tracking as t, ivr, ledger, invite
from onechat.calling.graph import GraphError

NOW = datetime(2026, 12, 2, 12, 0)
ROOT = "native:Support"


def flows(version=2):
    return {ROOT: {"version":2,"published_version":version,"entry_node":"end","nodes":[{"id":"end","type":"hangup","config":{"prompt":"Thanks"}}],"edges":[]}}


def call(**kw):
    d = dict(name="call", account="account", contact="contact", peer="123456789", call_invitation="inv")
    d.update(kw)
    return SimpleNamespace(**d)


def row(**kw):
    d = dict(account="account",contact="contact",voice_call="call",status="Claimed",expires_at=NOW+timedelta(minutes=1),target_flow="Support",target_version=2,target_digest=r.fingerprint(flows()),target_user="automation")
    d.update(kw)
    return SimpleNamespace(**d)


class TestInvitationRoute(TestCase):
    def test_fingerprint_stable_for_mapping_order(self):
        self.assertEqual(r.fingerprint({"b":1,"a":2}), r.fingerprint({"a":2,"b":1}))
        self.assertNotEqual(r.fingerprint(flows(2)),r.fingerprint(flows(3)))

    def test_fingerprint_bounds(self):
        for obj in ({"bad":float("nan")},{"bad":"x"*(r.MAX_SNAPSHOT_BYTES+1)}):
            with self.assertRaises(GraphError): r.fingerprint(obj)

    def test_route_explicitly_gated_by_correlation_and_cta(self):
        with patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="account" and field=="voice_invitation_route"),patch.object(t,"enabled_for",return_value=True),patch.object(invite,"enabled_for",return_value=True):
            self.assertTrue(r.enabled_for("account"))
            self.assertFalse(r.enabled_for("other"))
        with patch("onechat.calling.settings.feature",side_effect=lambda account,field: account=="account" and field=="voice_invitation_route"),patch.object(t,"enabled_for",return_value=False),patch.object(invite,"enabled_for",return_value=True):
            self.assertFalse(r.enabled_for("account"))

    def test_freeze_pins_revision_digest_and_identity(self):
        with patch.object(r,"enabled_for",return_value=True),patch.object(r,"current_user",return_value="automation"),patch.object(frappe,"session",SimpleNamespace(user="automation")),patch.object(r,"authorized",return_value=True),patch.object(ivr,"snapshot",return_value=flows()) as read:
            self.assertEqual(r.freeze("account","Support","contact"),{"target_flow":"Support","target_version":2,"target_digest":r.fingerprint(flows()),"target_user":"automation"})
            read.assert_called_once_with("account",ROOT)

    def test_freeze_denied_or_disabled_never_returns_route(self):
        with patch.object(r,"enabled_for",return_value=False),patch.object(ivr,"snapshot") as read:
            with self.assertRaises(GraphError):r.freeze("account","Support","contact")
            read.assert_not_called()
        with patch.object(r,"enabled_for",return_value=True),patch.object(r,"current_user",return_value="automation"),patch.object(frappe,"session",SimpleNamespace(user="automation")),patch.object(r,"authorized",return_value=False),patch.object(ivr,"snapshot",return_value=flows()):
            with self.assertRaises(GraphError):r.freeze("account","Support","contact")

    def resolve(self, invitation, current=None, doc=None, user="automation", authorized=True):
        with patch.object(r,"enabled_for",return_value=True),patch.object(frappe.db,"get_value",return_value=invitation),patch.object(ledger,"exact_contact",return_value="contact"),patch("frappe.utils.get_datetime",side_effect=lambda v:v),patch("frappe.utils.now_datetime",return_value=NOW),patch.object(ivr,"snapshot",return_value=current if current is not None else flows()),patch.object(r,"current_user",return_value=user),patch.object(r,"authorized",return_value=authorized):
            return r.resolve(doc or call())

    def test_matching_claim_routes_exact_snapshot(self):
        self.assertEqual(self.resolve(row()),(ROOT,flows()))

    def test_wrong_call_contact_account_expiry_or_claim_rejected(self):
        for bad in (row(voice_call="other"),row(contact="other"),row(account="other"),row(status="Invited"),row(expires_at=NOW),row(target_flow=None)):
            self.assertIsNone(self.resolve(bad))

    def test_republished_and_changed_linked_graph_rejected(self):
        self.assertIsNone(self.resolve(row(),flows(3)))
        altered=flows();altered["legacy"]=dict(altered[ROOT])
        self.assertIsNone(self.resolve(row(),altered))

    def test_permission_or_automation_identity_change_rejected(self):
        self.assertIsNone(self.resolve(row(),authorized=False))
        self.assertIsNone(self.resolve(row(),user="another"))
        self.assertIsNone(self.resolve(row(),user=None))

    def test_unattributed_and_disabled_calls_do_not_query(self):
        with patch.object(r,"enabled_for",return_value=True),patch.object(frappe.db,"get_value") as read:
            self.assertIsNone(r.resolve(call(call_invitation=None)))
            read.assert_not_called()
        with patch.object(r,"enabled_for",return_value=False),patch.object(frappe.db,"get_value") as read:
            self.assertIsNone(r.resolve(call()))
            read.assert_not_called()

    def test_unavailable_snapshot_falls_back(self):
        with patch.object(r,"enabled_for",return_value=True),patch.object(frappe.db,"get_value",return_value=row()),patch.object(ledger,"exact_contact",return_value="contact"),patch("frappe.utils.get_datetime",side_effect=lambda v:v),patch("frappe.utils.now_datetime",return_value=NOW),patch.object(ivr,"snapshot",side_effect=GraphError("Unavailable")):
            self.assertIsNone(r.resolve(call()))
