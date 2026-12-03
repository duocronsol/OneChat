// SPDX-License-Identifier: AGPL-3.0-only
// Adapted from shridarpatil/whatomate internal/calling/webrtc.go,
// commit f341507fcbdcd79502e596f06f97d394df29a3ef. See ../README.md.
package media

import (
	"context"
	"errors"
	"fmt"
	"net"

	"github.com/pion/interceptor"
	"github.com/pion/webrtc/v4"
)

type Config struct {
	ICEServers []webrtc.ICEServer
	RelayOnly bool
	UDPPortMin uint16
	UDPPortMax uint16
	PublicIP string
	BindIP string
}

type Peer struct {
	Connection *webrtc.PeerConnection
	Audio *webrtc.TrackLocalStaticRTP
}

// NewPeer creates a single audio peer. The caller owns Close and must install
// exactly one OnTrack reader before exchanging SDP. No call is accepted at Meta.
func NewPeer(config Config, streamID string) (*Peer, error) {
	engine := &webrtc.MediaEngine{}
	for _, codec := range []webrtc.RTPCodecParameters{
		{RTPCodecCapability: webrtc.RTPCodecCapability{MimeType: webrtc.MimeTypeOpus, ClockRate: 48000, Channels: 2}, PayloadType: 111},
		{RTPCodecCapability: webrtc.RTPCodecCapability{MimeType: "audio/telephone-event", ClockRate: 8000}, PayloadType: 101},
	} {
		if err := engine.RegisterCodec(codec, webrtc.RTPCodecTypeAudio); err != nil {
			return nil, err
		}
	}
	settings := webrtc.SettingEngine{}
	if config.UDPPortMin != 0 || config.UDPPortMax != 0 {
		if config.UDPPortMin == 0 || config.UDPPortMax < config.UDPPortMin {
			return nil, errors.New("invalid UDP port range")
		}
		if err := settings.SetEphemeralUDPPortRange(config.UDPPortMin, config.UDPPortMax); err != nil {
			return nil, err
		}
	}
	// On a directly addressed server, use only the intended local IP.
	// Do not advertise Docker or other private-interface ports as public.
	if config.BindIP != "" {
		bind := net.ParseIP(config.BindIP)
		if bind == nil || bind.IsUnspecified() || bind.IsLoopback() || bind.IsMulticast() {
			return nil, errors.New("invalid media bind address")
		}
		addresses, err := net.InterfaceAddrs()
		if err != nil { return nil, errors.New("media interface discovery failed") }
		found := false
		for _, address := range addresses {
			if ip, _, e := net.ParseCIDR(address.String()); e == nil && ip.Equal(bind) { found = true; break }
		}
		if !found { return nil, errors.New("media bind address unavailable") }
		settings.SetIPFilter(func(ip net.IP) bool { return ip.Equal(bind) })
		if bind.To4() != nil {
			settings.SetNetworkTypes([]webrtc.NetworkType{webrtc.NetworkTypeUDP4})
		} else {
			settings.SetNetworkTypes([]webrtc.NetworkType{webrtc.NetworkTypeUDP6})
		}
	}
	if config.PublicIP != "" && !config.RelayOnly && (config.BindIP == "" || !net.ParseIP(config.PublicIP).Equal(net.ParseIP(config.BindIP))) {
		if err := settings.SetICEAddressRewriteRules(webrtc.ICEAddressRewriteRule{
			External: []string{config.PublicIP}, AsCandidateType: webrtc.ICECandidateTypeHost,
		}); err != nil {
			return nil, err
		}
	}
	ice := webrtc.Configuration{ICEServers: config.ICEServers}
	if config.RelayOnly {
		if len(config.ICEServers) == 0 {
			return nil, errors.New("relay-only mode requires an ICE server")
		}
		ice.ICETransportPolicy = webrtc.ICETransportPolicyRelay
	}
	registry := &interceptor.Registry{}
	if err := webrtc.RegisterDefaultInterceptors(engine, registry); err != nil {
		return nil, err
	}
	api := webrtc.NewAPI(webrtc.WithMediaEngine(engine), webrtc.WithSettingEngine(settings), webrtc.WithInterceptorRegistry(registry))
	pc, err := api.NewPeerConnection(ice)
	if err != nil {
		return nil, err
	}
	audio, err := webrtc.NewTrackLocalStaticRTP(webrtc.RTPCodecCapability{MimeType: webrtc.MimeTypeOpus, ClockRate: 48000, Channels: 2}, "audio", streamID)
	if err != nil {
		pc.Close()
		return nil, err
	}
	sender, err := pc.AddTrack(audio)
	if err != nil {
		pc.Close()
		return nil, err
	}
	go func() {
		// Drain RTCP so interceptors and feedback remain functional.
		buf := make([]byte, 1500)
		for {
			if _, _, err := sender.Read(buf); err != nil {
				return
			}
		}
	}()
	return &Peer{Connection: pc, Audio: audio}, nil
}

func (p *Peer) Close() error { return p.Connection.Close() }

func (p *Peer) Answer(ctx context.Context, offer string) (string, error) {
	if err := p.Connection.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeOffer, SDP: offer}); err != nil {
		return "", fmt.Errorf("invalid remote offer: %w", err)
	}
	answer, err := p.Connection.CreateAnswer(nil)
	if err != nil {
		return "", err
	}
	return p.localSDP(ctx, answer)
}

func (p *Peer) Offer(ctx context.Context) (string, error) {
	offer, err := p.Connection.CreateOffer(nil)
	if err != nil {
		return "", err
	}
	return p.localSDP(ctx, offer)
}

func (p *Peer) SetAnswer(answer string) error {
	return p.Connection.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeAnswer, SDP: answer})
}

func (p *Peer) localSDP(ctx context.Context, desc webrtc.SessionDescription) (string, error) {
	done := webrtc.GatheringCompletePromise(p.Connection)
	if err := p.Connection.SetLocalDescription(desc); err != nil {
		return "", err
	}
	select {
	case <-ctx.Done():
		return "", ctx.Err()
	case <-done:
	}
	if local := p.Connection.LocalDescription(); local != nil {
		return local.SDP, nil
	}
	return "", errors.New("missing local description")
}
