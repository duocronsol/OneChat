package main

import (
 "context"
 "encoding/json"
 "log"
 "net"
 "net/http"
 "os"
 "os/signal"
 "strconv"
 "syscall"
 "time"

 "github.com/duocronsol/OneChat/services/voice/media"
 "github.com/duocronsol/OneChat/services/voice/service"
 "github.com/pion/webrtc/v4"
)
// Locally qualified capabilities need no hidden environment switch.
// An explicit 0 or any unknown value disables the capability.
func releasedCapability(value string) bool {return value==""||value=="1"}
func main(){
 site,secret:=os.Getenv("ONECHAT_VOICE_SITE"),os.Getenv("ONECHAT_VOICE_SECRET")
 if site==""||len(secret)<32{log.Fatal("site and minimum 32-byte secret required")}
 addr:=os.Getenv("ONECHAT_VOICE_LISTEN");if addr==""{addr="127.0.0.1:8765"}
 host,_,err:=net.SplitHostPort(addr);if err!=nil{log.Fatal("invalid listen address")}
 // Only bind to loopback. For a separate host, use an authenticated TLS reverse proxy.
 if ip:=net.ParseIP(host);ip==nil||!ip.IsLoopback(){log.Fatal("control listener must be loopback")}
 cfg:=media.Config{PublicIP:os.Getenv("ONECHAT_VOICE_PUBLIC_IP"),BindIP:os.Getenv("ONECHAT_VOICE_BIND_IP")}
 if raw:=os.Getenv("ONECHAT_VOICE_ICE_JSON");raw!=""{
  if err=json.Unmarshal([]byte(raw),&cfg.ICEServers);err!=nil{log.Fatal("invalid ICE configuration")}
 }
 if len(cfg.ICEServers)==0{cfg.ICEServers=[]webrtc.ICEServer{}}
 cfg.RelayOnly=os.Getenv("ONECHAT_VOICE_RELAY_ONLY")=="1"
 parsePort:=func(key string)uint16{raw:=os.Getenv(key);if raw==""{return 0};p,e:=strconv.ParseUint(raw,10,16);if e!=nil||p==0{log.Fatal("invalid UDP port")};return uint16(p)}
 cfg.UDPPortMin=parsePort("ONECHAT_VOICE_UDP_MIN");cfg.UDPPortMax=parsePort("ONECHAT_VOICE_UDP_MAX")
 holdFrames,err:=service.LoadHoldAsset(os.Getenv("ONECHAT_VOICE_HOLD_ASSET"));if err!=nil{log.Fatal("invalid hold music asset")}
 limit:=16
 if raw:=os.Getenv("ONECHAT_VOICE_MAX_SESSIONS");raw!=""{n,e:=strconv.Atoi(raw);if e!=nil||n<1||n>128{log.Fatal("invalid media session limit")};limit=n}
 s:=&service.Server{HoldFrames:holdFrames,Site:site,Auth:service.Authenticator{Secret:[]byte(secret)},Config:cfg,Prompts:service.PromptSource{Directory:os.Getenv("ONECHAT_VOICE_PROMPT_DIR"),TTS:os.Getenv("ONECHAT_VOICE_TTS"),FFmpeg:os.Getenv("ONECHAT_VOICE_FFMPEG")},MaxSessions:limit,MobilePilot:os.Getenv("ONECHAT_VOICE_MOBILE_PILOT")=="1",HandoffPilot:os.Getenv("ONECHAT_VOICE_HANDOFF_PILOT")=="1",InternalPilot:releasedCapability(os.Getenv("ONECHAT_VOICE_INTERNAL_ANCHOR_PILOT")),AttendedPilot:releasedCapability(os.Getenv("ONECHAT_VOICE_ATTENDED_PILOT")),ConferencePilot:releasedCapability(os.Getenv("ONECHAT_VOICE_CONFERENCE_PILOT"))&&media.ConferenceCodecAvailable()}
 httpServer:=&http.Server{Addr:addr,Handler:s,ReadHeaderTimeout:3*time.Second,ReadTimeout:5*time.Second,WriteTimeout:20*time.Second,IdleTimeout:30*time.Second,MaxHeaderBytes:8192}
 ctx,stop:=signal.NotifyContext(context.Background(),os.Interrupt,syscall.SIGTERM);defer stop()
 go func(){ticker:=time.NewTicker(time.Second*5);defer ticker.Stop();for{select{case <-ctx.Done():return;case now:=<-ticker.C:s.Sweep(now)}}}()
 go func(){<-ctx.Done();shutdown,cancel:=context.WithTimeout(context.Background(),20*time.Second);defer cancel();_ = httpServer.Shutdown(shutdown);s.Close()}()
 log.Print("OneChat voice control listening")
 if err=httpServer.ListenAndServe();err!=nil&&err!=http.ErrServerClosed{log.Fatal("voice listener failed")}
}
