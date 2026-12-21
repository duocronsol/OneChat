"""Admin metadata-only mirror readiness checks."""
from unittest.mock import patch
import frappe
from onechat.tests.compat import UnitTestCase
from onechat.collaboration import mirror_diagnostics as d

class TestMirrorDiagnostics(UnitTestCase):
    def test_requested_is_not_approved_or_active(self):
        with (patch.object(d,"require_admin"),
              patch.object(d.ledger,"ready",return_value=True),
              patch.object(d.policy,"ready",return_value=True),
              patch.object(d.policy,"read",return_value=({"mirror_requested":True,"mirror_accounts":["A"],"daily_limit":100},3)),
              patch.object(d.policy,"account_options",return_value=["A","B"]),
              patch.object(frappe,"conf",frappe._dict(onechat_mirror_approved_accounts=["B"])),
              patch.object(frappe.db,"table_exists",return_value=True),
              patch.object(frappe.db,"sql",return_value=[]),
              patch.object(frappe.db,"get_value",return_value=0),
              patch.object(d.mirror_transport,"enabled",return_value=False)):
            result=d.status()
        self.assertFalse(result["active"])
        a,b=result["rows"]
        self.assertTrue(a["requested"])
        self.assertFalse(a["approval_configured"])
        self.assertEqual(a["blockers"],["provider_approval_not_configured","delivery_release_closed"])
        self.assertTrue(b["approval_configured"])
        self.assertFalse(b["requested"])
        self.assertEqual(b["blockers"],["policy_not_requested","delivery_release_closed"])

    def test_requires_admin_before_queries(self):
        with patch.object(d,"require_admin",side_effect=frappe.PermissionError),patch.object(d.ledger,"ready") as ready:
            with self.assertRaises(frappe.PermissionError):
                d.status()
        ready.assert_not_called()
