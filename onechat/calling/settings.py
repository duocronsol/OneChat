"""Account-level calling configuration. No provider writes or secret disclosure."""
import frappe
from frappe.utils import cint

ACCOUNT = "OneChat Account"
FLOW = "OneChat Flow"
FEATURES = {
    "voice_rotation": "onechat_voice_rotation_accounts",
    "voice_reservation": "onechat_voice_reservation_accounts",
    "voice_cta": "onechat_voice_cta_accounts",
    "voice_outbound": "onechat_voice_outbound_accounts",
    "voice_multi_call": "onechat_voice_multi_call_accounts",
    "voice_mixed_call": "onechat_voice_mixed_call_accounts",
    "voice_correlation": "onechat_voice_correlated_invitation_accounts",
    "voice_invitation_route": "onechat_voice_invitation_route_accounts",
    "voice_chat_handoff": "onechat_voice_chat_handoff_accounts",
}


def feature(account, field):
    return bool(account and field in FEATURES and frappe.db.has_column(ACCOUNT,field)
        and cint(frappe.db.get_value(ACCOUNT,account,field)))


def normalize_features(values):
    if not isinstance(values,dict) or set(values) - set(FEATURES):
        frappe.throw("Invalid calling feature settings.")
    result = {key:int(bool(cint(values.get(key)))) for key in FEATURES}
    if result["voice_invitation_route"] and not (result["voice_cta"] and result["voice_correlation"]):
        frappe.throw("Invitation routing requires call invitations and correlation.")
    if result["voice_correlation"] and not result["voice_cta"]:
        frappe.throw("Correlation requires call invitations.")
    return result



def enabled_accounts():
    if cint(frappe.conf.get("onechat_voice_emergency_stop")):
        return []
    if not frappe.db.has_column(ACCOUNT, "voice_enabled"):
        return []
    return frappe.get_all(ACCOUNT, filters={"channel":"WhatsApp","status":"Active","voice_enabled":1}, pluck="name")


def account_enabled(name):
    return bool(name and not cint(frappe.conf.get("onechat_voice_emergency_stop"))
        and frappe.db.has_column(ACCOUNT, "voice_enabled")
        and frappe.db.exists(ACCOUNT, {"name":name,"channel":"WhatsApp","status":"Active","voice_enabled":1}))


def guard(name, write=False):
    from onechat.workspace.session import require_app_user, require_admin, require
    from onechat.inbox import accounts
    require_app_user()
    require_admin()
    require(ACCOUNT, "write" if write else "read", name)
    if not accounts.can_use(name):
        frappe.throw("This account is not available to you.", frappe.PermissionError)
    doc = frappe.get_doc(ACCOUNT, name)
    if doc.channel != "WhatsApp":
        frappe.throw("Calling requires a WhatsApp account.")
    return doc


def flow_options(account):
    from onechat.calling.ivr import snapshot
    from onechat.calling.unified import native_ref
    from onechat.workspace.session import can_read
    rows = frappe.get_list(FLOW, filters={"trigger_type":"WhatsApp Call","is_active":1},
        fields=["name","flow_name","published_version"], limit_page_length=200)
    result = []
    for row in rows:
        if not row.published_version:
            continue
        try:
            graphs = snapshot(account, native_ref(row.name))
            if not all(can_read(FLOW,ref[7:]) for ref in graphs):
                continue
        except (ValueError, frappe.PermissionError):
            continue
        result.append({"name":row.name,"label":row.flow_name or row.name,"version":row.published_version})
    return result


def media_configuration():
    """Return a fixed diagnostic code, never configuration values."""
    if not frappe.conf.get("onechat_voice_url"):
        return "missing_endpoint"
    if len(str(frappe.conf.get("onechat_voice_secret") or "")) < 32:
        return "missing_authentication"
    return "configured"


def probe_media():
    from onechat.calling.client import request_voice
    from uuid import uuid4
    if media_configuration() != "configured":
        return False
    try:
        return request_voice(frappe.local.site,"configuration-test","config-check-"+uuid4().hex,"close").get("ok") is True
    except Exception:
        return False


def probe_media_negotiation():
    """A synthetic, candidate-free offer; no provider, browser or customer call."""
    from onechat.calling.client import request_voice
    from uuid import uuid4
    if media_configuration() != "configured":
        return False
    call = "config-media-" + uuid4().hex
    # Fixed test-only SDP, no real remote candidate, no usable remote certificate.
    offer = "\r\n".join([
        "v=0", "o=- 123456 2 IN IP4 127.0.0.1", "s=-", "t=0 0",
        "a=group:BUNDLE 0", "a=msid-semantic: WMS *",
        "m=audio 9 UDP/TLS/RTP/SAVPF 111 101", "c=IN IP4 0.0.0.0",
        "a=mid:0", "a=ice-ufrag:synt", "a=ice-pwd:syntheticpassword1234567890",
        "a=fingerprint:sha-256 " + ":".join(["AA"] * 32),
        "a=setup:actpass", "a=sendrecv", "a=rtcp-mux",
        "a=rtpmap:111 opus/48000/2", "a=rtpmap:101 telephone-event/8000", "",
    ])
    ok = closed = False
    try:
        answer = request_voice(frappe.local.site, "configuration-test", call, "caller_offer", offer).get("sdp")
        ok = isinstance(answer, str) and answer.startswith("v=0") and any(
            line.startswith("a=candidate:") for line in answer.splitlines())
    except Exception:
        pass
    finally:
        try:
            closed = request_voice(frappe.local.site, "configuration-test", call, "close").get("ok") is True
        except Exception:
            pass
    return bool(ok and closed)


def negotiation_readiness(live, media_state):
    if media_state == "blocked":
        return "blocked", "Resolve the media control configuration first."
    if not live or media_state != "ok":
        return "unchecked", "Run readiness checks to test local WebRTC offer and answer."
    if probe_media_negotiation():
        return "ok", "Local offer, answer, candidate gathering and cleanup passed. Remote audio is not verified."
    return "blocked", "Local WebRTC negotiation or cleanup failed. Check service network permissions, ICE configuration and capacity."


def prompt_asset_readiness(live, media_state, graphs):
    """Verify published static prompts via the same parser used for playback."""
    if media_state == "blocked":
        return "blocked", "Resolve media configuration first."
    if not live or not graphs or media_state != "ok":
        return "unchecked", "Run readiness with a published incoming flow."
    from onechat.calling.chat_handoff import PROMPT
    from onechat.calling.client import request_voice
    from uuid import uuid4
    prompts = set()
    for graph in graphs.values():
        for node in graph["nodes"]:
            cfg = node.get("config", {})
            kind = node["type"]
            if (kind in ("greeting", "menu", "gather", "dial_extension", "hangup", "issue_selection")
                    or (kind in ("issue_select", "issue_link") and cfg.get("mode", "reference") == "reference")) and cfg.get("prompt"):
                prompts.add(cfg["prompt"])
            if kind in ("continue_chat", "continue_flow"):
                prompts.add(PROMPT)
    if not prompts:
        return "ok", "No static speech prompts in the published route."
    if len(prompts) > 64:
        return "warning", "Published route exceeds the 64-prompt readiness check limit."
    items = sorted(prompts)
    counts = dict.fromkeys(("cached", "missing", "invalid"), 0)
    try:
        for i in range(0, len(items), 8):
            batch = items[i:i+8]
            result = request_voice(frappe.local.site, "configuration-test",
                "config-prompts-"+uuid4().hex, "prompt_check", prompts=batch)
            if (set(result) != set(counts) or any(type(v) is not int or v < 0 for v in result.values())
                    or sum(result.values()) != len(batch)):
                raise ValueError("Invalid prompt check result.")
            for key in counts:
                counts[key] += result[key]
    except Exception:
        return "warning", "Prompt cache check unavailable. Verify the deployed voice engine version."
    if counts["invalid"]:
        return "blocked", f'{counts["invalid"]} published prompt assets are unreadable or invalid.'
    if counts["missing"]:
        return "warning", f'{counts["cached"]}/{len(items)} cached prompts valid. Missing prompts may use the legacy speech fallback.'
    return "ok", f'All {len(items)} published prompt assets passed the voice playback parser. Remote audio is not verified.'


def media_readiness(live=False):
    config = media_configuration()
    if config == "missing_endpoint":
        return "blocked", "Deployment must configure the voice service endpoint."
    if config == "missing_authentication":
        return "blocked", "Deployment must provision shared media authentication. The endpoint alone is insufficient."
    if not live:
        return "unchecked", "Run readiness checks to verify authenticated local control."
    if probe_media():
        return "ok", "Authenticated local control passed. Live WhatsApp audio is not verified."
    return "blocked", "Authenticated local control failed. Check service health, endpoint and shared authentication on the host."


def provider_checks(doc):
    # Never send the account credential to a configurable third-party URL.
    result = {"provider":False,"subscription":False,"calls_field":None}
    if str(doc.url).rstrip("/") != "https://graph.facebook.com":
        return result
    try:
        from onechat.whatsapp.accounts import graph
        phone, business = str(doc.phone_id), str(doc.business_id)
        if not phone.isdecimal() or not business.isdecimal():
            return result
        settings = graph(doc, phone+"/settings")
        result["provider"] = (settings.get("calling") or {}).get("status") == "ENABLED"
        data = graph(doc,business+"/subscribed_apps").get("data",[])
        match = next((r for r in data if str((r.get("whatsapp_business_api_data") or {}).get("id")) == str(doc.app_id)),None)
        result["subscription"] = bool(match)
        if match and isinstance(match.get("subscribed_fields"),list):
            result["calls_field"] = "calls" in match["subscribed_fields"]
    except Exception:
        pass
    return result


def readiness(doc, flow, live=False):
    from onechat.calling.ivr import snapshot
    from onechat.calling.unified import native_ref
    from onechat.calling.direct_agent import registered
    from onechat.calling.reservations import available_agent
    from onechat.workspace.session import can_read
    checks = []
    def add(key, label, state, detail):
        checks.append({"key":key,"label":label,"state":state,"detail":detail})
    add("account","WhatsApp account","ok" if doc.status=="Active" else "blocked","Account must be active.")
    try:
        secret_ok = bool(doc.get_password("app_secret",raise_exception=False))
    except Exception:
        secret_ok = False
    add("signature","Webhook signature","ok" if secret_ok else "blocked","Meta app secret is configured." if secret_ok else "Set the Meta app secret in Setup.")
    media_state, media_detail = media_readiness(live)
    add("media","Media service",media_state,media_detail)
    negotiation_state, negotiation_detail = negotiation_readiness(live, media_state)
    add("media_negotiation","Local WebRTC negotiation",negotiation_state,negotiation_detail)
    from onechat.calling.ivr import configured_flow
    valid = False
    graphs = {}
    selected = ""
    detail = "Publish an incoming WhatsApp call trigger matching this account."
    try:
        root = configured_flow(doc.name)
        if root:
            graphs = snapshot(doc.name,root)
            valid = all(can_read(FLOW,ref[7:]) for ref in graphs)
            if valid:
                selected = root[7:]
                detail = "Automatic incoming call route: " + selected
            else:
                graphs = {}
                detail = "The matching published flow is not accessible."
    except (ValueError, frappe.PermissionError) as exc:
        graphs = {}
        # Fixed details; never surface an arbitrary exception or restricted flow name.
        detail = ("Multiple or invalid incoming call triggers. Review active published flows and their account scope."
            if not isinstance(exc, frappe.PermissionError) else "The matching published flow is not accessible.")
    add("flow","Native incoming call trigger","ok" if valid else "blocked",detail)
    prompt_state, prompt_detail = prompt_asset_readiness(live, media_state, graphs)
    add("prompt_assets","Published IVR audio assets",prompt_state,prompt_detail)
    users = frappe.get_all("OneChat User",filters={"enabled":1},pluck="user",limit_page_length=200)
    eligible = [u for u in users if registered(u,doc.name)]
    available = sum(bool(available_agent(u)) for u in eligible)
    from onechat.inbox.visibility import teams_of
    for target in sorted({n["config"]["team"] for g in graphs.values() for n in g["nodes"] if n["type"]=="transfer"}):
        members = [u for u in eligible if target in teams_of(u)]
        count = sum(bool(available_agent(u)) for u in members)
        add("team:"+target,"Team: "+target,"ok" if count else "warning",f"{count} available of {len(members)} eligible members.")
    for target in sorted({n["config"]["user"] for g in graphs.values() for n in g["nodes"] if n["type"]=="transfer_user"}):
        add("agent:"+target,"Agent: "+target,"ok" if target in eligible and available_agent(target) else "warning","Selected agent must be available and authorized when the call arrives.")
    add("agents","Eligible agents","ok" if available else "warning",f"{available} available of {len(eligible)} registered account agents. Actual call routing also checks contact and team access.")
    add("emergency","Infrastructure stop","blocked" if cint(frappe.conf.get("onechat_voice_emergency_stop")) else "ok","Emergency stop overrides all account settings.")
    if live:
        try:
            from frappe.utils.scheduler import is_scheduler_inactive
            from frappe.utils.background_jobs import get_workers, get_queue
            scheduler_ok = not is_scheduler_inactive(verbose=False)
            from onechat.calling.queues import worker_health
            health = worker_health()
            short_ok = bool(health["prepare"]["workers"])
            long_ok = bool(health["ivr"]["workers"])
        except Exception:
            scheduler_ok = short_ok = long_ok = False
        add("scheduler","Scheduler","ok" if scheduler_ok else "blocked","Required for timeout and cleanup jobs.")
        from onechat.calling.queues import dedicated
        mode = "Dedicated" if dedicated() else "Shared (priority fallback)"
        add("short_worker","Call preparation worker","ok" if short_ok else "blocked",mode + ". Required for incoming call preparation.")
        add("long_worker","IVR worker","ok" if long_ok else "blocked",mode + ". Required for IVR execution.")
        add("voice_queue_isolation","Voice queue isolation","ok" if dedicated() and short_ok and long_ok else "warning","Provision dedicated call preparation and IVR workers to avoid ERP queue delays.")
        p = provider_checks(doc)
        add("provider","Meta calling","ok" if p["provider"] else "blocked","Meta number calling must report ENABLED.")
        add("subscription","Business app subscription","ok" if p["subscription"] else "blocked","Expected app must be subscribed to the business account.")
        add("webhook","Calls webhook field","ok" if p["calls_field"] is True else "blocked" if p["calls_field"] is False else "warning","Field subscription is not verifiable here; a real incoming call is required." if p["calls_field"] is None else "Calls field subscription.")
    else:
        for key,label in (("scheduler","Scheduler"),("short_worker","Short queue worker"),("long_worker","Long queue worker"),("provider","Meta calling"),("subscription","Business app subscription"),("webhook","Calls webhook field")):
            add(key,label,"unchecked","Run readiness checks.")
    fields = ["status","creation","contact","prepared","offer_received","provider_accepted"]
    if frappe.db.has_column("OneChat Voice Call","failure_stage"):
        fields.append("failure_stage")
    latest = frappe.db.get_value("OneChat Voice Call",{"account":doc.name},fields,order_by="creation desc",as_dict=True)
    state, receipt_detail = receipt_status(latest)
    add("receipt","Incoming call evidence",state,receipt_detail)
    return {"checks":checks,"ready":all(c["state"] not in ("blocked","unchecked") for c in checks),"flow":selected}


@frappe.whitelist()
def get_settings(account: str):
    doc = guard(account)
    return {"enabled":bool(doc.voice_enabled),
        "features":{key:bool(doc.get(key)) for key in FEATURES},**readiness(doc,None)}


@frappe.whitelist(methods=["POST"])
def check(account: str, flow: str | None=None):
    doc = guard(account)
    return readiness(doc,None,live=True)


@frappe.whitelist(methods=["POST"])
def save(account: str, flow: str | None=None, enabled: int=0, features=None):
    doc = guard(account,write=True)
    # Ignore the obsolete flow argument for older clients. Activation is
    # gated exclusively by the current published trigger resolution.
    values = normalize_features(frappe.parse_json(features)) if features is not None else {key:int(bool(doc.get(key))) for key in FEATURES}
    active = bool(cint(enabled))
    selected = ""
    if active:
        result = readiness(doc,None,live=True)
        if not result["ready"]:
            frappe.throw("Resolve blocked calling readiness checks before enabling.")
        selected = result["flow"]
    if not frappe.db.has_column(ACCOUNT,"voice_outbound"):
        if values.get("voice_outbound"):frappe.throw("Update the OneChat outbound schema first.")
        values.pop("voice_outbound",None)
    elif values.get("voice_outbound") and active:
        from onechat.calling.outbound_attempts import ready,capabilities
        if not ready() or not capabilities():frappe.throw("Outbound media service is not ready.")
    if not frappe.db.has_column(ACCOUNT,"voice_multi_call"):
        if values.get("voice_multi_call"):frappe.throw("Update the OneChat call switching schema first.")
        values.pop("voice_multi_call",None)
    elif values.get("voice_multi_call") and active:
        from onechat.calling.inbound_switch import ready
        if not ready():frappe.throw("Call switching schema is not ready.")
    if not frappe.db.has_column(ACCOUNT,"voice_mixed_call"):
        if values.get("voice_mixed_call"):frappe.throw("Update the OneChat mixed calling schema first.")
        values.pop("voice_mixed_call",None)
    elif values.get("voice_mixed_call") and active:
        from onechat.calling import inbound_switch,outbound_attempts
        if not values.get("voice_outbound") or not inbound_switch.ready() or not outbound_attempts.ready() or not outbound_attempts.capabilities():
            frappe.throw("Mixed calling requires enabled outbound calling and ready media and device schemas.")
    # Lock and recheck after network probes; only approved calling fields change.
    locked = frappe.get_doc(ACCOUNT,account,for_update=True)
    from onechat.workspace.session import require
    require(ACCOUNT,"write",account)
    if locked.modified != doc.modified:
        frappe.throw("Account changed during validation. Refresh and try again.")
    frappe.db.set_value(ACCOUNT,account,{"voice_enabled":int(active),**values})
    return {"enabled":active,"flow":selected}

def receipt_status(latest):
    if not latest:
        return "warning", "No incoming call recorded yet."
    detail = f"Last recorded call: {latest.status} ({latest.creation})."
    if latest.offer_received:
        detail += " Signed incoming offer received."
    if not latest.contact:
        detail += " No matched account contact; only public IVR is available."
    stages = {
        "offer_expired": "The cached offer expired before preparation.",
        "ended_before_preparation": "The caller or provider ended the call before preparation completed.",
        "preparation_timeout": "The queued incoming call was not prepared before expiry.",
        "provider_terminated_failed": "The provider reported unsuccessful call termination.",
        "ended_before_ivr_audio": "The call ended before the first IVR prompt completed or an agent answered.",
        "routing": "Published incoming flow could not be resolved or validated.",
        "media_negotiation": "Voice engine could not prepare a media answer.",
        "provider_pre_accept": "Provider pre-accept did not complete.",
        "provider_accept": "Provider accept did not complete.",
        "ivr_enqueue": "IVR scheduling did not complete.",
        "ivr_runtime": "The IVR runtime did not finish successfully.",
        "ivr_snapshot": "The frozen published flow could not be loaded.",
        "ivr_media_connection": "Remote caller media did not connect or was lost.",
        "ivr_play_request": "The media engine rejected the prompt playback request.",
        "ivr_playback": "The prompt did not finish playing successfully.",
        "ivr_media_control": "The media engine could not complete a playback control operation.",
    }
    stage = getattr(latest, "failure_stage", None)
    if stage in stages:
        return "warning", detail + " " + stages[stage]
    if latest.status in ("Failed", "Missed", "Rejected"):
        return "warning", detail + " The call did not complete successfully."
    if latest.prepared and latest.provider_accepted:
        return "ok", detail + " Provider accepted the call. Audible audio and DTMF are not certified."
    return "warning", detail + " Media preparation or provider acceptance has not completed."
