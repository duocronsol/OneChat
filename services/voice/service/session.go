// SPDX-License-Identifier: AGPL-3.0-only
// Voice session and bridge adapted conceptually from Whatomate
// internal/calling/session.go and bridge.go at f341507fcbdcd79502e596f06f97d394df29a3ef.
// Uses a single reader per remote track; media never passes through Frappe.
package service

import (
 "context"
 "crypto/sha256"
 "errors"
 "strings"
 "sync"
 "time"

 "github.com/duocronsol/OneChat/services/voice/media"
 "github.com/pion/webrtc/v4"
 "github.com/pion/rtp"
)

type Session struct {
 mu sync.Mutex
 caller,agent *media.Peer
 callerOffer,agentOffer [32]byte
 callerAnswer,agentAnswer string
 held,closed bool
 digits []byte
 holdCancel context.CancelFunc
 holdGeneration uint64
 playCancel context.CancelFunc
 playState string
 playGeneration uint64
 created,last time.Time
 callerSeq,agentSeq rewriter
}

// Rewrite each outgoing RTP stream continuously across track changes.
// The timestamp offset is rebased on source SSRC changes and after hold.
type rewriter struct {
 initialized bool
 source uint32
 inTS,outTS uint32
 seq uint16
 reset bool
}
func (r *rewriter) packet(p *rtp.Packet) *rtp.Packet {
 q:=*p
 q.Header=p.Header
 if !r.initialized {
  r.initialized=true;r.source=p.SSRC;r.inTS=p.Timestamp;r.outTS=p.Timestamp;r.seq=p.SequenceNumber
 } else {
  r.seq++
  delta:=p.Timestamp-r.inTS
  if r.reset || r.source!=p.SSRC || delta>48000*2 {delta=960}
  r.outTS+=delta;r.inTS=p.Timestamp;r.source=p.SSRC;r.reset=false
 }
 q.SequenceNumber=r.seq;q.Timestamp=r.outTS
 // Source extension IDs belong to the source's SDP, not the destination's.
 q.Header.Extension=false;q.Header.Extensions=nil
 q.Header.CSRC=nil
 return &q
}

func (s *Session) attach(peer *media.Peer, fromCaller bool) {
 peer.Connection.OnTrack(func(track *webrtc.TrackRemote, receiver *webrtc.RTPReceiver) {
  var decoder media.Decoder
  for {
   pkt,_,err:=track.ReadRTP()
   if err!=nil{return}
   mime:=""
   for _,codec:=range receiver.GetParameters().Codecs {
    if uint8(codec.PayloadType)==pkt.PayloadType {mime=codec.MimeType;break}
   }
   s.mu.Lock()
   if s.closed {s.mu.Unlock();return}
   if (fromCaller && s.caller!=peer)||(!fromCaller && s.agent!=peer) {s.mu.Unlock();return}
   if fromCaller && strings.EqualFold(mime,"audio/telephone-event") {
    if digit,ok:=decoder.Decode(pkt.SSRC,pkt.Timestamp,pkt.Payload);ok && s.agent==nil && len(s.digits)<32 {s.digits=append(s.digits,digit)}
    s.mu.Unlock();continue
   }
   if !strings.EqualFold(mime,webrtc.MimeTypeOpus) || s.held {s.mu.Unlock();continue}
   dst,r:=s.caller,&s.callerSeq
   if fromCaller {dst,r=s.agent,&s.agentSeq}
   if dst!=nil {
    packet:=r.packet(pkt)
    // Pion writes synchronously; serialize with replacement and closing.
    _=dst.Audio.WriteRTP(packet)
   }
   s.mu.Unlock()
  }
 })
}

func (s *Session) answer(ctx context.Context,cfg media.Config,role,offer string) (string,error) {
 s.mu.Lock()
 if s.closed {s.mu.Unlock();return "",errors.New("closed session")}
 current,oldHash,answer:=s.caller,s.callerOffer,s.callerAnswer
 if role=="agent" {current,oldHash,answer=s.agent,s.agentOffer,s.agentAnswer}
 hash:=sha256.Sum256([]byte(offer))
 if current!=nil {
  s.mu.Unlock()
  if hash==oldHash && answer!="" {return answer,nil}
  return "",errors.New("peer already exists")
 }
 peer,err:=media.NewPeer(cfg,role)
 if err!=nil{s.mu.Unlock();return "",err}
 if role=="caller" {s.caller=peer;s.callerOffer=hash} else {s.stopPromptLocked();s.digits=nil;s.agent=peer;s.agentOffer=hash}
 s.attach(peer,role=="caller")
 s.mu.Unlock()
 answer,err=peer.Answer(ctx,offer)
 s.mu.Lock()
 if s.closed || (role=="caller" && s.caller!=peer)||(role=="agent" && s.agent!=peer) {s.mu.Unlock();peer.Close();return "",errors.New("peer removed")}
 if err!=nil {
  if role=="caller" {s.caller=nil} else {s.agent=nil}
  s.mu.Unlock();peer.Close();return "",err
 }
 if role=="caller" {s.callerAnswer=answer} else {s.agentAnswer=answer}
 s.last=time.Now();s.mu.Unlock()
 return answer,nil
}

func (s *Session) close() {
 s.mu.Lock()
 s.closed=true;s.stopHoldLocked();s.stopPromptLocked(); a,b:=s.caller,s.agent;s.caller=nil;s.agent=nil;s.digits=nil
 s.mu.Unlock()
 if a!=nil {a.Close()};if b!=nil {b.Close()}
}
func (s *Session) detachAgent() {
 s.mu.Lock();s.stopHoldLocked();s.held=false;p:=s.agent;s.agent=nil;s.agentAnswer="";s.last=time.Now();s.callerSeq.reset=true;s.agentSeq=rewriter{};s.mu.Unlock()
 if p!=nil {p.Close()}
}
func (s *Session) setHold(held bool, frames [][]byte) {
 s.mu.Lock();defer s.mu.Unlock()
 if s.closed || s.held==held {return}
 s.stopHoldLocked()
 s.callerSeq.reset=true;s.agentSeq.reset=true;s.held=held
 if held && s.caller!=nil && s.agent!=nil && len(frames)>0 {s.startHoldLocked(frames)}
}
type Status struct {
 Caller string `json:"caller"`
 CallerICE string `json:"caller_ice"`
 AgentICE string `json:"agent_ice"`
 Agent string `json:"agent"`
 Held bool `json:"held"`
 Playback string `json:"playback"`
}
func (s *Session) status() Status {
 s.mu.Lock();defer s.mu.Unlock()
 r:=Status{Caller:"absent",Agent:"absent",CallerICE:"absent",AgentICE:"absent",Held:s.held,Playback:s.playState}
 if s.caller!=nil {r.Caller=s.caller.Connection.ConnectionState().String();r.CallerICE=s.caller.Connection.ICEConnectionState().String()}
 if s.agent!=nil {r.Agent=s.agent.Connection.ConnectionState().String();r.AgentICE=s.agent.Connection.ICEConnectionState().String()}
 return r
}
func (s *Session) drainDigits() string {
 s.mu.Lock();defer s.mu.Unlock()
 d:=string(s.digits);s.digits=nil;return d
}
