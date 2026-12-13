#!/usr/bin/env python3
"""Safe Garena HTTP-tier monitor (no auth, no account, no login).

Probes every 30 min:
  - NLE host (NetworkLogEvent path, POST empty)   -> the pre-login telemetry channel
  - login tier (loginbp/Ping, POST empty)          -> the MajorLogin family
  - version config (ver.php, GET)                  -> control (known200)

Appends one line per cycle to reports/nle_monitor.log (UTC time + statuses).
Exit criteria: none — runs until stopped; the first non-503 on NLE/login
marks recovery for the ban-RCA follow-up.
"""
import datetime
import ssl
import time
import urllib.request

CHECKS = [
    ("nle", "POST", "https://nanetwork.ggblueshark.com/NetworkLogEvent",
     {"Content-Type": "application/octet-stream"}),
    ("loginbp", "POST", "https://loginbp.ppmainecoonghj.com/Ping",
     {"Content-Type": "application/x-www-form-urlencoded"}),
    ("ver", "GET",
     "https://version.ggwhitehawk.com/live/ver.php?version=1.134.21"
     "&lang=en&device=android&channel=android&appstore=googleplay"
     "&region=NA&whitelist_version=1.3.0&whitelist_sp_version=1.0.0",
     {}),
]
LOG = "/home/user/Free-Fire-Glory-Bot/reports/nle_monitor.log"
INTERVAL_S = 1800

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def probe(method, url, headers):
    req = urllib.request.Request(url, data=b"" if method == "POST" else None,
                                 method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10, context=CTX) as r:
            return str(r.status)
    except urllib.error.HTTPError as e:
        return str(e.code)
    except Exception as e:
        return type(e).__name__


def cycle():
    parts = [datetime.datetime.now(datetime.timezone.utc)
             .isoformat(timespec="seconds").replace("+00:00", "Z")]
    for name, method, url, headers in CHECKS:
        parts.append(f"{name}={probe(method, url, headers)}")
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
