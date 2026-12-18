"""Actual permission/attachment integration, rolled back. No provider I/O."""
import base64,secrets,io
import frappe
from PIL import Image
from unittest.mock import patch
from onechat.collaboration import api,media,threads as t,activity,alerts,search,group_expansion as expand
from onechat.calling import extensions
from onechat.workspace import push_outbox

def nonce():return secrets.token_hex(16)
def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Expected permission denial")
def invalid(fn):
    try:fn()
    except frappe.ValidationError:return
    raise AssertionError("Expected validation error")
def run():
    assert media.ready()
    users=[r["user"] for r in extensions.directory()["rows"] if t.registered(r["user"])]
    a,b,c=users[:3]
    counts={dt:frappe.db.count(dt) for dt in (*t.TABLES,media.ATTACHMENT,"OneChat Message","OneChat Voice Call","OneChat Push Delivery")}
    try:
        with patch.object(frappe,"publish_realtime") as realtime,patch.object(push_outbox,"enqueue") as push:
            frappe.set_user(a)
            thread=api.create_group([b],"Synthetic media "+nonce(),"Group",nonce())["name"]
            payload=base64.b64encode(b"Private collaboration test").decode()
            n=nonce()
            args=dict(thread=thread,filename="notes.txt",encoded=payload,nonce=n,caption="Synthetic caption")
            row=media.send(**args)
            assert media.send(**args)==row
            assert push.call_count==1
            invalid(lambda:media.send(**{**args,"encoded":base64.b64encode(b"Different").decode()}))
            invalid(lambda:api.send_message(thread,"Synthetic caption",n))
            meta=next(r["attachment"] for r in api.timeline(thread)["rows"] if r["name"]==row["name"])
            assert meta["filename"]=="notes.txt" and "payload" not in meta and "sha256" not in meta
            assert media.fetch(thread,row["name"])["payload"]==payload
            from openpyxl import Workbook
            workbook=Workbook();workbook.active["A1"]="Synthetic attachment"
            excel=io.BytesIO();workbook.save(excel)
            excel_payload=base64.b64encode(excel.getvalue()).decode()
            spreadsheet=media.send(thread,"ASM Plan of action.xlsx",excel_payload,nonce(),caption="Synthetic Excel")
            assert media.fetch(thread,spreadsheet["name"])["payload"]==excel_payload
            assert media.fetch(thread,spreadsheet["name"])["mime"]=="application/octet-stream"
            assert [r["name"] for r in search.messages(thread,"synthetic caption")["rows"]]==[row["name"]]
            assert not search.messages(thread,"%%")["rows"]
            buf=io.BytesIO();Image.new("RGB",(2,2)).save(buf,format="PNG")
            picture=media.send(thread,"image.png",base64.b64encode(buf.getvalue()).decode(),nonce())
            voice=media.send(thread,"voice.ogg",base64.b64encode(b"OggS"+b"x"*50).decode(),nonce(),voice_note=1,reply_to=row["name"])
            frappe.set_user(b)
            assert media.fetch(thread,picture["name"])["mime"]=="image/png"
            assert media.fetch(thread,spreadsheet["name"])["payload"]==excel_payload
            assert media.fetch(thread,voice["name"])["voice_note"]==1
            assert any(r["thread"]==thread for r in alerts.pending()["rows"])
            api.mark_read(thread, max(r["sequence"] for r in api.timeline(thread)["rows"]))
            assert any(c.args[0]=="onechat_internal_read" and c.kwargs["user"]==b and c.kwargs["after_commit"] for c in realtime.call_args_list)
            assert all(r["thread"]!=thread for r in alerts.pending()["rows"])
            frappe.set_user(c)
            deny(lambda:media.fetch(thread,row["name"]))
            deny(lambda:media.fetch(thread,spreadsheet["name"]))
            deny(lambda:search.messages(thread,"synthetic"))
            deny(lambda:media.send(**args))
            frappe.set_user(a)
            api.add_member(thread,c)
            frappe.set_user(c)
            deny(lambda:media.fetch(thread,row["name"]))
            assert not search.messages(thread,"synthetic")["rows"]
            frappe.set_user(a)
            later=media.send(thread,"later.txt",payload,nonce())
            frappe.set_user(c)
            assert media.fetch(thread,later["name"])["payload"]==payload
            assert [r["name"] for r in search.messages(thread,"later.txt")["rows"]]==[later["name"]]
            frappe.set_user(a)
            api.remove_member(thread,b)
            frappe.set_user(b)
            deny(lambda:media.fetch(thread,picture["name"]))
            deny(lambda:media.fetch(thread,spreadsheet["name"]))
            deny(lambda:search.messages(thread,"synthetic"))
            frappe.set_user(a)
            api.add_member(thread,b)
            frappe.set_user(b)
            deny(lambda:media.fetch(thread,picture["name"]))
            deny(lambda:media.fetch(thread,later["name"]))
            frappe.set_user(a)
            dm=api.open_dm(b)["name"]
            dm_msg=api.send_message(dm,"DM-only synthetic content",nonce())
            choice=expand.candidates(dm,[c])["rows"]
            assert any(r["name"]==thread for r in choice)
            reused=expand.expand(dm,[c],nonce(),existing=thread)
            assert reused["name"]==thread
            new=expand.expand(dm,[c],nonce(),title="Synthetic new group")["name"]
            assert new!=dm and new!=thread
            frappe.set_user(c)
            assert not any(r["name"]==dm_msg["name"] for r in api.timeline(new)["rows"])
            deny(lambda:api.timeline(dm))
            deny(lambda:expand.candidates(dm,[a]))
            print("dm_expansion_explicit_group_reuse_no_dm_history",True)
            print("attachment_idempotence_metadata_only_member_revocation_join_cutoff",True)
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("synthetic_rows_rolled_back_no_provider_messages_calls_or_push",True)

if __name__=="__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2]);frappe.connect();frappe.set_user("Administrator")
    try:run()
    finally:frappe.db.rollback();frappe.destroy()
