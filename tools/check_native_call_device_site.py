"""Real isolated Frappe test for scoped native call wake credentials."""

import secrets
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from check_isolated_security_site import SITE, fixture_agents, insert
from frappe import sessions
from frappe.utils import add_to_date, now_datetime
from frappe.utils.password import decrypt

from onechat.calling import ledger, native_offer_policy, reservations
from onechat.calling import native_device_policy as policy
from onechat.calling import native_devices as devices
from onechat.inbox import visibility


def act(user, sid=None, credential=None):
	frappe.set_user(user)
	frappe.local.session.sid = sid or "Guest"
	frappe.local.request = SimpleNamespace(
		cookies={"sid": sid} if sid else {},
		headers={"X-OneChat-Call-Device": credential} if credential else {},
	)


def expect_denied(fn):
	try:
		fn()
	except frappe.PermissionError:
		return
	raise AssertionError("Expected access denial")


def run():
	assert frappe.local.site == SITE
	assert set(frappe.get_installed_apps()) == {"frappe", "onechat"}
	assert frappe.session.user == "Administrator"
	assert not frappe.db.count("OneChat User")
	assert not devices.ready()
	dt = devices.DOCTYPE
	assert frappe.db.table_exists(dt)
	counts = {
		name: frappe.db.count(name)
		for name in (dt, "User", "OneChat Account", "OneChat Contact", ledger.CALL)
	}
	try:
		fixture_agents()
		a, b, *_ = visibility.app_users()
		tag = secrets.token_hex(12)
		name = secrets.token_hex(32)
		device_id = secrets.token_hex(32)
		account = insert(
			"OneChat Account",
			tag,
			account_name=tag,
			channel="WhatsApp",
			status="Active",
			phone_id="123456789",
			voice_enabled=1,
			voice_reservation=1,
		)
		contact = insert(
			"OneChat Contact",
			tag + "-contact",
			contact_name="Fixture",
			channel="WhatsApp",
			whatsapp_account=account,
			disable=0,
		)
		now = now_datetime()
		insert(
			ledger.CALL,
			name,
			call_key=name,
			account=account,
			call_id=tag,
			phone_id="123456789",
			peer="fixture",
			contact=contact,
			status="Queued",
			queue_user=a,
			queue_since=now,
			started_at=now,
			answer_deadline=add_to_date(now, seconds=120),
			queue_source="IVR",
			prepared=1,
			provider_accepted=1,
		)
		frappe.local.onechat_visibility_mode = visibility.ALL
		frappe.local.onechat_account_teams = {}
		stored_ids = []
		raw_ids = ["fixture-a-" + tag, "fixture-b-" + tag]
		table = frappe.qb.DocType("Sessions")
		for agent, sid in zip((a, b), raw_ids, strict=True):
			stored = getattr(sessions, "hash_sid", lambda x: x)(sid)
			stored_ids.append(stored)
			(
				frappe.qb.into(table)
				.columns(table.sid, table.user, table.status, table.lastupdate, table.sessiondata)
				.insert((stored, agent, "Active", now, "{}"))
			).run()
		act(a, raw_ids[0])
		expect_denied(lambda: devices.enroll(device_id, "iOS"))
		with patch.dict(
			frappe.conf, {"onechat_native_wake_auth_pilot": True, "onechat_native_offer_pilot": True}
		):
			act(a)
			expect_denied(lambda: devices.enroll(device_id, "iOS"))
			act(a, raw_ids[0])
			old = devices.enroll(device_id, "iOS")["credential"]
			new = devices.enroll(device_id, "iOS")["credential"]
			row = frappe.db.get_value(
				dt, policy.device_key(device_id), ["session_ref", "secret_digest"], as_dict=True
			)
			assert row.secret_digest == policy.digest(new) and new != old
			assert stored_ids[0] not in row.session_ref and decrypt(row.session_ref) == stored_ids[0]
			act(b, raw_ids[1])
			expect_denied(lambda: devices.enroll(device_id, "Android"))
			assert devices.revoke(device_id)["ok"]
			other = devices.enroll(secrets.token_hex(32), "Android")["credential"]
			for bad in (None, old, other, "garbage"):
				act("Guest", credential=bad)
				assert devices.check_offer(name).json == {"ring": False, "valid_for": 0}
			act("Guest", credential=new)
			result = devices.check_offer(name)
			assert result.json == {"ring": True, "valid_for": 10}
			assert result.headers["Cache-Control"] == "no-store"
			assert frappe.session.user == "Guest"
			assert frappe.db.get_value(ledger.CALL, name, "status") == "Queued"
			assert not devices.prepare_claim(name).json["ring"]
			with patch.dict(frappe.conf, {"onechat_native_wake_claim_pilot": True}):
				proof = devices.prepare_claim(name).json["proof"]
				act("Guest", credential=other)
				assert not devices.claim_offer(name, proof).json["ring"]
				act("Guest", credential=new)
				frappe.db.set_value(ledger.CALL, name, "queue_source", "Transfer")
				assert not devices.claim_offer(name, proof).json["ring"]
				proof = devices.prepare_claim(name).json["proof"]
				act(a, raw_ids[0])
				rotated = devices.enroll(device_id, "iOS")["credential"]
				second_device = devices.enroll(secrets.token_hex(32), "iOS")["credential"]
				act("Guest", credential=rotated)
				assert not devices.claim_offer(name, proof).json["ring"]
				proof = devices.prepare_claim(name).json["proof"]
				claimed = devices.claim_offer(name, proof)
				assert claimed.json["ring"] and claimed.headers["Cache-Control"] == "no-store"
				token = claimed.json["reservation_token"]
				assert native_offer_policy.lease_allows_device(token, device_id)
				assert not devices.claim_offer(name, proof).json["ring"]
				act("Guest", credential=second_device)
				devices.release_claim(name, token)
				doc = frappe.get_doc(ledger.CALL, name)
				assert reservations.matches(doc, a, token, now_datetime())
				act("Guest", credential=rotated)
				devices.release_claim(name, token)
				doc.reload()
				assert doc.status == "Queued" and not doc.reservation_owner
				assert frappe.session.user == "Guest"
				new = rotated
			frappe.db.set_value(ledger.CALL, name, "queue_user", b)
			assert not devices.check_offer(name).json["ring"]
			frappe.db.set_value(ledger.CALL, name, "queue_user", a)
			frappe.db.delete("Sessions", {"sid": stored_ids[0], "user": a})
			assert not devices.check_offer(name).json["ring"]
			act(a, raw_ids[0])
			assert devices.revoke(device_id)["ok"]
			assert not frappe.db.exists(dt, policy.device_key(device_id))
		print("wake scope, encrypted session, rotation, owner revoke, reroute, logout and exact claim/release PASS")
	finally:
		frappe.local.request = None
		frappe.set_user("Administrator")
		frappe.db.rollback()
	assert all(frappe.db.count(dt) == n for dt, n in counts.items())
	print("native_wake_synthetic_fixtures_rolled_back PASS")
