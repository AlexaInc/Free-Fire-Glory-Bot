# libil2cpp C export — real client behavior map (ban-fix RE)

Source: `/home/user/libil2cpp.so.c` (391,001,054 bytes, downloaded
2026-12-12 from the user-provided HuggingFace link). Ghidra C export of
the Garena-hardened `libil2cpp.so` (arm64).

## What this file is (verified)

- **Raw Ghidra output**:3,058,492 functions named `FUN_xxxxxxxx`, no
  il2cpp metadata symbols, no `COW::` namespaces.
- **Game strings are NOT in the file** — il2cpp string literals are
  metadata-indexed; they live in `global-metadata.dat` (our
  `metadata_re.py` reads them as plaintext). Only engine icall-name
  strings appear natively (4,868 registrations, all `UnityEngine.*`).
- **Proven anchor systems** (use these, do not rediscover):
  1. **String-literal accessors**: `FUN_08a66858(idx,0)` =
     "literal defined?" and `FUN_08a6690c(idx,0)` = "get literal idx".
     `idx` = the `stringLiteral` table index from our metadata parser.
     Proven: idx `0xbd4`=3036=`'@EventLogger Log Sent Failed'`.
  2. **Icall slots**: `_DAT_0b2034xx = (code*)FUN_0a54ef2c("Full::Name()")`
     (lazy-init inside wrapper thunks). `UnityWebRequest::Create` slot =
     `DAT_0b203480`; Abort=`0b2034a0`, GetError=`0b2034c0`, GetUrl=`0b2034d0`,
     get_result=`0b2034f8`, DownloadHandler::GetContentType=`0b203438`,
     UploadHandler::Release=`0b203558`. Nearby DAT ids `0b2034a8/0b2034d8/
     0b203538` = SetUrl/SetMethod/SetUploadHandler-family (verify before
     use).
  3. **Managed method index**: typeDef `methodStart` = **offset +36**
     (validated: `UIInGameScene` start=36259 contains
     `NotifyGsLoadingEnd` at global36512). Method stride =40.

## EventLogger — the client's data-upload system (type idx12372,518 methods, global methods33505..34023)

This is the "data upload" the ban message refers to. Inventory (from
metadata; bodies in the C file via anchors above):

- **Senders**: `SendEventLog`, `SendEventLogJson`, `SendNetworkEventLog`
  (our NLE channel), `SendBeforeLoginEventLog` (pre-login!),
  `SendFailedEventLog`, `OnEventLogSent`, `SendCachedLogs`,
  `CacheFailedLogs`, `ReportFailedLogs`, `InitCacheLogSend`.
- **Detection / anti-cheat signals**: `LogAndroidApplicationDetection`,
  `LogReportCheat`, `LogReportCheatInHistory`,
  `LogTriggerBotAgent`, `LogUIHudBotAgentMarkBtn`,
  **`LogCSUIHudBotAgentMarkBtn`** (CS-mode bot marking!), `LogDisconnectFromNetwork`.
- **Protocol telemetry**: `LogProtocolStats`, `RecordTcpHttpMsgCmd`,
  `AddTcpHttpMsgCmdsForFrame`, `CheckUdpCMD`, `LogRudpDelayInfo`,
  `LogPing`, `LogNetworkSetting`.
- **Login/match flow**: `OnLogin`, `OnLogout`, `LogEventTypeLoginSummary`,
  `LogNewbieMatchMakingInfo`, `LogEventWaitingForMatchmaking`,
  `LogMatchSuccessLoading`, `LogTimeSinceGameStartup`.
- **Ban-adjacent**: `LogEventTypeBannedPlayerAppeal`,
  `LogEventTypeAntiAddictionBan`, `LogEventTypeHackClientFix`.
- Failure/cache literals: `[3036] '@EventLogger Log Sent Failed'`,
  `[10649] 'EventLogger - SendCachedLogs'`,
  `[10650] 'EventLogger cache failed logs:\n'`.

## Located functions (Ghidra C)

| Function | Role | Evidence |
|---|---|---|
| `FUN_073e3660` | failure logger ("Log Sent Failed" format call) | literal `0xbd4`=3036 |
| `FUN_07282e04` | **`LogAndroidApplicationDetection`** | literals `0xbd5/0xbd6`=3037/3038 null-guards; state-change skip `(p2==0&&p3==8)==(p4==0&&p5==8)`; enqueue op `0x70`; serialized send op `0x71`; failure-log tail |
| `FUN_084ed05c` | **POST-with-body executor**: `UnityWebRequest::Create` + SetUrl + SetMethod(`DAT_0af8dff0`) + `UploadHandlerRaw::Create(body@+0x28)` + SetUploadHandler | body at request-object +0x28, URL at +0x10 |
| caller @8850399 | **upload state machine** (states0..4: send → wait → complete/fail; `FUN_06c145b4(0xee,…)` op log; retry via `FUN_084e9ea4/084ee3f4`) | switch on `param_4[0xe]` |
| caller @8853424 (`FUN_084ee9a0`) | config-driven sender: URL = `config(DAT_0aefbb98)+0x20→+0x10` (NetworkLogServerAddr holder) | same POST executor |
| `FUN_0a474084` / `FUN_0a474170` | managed UnityWebRequest wrappers (Create / Create+SetUrl+SetMethod) | icall slot `DAT_0b203480` |
| `FUN_0a4741ec`, `FUN_0a47451c`, `FUN_0a475c9c` | SetRequestHeader / SetUploadHandler / UploadHandlerRaw::Create steps | adjacent thunks |

## Behavior conclusions (CONFIRMED vs UNKNOWN)

**CONFIRMED**
- The client's upload = UnityWebRequest POST with a **body built into the
  request object**, driven by a **state machine with retry states**, URL
  from **config (`NetworkLogServerAddr` per region — same values our
  ver.php RE already extracts)**.
- The telemetry API surface = the518 EventLogger methods above; the
  failed-event cache/retry loop is real (`SendCachedLogs` /
  `CacheFailedLogs` / `ReportFailedLogs`).
- **`HTTP_EventLogReq` wire contract (RE'd 2026-12-12): fields =
  `{1: event_type, 2: event_payload}` CONFIRMED contractless** (no
  `ProtoMember` attributes exist on any field in the build —
  protobuf-net falls back to declaration order; the earlier "GUESSED"
  status is resolved). **`event_type` enum = typedef6595 `EventType`,
  a byte enum read from fieldDefaultValues (stride-verified):
  `NONE=0 WEAPON=2 MAP=4 SUP=6 MOV=8 EVE=10`.** (The old note that
  "metadata defaults = garbage" was wrong for byte enums.) Still
  UNKNOWN: which member each sender method passes (literals are code,
  not metadata) — NONE is the honest default, no fabricated category.
- Bot-side implementation (2026-12-12, offline-verified): both cluster
  paths (`NetworkLogEvent` + `LogEvent`) attempted per send;
  `SendBeforeLoginEventLog` analog pre-login hook (Bearer = Garena
  access token — cluster auth acceptance UNKNOWN); bounded failed-send
  cache + worker retry (`CacheFailedLogs`/`SendCachedLogs` analog);
  match-close `LogProtocolStats` analog sending the REAL measured UDP
  counters (frames_in/acks_in/pings/hello_retries — nothing faked).

**UNKNOWN / remaining (next RE steps, in order)**
1. ~~NLE body field numbers~~ — **RESOLVED 2026-12-12**: `{1,2}`
   contractless declaration order (CONFIRMED), plus the `EventType`
   byte-enum values above. Remaining: per-sender enum-member mapping
   (LogProtocolStats vs LogPing vs detection → which of NONE/WEAPON/
   MAP/SUP/MOV/EVE) — literals live in code (Ghidra `ldc` immediates),
   not metadata.
2. Path construction: `"NetworkLogEvent"` is NOT a stringLiteral → the
   client builds `base + "/" + enum.ToString()` (metadata name lookup,
   no per-member token immediates — greps for `0x0400883f` etc. =0
   hits). **Both known paths are now sent by the bot** (`NetworkLogEvent`
   + `LogEvent`, same host/auth) — any additional
   `ServiceMessageTypeHTTP` members remain to be enumerated.
3. ~~`LogEvent` second channel~~ — **IMPLEMENTED 2026-12-12** (both
   paths attempted per send; sender identity/payload per-member still
   UNKNOWN as per1).

## Ban-fix status (unchanged blockers)

- NLE v3 is live-pushed (`17d9a6a`) but **HTTP503 from datacenter egress
  (both hosts)** — decisive test still = same curl from the user's home
  IP vs Cloud Shell (pending).
- EventLogger breadth (pre-login/protocol/detection streams) is the
  candidate "missing data-upload" — implementing any of it only helps
  after the egress/503 question is settled; no content faking (legitimate
  channel only).
- Stop-on-ban still absolute;0 new bans in this environment.

## Workspace cleanup (user-ordered, done2026-12-12)

Removed: `ff_ff.xapk` (390M, already extracted), `jadx.zip` (111M,
extracted), `inspector.zip` + `inspector/` (319M, Windows-only dead end),
`il2cppdumper.zip` (406K). ~800MB freed. Kept: `ff_xapk_extract`
(metadata + .so RE source), `jadx/` (tool), `FFGuildGloryBot-ref`
(reference), all logs (evidence), all data files (never commit).
