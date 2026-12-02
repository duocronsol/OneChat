package service

import (
 "crypto/hmac"
 "crypto/sha256"
 "encoding/hex"
 "errors"
 "regexp"
 "strconv"
 "sync"
 "time"
)

const MaxBody = 256 * 1024
var identifier = regexp.MustCompile("^[A-Za-z0-9_.:+/=-]{1,256}$")

// Authenticator uses the same envelope as onechat.calling.signaling.
// One instance and one unique secret per site. Nonces are bounded and expire.
type Authenticator struct {
 Secret []byte
 mu sync.Mutex
 nonces map[string]time.Time
}
func (a *Authenticator) Verify(body []byte, stamp, nonce, sig string, now time.Time) error {
 t, err := strconv.ParseInt(stamp, 10, 64)
 if err != nil || strconv.FormatInt(t,10) != stamp || t < 0 || t < now.Unix()-60 || t > now.Unix()+60 || !identifier.MatchString(nonce) || len(a.Secret)<32 || len(body)>MaxBody {
  return errors.New("invalid envelope")
 }
 mac:=hmac.New(sha256.New,a.Secret)
 mac.Write([]byte(stamp+"\n"+nonce+"\n")); mac.Write(body)
 got, err:=hex.DecodeString(sig)
 if err!=nil || !hmac.Equal(mac.Sum(nil),got) {return errors.New("invalid envelope")}
 a.mu.Lock(); defer a.mu.Unlock()
 if a.nonces==nil {a.nonces=make(map[string]time.Time)}
 for k,v:=range a.nonces {if !v.After(now) {delete(a.nonces,k)}}
 if _,ok:=a.nonces[nonce];ok {return errors.New("replay")}
 if len(a.nonces)>=10000 {return errors.New("nonce capacity")}
 a.nonces[nonce]=now.Add(121*time.Second)
 return nil
}
