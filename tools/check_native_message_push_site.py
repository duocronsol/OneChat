"""Rollback-only native push check for the isolated synthetic acceptance bench."""

import json
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from check_isolated_security_site import SITE, fixture_agents
from frappe import sessions
from frappe.utils import now_datetime
from frappe.utils.password import decrypt

from onechat.workspace import native_message_push as native
from onechat.workspace import push_devices as web


def run():
	assert frappe.local.site == SITE
	assert set(frappe.get_installed_apps()) == {"frappe", "onechat"}
	assert frappe.session.user == "Administrator"
	assert not frappe.db.count("OneChat User")
	saved_count = frappe.db.count(web.DOCTYPE)
	tag = secrets.token_hex(20)
	token = f"ExpoPushToken[{tag}]"
	raw_sid = "test-" + tag
	sid = getattr(sessions, "hash_sid", lambda value: value)(raw_sid)
	table = frappe.qb.DocType("Sessions")
	try:
		fixture_agents()
		owner, other, *_ = frappe.get_all("OneChat User", pluck="user", order_by="user")
		frappe.set_user(owner)
		frappe.local.session.sid = raw_sid
		frappe.local.request = SimpleNamespace(cookies={"sid": raw_sid})
		(
			frappe.qb.into(table)
			.columns(table.sid, table.user, table.status, table.lastupdate, table.sessiondata)
			.insert((sid, owner, "Active", now_datetime(), "{}"))
		).run()
		with (
			patch.dict(
				frappe.conf,
				{"onechat_native_message_push": True, "onechat_expo_push_access_token": "fixture"},
			),
			patch.object(native.requests, "Session") as request,
		):
			first = native.enroll(token)
			key = first["id"]
			assert native.enroll(token)["id"] == key
			device = frappe.db.get_value(
				web.DOCTYPE, key, ["name", "user", "transport", "encrypted_subscription"], as_dict=True
			)
			assert device.user == owner and device.transport == "Expo"
			assert token not in device.encrypted_subscription
			assert json.loads(decrypt(device.encrypted_subscription)) == {"token": token, "session": sid}
			assert web.subscription_for(key) is None
			assert native.deliver(key, device, "call", 20) == "not_ready"
			request.assert_not_called()
			# No provider operation is made: a mocked HTTP receipt is returned.
			response = request.return_value.__enter__.return_value.post.return_value
			response.status_code = 200
			response.json.return_value = {"data": {"status": "ok"}}
			assert native.deliver(key, device, "message", 20) == "accepted"
			request.assert_called_once()
			request.reset_mock()
			frappe.set_user(other)
			assert not native.revoke(token)["revoked"]
			frappe.set_user(owner)
			frappe.db.delete("Sessions", {"sid": sid, "user": owner})
			assert native.deliver(key, device, "message", 20) == "not_ready"
			request.assert_not_called()
			assert native.revoke(token)["revoked"]
			print(
				"native session binding, encrypted opt-in, web transport isolation, mock send and revoke PASS"
			)
	finally:
		frappe.local.request = None
		frappe.set_user("Administrator")
		frappe.db.rollback()
	assert frappe.db.count(web.DOCTYPE) == saved_count
	assert not frappe.db.count("OneChat User")


if __name__ == "__main__":
	sites = Path(sys.argv[1]).resolve()
	assert sites.name == "sites" and sites.parent.name == "onechat-b112-isolated"
	frappe.init(site=SITE, sites_path=str(sites))
	frappe.connect()
	frappe.set_user("Administrator")
	try:
		run()
	finally:
		frappe.db.rollback()
		frappe.destroy()
