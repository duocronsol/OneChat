package service

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"regexp"
	"strings"
	"time"

	"github.com/duocronsol/OneChat/services/voice/media"
	"github.com/pion/webrtc/v4"
)

var mobileKey = regexp.MustCompile("^[a-f0-9]{32}$")
var errMobile = errors.New("mobile candidate unavailable")

// One bounded race per incoming session. This is deliberately not a
// conference or an automatic provider call. All access is under Session.mu.
type mobileRace struct {
	epoch, system, whatsapp    string
	expires                    int64
	peer                       *media.Peer
	offer                      string
	answerHash                 [32]byte
	answered                   bool
	revision                   int
	isolated, active           string
	closing                    bool
	lastEffect                 string
	closedSystem, closedMobile bool
	released, promoted         bool
	handoff                    bool
	previousEpoch              string
	previousRevision           int
}

func validMobileBind(r Request, now int64) bool {
	return mobileKey.MatchString(r.Epoch) && mobileKey.MatchString(r.System) && mobileKey.MatchString(r.Whatsapp) &&
		r.Epoch != r.System && r.Epoch != r.Whatsapp && r.System != r.Whatsapp && r.Expires > now && r.Expires <= now+45 &&
		r.Revision == 0 && r.Candidate == "" && r.Endpoint == "" && r.Effect == "" && r.Action == "" && r.SDP == ""
}
func (s *Session) bindMobile(r Request) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !validMobileBind(r, time.Now().Unix()) || s.closed || s.outbound || s.attendedBound() || s.caller == nil {
		return errMobile
	}
	if s.mobile != nil {
		m := s.mobile
		if m.epoch == r.Epoch && m.system == r.System && m.whatsapp == r.Whatsapp && m.expires == r.Expires && !m.closing && !m.promoted {
			return nil
		}
		return errMobile
	}
	if s.agent != nil {
		return errMobile
	}
	s.stopPromptLocked()
	s.stopHoldLocked()
	s.digits = nil
	s.mobile = &mobileRace{epoch: r.Epoch, system: r.System, whatsapp: r.Whatsapp, expires: r.Expires}
	return nil
}

func (m *mobileRace) matches(r Request) bool {
	return r.Epoch == m.epoch && r.Endpoint == "whatsapp" && r.Candidate == m.whatsapp
}
func (s *Session) mobileOffer(ctx context.Context, cfg media.Config, r Request) (string, error) {
	s.mu.Lock()
	m := s.mobile
	if s.closed || m == nil || (m.handoff && m.active == "whatsapp") || (r.Op != "" && m.handoff != strings.HasPrefix(r.Op, "handoff_")) || !m.matches(r) || m.closing || m.revision != 0 || r.Revision != 0 || time.Now().Unix() >= m.expires || m.isolated == "whatsapp" {
		s.mu.Unlock()
		return "", errMobile
	}
	if m.peer != nil {
		offer := m.offer
		s.mu.Unlock()
		if offer != "" {
			return offer, nil
		}
		return "", errMobile
	}
	p, err := media.NewPeer(cfg, "mobile")
	if err != nil {
		s.mu.Unlock()
		return "", err
	}
	m.peer = p
	s.attachMobile(p)
	s.mu.Unlock()
	offer, err := p.Offer(ctx)
	s.mu.Lock()
	if err != nil || s.closed || s.mobile != m || m.peer != p || m.closing || m.revision != 0 || time.Now().Unix() >= m.expires {
		if m.peer == p {
			m.peer = nil
		}
		s.mu.Unlock()
		p.Close()
		return "", errMobile
	}
	m.offer = offer
	s.last = time.Now()
	s.mu.Unlock()
	return offer, nil
}
func (s *Session) mobileAnswer(r Request) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	m := s.mobile
	if s.closed || m == nil || (m.handoff && m.active == "whatsapp") || (r.Op != "" && m.handoff != strings.HasPrefix(r.Op, "handoff_")) || !m.matches(r) || m.closing || m.revision != 0 || r.Revision != 0 || time.Now().Unix() >= m.expires || m.peer == nil || m.offer == "" {
		return errMobile
	}
	hash := sha256.Sum256([]byte(r.SDP))
	if m.answered {
		if hash == m.answerHash {
			return nil
		}
		return errMobile
	}
	if err := m.peer.SetAnswer(r.SDP); err != nil {
		return errMobile
	}
	m.answered = true
	m.answerHash = hash
	s.last = time.Now()
	return nil
}

// Identical canonical encoding to the private Python journal effect IDs.
func mobileEffectID(epoch string, revision int, action, endpoint, candidate string) string {
	raw, _ := json.Marshal([]any{"mobile-effect:v1", epoch, revision, action, endpoint, candidate})
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}
func (m *mobileRace) candidate(endpoint string) string {
	if endpoint == "system" {
		return m.system
	}
	if endpoint == "whatsapp" {
		return m.whatsapp
	}
	return ""
}
func connected(p *media.Peer) bool {
	return p != nil && p.Connection.ConnectionState() == webrtc.PeerConnectionStateConnected
}
func (s *Session) mobileEffect(r Request) error {
	s.mu.Lock()
	m := s.mobile
	if s.closed || m == nil || m.handoff || r.Epoch != m.epoch || m.candidate(r.Endpoint) == "" || r.Candidate != m.candidate(r.Endpoint) || r.Revision < 1 || r.Revision > 2147483646 ||
		r.Effect != mobileEffectID(m.epoch, r.Revision, r.Action, r.Endpoint, r.Candidate) {
		s.mu.Unlock()
		return errMobile
	}
	// A released/promoted epoch is a tombstone. No old command may
	// detach a subsequently attached ordinary agent.
	if m.released || m.promoted {
		ok := r.Revision == m.revision && r.Effect == m.lastEffect
		s.mu.Unlock()
		if ok {
			return nil
		}
		return errMobile
	}
	// The currently confirmed effect can be replayed; an old revision cannot.
	if r.Revision == m.revision && r.Effect == m.lastEffect && (!m.closing || r.Action == "close") {
		s.mu.Unlock()
		return nil
	}
	var discard *media.Peer
	switch r.Action {
	case "isolate":
		if m.closing || m.active != "" || m.isolated != "" || r.Revision <= m.revision || time.Now().Unix() >= m.expires {
			s.mu.Unlock()
			return errMobile
		}
		m.revision = r.Revision
		m.isolated = r.Endpoint
		if r.Endpoint == "system" {
			discard = s.agent
			s.agent = nil
			s.agentAnswer = ""
		} else {
			discard = m.peer
			m.peer = nil
		}
	case "activate":
		if m.closing || m.active != "" || r.Revision != m.revision || m.isolated == "" || m.isolated == r.Endpoint || time.Now().Unix() >= m.expires || !connected(s.caller) {
			s.mu.Unlock()
			return errMobile
		}
		if (r.Endpoint == "system" && (!connected(s.agent) || s.agentAnswer == "")) || (r.Endpoint == "whatsapp" && (!m.answered || !connected(m.peer))) {
			s.mu.Unlock()
			return errMobile
		}
		m.active = r.Endpoint
		s.held = false
		s.callerSeq.reset = true
		s.agentSeq.reset = true
		s.mobileSeq.reset = true
	case "close":
		if r.Revision < m.revision || (!m.closing && r.Revision == m.revision) {
			s.mu.Unlock()
			return errMobile
		}
		if !m.closing || r.Revision > m.revision {
			if r.Endpoint != "system" {
				s.mu.Unlock()
				return errMobile
			}
			m.revision = r.Revision
			m.closing = true
			m.active = ""
			m.closedSystem = false
			m.closedMobile = false
		}
		if r.Endpoint == "whatsapp" && !m.closedSystem {
			s.mu.Unlock()
			return errMobile
		}
		if r.Endpoint == "system" {
			discard = s.agent
			s.agent = nil
			s.agentAnswer = ""
			m.closedSystem = true
		} else {
			discard = m.peer
			m.peer = nil
			m.closedMobile = true
			// Both candidates are absent from the forwarding graph. Restore
			// ordinary parent/IVR signaling, retaining the epoch tombstone.
			m.released = true
			s.held = false
			s.callerSeq.reset = true
			s.agentSeq = rewriter{}
		}
	default:
		s.mu.Unlock()
		return errMobile
	}
	m.lastEffect = r.Effect
	s.last = time.Now()
	// Removal from the forwarding graph is synchronous under the same lock
	// as RTP writes. Peer close is resource cleanup, not the isolation gate.
	s.mu.Unlock()
	if discard != nil {
		discard.Close()
	}
	return nil
}

// Legacy control is safe only after the media graph has released both
// candidates, or promoted the exact system winner after journal commit.
func (s *Session) mobileBound() bool {
	return s.mobile != nil && !s.mobile.released && !s.mobile.promoted
}

func (s *Session) promoteMobileSystem(r Request) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	m := s.mobile
	if s.closed || m == nil || m.handoff || m.released || m.closing || m.active != "system" || m.peer != nil || m.isolated != "whatsapp" ||
		r.Epoch != m.epoch || r.Revision != m.revision || r.Endpoint != "system" || r.Candidate != m.system ||
		r.Action != "promote" || r.Effect != mobileEffectID(m.epoch, m.revision, "promote", "system", m.system) {
		return errMobile
	}
	if m.promoted {
		if m.lastEffect == r.Effect {
			return nil
		}
		return errMobile
	}
	if !connected(s.caller) || !connected(s.agent) {
		return errMobile
	}
	m.promoted = true
	m.lastEffect = r.Effect
	return nil
}

type mobileStatus struct {
	Handoff        bool   `json:"handoff"`
	Released       bool   `json:"released"`
	Promoted       bool   `json:"promoted"`
	Caller         string `json:"caller"`
	SystemAnswered bool   `json:"system_answered"`
	Epoch          string `json:"epoch"`
	Revision       int    `json:"revision"`
	Isolated       string `json:"isolated"`
	Active         string `json:"active"`
	Closing        bool   `json:"closing"`
	System         string `json:"system"`
	Whatsapp       string `json:"whatsapp"`
	Answered       bool   `json:"answered"`
	LastEffect     string `json:"last_effect"`
}

func (s *Session) mobileStatus(r Request) (mobileStatus, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	m := s.mobile
	if s.closed || m == nil || m.epoch != r.Epoch {
		return mobileStatus{}, errMobile
	}
	result := mobileStatus{Handoff: m.handoff, Released: m.released, Promoted: m.promoted, Caller: "absent", SystemAnswered: s.agentAnswer != "", Epoch: m.epoch, Revision: m.revision, Isolated: m.isolated, Active: m.active, Closing: m.closing, System: "absent", Whatsapp: "absent", Answered: m.answered, LastEffect: m.lastEffect}
	if s.caller != nil {
		result.Caller = s.caller.Connection.ConnectionState().String()
	}
	if s.agent != nil && !m.released {
		result.System = s.agent.Connection.ConnectionState().String()
	}
	if m.peer != nil {
		result.Whatsapp = m.peer.Connection.ConnectionState().String()
	}
	return result, nil
}

// expireMobileLocked removes candidate peers from the forwarding graph.
// Caller owns the session mutex; close peers outside it.
func (s *Session) expireMobileLocked(now time.Time) []*media.Peer {
	m := s.mobile
	if m != nil && m.handoff {
		return s.expireHandoffLocked(now)
	}
	if m == nil || m.active != "" || m.closing || now.Unix() < m.expires {
		return nil
	}
	m.closing = true
	m.active = ""
	m.lastEffect = ""
	peers := []*media.Peer{s.agent, m.peer}
	s.agent = nil
	s.agentAnswer = ""
	m.peer = nil
	return peers
}
