package service

import (
 "bytes"
 "context"
 "crypto/hmac"
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "fmt"
 "net/http"
 "net/http/httptest"
 "strconv"
 "testing"
 "time"

 "github.com/duocronsol/OneChat/services/voice/media"
 "github.com/pion/rtp"
 "github.com/pion/webrtc/v4"
)

var testSecret=[]byte("01234567890123456789012345678901")

func signed(t *testing.T,s *Server,r Request,nonce string)(int,map[string]any){
 t.Helper()
 body,err:=json.Marshal(r);if err!=nil{t.Fatal(err)}
 req:=httptest.NewRequest(http.MethodPost,"/v1/session",bytes.NewReader(body))
 stamp:=strconv.FormatInt(time.Now().Unix(),10)
 mac:=hmac.New(sha256.New,testSecret);mac.Write([]byte(stamp+"\n"+nonce+"\n"));mac.Write(body)
 req.Header.Set("X-Voice-Timestamp",stamp);req.Header.Set("X-Voice-Nonce",nonce)
 req.Header.Set("X-Voice-Signature",hex.EncodeToString(mac.Sum(nil)))
 w:=httptest.NewRecorder();s.ServeHTTP(w,req)
 var response map[string]any
 if err=json.Unmarshal(w.Body.Bytes(),&response);err!=nil{t.Fatal(err)}
 return w.Code,response
}
func TestScopeReplayAndClosedSession(t *testing.T){
 s:=&Server{Site:"test.local",Auth:Authenticator{Secret:testSecret}}
 defer s.Close()
 r:=Request{Site:"other.local",Account:"123",Call:"call1",Op:"close"}
 if code,_:=signed(t,s,r,"1");code!=400{t.Fatalf("wrong scope: %d",code)}
 r.Site=s.Site
 if code,_:=signed(t,s,r,"2");code!=200{t.Fatalf("close: %d",code)}
 if code,_:=signed(t,s,r,"2");code!=401{t.Fatalf("replay: %d",code)}
 r.Op="caller_offer";r.SDP="v=0"
 if code,_:=signed(t,s,r,"3");code!=409{t.Fatalf("resurrected: %d",code)}
}
func TestCapacityAndExpiry(t *testing.T){
 s:=&Server{Site:"test.local",MaxSessions:1}
 defer s.Close()
 a:=Request{Site:s.Site,Account:"123",Call:"a"}
 b:=a;b.Call="b"
 if _,err:=s.get(a,true);err!=nil{t.Fatal(err)}
 if _,err:=s.get(b,true);err==nil{t.Fatal("capacity not enforced")}
 s.Sweep(time.Now().Add(4*time.Minute))
 if _,err:=s.get(b,true);err!=nil{t.Fatal(err)}
 if _,err:=s.get(a,true);err==nil{t.Fatal("expired call revived")}
}
func TestRTPContinuity(t *testing.T){
 r:=rewriter{}
 a:=r.packet(&rtp.Packet{Header:rtp.Header{Version:2,SSRC:1,SequenceNumber:100,Timestamp:1000}})
 b:=r.packet(&rtp.Packet{Header:rtp.Header{Version:2,SSRC:1,SequenceNumber:101,Timestamp:1960}})
 c:=r.packet(&rtp.Packet{Header:rtp.Header{Version:2,SSRC:2,SequenceNumber:5,Timestamp:10}})
 if b.SequenceNumber!=a.SequenceNumber+1 || b.Timestamp!=a.Timestamp+960 || c.SequenceNumber!=b.SequenceNumber+1 || c.Timestamp!=b.Timestamp+960{t.Fatal("discontinuity")}
}
func TestAuthenticatedBidirectionalBridge(t *testing.T){
 s:=&Server{Site:"test.local",Auth:Authenticator{Secret:testSecret}}
 defer s.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),30*time.Second);defer cancel()
 caller,err:=media.NewPeer(media.Config{},"caller");if err!=nil{t.Fatal(err)};defer caller.Close()
 agent,err:=media.NewPeer(media.Config{},"agent");if err!=nil{t.Fatal(err)};defer agent.Close()
 receivedCaller,receivedAgent:=make(chan byte,32),make(chan byte,32)
 readyCaller,readyAgent:=make(chan struct{},1),make(chan struct{},1)
 watch:=func(p *media.Peer,ready chan struct{},received chan byte){
  p.Connection.OnConnectionStateChange(func(st webrtc.PeerConnectionState){if st==webrtc.PeerConnectionStateConnected{select{case ready<-struct{}{}:default:}}})
  p.Connection.OnTrack(func(track *webrtc.TrackRemote,_ *webrtc.RTPReceiver){for{pkt,_,err:=track.ReadRTP();if err!=nil{return};if len(pkt.Payload)>0{select{case received<-pkt.Payload[0]:default:}}}})
 }
 watch(caller,readyCaller,receivedCaller);watch(agent,readyAgent,receivedAgent)
 r:=Request{Site:s.Site,Account:"123",Call:"bridge"}
 for i,p:=range []*media.Peer{caller,agent}{
  offer,err:=p.Offer(ctx);if err!=nil{t.Fatal(err)}
  r.Op=[]string{"caller_offer","agent_offer"}[i];r.SDP=offer
  code,res:=signed(t,s,r,fmt.Sprintf("offer%d",i))
  if code!=200{t.Fatalf("offer failed: %d %v",code,res)}
  answer,ok:=res["sdp"].(string);if !ok{t.Fatal("missing answer")}
  if err=p.SetAnswer(answer);err!=nil{t.Fatal(err)}
 }
 for _,ch:=range []chan struct{}{readyCaller,readyAgent}{select{case <-ch:case <-ctx.Done():t.Fatal("ICE connection timeout")}}
 // The bridge forwards encoded RTP payload bytes unchanged; no audio decoding.
 // Send several packets so both remote tracks have been discovered by Pion.
 for i:=uint16(1);i<=25;i++{
  for j,p:=range []*media.Peer{caller,agent}{
   payload:=[]byte{byte(7+j),0xff,0xfe}
   err=p.Audio.WriteRTP(&rtp.Packet{Header:rtp.Header{Version:2,SequenceNumber:i,Timestamp:uint32(i)*960,SSRC:uint32(j+1)},Payload:payload})
   if err!=nil{t.Fatal(err)}
  };time.Sleep(20*time.Millisecond)
 }
 for i,ch:=range []chan byte{receivedCaller,receivedAgent}{
  select{case value:=<-ch:if value!=byte(8-i){t.Fatalf("wrong direction: %d",value)}
  case <-ctx.Done():t.Fatalf("no RTP forwarded to peer %d",i)}
 }
 r.SDP="";r.Op="hold";if code,_:=signed(t,s,r,"hold");code!=200{t.Fatal(code)}
 r.Op="status";if code,res:=signed(t,s,r,"status");code!=200 || res["held"]!=true{t.Fatal("hold failed")}
 r.Op="resume";if code,_:=signed(t,s,r,"resume");code!=200{t.Fatal(code)}
 r.Op="detach_agent";if code,_:=signed(t,s,r,"detach");code!=200{t.Fatal(code)}
 r.Op="status";if code,res:=signed(t,s,r,"status2");code!=200 || res["agent"]!="absent"{t.Fatal("detach failed")}
 r.Op="close";if code,_:=signed(t,s,r,"close");code!=200{t.Fatal(code)}
}
