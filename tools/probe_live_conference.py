"""Synthetic three-browser media probe. No DB writes, no provider/customer traffic."""
import argparse,secrets,time
import frappe
from playwright.sync_api import sync_playwright
from onechat.calling import conference_media as media
from onechat.calling.internal_signal import configured_ice

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--site",required=True)
parser.add_argument("--sites-path",required=True)
parser.add_argument("--chromium",required=True,help="Existing Chromium or headless-shell binary")
parser.add_argument("--transport",choices=("udp","tcp"),default="udp")
parser.add_argument("--confirm-live-probe",action="store_true",required=True,help="Explicitly reserve three synthetic media seats on this site")
args=parser.parse_args()
frappe.init(site=args.site,sites_path=args.sites_path)
frappe.connect()
room=secrets.token_hex(32)
ids=[secrets.token_hex(16) for _ in range(3)]
freqs=[440,700,1000]
created=False
try:
    for dt,states in [("OneChat Call Session",["Ringing","Connecting","Connected"]),("OneChat Voice Call",["Ringing","IVR","Queued","Connected","Held"]),("OneChat Conference",["Open","Closing"])]:
        assert not frappe.db.count(dt,{"status":["in",states]}), "Active call; probe postponed"
    assert media.available(), "Conference unavailable"
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chromium,args=["--no-sandbox","--autoplay-policy=no-user-gesture-required","--disable-background-timer-throttling","--disable-renderer-backgrounding","--disable-backgrounding-occluded-windows"],headless=True)
        pages=[]
        for i in range(3):
            ice=[s for s in configured_ice("conference-probe-"+secrets.token_hex(16)) if s.get("credential")]
            assert ice and ice[0].get("credential")
            ice[0]["urls"]=[url for url in ice[0]["urls"] if ("transport="+args.transport) in url or ("transport=" not in url and args.transport=="udp" and url.startswith("turn:"))]
            assert ice[0]["urls"],"Requested TURN transport is not configured"
            media.control(room,"reserve",ids[i]);created=True
            page=browser.new_page()
            page.set_content("<html><body>OneChat synthetic media probe</body></html>")
            offer=page.evaluate("""async ({ice,freq})=>{
                const pc=window.pc=new RTCPeerConnection({iceServers:ice,iceTransportPolicy:"relay"});
                const ctx=window.ctx=new AudioContext(); await ctx.resume();
                const oscillator=ctx.createOscillator(),gain=ctx.createGain(),dest=ctx.createMediaStreamDestination();
                oscillator.frequency.value=freq;gain.gain.value=0.08;oscillator.connect(gain).connect(dest);const localAnalyser=window.localAnalyser=ctx.createAnalyser();localAnalyser.fftSize=4096;gain.connect(localAnalyser);const silent=ctx.createGain();silent.gain.value=0;localAnalyser.connect(silent).connect(ctx.destination);oscillator.start();window.oscillator=oscillator;window.dest=dest;
                pc.addTrack(dest.stream.getAudioTracks()[0],dest.stream);
                pc.ontrack=e=>{const stream=new MediaStream([e.track]);const audio=window.audio=document.createElement("audio");audio.autoplay=true;audio.volume=0.05;audio.srcObject=stream;document.body.appendChild(audio);audio.play().catch(()=>{});const source=ctx.createMediaStreamSource(stream);const analyser=window.analyser=ctx.createAnalyser();analyser.fftSize=4096;analyser.smoothingTimeConstant=0.1;source.connect(analyser);const zero=ctx.createGain();zero.gain.value=0;analyser.connect(zero).connect(ctx.destination);window.source=source;};
                await pc.setLocalDescription(await pc.createOffer());
                await new Promise((resolve,reject)=>{if(pc.iceGatheringState==="complete")return resolve();let timer=setTimeout(()=>reject(new Error("ICE gather timeout")),14000);pc.addEventListener("icegatheringstatechange",()=>{if(pc.iceGatheringState==="complete"){clearTimeout(timer);resolve();}});});
                if(!pc.localDescription.sdp.includes("typ relay"))throw new Error("No relay candidate");
                return pc.localDescription.sdp;
            }""",{"ice":ice,"freq":freqs[i]})
            answer=media.control(room,"offer",ids[i],sdp=offer)["sdp"]
            page.evaluate("""async sdp=>{await pc.setRemoteDescription({type:"answer",sdp});}""",answer)
            pages.append(page)
        for i,page in enumerate(pages):
            page.wait_for_function("pc.connectionState === \"connected\"",timeout=18000)
            state=media.control(room,"status",ids[i])
            assert state["connected"] and not state["active"], "Expected connected isolated leg"
            selected=page.evaluate("""async()=>{const s=await pc.getStats();for(const v of s.values())if(v.type==="transport"&&v.selectedCandidatePairId){const pair=s.get(v.selectedCandidatePairId);return s.get(pair.localCandidateId).candidateType;}return null;}""")
            assert selected=="relay",f"Unexpected candidate type {selected}"
            print(f"Peer {i+1}: authenticated TURN relay and DTLS connected",flush=True)
        for i in range(3):
            media.control(room,"command",ids[i],revision=1,action="activate")
        for i in range(3):
            media.control(room,"heartbeat",ids[i])
        time.sleep(2)
        def samples():
            return [page.evaluate("""async freqs=>{if(!window.analyser)return null;let frames=[];for(let k=0;k<12;k++){const a=new Float32Array(analyser.frequencyBinCount);analyser.getFloatFrequencyData(a);frames.push(freqs.map(f=>{const b=Math.round(f*analyser.fftSize/ctx.sampleRate);return Math.max(...a.slice(b-2,b+3));}));await new Promise(r=>setTimeout(r,60));}return freqs.map((_,i)=>Math.max(...frames.map(a=>a[i])));}""",freqs) for page in pages]
        values=samples()
        for i,page in enumerate(pages):
            details=page.evaluate("""async()=>{const stats=await pc.getStats();let rows=[];for(const s of stats.values()){if(["inbound-rtp","outbound-rtp","media-source"].includes(s.type))rows.push({type:s.type,kind:s.kind,packetsSent:s.packetsSent,packetsReceived:s.packetsReceived,bytesSent:s.bytesSent,bytesReceived:s.bytesReceived,totalAudioEnergy:s.totalAudioEnergy,totalSamplesDuration:s.totalSamplesDuration,audioLevel:s.audioLevel,concealedSamples:s.concealedSamples});}let a=new Float32Array(localAnalyser.frequencyBinCount);localAnalyser.getFloatFrequencyData(a);return {state:ctx.state,time:ctx.currentTime,localPeak:Math.max(...a),remote:!!analyser,playing:window.audio&&!audio.paused,track:window.audio&&audio.srcObject.getAudioTracks()[0].readyState,rows};}""")
            assert any(row.get("type")=="inbound-rtp" and (row.get("packetsReceived") or 0)>0 and (row.get("totalSamplesDuration") or 0)>0 for row in details["rows"]),f"No decoded audio at peer {i+1}"
            print("Peer",i+1,"decoded inbound audio; spectra",values[i],flush=True)
        for i,row in enumerate(values):
            assert row is not None,f"No remote track for peer {i+1}"
            other=[row[j] for j in range(3) if j!=i]
            assert min(other)>-60 and min(other)>row[i]+12,(i,row)
            print(f"Peer {i+1}: both other tones present; own tone suppressed",flush=True)
        media.control(room,"command",ids[2],revision=2,action="hold")
        assert media.control(room,"status",ids[2])["held"]
        time.sleep(4)
        values=samples()
        print("Hold spectra",values,flush=True)
        for i in (0,1):
            assert values[i][1-i]>-60 and values[i][1-i]>values[i][2]+12,(i,values[i])
        print("Hold isolates third participant without interrupting first two",flush=True)
        media.control(room,"command",ids[2],revision=3,action="resume")
        assert not media.control(room,"status",ids[2])["held"]
        time.sleep(4)
        values=samples()
        print("Resume spectra",values,flush=True)
        for i,row in enumerate(values):
            assert min(row[j] for j in range(3) if j!=i)>-60
        print("Resume restores all three participants: PASS",flush=True)
        browser.close()
finally:
    try:
        if created:
            media.control(room,"close")
            print("Synthetic conference closed",flush=True)
    finally:
        frappe.destroy()
