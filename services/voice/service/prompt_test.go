package service

import (
 "bytes"
 "context"
 "crypto/sha256"
 "encoding/hex"
 "os"
 "path/filepath"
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
