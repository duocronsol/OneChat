"""Conservative window evidence from signed, account-bound inbound timestamps.
Cache loss means closed. A replay never opens a fresh 24-hour window.
No phone numbers or message content in cache keys/values.
"""
import time
import re
import frappe
from onechat.collaboration import keys

WINDOW=24*60*60
MARGIN=60
SENDER=re.compile(r"[1-9][0-9]{6,14}\Z")

def key(account,sender):
    return "onechat:mirror-window:"+keys.digest("onechat:mirror-window:v1",account,sender)

def stamp(value,now):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,12}",value):
        return None
    n=int(value)
    return n if now-WINDOW+MARGIN<n<=now else None

def observe(account,message,now=None):
    now=int(time.time()) if now is None else now
    if not isinstance(message,dict):return
    sender=message.get("from")
    if not isinstance(sender,str) or not SENDER.fullmatch(sender):return
    if message.get("type") not in ("text","image","audio","video","document","sticker","location","contacts","interactive","button"):return
    if not isinstance(message.get("id"),str) or not message["id"]:return
    ts=stamp(message.get("timestamp"),now)
    if ts is None:return
    k=key(account,sender)
    old=frappe.cache().get_value(k,use_local_cache=False)
    if type(old) is int and old>=ts:return
    frappe.cache().set_value(k,ts,expires_in_sec=ts+WINDOW-now)

def open_window(account,sender,now=None):
    now=int(time.time()) if now is None else now
    value=frappe.cache().get_value(key(account,sender),use_local_cache=False)
    return type(value) is int and now-WINDOW+MARGIN<value<=now
