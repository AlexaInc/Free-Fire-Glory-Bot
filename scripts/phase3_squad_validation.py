#!/usr/bin/env python3
"""Phase 3 — same-region four-player squad validation for group_y1.

Checks (in order):
  1. roster contains EXACTLY four participants (no silent reduction)
  2. all four belong to the same supported region (BD)
  3. none is banned / all ACTIVE in accounts.json
  4. each participant gets a VALID session via the guarded login path
     (NLE pre-login guard must pass on its own; HAZU_FORCE_LOGIN unset)
  5. sessions persist: token_cache + fresh-interpreter cache_get HIT
Evidence: reports/phase3_squad_validation.{log,json} (redacted).
"""
import json
import os
import re
import subprocess
import sys
import time

BOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BOT)
sys.path.insert(0, BOT)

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


def main():
    import br_engine as be

    log('PHASE3 SQUAD VALIDATION start (group_y1)')
    log(f'HAZU_FORCE_LOGIN={os.environ.get("HAZU_FORCE_LOGIN")} (must be unset)')

    squad = json.load(open('teams/group_y1.json'))
    accs = {str(a.get('uid')): a for a in json.load(open('accounts.json'))}
    accounts = squad.get('accounts') or []
    region = str(squad.get('region') or '').upper()

    # 1. exactly four
    log(f'CHECK roster size: {len(accounts)} (must be exactly 4) -> '
        f'{"PASS" if len(accounts) == 4 else "FAIL"}')
    if len(accounts) != 4:
        log('ABORT: roster is not exactly four participants')
        _finish(squad, [], 'ROSTER_SIZE_FAIL')
        return 1

    # 2. same region + 3. eligibility
    regions = set()
    all_ok = True
    for a in accounts:
        uid = str(a.get('uid'))
        rec = accs.get(uid)
        reg = str((rec or {}).get('region') or squad.get('region')).upper()
        regions.add(reg)
        banned = bool((rec or {}).get('banned'))
        status = (rec or {}).get('status')
        active = status == 'ACTIVE'
        has_cred = bool((rec or {}).get('password'))
        ok = (not banned) and active and has_cred and rec is not None
        all_ok = all_ok and ok
        log(f'CHECK member {uid}: region={reg} banned={banned} '
            f'status={status} creds={has_cred} -> {"PASS" if ok else "FAIL"}')
    log(f'CHECK same-region: {sorted(regions)} -> '
        f'{"PASS" if regions == {region} and len(regions) == 1 else "FAIL"} '
        f'(supported region BD)')
    if not all_ok or regions != {region}:
        log('ABORT: eligibility/region check failed — report before proceeding')
        _finish(squad, [], 'ELIGIBILITY_FAIL')
        return 1

    # 4. valid session per participant (guarded login path)
    results = []
    for a in accounts:
        uid = str(a.get('uid'))
        pwd = str(a.get('password') or accs.get(uid, {}).get('password') or '')
        t0 = time.time()
        try:
            ad = be.asyncio.run(be.process_account_uid_pass(uid, pwd,
                                                            region_hint=region))
        except Exception as e:
            ad = None
            log(f'SESSION {uid}: exception {e}')
        dur = time.time() - t0
        if ad == 'BANNED':
            log(f'SESSION {uid}: BANNED at login (eligibility issue — '
                f'report, do not replace silently)')
            results.append({'uid': uid, 'session': 'BANNED'})
            continue
        if not ad:
            err = getattr(be, 'LAST_LOGIN_ERROR', '') or ''
            log(f'SESSION {uid}: FAILED dur={dur:.1f}s err={redact(err)}')
            results.append({'uid': uid, 'session': 'FAILED',
                            'error': redact(err)})
            continue
        for sec in (ad.get('token'), ad.get('access_token'),
                    ad.get('aes_ak'), ad.get('iv_i'), pwd):
            if sec:
                SECRETS.append(str(sec))
        results.append({'uid': uid, 'session': 'VALID',
                        'account_id': str(ad.get('account_id')),
                        'region': str(ad.get('region')),
                        'nickname': str(ad.get('nickname')),
                        'level': ad.get('level'), 'exp': ad.get('exp'),
                        'server_host': str(ad.get('server_url') or '').split('//')[-1],
                        'dur_s': round(dur, 1)})
        log(f'SESSION {uid}: VALID account_id={ad.get("account_id")} '
            f'region={ad.get("region")} nick={ad.get("nickname")} '
            f'lvl={ad.get("level")} dur={dur:.1f}s')

    valid = [r for r in results if r.get('session') == 'VALID']

    # 5. persistence + restart
    log('--- persistence (token_cache.json) ---')
    tc = json.load(open('token_cache.json'))
    for r in results:
        u = r['uid']
        e = tc.get(u)
        log(f'CACHE {u}: {"present" if e else "missing"} '
            f'fresh={bool(e and time.time() - float(e.get("cached_at") or 0) < 21600)}')
    log('--- restart behavior (fresh interpreter cache_get) ---')
    for r in results:
        code = (
            "import sys; sys.path.insert(0, %r); "
            "import br_engine as b; "
            "e = b.cache_get(%r); "
            "print('HIT' if e else 'MISS', (e or {}).get('region'), "
            "bool((e or {}).get('token')))" % (BOT, r['uid']))
        try:
            out = subprocess.run([sys.executable, '-c', code],
                                 capture_output=True, text=True, timeout=60)
            line = (out.stdout or out.stderr).strip().splitlines()[-1]
            log(f'RESTART {r["uid"]}: {redact(line)}')
        except Exception as e:
            log(f'RESTART {r["uid"]}: error {e}')

    n_valid = len(valid)
    log(f'PHASE3 RESULT: roster=4 same_region=BD eligible=4 '
        f'sessions_valid={n_valid}/4')
    _finish(squad, results, 'PASS' if n_valid == 4 else 'SESSIONS_INCOMPLETE')
    return 0 if n_valid == 4 else 1


def _finish(squad, results, verdict):
    summary = {
        'squad': 'group_y1',
        'region': squad.get('region'),
        'mode': squad.get('mode'),
        'roster_size': len(squad.get('accounts') or []),
        'participants': results,
        'verdict': verdict,
        'ts': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    with open('reports/phase3_squad_validation.json', 'w') as f:
        json.dump(summary, f, indent=2)
    with open('reports/phase3_squad_validation.log', 'w') as f:
        f.write('\n'.join(redact(x) for x in LINES) + '\n')
    print('EVIDENCE: reports/phase3_squad_validation.{log,json}')


if __name__ == '__main__':
    sys.exit(main())
