package service

import (
 "bytes"
 "context"
 "crypto/sha256"
 "encoding/hex"
 "os"
 "path/filepath"
 "sort"
 "testing"
 "time"

 "github.com/duocronsol/OneChat/services/voice/media"
 "github.com/pion/webrtc/v4"
)

func testPage(packets ...[]byte) []byte {
 h:=make([]byte,27);copy(h,[]byte("OggS"));h[26]=byte(len(packets))
 for _,p:=range packets{h=append(h,byte(len(p)))}
 for _,p:=range packets{h=append(h,p...)}
 return h
}
func TestPromptOpusPackets(t *testing.T){
 head:=make([]byte,19);copy(head,[]byte("OpusHead"))
 tags:=[]byte("OpusTags")
 // CELT fullband 20ms, one frame.
 frame:=[]byte{0xf8,0xff,0xfe}
 data:=testPage(head,tags,frame,frame)
 packets,err:=opusPackets(bytes.NewReader(data))
 if err!=nil||len(packets)!=2||!bytes.Equal(packets[0],frame){t.Fatalf("unexpected parse: %v",err)}
 if _,err=opusPackets(bytes.NewReader(data[:len(data)-1]));err==nil{t.Fatal("truncated packet accepted")}
 if _,err=opusPackets(bytes.NewReader(testPage(head,tags,[]byte{0xf9,0})));err==nil{t.Fatal("unsupported frame accepted")}
}
func TestPromptOutputBound(t *testing.T){
 b:=&cappedBuffer{limit:3}
 if _,err:=b.Write([]byte{1,2,3});err!=nil{t.Fatal(err)}
 if _,err:=b.Write([]byte{4});err==nil{t.Fatal("limit ignored")}
}

func TestPromptPlaybackLoopback(t *testing.T){
 root:=t.TempDir()
 prompt:="Test prompt"
 hash:=sha256.Sum256([]byte(prompt))
 head:=make([]byte,19);copy(head,[]byte("OpusHead"))
 frame:=[]byte{0xf8,0xff,0xfe}
 packets:=[][]byte{head,[]byte("OpusTags")}
 for i:=0;i<30;i++{packets=append(packets,frame)}
 if err:=os.WriteFile(filepath.Join(root,hex.EncodeToString(hash[:])+".ogg"),testPage(packets...),0600);err!=nil{t.Fatal(err)}
 s:=&Server{Site:"test.local",Auth:Authenticator{Secret:testSecret},Prompts:PromptSource{Directory:root}}
 defer s.Close()
 caller,err:=media.NewPeer(media.Config{},"prompt-caller");if err!=nil{t.Fatal(err)};defer caller.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),25*time.Second);defer cancel()
 ready:=make(chan struct{},1);got:=make(chan []byte,1)
 caller.Connection.OnConnectionStateChange(func(st webrtc.PeerConnectionState){if st==webrtc.PeerConnectionStateConnected{select{case ready<-struct{}{}:default:}}})
 caller.Connection.OnTrack(func(track *webrtc.TrackRemote,_ *webrtc.RTPReceiver){for{p,_,e:=track.ReadRTP();if e!=nil{return};select{case got<-p.Payload:default:}}})
 offer,err:=caller.Offer(ctx);if err!=nil{t.Fatal(err)}
 r:=Request{Site:s.Site,Account:"123",Call:"prompt",Op:"caller_offer",SDP:offer}
 code,res:=signed(t,s,r,"offer")
 if code!=200{t.Fatalf("offer: %d",code)}
 if err=caller.SetAnswer(res["sdp"].(string));err!=nil{t.Fatal(err)}
 select{case <-ready:case <-ctx.Done():t.Fatal("not connected")}
 r.SDP="";r.Op="play";r.Prompt=prompt
 if code,_=signed(t,s,r,"play");code!=200{t.Fatalf("play: %d",code)}
 select{case payload:=<-got:if !bytes.Equal(payload,frame){t.Fatal("wrong prompt packet")};case <-ctx.Done():t.Fatal("no prompt RTP")}
 r.Op="stop_prompt";r.Prompt=""
 if code,_=signed(t,s,r,"stop");code!=200{t.Fatal(code)}
 r.Op="status";if code,res=signed(t,s,r,"status");code!=200||res["playback"]!="idle"{t.Fatal("not stopped")}
}

 
// Optional deployment validation of locally rendered assets. Never commit
// actual customer prompts or recordings to the test repository.
func TestStagedNeuralPromptAssets(t *testing.T) {
 dir:=os.Getenv("ONECHAT_TEST_PROMPT_DIR")
 if dir==""{t.Skip("no external staging directory")}
 entries,err:=os.ReadDir(dir);if err!=nil{t.Fatal("cannot open staging directory")}
 count:=0
 for _,entry:=range entries{
  name:=entry.Name()
  if filepath.Ext(name)!=".ogg"{continue}
  base:=name[:len(name)-4]
  if _,e:=hex.DecodeString(base);len(base)!=64||e!=nil{t.Fatal("invalid cache key")}
  info,e:=entry.Info();if e!=nil||!info.Mode().IsRegular()||info.Size()>maxOgg{t.Fatal("invalid staged asset")}
  file,e:=os.Open(filepath.Join(dir,name));if e!=nil{t.Fatal("cannot open staged asset")}
  packets,e:=opusPackets(file);file.Close()
  if e!=nil||len(packets)==0{t.Fatal("staged asset rejected by voice parser")}
  count++
 }
 if count==0{t.Fatal("no staged assets")}
 t.Logf("validated %d staged prompt assets",count)
}


// Exercise actual staged audio over a connected peer, not only file parsing.
func TestStagedNeuralPromptPlayback(t *testing.T) {
 dir:=os.Getenv("ONECHAT_TEST_PROMPT_DIR")
 if dir==""{t.Skip("no external staging directory")}
 entries,err:=os.ReadDir(dir);if err!=nil{t.Fatal("cannot read staging directory")}
 count:=0
 for _,entry:=range entries {
  if filepath.Ext(entry.Name())!=".ogg"{continue}
  count++
  data,err:=os.ReadFile(filepath.Join(dir,entry.Name()));if err!=nil{t.Fatal("asset unavailable")}
  expected,err:=opusPackets(bytes.NewReader(data));if err!=nil{t.Fatal("invalid asset")}
  t.Run("asset-"+string(rune('0'+count)),func(t *testing.T){
   prompt:="Synthetic playback validation"
   hash:=sha256.Sum256([]byte(prompt));root:=t.TempDir()
   if err:=os.WriteFile(filepath.Join(root,hex.EncodeToString(hash[:])+".ogg"),data,0600);err!=nil{t.Fatal("stage failed")}
   s:=&Server{Site:"test.local",Auth:Authenticator{Secret:testSecret},Prompts:PromptSource{Directory:root}}
   defer s.Close()
   caller,err:=media.NewPeer(media.Config{},"neural-caller");if err!=nil{t.Fatal(err)};defer caller.Close()
   ctx,cancel:=context.WithTimeout(context.Background(),40*time.Second);defer cancel()
   type receivedFrame struct { payload []byte; sequence uint16; stamp uint32; received time.Time }
   ready:=make(chan struct{},1);got:=make(chan receivedFrame,len(expected)+10)
   caller.Connection.OnConnectionStateChange(func(st webrtc.PeerConnectionState){if st==webrtc.PeerConnectionStateConnected{select{case ready<-struct{}{}:default:}}})
   caller.Connection.OnTrack(func(track *webrtc.TrackRemote,_ *webrtc.RTPReceiver){for{p,_,e:=track.ReadRTP();if e!=nil{return};select{case got<-receivedFrame{append([]byte(nil),p.Payload...),p.SequenceNumber,p.Timestamp,time.Now()}:default:}}})
   offer,err:=caller.Offer(ctx);if err!=nil{t.Fatal(err)}
   r:=Request{Site:s.Site,Account:"123",Call:"neural",Op:"caller_offer",SDP:offer}
   code,res:=signed(t,s,r,"offer");if code!=200{t.Fatal("offer failed")}
   if err=caller.SetAnswer(res["sdp"].(string));err!=nil{t.Fatal(err)}
   select{case <-ready:case <-ctx.Done():t.Fatal("connection timeout")}
   r.SDP="";r.Op="play";r.Prompt=prompt
   if code,_=signed(t,s,r,"play");code!=200{t.Fatal("play rejected")}
   // Require the real RTP payload sequence and completed playback.
   var previous receivedFrame
   var gaps []time.Duration
   for i,frame:=range expected {
    select{case packet:=<-got:
     if !bytes.Equal(packet.payload,frame){t.Fatal("audio payload differs")}
     if i>0 {
      if packet.sequence-previous.sequence!=1||packet.stamp-previous.stamp!=960{t.Fatal("non-continuous RTP clock")}
      gaps=append(gaps,packet.received.Sub(previous.received))
     }
     previous=packet
    case <-ctx.Done():t.Fatal("audio packet timeout")}
   }
   if len(gaps)>0 {
    sort.Slice(gaps,func(i,j int)bool{return gaps[i]<gaps[j]})
    t.Logf("frames=%d median_gap=%v p95_gap=%v max_gap=%v",len(expected),gaps[len(gaps)/2],gaps[(len(gaps)-1)*95/100],gaps[len(gaps)-1])
   }
   r.Prompt="";r.Op="status"
   code,res=signed(t,s,r,"status");if code!=200||res["playback"]!="done"{
    time.Sleep(100*time.Millisecond);code,res=signed(t,s,r,"status-retry")
    if code!=200||res["playback"]!="done"{t.Fatal("playback did not complete")}
   }
   r.Op="close";if code,_=signed(t,s,r,"close");code!=200{t.Fatal("close failed")}
  })
 }
 if count==0{t.Fatal("no assets")}
}


func TestPromptCheckIsReadOnlyAndScoped(t *testing.T) {
 root:=t.TempDir()
 head:=make([]byte,19);copy(head,[]byte("OpusHead"))
 hash:=sha256.Sum256([]byte("cached"))
 if err:=os.WriteFile(filepath.Join(root,hex.EncodeToString(hash[:])+".ogg"),testPage(head,[]byte("OpusTags"),[]byte{0xf8,0xff,0xfe}),0600);err!=nil{t.Fatal(err)}
 hash=sha256.Sum256([]byte("invalid"))
 if err:=os.WriteFile(filepath.Join(root,hex.EncodeToString(hash[:])+".ogg"),[]byte("invalid"),0600);err!=nil{t.Fatal(err)}
 s:=&Server{Site:"test.local",Auth:Authenticator{Secret:testSecret},Prompts:PromptSource{Directory:root},MaxSessions:1}
 defer s.Close()
 req:=Request{Site:s.Site,Account:"configuration-test",Call:"check",Op:"prompt_check",Prompts:[]string{"cached","missing","invalid"}}
 code,res:=signed(t,s,req,"check-1")
 if code!=200||res["cached"]!=float64(1)||res["missing"]!=float64(1)||res["invalid"]!=float64(1){t.Fatal("wrong aggregate status")}
 if len(s.sessions)!=0||len(s.ended)!=0{t.Fatal("allocated session")}
 req.Site="other.local";if code,_=signed(t,s,req,"check-2");code!=400{t.Fatal("cross-site check accepted")}
 req.Site=s.Site;req.Prompts=nil;if code,_=signed(t,s,req,"check-3");code!=400{t.Fatal("empty check accepted")}
 req.Prompts=make([]string,17);if code,_=signed(t,s,req,"check-4");code!=400{t.Fatal("oversize check accepted")}
}

func TestCachedPromptRejectsSymlink(t *testing.T) {
 root:=t.TempDir()
 hash:=sha256.Sum256([]byte("symlink"))
 if err:=os.Symlink(filepath.Join(root,"absent"),filepath.Join(root,hex.EncodeToString(hash[:])+".ogg"));err!=nil{t.Fatal(err)}
 _,state:=(PromptSource{Directory:root}).cached("symlink")
 if state!="invalid"{t.Fatal("symlink accepted")}
}
