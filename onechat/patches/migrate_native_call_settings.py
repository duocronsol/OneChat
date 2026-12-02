"""Copy explicit native settings and feature preferences; never activate calling."""
import frappe


def execute():
    from onechat.calling.ivr import snapshot
    from onechat.calling.unified import native_ref
    from onechat.calling.settings import FEATURES
    mapping = frappe.conf.get("onechat_voice_unified_flows") or {}
    if not isinstance(mapping,dict):
        mapping = {}
    for account in frappe.get_all("OneChat Account",filters={"channel":"WhatsApp"},pluck="name"):
        if frappe.db.get_value("OneChat Account",account,"voice_flow"):
            continue
        values = {key:int(isinstance(frappe.conf.get(old),list) and account in frappe.conf.get(old)) for key,old in FEATURES.items()}
        if not values["voice_cta"]:
            values["voice_correlation"] = 0
        if not values["voice_correlation"]:
            values["voice_invitation_route"] = 0
        flow = mapping.get(account)
        if flow:
            try:
                snapshot(account,native_ref(flow))
                values["voice_flow"] = flow
            except ValueError:
                pass
        frappe.db.set_value("OneChat Account",account,{"voice_enabled":0,**values})
