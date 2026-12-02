package service

import (
 "context"
 "errors"
 "os"
 "path/filepath"
 "time"

 "github.com/pion/rtp"
)

// LoadHoldAsset is startup-only; no call or client supplies a path.
func LoadHoldAsset(path string) ([][]byte,error) {
 if path=="" {return nil,nil}
 if !filepath.IsAbs(path) {return nil,errors.New("hold asset requires absolute path")}
 info,err:=os.Stat(path)
 if err!=nil || !info.Mode().IsRegular() || info.Size()>maxOgg {return nil,errors.New("invalid hold asset")}
 f,err:=os.Open(path);if err!=nil{return nil,err};defer f.Close()
 return opusPackets(f)
}

func (s *Session) stopHoldLocked() {
 s.holdGeneration++
 if s.holdCancel!=nil {s.holdCancel();s.holdCancel=nil}
}
func (s *Session) startHoldLocked(frames [][]byte) {
 ctx,cancel:=context.WithCancel(context.Background())
 s.holdCancel=cancel
 generation:=s.holdGeneration
 go func(){
  defer cancel()
  ticker:=time.NewTicker(20*time.Millisecond);defer ticker.Stop()
  var seq uint16
  var stamp uint32
  index:=0
  for {
   select{case <-ctx.Done():return;case <-ticker.C:}
   s.mu.Lock()
   if s.closed||!s.held||s.caller==nil||s.agent==nil||generation!=s.holdGeneration {s.mu.Unlock();return}
   packet:=&rtp.Packet{Header:rtp.Header{Version:2,SSRC:0x484f4c44,SequenceNumber:seq,Timestamp:stamp},Payload:frames[index]}
   err:=s.caller.Audio.WriteRTP(s.callerSeq.packet(packet))
   s.mu.Unlock()
   if err!=nil{return}
   seq++;stamp+=960;index=(index+1)%len(frames)
  }
 }()
}
