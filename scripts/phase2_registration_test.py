#!/usr/bin/env python3
"""Phase 2 — official guest-registration flow validation (authorized test
accounts, small batch, NOT for replacing banned squad members).

Runs the official supported process end to end:
  Garena guest:register -> token:grant -> MajorRegister -> [NLE guard]
  -> MajorLogin -> region-lock verification -> active initialization
  (GetLoginData / newbie choice / Homer equip) -> accounts.json record.

Evidence written to reports/<TAG>.{log,json} is
REDACTED: no passwords, jwt, access tokens or keys are ever written.
"""
import base64
import json
import os
import re
import subprocess
import sys
import time

BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BOT)
sys.path.insert(0, BOT)

import guest_generator as gg  # noqa: E402

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 2
TAG = sys.argv[2] if len(sys.argv) > 2 else 'phase2_registration_evidence'
# Region override: `phase2_registration_test.py <count> <tag> <REGION>`
# (CS-step cohorts are NA — SG registration returns 401/400; BD was the
# historical default.)
REGION = (sys.argv[3] if len(sys.argv) > 3 else 'BD').upper()
ENV = 'mobile'
LINES = []
SECRETS = []


def log(msg):
    ts = time.strftime('%Y-%m-%dT%H:%M:%S')
    LINES.append(f'[{ts}] {msg}')
    print(LINES[-1], flush=True)


def redact(text):
    for s in SECRETS:
        if s and len(str(s)) >= 8:
            text = text.replace(str(s), '<redacted>')
    text = re.sub(r'eyJ[A-Za-z0-9_.=-]{10,}', '<jwt>', text)
    text = re.sub(r'\b[0-9a-fA-F]{48,}\b', '<hex>', text)
    return text


def jwt_claims(jwt):
    try:
        p = jwt.split('.')[1]
        p += '=' * (-len(p) % 4)
        return json.loads(base64.urlsafe_b64decode(p))
    except Exception:
        return {}


def main():
    log(f'PHASE2 REGISTRATION TEST start count={COUNT} region={REGION} '
        f'env={ENV} active_mode=True (official AccountGenerator pipeline)')
    log(f'HAZU_FORCE_LOGIN={os.environ.get("HAZU_FORCE_LOGIN")} (must be unset: '
        f'NLE guard must pass on its own)')

    records = []
    cb = []
    for i in range(COUNT):
        t0 = time.time()
        cb.clear()
        try:
            rec = gg.AccountGenerator.create_one(
                region=REGION, prefix='HZU', active_mode=True,
                player_env=ENV,
                callback=lambda m: cb.append(str(m)))
        except Exception as e:
            rec = None
            cb.append(f'[EXC] {e}')
        dur = time.time() - t0
        # keep callback lines (guard/equip/region warnings), redacted later
        for m in cb:
            log(f'  cb: {redact(m)}')
        if not rec:
            log(f'REG {i + 1}/{COUNT}: FAILED after {dur:.1f}s '
                f'(see cb lines; no account created)')
            continue
        for sec in (rec.get('password'), rec.get('jwt_token'),
                    rec.get('access_token'), rec.get('aes_ak'),
                    rec.get('iv_i')):
            if sec:
                SECRETS.append(str(sec))
        claims = jwt_claims(rec.get('jwt_token') or '')
        records.append(rec)
        log(f'REG {i + 1}/{COUNT}: OK uid={rec.get("uid")} '
            f'account_id={rec.get("account_id")} name={rec.get("name")} '
            f'region={rec.get("region")} level={rec.get("level")} '
            f'exp={rec.get("exp")} activation={rec.get("activation")} '
            f'status={rec.get("status")} env={rec.get("player_env")} '
            f'lock_region={claims.get("lock_region")!r} '
            f'note_region={claims.get("note_region")!r} '
            f'jwt_exp={claims.get("exp")} '
            f'server_host={(rec.get("server_url") or "").split("//")[-1]} '
            f'dur={dur:.1f}s')

    # ---- persistence: accounts.json round trip ----
    log('--- persistence check (accounts.json) ---')
    with open('accounts.json', encoding='utf-8') as f:
        accs = json.load(f)
    by_uid = {str(a.get('uid')): a for a in accs}
    persisted = []
    for rec in records:
        uid = str(rec.get('uid'))
        a = by_uid.get(uid)
        if not a:
            log(f'PERSIST {uid}: MISSING from accounts.json')
            continue
        required = ['uid', 'password', 'account_id', 'name', 'region',
                    'jwt_token', 'server_url', 'aes_ak', 'iv_i',
                    'access_token', 'status', 'activation', 'activated']
        missing = [k for k in required if not a.get(k)]
        banned = bool(a.get('banned'))
        persisted.append(uid)
        log(f'PERSIST {uid}: present fields_ok={not missing} '
            f'missing={missing or "none"} banned={banned} '
            f'status={a.get("status")} region={a.get("region")} '
            f'level={a.get("level")} exp={a.get("exp")}')

    # ---- restart behavior: fresh interpreter must resolve the session
    # from accounts.json without any network login ----
    log('--- restart behavior check (fresh interpreter, cache_get) ---')
    for uid in persisted:
        code = (
            "import sys; sys.path.insert(0, %r); "
            "import br_engine as b; "
            "e = b.cache_get(%r); "
            "print('HIT' if e else 'MISS', "
            "(e or {}).get('region'), (e or {}).get('account_id'), "
            "bool((e or {}).get('token')), bool((e or {}).get('access_token')))"
            % (BOT, uid))
        try:
            out = subprocess.run([sys.executable, '-c', code],
                                 capture_output=True, text=True, timeout=60)
            line = (out.stdout or out.stderr).strip().splitlines()[-1]
            log(f'RESTART {uid}: {redact(line)}')
        except Exception as e:
            log(f'RESTART {uid}: check error {e}')

    ok = len(records)
    log(f'PHASE2 RESULT: {ok}/{COUNT} registered, '
        f'{len(persisted)} persisted, restart checks above')
    summary = {
        'count_requested': COUNT,
        'registered': ok,
        'accounts': [
            {'uid': r.get('uid'), 'account_id': r.get('account_id'),
             'name': r.get('name'), 'region': r.get('region'),
             'level': r.get('level'), 'exp': r.get('exp'),
             'activation': r.get('activation'), 'status': r.get('status'),
             'player_env': r.get('player_env'),
             'lock_region': jwt_claims(r.get('jwt_token') or '').get('lock_region'),
             'note_region': jwt_claims(r.get('jwt_token') or '').get('note_region'),
             'date_created': r.get('date_created'),
             'server_host': (r.get('server_url') or '').split('//')[-1]}
            for r in records],
        'persisted_uids': persisted,
        'ts': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    with open('reports/%s.json' % TAG + '', 'w') as f:
        json.dump(summary, f, indent=2)
    with open('reports/%s.log' % TAG + '', 'w') as f:
        f.write('\n'.join(redact(x) for x in LINES) + '\n')
    print('EVIDENCE: reports/%s.{log,json}' % TAG)
    return 0 if ok == COUNT else 1


if __name__ == '__main__':
    sys.exit(main())
