"""Real isolated Frappe test for scoped native call wake credentials."""

import secrets
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from check_isolated_security_site import SITE, fixture_agents, insert
from frappe import sessions
from frappe.utils import add_to_date, now_datetime
from frappe.utils.password import decrypt

from onechat.calling import agent, ledger, native_offer_policy, native_voip_tokens, reservations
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
		for fixture_user, sid in zip((a, b), raw_ids, strict=True):
			stored = getattr(sessions, "hash_sid", lambda x: x)(sid)
			stored_ids.append(stored)
			(
				frappe.qb.into(table)
				.columns(table.sid, table.user, table.status, table.lastupdate, table.sessiondata)
				.insert((stored, fixture_user, "Active", now, "{}"))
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
		# Use a new active enrolled session; all side effects stay inside this
		# transaction or are mocked at the media and provider boundaries.
		with ExitStack() as stack:
			stack.enter_context(patch.dict(frappe.conf, {
				"onechat_native_wake_auth_pilot": True,
				"onechat_native_offer_pilot": True,
				"onechat_native_wake_claim_pilot": True,
				"onechat_voice_browser_stun": ["stun:synthetic.invalid:3478"],
			}))
			(
				frappe.qb.into(table)
				.columns(table.sid, table.user, table.status, table.lastupdate, table.sessiondata)
				.insert((stored_ids[0], a, "Active", now, "{}"))
			).run()
			act(a, raw_ids[0])
			ready_device = devices.enroll(device_id, "iOS")["credential"]
			act("Guest", credential=ready_device)
			origin = "https://onechat-test.example.invalid"
			token = secrets.token_hex(32)
			key = policy.device_key(device_id)
			assert native_voip_tokens.update_ios(token, origin).json == {"ok": False}
			assert native_voip_tokens.delivery_target(name, key) is None
			with patch.dict(frappe.conf, {
				"onechat_native_ios_pushkit_pilot": True,
				"onechat_native_ios_pushkit_origin": origin,
				"onechat_native_background_media_pilot": True,
			}):
				assert native_voip_tokens.update_ios(token, "https://wrong.example.invalid").json == {"ok": False}
				assert native_voip_tokens.update_ios("nonhex", origin).json == {"ok": False}
				assert native_voip_tokens.update_ios(token, origin).json == {"ok": True}
				row = frappe.db.get_value(
					dt, key, [native_voip_tokens.TOKEN_COLUMN, native_voip_tokens.DIGEST_COLUMN], as_dict=True
				)
				assert token not in row.get(native_voip_tokens.TOKEN_COLUMN)
				assert decrypt(row.get(native_voip_tokens.TOKEN_COLUMN)) == token
				target = native_voip_tokens.delivery_target(name, key)
				frame = target["payload"]["onechat"]
				assert target["push_token"] == token and frame["offer"] == name
				assert set(frame) == {"v", "origin", "uuid", "offer", "binding", "expires"}
				assert ready_device not in str(frame) and token not in str(frame)
				assert native_voip_tokens.delivery_target(name, key)["payload"]["onechat"]["uuid"] == frame["uuid"]
				act("Guest", credential=other)
				assert native_voip_tokens.update_ios(token, origin).json == {"ok": False}
				act("Guest", credential=second_device)
				assert native_voip_tokens.update_ios(token, origin).json == {"ok": True}
				assert native_voip_tokens.delivery_target(name, key) is None
				assert native_voip_tokens.update_ios("", origin).json == {"ok": True}
				act("Guest", credential=ready_device)
				frappe.db.set_value(ledger.CALL, name, "queue_user", b)
				assert native_voip_tokens.delivery_target(name, key) is None
				frappe.db.set_value(ledger.CALL, name, "queue_user", a)
				act(a, raw_ids[0])
				old_device = ready_device
				ready_device = devices.enroll(device_id, "iOS")["credential"]
				assert native_voip_tokens.delivery_target(name, key) is None
				act("Guest", credential=old_device)
				assert native_voip_tokens.update_ios(token, origin).json == {"ok": False}
				act("Guest", credential=ready_device)
				assert native_voip_tokens.update_ios(token, origin).json == {"ok": True}
				assert native_voip_tokens.delivery_target(name, key)["payload"]["onechat"]["binding"] != frame["binding"]
				assert native_voip_tokens.update_ios("", origin).json == {"ok": True}
				assert native_voip_tokens.delivery_target(name, key) is None
				assert frappe.session.user == "Guest"
			reservation = devices.claim_offer(name, devices.prepare_claim(name).json["proof"]).json[
				"reservation_token"
			]
			sdp = (
				"v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n"
				"a=fingerprint:sha-256 00:01\r\na=candidate:synthetic\r\n"
			)
			assert devices.connect_claim(name, reservation, sdp).json == {"ok": False}
			stack.enter_context(patch.dict(frappe.conf, {"onechat_native_background_media_pilot": True}))
			stack.enter_context(patch("onechat.calling.flow_assignment.schedule"))
			provider = stack.enter_context(patch.object(agent, "send"))
			cleanup = stack.enter_context(patch.object(agent, "close_media"))
			media = stack.enter_context(patch.object(agent, "control", side_effect=lambda doc, op, *_: {
				"agent_offer": {"sdp": sdp}, "resume": {"ok": True}, "status": {"held": False},
			}[op]))
			# Media calls cannot be made using another enrolled device, a
			# different browser lease, or an unprepared media description.
			act("Guest", credential=second_device)
			assert devices.ice_for_claim(name, reservation).json == {"ok": False}
			assert devices.connect_claim(name, reservation, sdp).json == {"ok": False}
			act("Guest", credential=ready_device)
			assert devices.connect_claim(name, reservation, "bad SDP").json == {"ok": False}
			assert devices.connect_claim(name, "a" * 90, sdp).json == {"ok": False}
			media.assert_not_called()
			ice = devices.ice_for_claim(name, reservation)
			assert ice.json == {"ok": True, "ice": [{"urls": ["stun:synthetic.invalid:3478"]}]}
			assert ice.headers["Cache-Control"] == "no-store"
			assert devices.connect_claim(name, reservation, sdp).json == {"ok": True, "sdp": sdp}
			assert devices.connect_claim(name, reservation, sdp).json == {"ok": False}
			assert [call.args[1] for call in media.call_args_list] == ["agent_offer", "resume", "status"]
			provider.assert_not_called()
			assert frappe.session.user == "Guest"
			assert frappe.db.get_value(ledger.CALL, name, ["status", "agent"]) == ("Connected", a)
			act("Guest", credential=second_device)
			assert devices.native_media_heartbeat(name).json == {"ok": False}
			assert devices.native_media_end(name).json == {"ok": False}
			provider.assert_not_called()
			act("Guest", credential=ready_device)
			assert devices.native_media_heartbeat(name).json == {"ok": True, "status": "Connected"}
			assert devices.native_media_end(name).json == {"ok": True, "status": "Completed"}
			assert devices.native_media_end(name).json == {"ok": False}
			provider.assert_called_once()
			assert provider.call_args.args[-1] == "terminate"
			cleanup.assert_called_once_with(name)
			assert frappe.session.user == "Guest"
		print("wake scope, encrypted session, rotation, owner revoke, reroute, logout, exact claim/release, scoped media and private PushKit registration PASS")
	finally:
		frappe.local.request = None
		frappe.set_user("Administrator")
		frappe.db.rollback()
	assert all(frappe.db.count(dt) == n for dt, n in counts.items())
	print("native_wake_synthetic_fixtures_rolled_back PASS")
