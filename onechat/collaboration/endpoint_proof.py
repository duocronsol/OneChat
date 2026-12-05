"""Self-service proof from the registered handset to the official business.

Only the signature-checked WhatsApp webhook invokes consume(). A reserved
control message is never inserted into the inbox or dispatched to flows.
No outbound messages, call permissions or routing activation.
"""
import hashlib
import re
import time
import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import now_datetime
from onechat.calling.meta import verify_account_signature
from onechat.collaboration import endpoint_registry as e, endpoint_verification as v

PREFIX="ONECHAT-VERIFY "
CODE=re.compile(r"ONECHAT-VERIFY ([0-9a-f]{64})\Z")

def is_control(message):
    text=(message.get("text") or {}).get("body") if message.get("type")=="text" else None
    return isinstance(text,str) and text.strip().upper().startswith("ONECHAT-VERIFY ")

def lookup(token):
    return hashlib.sha256(token.encode()).hexdigest()

def ready():
    return frappe.db.table_exists(e.DOCTYPE) and frappe.db.has_column(e.DOCTYPE,"challenge_lookup")

def configured(provider):
    if not provider or not provider.business_id or not provider.display_phone_number:
        return None
    number=re.sub(r"[^0-9]","",provider.display_phone_number)
    if not re.fullmatch(r"[1-9][0-9]{6,14}",number):return None
    return number if frappe.get_doc(e.ACCOUNT,provider.name).get_password("app_secret",raise_exception=False) else None

@frappe.whitelist(methods=["POST"])
@rate_limit(limit=6,seconds=600,ip_based=False,user_based=True)
def begin(account,expected_revision):
    user=e.actor()
    if not ready() or not isinstance(account,str) or not account or len(account)>140:
        frappe.throw(_("Verification is not available."))
    try:expected=e.revision(expected_revision)
    except ValueError:frappe.throw(_("Refresh your registration."))
    row,_=e.locked(user,account,expected)
    provider=e.allowed_account(account,user)
    number=configured(provider)
    if not row or row.state not in ("Pending","Verified") or not row.sender or not number or row.phone_id!=provider.phone_id:
        frappe.throw(_("Register your number first. The selected business account must have its phone number, business ID and webhook secret configured."))
    if row.sender==("+"+number):
        frappe.throw(_("Use your own WhatsApp number, not the business number."))
    challenge,token=v.issue(v.Binding(frappe.local.site,account,user,row.sender),int(time.time()))
    row.update(e.proof_reset())
    row.update(dict(state="Pending",revision=expected+1,challenge_lookup=lookup(token),
        challenge_digest=challenge.digest,challenge_issued=challenge.issued_at,
        challenge_expires=challenge.expires_at,proof_business_id=provider.business_id))
    row.save(ignore_permissions=True)
    return {"number":number,"message":PREFIX+token,"expires_at":challenge.expires_at,"registration":e.project(row,account)}

def consume(message,phone_id,business_id,raw,header):
    # Non-whitelisted internal entry, called only with parsed signed payload.
    if not ready() or not is_control(message):return False
    match=CODE.fullmatch(message["text"]["body"].strip())
    sender=message.get("from")
    if not match or not isinstance(sender,str) or not re.fullmatch(r"[1-9][0-9]{6,14}",sender) or not phone_id or not business_id:
        return False
    accounts=frappe.get_all(e.ACCOUNT,filters=dict(phone_id=str(phone_id),business_id=str(business_id),status="Active",channel="WhatsApp"),pluck="name",limit_page_length=2)
    if len(accounts)!=1:return False
    account=accounts[0]
    provider=frappe.get_doc(e.ACCOUNT,account,for_update=True)
    if not verify_account_signature(provider.get_password("app_secret",raise_exception=False),raw,header):return False
    if provider.status!="Active" or provider.channel!="WhatsApp" or str(provider.phone_id)!=str(phone_id) or str(provider.business_id)!=str(business_id):return False
    token=match.group(1)
    # Account lock serializes verification claims for the same provider account.
    names=frappe.db.sql("select name from `tabOneChat Agent Endpoint` where account=%s and challenge_lookup=%s and state='Pending' limit 2 for update",(account,lookup(token)))
    if len(names)!=1:return False
    row=frappe.get_doc(e.DOCTYPE,names[0][0],for_update=True)
    if row.sender!="+"+sender or row.phone_id!=str(phone_id) or row.proof_business_id!=str(business_id) or not e.registered(row.agent) or not e.allowed_account(account,row.agent):return False
    binding=v.Binding(frappe.local.site,account,row.agent,row.sender)
    challenge=v.Challenge(binding,row.challenge_digest,int(row.challenge_issued or 0),int(row.challenge_expires or 0))
    if not v.matches(challenge,binding,token,int(time.time()),authenticated_webhook=True,unused=True):return False
    duplicates=frappe.db.sql("select name from `tabOneChat Agent Endpoint` where account=%s and sender=%s and state='Verified' and name!=%s limit 1 for update",(account,row.sender,row.name))
    if duplicates:return False
    row.update(dict(state="Verified",revision=int(row.revision)+1,verified_at=now_datetime(),
        challenge_lookup="",challenge_digest="",challenge_issued=0,challenge_expires=0))
    row.save(ignore_permissions=True)
    return True
