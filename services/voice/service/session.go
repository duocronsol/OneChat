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
 "sync/atomic"
 "time"

 "github.com/duocronsol/OneChat/services/voice/media"
 "github.com/pion/webrtc/v4"
 "github.com/pion/rtp"
)

type Session struct {
 mu sync.Mutex
 internal,transferred bool
 callerBinding,agentBinding *peerBinding
 caller,agent *media.Peer
 callerOffer,agentOffer [32]byte
 callerAnswer,agentAnswer string
 outboundOffer string
 outboundAnswerHash [32]byte
 outbound, outboundAnswered bool
 held,closed bool
 digits []byte
 holdCancel context.CancelFunc
 holdGeneration uint64
 playCancel context.CancelFunc
 playState string
 playGeneration uint64
 created,last time.Time
 callerSeq,agentSeq,mobileSeq rewriter
 mobile *mobileRace
 handoffEpochs map[string]bool
 attended *attendedTransfer
 attendedEpochs map[string]bool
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
 role:="system";if fromCaller{role="caller"};s.attachRole(peer,role)
}
func (s *Session) attachMobile(peer *media.Peer){s.attachRole(peer,"whatsapp")}
type peerRoute struct{session *Session;role string;conference *conferenceSession;candidate string}
type peerBinding struct{route atomic.Pointer[peerRoute]}
func (s *Session) attachRole(peer *media.Peer, role string) {
 binding:=&peerBinding{}
 binding.route.Store(&peerRoute{session:s,role:role})
 if s.internal {
  if role=="caller"{s.callerBinding=binding}else if role=="system"{s.agentBinding=binding}
 }
 peer.Connection.OnTrack(func(track *webrtc.TrackRemote, receiver *webrtc.RTPReceiver) {
  var decoder media.Decoder
  for {
   pkt,_,err:=track.ReadRTP()
   if err!=nil{return}
   mime:=""
   for _,codec:=range receiver.GetParameters().Codecs {
    if uint8(codec.PayloadType)==pkt.PayloadType {mime=codec.MimeType;break}
   }
   route:=binding.route.Load()
   if route==nil{return}
   if route.conference!=nil {
    if !strings.EqualFold(mime,webrtc.MimeTypeOpus){continue}
    if !route.conference.pushAdopted(binding,route,peer,pkt){return};continue
   }
   s,role:=route.session,route.role
   fromCaller:=role=="caller"
   s.mu.Lock()
   if binding.route.Load()!=route{s.mu.Unlock();continue}
   if s.closed {s.mu.Unlock();return}
   if role=="system"&&s.attendedBound()&&s.attended.peer==peer {s.mu.Unlock();continue}
   if (fromCaller && s.caller!=peer)||(role=="system"&&s.agent!=peer)||(role=="whatsapp"&&(s.mobile==nil||s.mobile.peer!=peer)) {s.mu.Unlock();return}
   if fromCaller && strings.EqualFold(mime,"audio/telephone-event") {
    if digit,ok:=decoder.Decode(pkt.SSRC,pkt.Timestamp,pkt.Payload);ok && !s.mobileBound() && s.agent==nil && len(s.digits)<32 {s.digits=append(s.digits,digit)}
    s.mu.Unlock();continue
   }
   if !strings.EqualFold(mime,webrtc.MimeTypeOpus) || s.held {s.mu.Unlock();continue}
   dst,r:=s.caller,&s.callerSeq
   if fromCaller {dst,r=s.agent,&s.agentSeq}
   if m:=s.mobile;s.mobileBound() {
    if m.closing||m.active==""||(!fromCaller&&m.active!=role){s.mu.Unlock();continue}
    if fromCaller&&m.active=="whatsapp"{dst,r=m.peer,&s.mobileSeq}
   }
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
 return s.answerScoped(ctx,cfg,role,offer,nil)
}
func (s *Session) answerScoped(ctx context.Context,cfg media.Config,role,offer string,request *Request) (string,error) {
 s.mu.Lock()
 if s.closed||s.transferred {s.mu.Unlock();return "",errors.New("closed session")}
 if role=="agent" {
  if m:=s.mobile;s.mobileBound() {
   if (m.handoff && m.active=="system") || request==nil||(request.Op!=""&&m.handoff!=strings.HasPrefix(request.Op,"handoff_"))||request.Epoch!=m.epoch||request.Endpoint!="system"||request.Candidate!=m.system||request.Revision!=0||m.revision!=0||m.closing||m.isolated=="system"||time.Now().Unix()>=m.expires {s.mu.Unlock();return "",errMobile}
  } else if request!=nil{s.mu.Unlock();return "",errMobile}
 }
 if role=="caller" && s.outbound {s.mu.Unlock();return "",errors.New("outbound session")}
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
 var attended *media.Peer;if s.attended!=nil{attended=s.attended.peer;s.attended.peer=nil}
 var mobile *media.Peer;if s.mobile!=nil{mobile=s.mobile.peer;s.mobile.peer=nil;s.mobile.active="";s.mobile.closing=true}
 s.mu.Unlock()
 if a!=nil {a.Close()};if b!=nil {b.Close()};if mobile!=nil{mobile.Close()};if attended!=nil{attended.Close()}
}
func (s *Session) detachAgent() {
 s.mu.Lock();if s.mobileBound()||s.attendedBound(){s.mu.Unlock();return};s.stopHoldLocked();s.held=s.outbound;p:=s.agent;s.agent=nil;s.agentAnswer="";s.last=time.Now();s.callerSeq.reset=true;s.agentSeq=rewriter{};s.mu.Unlock()
 if p!=nil {p.Close()}
}
func (s *Session) setHold(held bool, frames [][]byte) {
 s.mu.Lock();defer s.mu.Unlock()
 if s.mobileBound() || s.attendedBound() || s.closed || s.held==held || (s.outbound && !held) {return}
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
 Outbound bool `json:"outbound"`
 OutboundAnswered bool `json:"outbound_answered"`
 HandoffOriginEpoch string `json:"handoff_origin_epoch"`
 HandoffOriginRevision int `json:"handoff_origin_revision"`
}
func (s *Session) status() Status {
 s.mu.Lock();defer s.mu.Unlock()
 r:=Status{Caller:"absent",Agent:"absent",CallerICE:"absent",AgentICE:"absent",Held:s.held,Playback:s.playState,Outbound:s.outbound,OutboundAnswered:s.outboundAnswered}
 if s.mobile!=nil && !s.mobileBound() {r.HandoffOriginEpoch=s.mobile.epoch;r.HandoffOriginRevision=s.mobile.revision}
 if s.caller!=nil {r.Caller=s.caller.Connection.ConnectionState().String();r.CallerICE=s.caller.Connection.ICEConnectionState().String()}
 if s.agent!=nil {r.Agent=s.agent.Connection.ConnectionState().String();r.AgentICE=s.agent.Connection.ICEConnectionState().String()}
 return r
}
func (s *Session) drainDigits() string {
 s.mu.Lock();defer s.mu.Unlock()
 d:=string(s.digits);s.digits=nil;return d
}

// Generate the external leg offer, idempotently, under a distinct outbound
// session key. No provider call is made by the media service.
func (s *Session) createOutbound(ctx context.Context,cfg media.Config) (string,error) {
 s.mu.Lock()
 if s.closed {s.mu.Unlock();return "",errors.New("closed session")}
 if s.outbound && s.caller!=nil && s.outboundOffer!="" {offer:=s.outboundOffer;s.mu.Unlock();return offer,nil}
 if s.caller!=nil || s.agent!=nil || s.outbound {s.mu.Unlock();return "",errors.New("session already allocated")}
 peer,err:=media.NewPeer(cfg,"caller")
 if err!=nil{s.mu.Unlock();return "",err}
 s.outbound=true;s.held=true;s.caller=peer;s.attach(peer,true)
 s.mu.Unlock()
 offer,err:=peer.Offer(ctx)
 s.mu.Lock()
 if err!=nil || s.closed || s.caller!=peer {
  if s.caller==peer{s.caller=nil}
  s.mu.Unlock();peer.Close();return "",errors.New("outbound offer unavailable")
 }
 s.outboundOffer=offer;s.last=time.Now();s.mu.Unlock()
 return offer,nil
}

func (s *Session) applyOutboundAnswer(answer string) error {
 s.mu.Lock();defer s.mu.Unlock()
 if s.closed || !s.outbound || s.caller==nil || s.outboundOffer=="" {return errors.New("outbound offer unavailable")}
 hash:=sha256.Sum256([]byte(answer))
 if s.outboundAnswered {
  if hash==s.outboundAnswerHash{return nil}
  return errors.New("conflicting answer")
 }
 if err:=s.caller.SetAnswer(answer);err!=nil{return err}
 s.outboundAnswered=true;s.outboundAnswerHash=hash;s.last=time.Now()
 return nil
}
func (s *Session) enableOutbound() error {
 s.mu.Lock();defer s.mu.Unlock()
 if s.closed || !s.outbound || !s.outboundAnswered || s.caller==nil || s.agent==nil {return errors.New("outbound media unavailable")}
 if s.caller.Connection.ConnectionState()!=webrtc.PeerConnectionStateConnected || s.agent.Connection.ConnectionState()!=webrtc.PeerConnectionStateConnected {return errors.New("outbound media not connected")}
 s.stopHoldLocked();s.held=false;s.callerSeq.reset=true;s.agentSeq.reset=true;s.last=time.Now()
 return nil
}
