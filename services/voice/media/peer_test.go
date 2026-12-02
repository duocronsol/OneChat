package media

import (
	"context"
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
