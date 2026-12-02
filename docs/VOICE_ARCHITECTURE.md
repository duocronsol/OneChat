# Voice integration architecture

OneChat remains the only operator-facing app and the authority for WhatsApp Account, Contact, User, Team and Conversation. Keep the existing message webhook and chatbot unchanged except for additive, account-gated call dispatch. Direct WhatsApp calls and call-button calls use the same business number. Meta eligibility is a release gate.

## Runtime boundaries

- Frappe: account identity, permissions, published graph versions, routing, call audit records and conversation timeline.
- Go service (adapt Whatomate calling primitives, Pion WebRTC): SDP negotiation, ICE/DTLS/SRTP, RTP/Opus, DTMF, media playback, hold, bridging, recording, in-memory active sessions. Do not run media in Python web workers. The existing Whatomate Manager is coupled to GORM, Redis, websocket hub, UUID models and assigner; extract interfaces rather than copy it blindly.
- Private authenticated service requests carry site/account/call identifiers and a short-lived authorized routing context; avoid direct database writes from Go. Use per-site scoping, replay protection, event IDs and idempotent state transitions. Browser sessions obtain scoped short-lived media credentials only after permission checks.
- Voice event dispatch: verify raw Meta body against the matching account's app secret, validate WABA/phone ID, enqueue/forward call events with bounded latency and durable duplicate handling; ordinary messaging continues even if voice is disabled or unavailable. Do not expose SDP, secrets, or raw DTMF to logs.
- Deploy media separately from production bench; test actual ICE connectivity, TURN fallback, timeouts and resource limits. No PSTN dependency.

## IVR flow contract

Version 2 graph: nodes with id/type/label/position/config; edges with from/to/condition; entry_node. Reuse Whatomate's graph vocabulary; adapt to the OneChat visual canvas and store immutable published versions. Validate structure and edges before publish. Eight initial nodes: greeting, menu, gather, http_callback, transfer, goto_flow, timing, hangup. Bound runtime steps and cross-flow jumps. HTTP callback must use approved destinations and credentials; no arbitrary network targets. Timing uses an explicit timezone. Dynamic ERPNext project selection is a later scoped extension only when needed for voice routing.

## Attribution

Upstream OneChat: https://github.com/OneBook-ERP/OneChat/tree/7c68fdf1e2115c434377897f1015c4b1117f8e14
Whatomate reference: https://github.com/shridarpatil/whatomate/tree/f341507fcbdcd79502e596f06f97d394df29a3ef
Relevant paths: internal/calling/{session,webrtc,bridge,dtmf,ivr,transfer,recorder}.go, pkg/whatsapp/call.go, internal/handlers/call_webhook.go, frontend/src/stores/calling.ts. Both are AGPL-3.0. Preserve notices and track exact imported code; this document is an original design, not an imported engine.
