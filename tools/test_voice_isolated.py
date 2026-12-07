"""Standalone regression harness; mocked Frappe, not live site integration tests.
Run in a fresh process from a checkout; do not import in a bench worker.
"""
import sys, types, json, unittest
from unittest.mock import MagicMock
import pathlib
root=pathlib.Path(__file__).resolve().parents[1]
# Load real branch source modules with a deliberately isolated Frappe mock.
for name, rel in {"onechat":"onechat","onechat.inbox":"onechat/inbox","onechat.integrations":"onechat/integrations","onechat.workspace":"onechat/workspace","onechat.tests":"onechat/tests","onechat.calling":"onechat/calling"}.items():
    mod=types.ModuleType(name); mod.__path__=[str(root/rel)]; sys.modules[name]=mod
    if "." in name:
        parent, child=name.rsplit(".",1); setattr(sys.modules[parent],child,mod)
frappe=types.ModuleType("frappe")
frappe._=lambda text:text
frappe.whitelist=lambda *args,**kwargs:lambda fn:fn
for attr in ["get_installed_apps","get_list","get_meta","get_roles","get_doc","get_all","new_doc","db","session","conf","cache","enqueue"]:
    setattr(frappe,attr,MagicMock())
frappe.PermissionError=PermissionError
frappe.throw=MagicMock(side_effect=PermissionError)
frappe.as_json=json.dumps
frappe.parse_json=json.loads
sys.modules["frappe"]=frappe
utils=types.ModuleType("frappe.utils"); utils.cint=lambda value:int(value or 0); utils.validate_email_address=MagicMock(); utils.now_datetime=MagicMock(); utils.add_to_date=MagicMock(); utils.get_datetime=MagicMock()
sys.modules["frappe.utils"]=utils
sys.modules["onechat.integrations"].find=MagicMock()
for name, attrs in {
    "onechat.inbox.conversations":["guard","save_note","digits","stop_for_agent"],
    "onechat.inbox.contact_accounts":["require_window"],
    "onechat.inbox.visibility":["check","can_see","teams_of","app_users"],
    "onechat.inbox.accounts":["can_use","teams_for"],
    "onechat.integrations.connection":["site"],
    "onechat.integrations.links":["of"],
    "onechat.workspace.session":["can_read","require_app_user","can","require","require_read","require_admin","can_use_app"],
}.items():
    mod=types.ModuleType(name)
    for attr in attrs: setattr(mod,attr,MagicMock())
    sys.modules[name]=mod
    parent, child=name.rsplit(".",1); setattr(sys.modules[parent],child,mod)
suite=unittest.defaultTestLoader.loadTestsFromNames(["onechat.tests.test_ivr_graph","onechat.tests.test_ivr_runtime","onechat.tests.test_call_signaling","onechat.tests.test_action_contract","onechat.tests.test_conversation_actions","onechat.tests.test_helpdesk_integration","onechat.tests.test_voice_contracts","onechat.tests.test_voice_ledger","onechat.tests.test_helpdesk_action_updates","onechat.tests.test_ivr_runner","onechat.tests.test_ivr_staging","onechat.tests.test_voice_workspace","onechat.tests.test_b06","onechat.tests.test_b07","onechat.tests.test_unified_voice","onechat.tests.test_flow_invitation","onechat.tests.test_invitation_tracking","onechat.tests.test_chat_handoff","onechat.tests.test_invitation_route","onechat.tests.test_direct_agent","onechat.tests.test_call_settings","onechat.tests.test_inbox_call_activity","onechat.tests.test_call_conversation_episode","onechat.tests.test_flow_assignment","onechat.tests.test_pbx_queue","onechat.tests.test_outbound_release","onechat.tests.test_inbound_switch","onechat.tests.test_mixed_switch","onechat.tests.test_reverse_mixed"])
result=unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not result.wasSuccessful())
