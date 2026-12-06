"""Trusted synthetic workline capacity check; no Meta calls, no usable remote peer.

Run on an initialized site console only when sufficient media capacity is
available. Two independent, candidate-free test offers share one synthetic
phone scope. Check that closing one never closes the other. No live SDP,
account identifiers, credentials or media are returned.
"""
from uuid import uuid4

def probe(site, request):
    scope="configuration-test"
    keys=["config-parallel-"+uuid4().hex for _ in range(2)]
    offer="\r\n".join([
        "v=0","o=- 123456 2 IN IP4 127.0.0.1","s=-","t=0 0",
        "a=group:BUNDLE 0","a=msid-semantic: WMS *",
        "m=audio 9 UDP/TLS/RTP/SAVPF 111 101","c=IN IP4 0.0.0.0",
        "a=mid:0","a=ice-ufrag:synt","a=ice-pwd:syntheticpassword1234567890",
        "a=fingerprint:sha-256 "+":".join(["AA"]*32),
        "a=setup:actpass","a=sendrecv","a=rtcp-mux",
        "a=rtpmap:111 opus/48000/2","a=rtpmap:101 telephone-event/8000","",
    ])
    result={"parallel_offers":False,"independent_close":False,"cleanup":False}
    def negotiate(key):
        answer=request(site,scope,key,"caller_offer",offer).get("sdp")
        return isinstance(answer,str) and answer.startswith("v=0") and any(line.startswith("a=candidate:") for line in answer.splitlines())
    try:
        # Do not share Frappe thread-local state in the caller: request must
        # be a thread-safe adapter or use sequential admission with both
        # sessions alive simultaneously. The site console uses sequential
        # admission below, proving coexistence rather than throughput.
        result["parallel_offers"]=all([negotiate(key) for key in keys])
        if result["parallel_offers"]:
            status=request(site,scope,keys[1],"status")
            before=status.get("caller") not in (None,"absent","closed")
            closed=request(site,scope,keys[0],"close").get("ok") is True
            after=request(site,scope,keys[1],"status").get("caller") not in (None,"absent","closed")
            first_gone=False
            try:
                request(site,scope,keys[0],"status")
            except Exception:
                first_gone=True
            result["independent_close"]=before and closed and after and first_gone
    finally:
        closed=[]
        for key in keys:
            try:closed.append(request(site,scope,key,"close").get("ok") is True)
            except Exception:closed.append(False)
        result["cleanup"]=all(closed)
    return result

def execute():
    import frappe
    from onechat.calling.client import request_voice
    from onechat.calling.settings import media_configuration
    if media_configuration()!="configured":raise RuntimeError("Media service unavailable.")
    if frappe.db.count("OneChat Voice Call",{"status":["in",["Ringing","IVR","Queued","Connected","Held"]]}):
        raise RuntimeError("Do not run synthetic capacity check during active calls.")
    return probe(frappe.local.site,request_voice)
