package media

import (
	"context"
	"net"
	"strings"
	"testing"
	"time"

	"github.com/pion/webrtc/v4"
)

func TestOfferAnswer(t *testing.T) {
	a, err := NewPeer(Config{}, "test-a")
	if err != nil { t.Fatal(err) }
	defer a.Close()
	b, err := NewPeer(Config{}, "test-b")
	if err != nil { t.Fatal(err) }
	defer b.Close()
	connected := make(chan struct{}, 1)
	b.Connection.OnConnectionStateChange(func(s webrtc.PeerConnectionState) {
		if s == webrtc.PeerConnectionStateConnected { select { case connected <- struct{}{}: default: } }
	})
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	offer, err := a.Offer(ctx)
	if err != nil { t.Fatal(err) }
	answer, err := b.Answer(ctx, offer)
	if err != nil { t.Fatal(err) }
	if err = a.SetAnswer(answer); err != nil { t.Fatal(err) }
	select {
	case <-connected:
	case <-ctx.Done(): t.Fatal("ICE connection did not establish")
	}
}

func TestInvalidRange(t *testing.T) {
	if p, err := NewPeer(Config{UDPPortMin: 2000, UDPPortMax: 1000}, "invalid"); err == nil {
		p.Close()
		t.Fatal("accepted invalid range")
	}
}

func TestPublicRewriteAnswer(t *testing.T) {
	a, err := NewPeer(Config{}, "synthetic-offer")
	if err != nil { t.Fatal(err) }
	defer a.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	offer, err := a.Offer(ctx)
	if err != nil { t.Fatal(err) }
	b, err := NewPeer(Config{PublicIP: "192.0.2.123"}, "synthetic-answer")
	if err != nil { t.Fatal(err) }
	defer b.Close()
	answer, err := b.Answer(ctx, offer)
	if err != nil { t.Fatal(err) }
	if !strings.Contains(answer, "192.0.2.123") || !strings.Contains(answer, "a=candidate:") {
		t.Fatal("advertised public candidate missing")
	}
}


func TestExplicitBindRejectsUnavailableAddress(t *testing.T) {
 for _,ip:=range []string{"127.0.0.1","0.0.0.0","not-an-ip","192.0.2.123"} {
  if p,e:=NewPeer(Config{BindIP:ip},"invalid");e==nil{p.Close();t.Fatal("accepted invalid bind address")}
 }
}

func TestExplicitBindWithICELitePeer(t *testing.T) {
 addresses,err:=net.InterfaceAddrs();if err!=nil{t.Fatal(err)}
 var ip net.IP
 for _,addr:=range addresses{
  v,_,e:=net.ParseCIDR(addr.String())
  if e==nil&&v.To4()!=nil&&!v.IsLoopback()&&v.IsGlobalUnicast(){ip=v;break}
 }
 if ip==nil{t.Skip("no usable non-loopback IPv4 interface")}
 engine:=&webrtc.MediaEngine{};if err=engine.RegisterDefaultCodecs();err!=nil{t.Fatal(err)}
 settings:=webrtc.SettingEngine{};settings.SetLite(true)
 settings.SetIPFilter(func(candidate net.IP)bool{return candidate.Equal(ip)})
 settings.SetNetworkTypes([]webrtc.NetworkType{webrtc.NetworkTypeUDP4})
 remote,err:=webrtc.NewAPI(webrtc.WithMediaEngine(engine),webrtc.WithSettingEngine(settings)).NewPeerConnection(webrtc.Configuration{})
 if err!=nil{t.Fatal(err)};defer remote.Close()
 if _,err=remote.AddTransceiverFromKind(webrtc.RTPCodecTypeAudio);err!=nil{t.Fatal(err)}
 caller,err:=NewPeer(Config{PublicIP:ip.String(),BindIP:ip.String()},"answer");if err!=nil{t.Fatal(err)};defer caller.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),20*time.Second);defer cancel()
 offer,err:=remote.CreateOffer(nil);if err!=nil{t.Fatal(err)}
 gathered:=webrtc.GatheringCompletePromise(remote);if err=remote.SetLocalDescription(offer);err!=nil{t.Fatal(err)}
 select{case <-gathered:case <-ctx.Done():t.Fatal("offer gather timeout")}
 if !strings.Contains(remote.LocalDescription().SDP,"a=ice-lite"){t.Fatal("ICE-lite offer missing")}
 answer,err:=caller.Answer(ctx,remote.LocalDescription().SDP);if err!=nil{t.Fatal(err)}
 count:=0
 for _,line:=range strings.Split(answer,"\n"){
  if strings.HasPrefix(line,"a=candidate:"){
   fields:=strings.Fields(line);if len(fields)<8||fields[4]!=ip.String(){t.Fatal("unintended candidate address")};count++
  }
 }
 if count<1||count>2{t.Fatalf("expected only bound IPv4 components; got %d",count)}
 if err=remote.SetRemoteDescription(webrtc.SessionDescription{Type:webrtc.SDPTypeAnswer,SDP:answer});err!=nil{t.Fatal(err)}
 ticker:=time.NewTicker(50*time.Millisecond);defer ticker.Stop()
 for {
  if caller.Connection.ConnectionState()==webrtc.PeerConnectionStateConnected{return}
  select{case <-ticker.C:case <-ctx.Done():t.Fatal("ICE-lite connection failed")}
 }
}
