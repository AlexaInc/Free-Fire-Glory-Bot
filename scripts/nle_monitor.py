#!/usr/bin/env python3
"""Safe Garena HTTP-tier monitor (no auth, no account, no login).

Probes every 30 min with the LIVE-VALIDATED request contract
(report §21.7 — the edge answers HTTP503 to requests missing a
well-formed ReleaseVersion header, and HTTP400 to invalid bodies):
  - NLE host nanetwork + sgnetwork (POST valid JSON body +
    ReleaseVersion from the live config)  -> pre-login telemetry channel
  - loginbp/Ping (same contract)          -> the MajorLogin family
  - version config (ver.php, GET)         -> control + ReleaseVersion source

A '200' here now means the endpoint ACCEPTS a well-formed client
request; anything else is a real tier fault (or a new contract drift).
Appends one line per cycle to reports/nle_monitor.log (UTC time +
statuses).  Exit criteria: none — runs until stopped.
"""
import datetime
import json
import ssl
import time
import urllib.request

UA = ("UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, "
      "libcurl/8.5.0-DEV)")
BODY = b'{"event_type":"NONE","event_payload":"{}"}'
VER_URL = ("https://version.ggwhitehawk.com/live/ver.php?version=1.134.21"
           "&lang=en&device=android&channel=android&appstore=googleplay"
           "&region=NA&whitelist_version=1.3.0&whitelist_sp_version=1.0.0")
LOG = "/home/user/Free-Fire-Glory-Bot/reports/nle_monitor.log"
INTERVAL_S = 1800
FALLBACK_REL = "OB55"  # config latest_release_version (never invented)

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def _req(method, url, headers, data=None):
    req = urllib.request.Request(url, data=data if method == "POST" else None,
                                 method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10, context=CTX) as r:
            return r.status, r.read(4096)
    except urllib.error.HTTPError as e:
        try:
            body = e.read(4096)
        except Exception:
            body = b""
        return e.code, body
    except Exception as e:
        return type(e).__name__, b""


def nle_headers(release):
    return {
        "User-Agent": UA,
        "Authorization": "Bearer monitor",
        "X-GA": "v1 1",
        "ReleaseVersion": release,
        "Content-Type": "application/octet-stream",
    }


def cycle():
    parts = [datetime.datetime.now(datetime.timezone.utc)
             .isoformat(timespec="seconds").replace("+00:00", "Z")]

    # control + ReleaseVersion source (same config the client uses)
    vst, vbody = _req("GET", VER_URL, {})
    release = FALLBACK_REL
    if vst == 200:
        try:
            j = json.loads(vbody.decode("utf-8", "replace"))
            release = str(j.get("latest_release_version") or release)
        except Exception:
            pass
    parts.append(f"ver={vst}")
    parts.append(f"rel={release}")

    for name, url in (
        ("nle", "https://nanetwork.ggblueshark.com/NetworkLogEvent"),
        ("nle-sg", "https://sgnetwork.ggblueshark.com/NetworkLogEvent"),
        ("log", "https://sgnetwork.ggblueshark.com/LogEvent"),
        ("loginbp", "https://loginbp.ppmainecoonghj.com/Ping"),
    ):
        st, _body = _req("POST", url, nle_headers(release), data=BODY)
        parts.append(f"{name}={st}")

    line = " ".join(parts)
    with open(LOG, "a") as f:
        f.write(line + "\n")
    print(line, flush=True)


if __name__ == "__main__":
    while True:
        try:
            cycle()
        except Exception as e:  # monitor must never die
            with open(LOG, "a") as f:
                f.write(f"monitor-error {e}\n")
        time.sleep(INTERVAL_S)
