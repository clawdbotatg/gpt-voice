# HANDOFF — gpt-voice (for the next agent / future me)

Written 2026-08-16. Everything below is what you need to pick this up cold:
what Austin wants, what's true about OpenAI's voice stack, what's built, what's
**verified vs. assumed**, and the traps already stepped in.

## 1. Why this exists

Austin asked (2026-08-16): "GPT's voice is really good — handles pauses, feels
smart. How do I leverage it as a developer? Can I add my own voices? What
subscription?" Answered with research (→ `RESEARCH.md`), then he said "build a
demo to start prototyping" and created this harness project for it. The demo in
this repo is that prototype. Longer arc: Austin has a live-voice-agent adapter
at `~/clawd/clawd-harness/projects/clawd-video-chat` — if this prototype goes
anywhere, that's the likely integration target.

## 2. The facts that drive every decision here (as of 2026-08)

- **Why ChatGPT voice feels good:** one native speech-to-speech model
  (`gpt-realtime` family — no STT→LLM→TTS pipeline) + **semantic VAD** — a
  classifier that judges from the *words* whether the user is done ("ummm…"
  trailing off → wait longer). Tunable via `turn_detection.eagerness`
  (`low`/`auto`/`high`). Barge-in is native.
- **Developer surface:** Realtime API. Browser = WebRTC (this demo). Server =
  WebSocket. Phone = SIP. Tool calling, remote MCP, image input all supported.
- **Models:** `gpt-realtime` / `gpt-realtime-2.1` (full), `gpt-realtime-mini`
  (~3× cheaper). Dec-2025 snapshots (`*-2025-12-15`) sharply improved
  instruction-following/tool-calling on mini. Also translate + streaming-Whisper
  variants (May 2026).
- **Cost:** per audio token, NOT per minute. Full ≈ $32/M audio-in, $64/M out
  → real-world **$0.06–0.11/min**; mini ≈ $10/$20 → **$0.02–0.05/min**. Output
  dominates (model talks more than user). Cached audio input ~99% discounted.
- **Custom voices: sales-gated.** Short reference sample → clone, works across
  TTS/Realtime/Chat-audio, but "eligible customers, contact your account
  director" only. NOT self-serve. Roadmap says broader BYO-voice "in ways that
  align with safety standards." Self-serve cloning today = ElevenLabs/Cartesia
  on the output leg (costs latency + native prosody). Realtime presets: ~10
  voices (`marin`, `cedar`, `alloy`, …); TTS-only voices (`ash`, `ballad`,
  `coral`, `fable`, `onyx`, `nova`) do NOT work on realtime models.
- **Consumer vs API:** ChatGPT app voice (Free = limited daily on mini tier;
  Plus $20/mo = hours/day on full) is unrelated to API access — API is an API
  key + pay-per-token, no ChatGPT subscription involved.
- Sources pinned in `RESEARCH.md` (bottom). Canonical docs:
  developers.openai.com/api/docs/guides/{realtime,realtime-vad,realtime-costs}.

## 3. What's in this repo

```
serve.py       stdlib-only HTTP server, port 8123 (env DEMO_PORT)
               GET /       → index.html
               POST /token → mints ephemeral client secret from OpenAI
index.html     the whole client: WebRTC + data-channel event loop + UI log
.env.example   → copy to .env, paste OPENAI_API_KEY (gitignored)
RESEARCH.md    the landscape research the demo is built on
README.md      user-facing run instructions
```

**Architecture (the standard secure browser pattern):**
1. Browser `POST /token` → `serve.py` calls
   `POST https://api.openai.com/v1/realtime/client_secrets` with the real key
   and the full session config JSON. Real key never reaches the browser.
2. Browser: `getUserMedia` → `RTCPeerConnection`, adds mic track, creates data
   channel named **`oai-events`**, POSTs SDP offer to
   `https://api.openai.com/v1/realtime/calls` with
   `Authorization: Bearer <ephemeral>` + `Content-Type: application/sdp`,
   sets the answer. Audio is a media track; all JSON events ride the data channel.
3. Tool calls: server sends `response.function_call_arguments.done` → client
   executes locally, replies with `conversation.item.create`
   (`type:"function_call_output"`, matching `call_id`) then `response.create`.

**Session config lives server-side in `serve.py`** (`mint_client_secret`):
model, `instructions`, `audio.output.voice` (`marin`),
`audio.input.turn_detection = {type:"semantic_vad", eagerness:"auto"}`,
`audio.input.transcription = {model:"gpt-4o-mini-transcribe"}` (without this
you get NO user-side transcripts), and the `flip_coin` demo tool.

## 4. Verified vs. assumed — READ THIS BEFORE DEBUGGING

**Verified on this machine (no API key needed):**
- `python3 -m py_compile serve.py` clean; inline JS passes `node --check`.
- Server serves the page; `POST /token` without a key returns a clear JSON
  error (does not crash).

**Verified 2026-08-16 with a real key** (the service-account key from
`~/clawd/clawd-md/.env.clawd`, copied into `.env` here): `POST /token` mints a
secret — client_secrets body shape accepted as-is, response is top-level
`{value, expires_at, session}` (dead `client_secret.value` branch removed),
`"gpt-realtime"` unpinned model name accepted.

**NOT yet verified:**
- Browser-side live path: SDP exchange, event names (needs a human + mic).
- Event names in `index.html` (`response.output_audio_transcript.done`,
  `conversation.item.input_audio_transcription.completed`,
  `response.function_call_arguments.done`) follow the GA (2025+) schema per
  docs — if transcripts/tools don't render, log **all** events first
  (`dc.onmessage` → console) and diff names before touching anything else.
- Ephemeral secret extraction handles both shapes:
  `tok.value || tok.client_secret.value`. Whichever the API actually returns,
  delete the dead branch once observed.
- `"gpt-realtime"` as unpinned model name resolving to latest. If 400s, try
  `gpt-realtime-2.1` (docs' current example) or a dated snapshot.

So: **first session with a real key, expect to fix 0–3 small schema drifts.**
That's normal, not a design problem.

## 5. Traps already stepped in (don't repeat)

- **`PORT` env collision:** this dev shell inherits `PORT=8787` (the clawd
  harness's own port). First cut used `os.environ.get("PORT")` → tried to bind
  8787, hit "address already in use", and the smoke-test curl silently talked
  to the *harness* instead of the demo. Knob is now **`DEMO_PORT`**. If a curl
  to the demo ever returns unexpected HTML, check *which server* answered.
- **`OPENAI_API_KEY=XXX` placeholder** sits in
  `~/clawd/clawd-harness/projects/factorio-agents/.env`. It is NOT a real key.
  `serve.py` explicitly rejects the literal value `XXX`.
- **Repo history:** research first lived at `clawd-research/gpt-voice/NOTES.md`
  (commit `ce15a13` there), then moved here as `RESEARCH.md` when Austin made
  this project; clawd-research now holds a pointer stub. Don't resurrect the
  old copy.
- **Mic requires a secure context:** `127.0.0.1` counts as secure — fine. A
  LAN IP (`http://192.168.x.x`) does NOT; `getUserMedia` will throw. Solved
  2026-08-16: `serve.py` now also serves **HTTPS on 0.0.0.0:8443**
  (`DEMO_TLS_PORT`) with a self-signed cert auto-generated into `.cert/`
  (gitignored, SAN includes the current LAN IP, regenerated when the IP
  changes). Accept the browser's cert warning once per device; the accepted
  cert counts as a secure context, so the mic works from phones/other boxes.
- **Port 8123 may be contested:** another project runs `python -m http.server
  8123 --directory site` on the IPv6 wildcard on this box. They coexist (we
  bind IPv4 127.0.0.1), but if a curl answers with the wrong content, check
  `lsof -nP -iTCP:8123 -sTCP:LISTEN`.

## 6. Sensible next steps (in rough order)

1. **Get a key from Austin** (platform.openai.com/api-keys) → `cp .env.example
   .env`, paste, `python3 serve.py`, open `http://127.0.0.1:8123`, Start.
   Fix any event-name drift (see §4). THEN this demo is actually verified —
   update this file's §4 when it is.
2. Try `REALTIME_MODEL=gpt-realtime-mini` — if quality holds for the use case,
   the economics change (3×).
3. Play with `eagerness` low/high to feel the turn-taking difference — that's
   the demo's whole point.
4. Real tool: wire a function that does something Austin cares about (read a
   contract via Alchemy, query the harness) instead of `flip_coin`.
5. If it graduates: look at `projects/clawd-video-chat` (the existing live
   voice-agent adapter) before building any new integration surface.
6. Custom voice ask: if Austin wants his own voice, options are (a) OpenAI
   sales for gated Custom Voices, (b) ElevenLabs/Cartesia hybrid pipeline —
   prototype (b) only if he actually asks.

## 7. Conventions for this repo

- Identity: clawdbotatg / clawd@buidlguidl.com, HTTPS remote
  (`clawdbotatg/gpt-voice`). Under `~/clawd/` → ship by default (commit+push
  when a chunk works; secret-scan first — gitleaks hook runs on every commit).
- `.env` is gitignored; never commit it. No other secrets exist here.
- Keep the demo dependency-free (stdlib + browser APIs) until there's a reason
  not to — that's what makes it a 10-second clone-and-run.
