package service

import (
 "bytes"
 "context"
 "os"
 "path/filepath"
 "testing"
 "time"

 "github.com/duocronsol/OneChat/services/voice/media"
 "github.com/pion/webrtc/v4"
)

func TestLoadHoldAsset(t *testing.T) {
 if frames,err:=LoadHoldAsset("");err!=nil||frames!=nil{t.Fatal("empty hold configuration rejected")}
 if _,err:=LoadHoldAsset("relative.ogg");err==nil{t.Fatal("relative hold asset accepted")}
 head:=make([]byte,19);copy(head,[]byte("OpusHead"))
 frame:=[]byte{0xf8,0xff,0xfe}
 path:=filepath.Join(t.TempDir(),"hold.ogg")
 if err:=os.WriteFile(path,testPage(head,[]byte("OpusTags"),frame),0600);err!=nil{t.Fatal(err)}
 frames,err:=LoadHoldAsset(path)
 if err!=nil||len(frames)!=1||!bytes.Equal(frames[0],frame){t.Fatal("hold asset failed to load")}
 if err=os.WriteFile(path,[]byte("bad"),0600);err!=nil{t.Fatal(err)}
 if _,err=LoadHoldAsset(path);err==nil{t.Fatal("invalid hold asset accepted")}
}
func TestHoldMediaLoopAndStop(t *testing.T){
 frame:=[]byte{0xf8,0xff,0xfe}
 s:=&Server{Site:"test.local",Auth:Authenticator{Secret:testSecret},HoldFrames:[][]byte{frame}}
 defer s.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),30*time.Second);defer cancel()
 caller,err:=media.NewPeer(media.Config{},"hold-caller");if err!=nil{t.Fatal(err)};defer caller.Close()
 agent,err:=media.NewPeer(media.Config{},"hold-agent");if err!=nil{t.Fatal(err)};defer agent.Close()
 got:=make(chan []byte,8)
 caller.Connection.OnTrack(func(track *webrtc.TrackRemote,_ *webrtc.RTPReceiver){for{p,_,e:=track.ReadRTP();if e!=nil{return};select{case got<-p.Payload:default:}}})
 for i,p:=range []*media.Peer{caller,agent}{
  ready:=make(chan struct{},1)
  p.Connection.OnConnectionStateChange(func(st webrtc.PeerConnectionState){if st==webrtc.PeerConnectionStateConnected{select{case ready<-struct{}{}:default:}}})
  offer,err:=p.Offer(ctx);if err!=nil{t.Fatal(err)}
  op:="caller_offer";if i==1{op="agent_offer"}
  r:=Request{Site:s.Site,Account:"123",Call:"hold",Op:op,SDP:offer}
  code,res:=signed(t,s,r,op);if code!=200{t.Fatalf("offer %d",code)}
  if err=p.SetAnswer(res["sdp"].(string));err!=nil{t.Fatal(err)}
  select{case <-ready:case <-ctx.Done():t.Fatal("not connected")}
 }
 r:=Request{Site:s.Site,Account:"123",Call:"hold",Op:"hold"}
 if code,_:=signed(t,s,r,"hold");code!=200{t.Fatal(code)}
 for i:=0;i<2;i++{select{case p:=<-got:if !bytes.Equal(p,frame){t.Fatal("unexpected hold RTP")};case <-ctx.Done():t.Fatal("hold loop absent")}}
 r.Op="resume";if code,_:=signed(t,s,r,"resume");code!=200{t.Fatal(code)}
 v,err:=s.get(r,false);if err!=nil{t.Fatal(err)}
 v.mu.Lock();held,cancelled:=v.held,v.holdCancel==nil;v.mu.Unlock()
 if held||!cancelled{t.Fatal("hold not stopped")}
 r.Op="hold";if code,_:=signed(t,s,r,"hold-again");code!=200{t.Fatal(code)}
 r.Op="detach_agent";if code,_:=signed(t,s,r,"detach");code!=200{t.Fatal(code)}
 v.mu.Lock();held,cancelled=v.held,v.holdCancel==nil;v.mu.Unlock()
 if held||!cancelled{t.Fatal("hold not stopped on transfer")}
}
