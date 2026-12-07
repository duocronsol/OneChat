from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from onechat.calling import flow_invitation as f
from onechat.calling.graph import GraphError
from onechat.calling.ledger import frappe
from onechat.inbox import contact_accounts

CFG={"text":"Please call us","button":"Call now","ttl_minutes":15}


class TestFlowInvitation(TestCase):
	def test_config_contract(self):
		text, spec=f.validate_config(CFG)
		self.assertEqual(text,CFG["text"])
		self.assertEqual(spec["type"],"voice_call")
		for config in ({"text":"{{contact.name}}"},{"text":"Hi","to":"123"},{"text":"Hi","ttl_minutes":1441}):
			with self.assertRaises(GraphError): f.validate_config(config)

	def test_graph_rejects_non_whatsapp_triggers(self):
		for kind,config in (("scheduled_trigger",{}),("comment_received",{}),("message_received",{"channel":"Instagram"}),("message_received",{"channel":"Any"})):
			start={"kind":kind,"config":config}
			invite={"kind":f.KIND,"config":CFG}
			g=SimpleNamespace(nodes={"start":start,"invite":invite},kind=lambda n:n["kind"],config=lambda n:n["config"],trigger=lambda:"start")
			with self.assertRaises(GraphError): f.validate_graph_invites(g)

	def test_graph_accepts_whatsapp_customer_trigger(self):
		start={"kind":"message_received","config":{"channel":"WhatsApp"}}
		invite={"kind":f.KIND,"config":CFG}
		g=SimpleNamespace(nodes={"start":start,"invite":invite},kind=lambda n:n["kind"],config=lambda n:n["config"],trigger=lambda:"start")
		f.validate_graph_invites(g)

	def test_no_fallback_admin_or_unconfigured_identity(self):
		with patch.object(frappe,"session",SimpleNamespace(user="Administrator")),patch.object(frappe,"get_doc") as get:
			for user in (None,"Administrator","agent"):
				with self.assertRaises(GraphError): f.create_invitation("C","A",CFG,user)
			get.assert_not_called()

	def test_call_invitation_requires_explicit_account_flag(self):
		with patch.object(frappe,"session",SimpleNamespace(user="agent")),patch.object(f,"enabled_for",return_value=False),patch.object(frappe,"get_doc") as get:
			with self.assertRaises(GraphError): f.create_invitation("C","A",CFG,"agent")
			get.assert_not_called()

	def test_exact_contact_and_window_and_permissions(self):
		row=SimpleNamespace(disable=0,channel="WhatsApp",whatsapp_account="A",wa_number="123456789")
		doc=MagicMock()
		doc.name="M"
		doc.message_id="provider-message"
		doc.status="Success"
		window=SimpleNamespace(account="A")
		with patch.object(frappe,"session",SimpleNamespace(user="agent")),patch.object(f,"enabled_for",return_value=True),patch.object(frappe,"get_doc",side_effect=[row,doc]) as get,patch("onechat.workspace.session.can_read",return_value=True),patch.object(contact_accounts,"rows_of",return_value=[window],create=True),patch.object(contact_accounts,"window_open",return_value=True,create=True),patch.object(f,"validate_message") as validate:
			self.assertEqual(f.create_invitation("C","A",CFG,"agent"),"M")
			data=get.call_args.args[0]
			self.assertEqual((data["to"],data["whatsapp_account"],data["reference_name"],data["source"]),("123456789","A","C","Bot"))
			validate.assert_called_once_with(doc)
			doc.insert.assert_called_once_with()
			self.assertTrue(doc.flags.onechat_flow)

	def test_closed_or_missing_window_never_creates_message(self):
		row=SimpleNamespace(disable=0,channel="WhatsApp",whatsapp_account="A",wa_number="123456789")
		for windows in ([],[SimpleNamespace(account="A")]):
			with patch.object(frappe,"session",SimpleNamespace(user="agent")),patch.object(f,"enabled_for",return_value=True),patch.object(frappe,"get_doc",return_value=row) as get,patch("onechat.workspace.session.can_read",return_value=True),patch.object(contact_accounts,"rows_of",return_value=windows,create=True),patch.object(contact_accounts,"window_open",return_value=False,create=True):
				with self.assertRaises(GraphError): f.create_invitation("C","A",CFG,"agent")
				get.assert_called_once_with("OneChat Contact","C")

	def test_other_account_never_sends(self):
		row=SimpleNamespace(disable=0,channel="WhatsApp",whatsapp_account="B",wa_number="123456789")
		with patch.object(frappe,"session",SimpleNamespace(user="agent")),patch.object(f,"enabled_for",return_value=True),patch.object(frappe,"get_doc",return_value=row) as get,patch("onechat.workspace.session.can_read",return_value=True):
			with self.assertRaises(GraphError): f.create_invitation("C","A",CFG,"agent")
			get.assert_called_once_with("OneChat Contact","C")
