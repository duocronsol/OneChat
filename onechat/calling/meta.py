"""Server-side payloads for incoming WhatsApp call signaling.

Adapted from Whatomate pkg/whatsapp/call.go at f341507f. The functions are
not whitelisted; an authenticated call coordinator must authorize the
account/session first. No business-initiated call support in this batch.
"""
import hashlib
import hmac

from onechat.calling.signaling import MAX_BODY, SignalError, checked_id


def verify_account_signature(secret, body, header):
	if not isinstance(secret, str) or not secret or not isinstance(body, bytes) or len(body) > MAX_BODY:
		return False
	if not isinstance(header, str) or not header.startswith("sha256="):
		return False
	expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
	return hmac.compare_digest(expected, header[7:])


def action_payload(call_id, action, answer=None):
	checked_id(call_id)
	if action not in ("pre_accept", "accept", "reject", "terminate"):
		raise SignalError("Unsupported inbound call action.")
	payload = {"messaging_product": "whatsapp", "call_id": call_id, "action": action}
	if action in ("pre_accept", "accept"):
		if not isinstance(answer, str) or not answer.startswith("v=0") or len(answer.encode()) > MAX_BODY:
			raise SignalError("A valid SDP answer is required.")
		payload["session"] = {"sdp_type": "answer", "sdp": answer}
	elif answer is not None:
		raise SignalError("This call action cannot contain a media description.")
	return payload


def send(account, call_id, action, answer=None):
	"""Use the existing OneChat account credential path, never pass a token to the browser."""
	import frappe
	from onechat.whatsapp.accounts import graph

	from onechat.calling.ledger import account_enabled
	if action in ("pre_accept", "accept") and not account_enabled(account.name):
		raise SignalError("Calling is disabled.")
	if account.channel != "WhatsApp" or account.status != "Active":
		raise SignalError("WhatsApp calling account is inactive.")
	phone = checked_id(str(account.phone_id))
	if not phone.isdecimal():
		raise SignalError("Invalid phone number ID.")
	if str(account.url).rstrip("/") != "https://graph.facebook.com":
		raise SignalError("Voice signaling requires the Meta Graph API.")
	payload = action_payload(call_id, action, answer)
	try:
		result = graph(account, f"{phone}/calls", method="POST", payload=payload)
	except Exception:
		# Do not propagate provider error bodies or request parameters.
		raise SignalError("Meta call action failed.") from None
	if not result.get("success"):
		raise SignalError("Meta did not confirm the call action.")
	return True
