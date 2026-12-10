package service

import (
 "context"
 "encoding/json"
 "errors"
 "io"
 "net/http"
 "strings"
 "sync"
 "time"

 "github.com/duocronsol/OneChat/services/voice/media"
)

type Request struct {
 Site string `json:"site"`
 Account string `json:"account"`
 Call string `json:"call"`
 Op string `json:"op"`
 SDP string `json:"sdp,omitempty"`
 Prompt string `json:"prompt,omitempty"`
 Prompts []string `json:"prompts,omitempty"`
 Epoch string `json:"epoch,omitempty"`
 System string `json:"system,omitempty"`
 Whatsapp string `json:"whatsapp,omitempty"`
 Expires int64 `json:"expires,omitempty"`
 Revision int `json:"revision,omitempty"`
 Endpoint string `json:"endpoint,omitempty"`
 Candidate string `json:"candidate,omitempty"`
 Effect string `json:"effect,omitempty"`
 Action string `json:"action,omitempty"`
 Source string `json:"source,omitempty"`
 PreviousEpoch string `json:"previous_epoch,omitempty"`
 PreviousRevision int `json:"previous_revision,omitempty"`
}
type sessionKey struct{site,account,call string}
type Server struct {
 Site string
 Auth Authenticator
 Config media.Config
 Prompts PromptSource
 HoldFrames [][]byte
 MaxSessions int
 // Not exposed by the production launcher; test-only until acceptance.
 MobilePilot bool
 HandoffPilot bool
 InternalPilot bool
 AttendedPilot bool
 ConferencePilot bool
 conferences map[sessionKey]*conferenceSession
 splices map[sessionKey]spliceRecord
 conversions map[sessionKey]conferenceConversion
 mu sync.Mutex
 sessions map[sessionKey]*Session
 // Recently closed IDs prevent stale connect retries resurrecting a call.
 ended map[sessionKey]time.Time
}
func (s *Server) Sweep(now time.Time) {
 var closing []*Session
 var expiredPeers []*media.Peer
 s.mu.Lock()
 for k,v:=range s.conversions {if !v.expires.After(now){delete(s.conversions,k)}}
 for k,v:=range s.splices {if !v.expires.After(now){delete(s.splices,k)}}
 for k,v:=range s.ended {if !v.After(now){delete(s.ended,k)}}
 for k,c:=range s.conferences {if c.expire(now){c.close();delete(s.conferences,k);s.ended[k]=now.Add(10*time.Minute)}}
 for k,v:=range s.sessions {
  v.mu.Lock();expiredPeers=append(expiredPeers,v.expireMobileLocked(now)...);expiredPeers=append(expiredPeers,v.expireAttendedLocked(now));expired:=now.Sub(v.created)>2*time.Hour || (v.agent==nil && (v.mobile==nil||v.mobile.active!="whatsapp") && now.Sub(v.last)>3*time.Minute) || (v.caller==nil && now.Sub(v.last)>time.Minute);v.mu.Unlock()
  if expired {v.mu.Lock();v.closed=true;v.mu.Unlock();delete(s.sessions,k);s.ended[k]=now.Add(10*time.Minute);closing=append(closing,v)}
 }
 s.mu.Unlock()
 for _,p:=range expiredPeers{if p!=nil{p.Close()}}
 for _,v:=range closing {v.close()}
}
func (s *Server) Close() {
 s.mu.Lock();all:=s.sessions;s.sessions=nil;rooms:=s.conferences;s.conferences=nil;s.mu.Unlock()
 for _,c:=range rooms {c.close()}
 for _,v:=range all {v.close()}
}
// Called with Server.mu; a mobile candidate reserves one extra session
// capacity slot for its entire parent lifetime.
func (s *Server) usedLocked()int {
 used:=len(s.sessions)
 for _,c:=range s.conferences {used+=c.count()}
 for _,v:=range s.sessions{v.mu.Lock();if v.mobileBound(){used++};if v.attendedBound(){used++};v.mu.Unlock()}
 return used
}
func (s *Server) bindMobile(r Request)error{
 s.mu.Lock();defer s.mu.Unlock()
 v:=s.sessions[sessionKey{r.Site,r.Account,r.Call}]
 if v==nil{return errMobile}
 v.mu.Lock();bound:=v.mobile!=nil;v.mu.Unlock()
 limit:=s.MaxSessions;if limit<=0{limit=16}
 if !bound&&s.usedLocked()>=limit{return errMobile}
 return v.bindMobile(r)
}
func (s *Server) get(r Request,create bool) (*Session,error) {
 k:=sessionKey{r.Site,r.Account,r.Call}
 s.mu.Lock();defer s.mu.Unlock()
 if s.sessions==nil{s.sessions=make(map[sessionKey]*Session)}
 if s.ended==nil{s.ended=make(map[sessionKey]time.Time)}
 if _,ok:=s.ended[k];ok{return nil,errors.New("session ended")}
 if _,ok:=s.splices[k];ok&&s.sessions[k]==nil{return nil,errors.New("session ended")}
 if v:=s.sessions[k];v!=nil{return v,nil}
 if !create{return nil,errors.New("unknown session")}
 limit:=s.MaxSessions;if limit<=0{limit=16}
 if s.usedLocked()>=limit || len(s.ended)>=10000{return nil,errors.New("session capacity")}
 v:=&Session{created:time.Now(),last:time.Now(),internal:r.Account==spliceAccount};s.sessions[k]=v;return v,nil
}
func (s *Server) end(r Request) {
 k:=sessionKey{r.Site,r.Account,r.Call}
 s.mu.Lock()
 v:=s.sessions[k];if v!=nil{v.mu.Lock();v.closed=true;v.mu.Unlock()};delete(s.sessions,k)
 if s.ended==nil{s.ended=make(map[sessionKey]time.Time)}
 if v!=nil || len(s.ended)<10000 {s.ended[k]=time.Now().Add(10*time.Minute)}
 s.mu.Unlock()
 if v!=nil{v.close()}
}
func write(w http.ResponseWriter,code int,value any) {
 w.Header().Set("Content-Type","application/json");w.Header().Set("Cache-Control","no-store");w.WriteHeader(code);_ = json.NewEncoder(w).Encode(value)
}
func (s *Server) ServeHTTP(w http.ResponseWriter,r *http.Request) {
 if r.URL.Path=="/health" && r.Method=="GET" {write(w,200,map[string]bool{"ok":true});return}
 if r.URL.Path!="/v1/session" || r.Method!="POST" {write(w,404,map[string]string{"error":"not found"});return}
 body,err:=io.ReadAll(http.MaxBytesReader(w,r.Body,MaxBody))
 if err!=nil {write(w,413,map[string]string{"error":"invalid request"});return}
 if s.Auth.Verify(body,r.Header.Get("X-Voice-Timestamp"),r.Header.Get("X-Voice-Nonce"),r.Header.Get("X-Voice-Signature"),time.Now())!=nil {
  write(w,401,map[string]string{"error":"unauthorized"});return
 }
 var req Request
 if json.Unmarshal(body,&req)!=nil || req.Site!=s.Site || !identifier.MatchString(req.Account)||!identifier.MatchString(req.Call) {
  write(w,400,map[string]string{"error":"invalid scope"});return
 }
 if req.Op=="capabilities" {
  if req.SDP!=""||req.Prompt!=""||len(req.Prompts)!=0{write(w,400,map[string]string{"error":"invalid capability check"});return}
  s.mu.Lock();used:=s.usedLocked();limit:=s.MaxSessions;s.mu.Unlock();if limit<=0{limit=16}
  write(w,200,map[string]any{"outbound":true,"used":used,"limit":limit,"mobile_pilot":s.MobilePilot,"handoff_pilot":s.MobilePilot&&s.HandoffPilot,"internal_splice":s.InternalPilot&&s.AttendedPilot,"internal_anchor_pilot":s.InternalPilot,"attended_pilot":s.AttendedPilot,"outbound_attended":s.AttendedPilot,"conference_convert":s.ConferencePilot&&s.InternalPilot&&media.ConferenceCodecAvailable(),"conference_pilot":s.ConferencePilot&&media.ConferenceCodecAvailable()});return
 }
 if req.Op=="conference_convert"||req.Op=="conference_convert_status"||req.Op=="conference_convert_abort"{s.serveConversion(w,req);return}
 if req.Account==conferenceAccount || strings.HasPrefix(req.Op,"conference_"){s.serveConference(w,r,req);return}
 if req.Op=="internal_splice"||req.Op=="internal_splice_status"||req.Op=="internal_splice_abort"{s.serveSplice(w,req);return}
 if req.Account=="onechat-internal" || strings.HasPrefix(req.Op,"internal_"){s.serveInternal(w,r,req);return}
 if strings.HasPrefix(req.Op,"attended_"){s.serveAttended(w,r,req);return}
 if strings.HasPrefix(req.Op,"handoff_"){s.serveHandoff(w,r,req);return}
 if req.Source!=""||req.PreviousEpoch!=""||req.PreviousRevision!=0{write(w,400,map[string]string{"error":"unexpected handoff scope"});return}
 if req.Op=="mobile_probe" {
  if !mobileKey.MatchString(req.Epoch)||req.SDP!=""||req.Prompt!=""||len(req.Prompts)!=0||req.Endpoint!=""||req.Candidate!=""||req.Action!=""||req.Effect!=""||req.System!=""||req.Whatsapp!=""||req.Expires!=0||req.Revision!=0 {write(w,400,map[string]string{"error":"invalid probe"});return}
  s.mu.Lock();v:=s.sessions[sessionKey{req.Site,req.Account,req.Call}]
  present,bound,matching:=false,false,false
  if v!=nil{v.mu.Lock();present=!v.closed;bound=v.mobileBound();matching=v.mobile!=nil&&v.mobile.epoch==req.Epoch;v.mu.Unlock()}
  s.mu.Unlock()
  write(w,200,map[string]bool{"present":present,"bound":bound,"matching":matching});return
 }
 if strings.HasPrefix(req.Op,"mobile_") {
  if !s.MobilePilot && req.Op!="mobile_status" && !(req.Op=="mobile_effect"&&req.Action=="close") {write(w,409,map[string]string{"error":"mobile pilot unavailable"});return}
  s.serveMobile(w,r,req);return
 }
 if req.Op=="close" {s.end(req);write(w,200,map[string]bool{"ok":true});return}
 // Authenticated, site-scoped read-only preflight, no call/session creation.
 if req.Op=="prompt_check" {
  if len(req.Prompts)==0||len(req.Prompts)>16||req.SDP!=""||req.Prompt!=""{write(w,400,map[string]string{"error":"invalid prompt check"});return}
  for _,p:=range req.Prompts{if p==""||len(p)>maxPromptBytes{write(w,400,map[string]string{"error":"invalid prompt check"});return}}
  counts:=map[string]int{"cached":0,"missing":0,"invalid":0}
  for _,p:=range req.Prompts{_,state:=s.Prompts.cached(p);counts[state]++}
  write(w,200,counts);return
 }
 switch req.Op {
 case "caller_offer","agent_offer","outbound_answer":
  if !strings.HasPrefix(req.SDP,"v=0"){write(w,400,map[string]string{"error":"invalid offer"});return}
 case "play":
  if req.Prompt=="" || len(req.Prompt)>maxPromptBytes{write(w,400,map[string]string{"error":"invalid prompt"});return}
 case "status","hold","resume","detach_agent","digits","stop_prompt","outbound_offer","outbound_enable":
  if req.SDP!=""{write(w,400,map[string]string{"error":"unexpected media description"});return}
 default:write(w,400,map[string]string{"error":"unsupported operation"});return
 }
 v,err:=s.get(req,req.Op=="caller_offer"||req.Op=="outbound_offer")
 if err!=nil{write(w,409,map[string]string{"error":"session unavailable"});return}
 v.mu.Lock();mobileBound:=v.mobileBound()||v.attendedBound();v.mu.Unlock()
 if mobileBound && (req.Op=="hold"||req.Op=="resume"||req.Op=="detach_agent"||req.Op=="play"||req.Op=="outbound_enable"){
  write(w,409,map[string]string{"error":"mobile race control required"});return
 }
 switch req.Op {
 case "outbound_offer":
  ctx,cancel:=context.WithTimeout(r.Context(),15*time.Second);defer cancel()
  offer,err:=v.createOutbound(ctx,s.Config);if err!=nil{write(w,409,map[string]string{"error":"negotiation failed"});return}
  write(w,200,map[string]string{"sdp":offer});return
 case "outbound_answer":
  if err:=v.applyOutboundAnswer(req.SDP);err!=nil{write(w,409,map[string]string{"error":"answer rejected"});return}
 case "outbound_enable":
  if err:=v.enableOutbound();err!=nil{write(w,409,map[string]string{"error":"media not connected"});return}
 case "caller_offer","agent_offer":
  role:="caller";if req.Op=="agent_offer"{role="agent"}
  ctx,cancel:=context.WithTimeout(r.Context(),15*time.Second);defer cancel()
  answer,err:=v.answer(ctx,s.Config,role,req.SDP)
  if err!=nil{write(w,409,map[string]string{"error":"negotiation failed"});return}
  write(w,200,map[string]string{"sdp":answer});return
 case "status":write(w,200,v.status());return
 case "digits":write(w,200,map[string]string{"digits":v.drainDigits()});return
 case "play":
  if err:=v.startPrompt(s.Prompts,req.Prompt);err!=nil{write(w,409,map[string]string{"error":"playback unavailable"});return}
 case "stop_prompt":v.stopPrompt()
 case "hold":v.setHold(true,s.HoldFrames)
 case "resume":v.setHold(false,nil)
 case "detach_agent":v.detachAgent()
 }
 write(w,200,map[string]bool{"ok":true})
}

func (s *Server) serveMobile(w http.ResponseWriter,r *http.Request,req Request){
 fail:=func(){write(w,409,map[string]string{"error":"mobile candidate unavailable"})}
 if req.Prompt!=""||len(req.Prompts)!=0||!mobileKey.MatchString(req.Epoch){fail();return}
 if req.Op=="mobile_bind"{if s.bindMobile(req)!=nil{fail();return};write(w,200,map[string]bool{"ok":true});return}
 if req.System!=""||req.Whatsapp!=""||req.Expires!=0{fail();return}
 v,err:=s.get(req,false);if err!=nil{fail();return}
 switch req.Op {
 case "mobile_browser_offer":
  if !strings.HasPrefix(req.SDP,"v=0")||req.Action!=""||req.Effect!=""{fail();return}
  ctx,cancel:=context.WithTimeout(r.Context(),15*time.Second);defer cancel()
  answer,err:=v.answerScoped(ctx,s.Config,"agent",req.SDP,&req);if err!=nil{fail();return}
  write(w,200,map[string]string{"sdp":answer});return
 case "mobile_offer":
  if req.SDP!=""||req.Action!=""||req.Effect!=""{fail();return}
  ctx,cancel:=context.WithTimeout(r.Context(),15*time.Second);defer cancel()
  offer,err:=v.mobileOffer(ctx,s.Config,req);if err!=nil{fail();return}
  write(w,200,map[string]string{"sdp":offer});return
 case "mobile_answer":
  if !strings.HasPrefix(req.SDP,"v=0")||req.Action!=""||req.Effect!=""||v.mobileAnswer(req)!=nil{fail();return}
 case "mobile_effect":
  if req.SDP!=""||v.mobileEffect(req)!=nil{fail();return}
 case "mobile_promote":
  if req.SDP!=""||v.promoteMobileSystem(req)!=nil{fail();return}
 case "mobile_status":
  if req.SDP!=""||req.Action!=""||req.Effect!=""||req.Candidate!=""||req.Endpoint!=""{fail();return}
  status,err:=v.mobileStatus(req);if err!=nil{fail();return};write(w,200,status);return
 default:fail();return
 }
 write(w,200,map[string]bool{"ok":true})
}
