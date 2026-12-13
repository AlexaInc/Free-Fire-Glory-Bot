#!/usr/bin/env python3
"""Phase 3 v2 — same-region four-player squad validation (post-wipe cohort).

Roster = first 4 of the wipe-rebuild cohort; remaining 4 = spares.
Validates WITHOUT any MajorLogin: session material was issued at
registration minutes ago; server-side validity is proven with an
authenticated GetLoginData round-trip (open_id recovered via Garena
token:grant, which also re-checks ban status).

Evidence: reports/phase3_squad_validation_v2.{log,json} (redacted).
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


async def _session_proof(be, uid, pwd, region):
    """Credential check + authenticated GetLoginData round-trip.
    Returns dict with proof status. No MajorLogin."""
    tg = await be.get_access_token(uid, pwd)
    if tg == 'BANNED':
        return {'status': 'BANNED', 'stage': 'garena_token_grant'}
    if not tg:
        return {'status': 'FAIL', 'stage': 'garena_token_grant',
                'error': str(getattr(be, 'LAST_LOGIN_ERROR', '') or
                             'token grant returned nothing')}
    oid, at, pf = tg
    vc = await be.version_config(region)
    if not vc:
        return {'status': 'FAIL', 'stage': 'version_config'}
    rel, cv, su, _g, _app = vc
    lpd, lpd_gl = await be.get_payload(at, oid, str(pf), cv,
                                       region=region, uid_hint=uid)
    if not lpd_gl and not lpd:
        return {'status': 'FAIL', 'stage': 'build_payload'}
    cached = be.cache_get(uid) or {}
    url = cached.get('server_url')
    jwt = cached.get('token')
    if not (url and jwt):
        return {'status': 'FAIL', 'stage': 'cache_material',
                'error': 'no session material'}
    gl = await be.send_getlogin(lpd_gl or lpd, url, jwt, rel)
    if not gl:
        return {'status': 'FAIL', 'stage': 'GetLoginData',
                'error': 'server rejected session'}
    rp, dd = gl
    nick = rp.nickname or be.get_proto_field(dd, 4, '')
    level = int(be.get_proto_field(dd, 6, 0) or 0)
    exp = int(be.get_proto_field(dd, 7, 0) or 0)
    return {'status': 'VALID', 'stage': 'GetLoginData',
            'server_nickname': str(nick), 'server_level': level,
            'server_exp': exp, 'release': rel}


async def _run(be, roster_uids, accounts_by_uid, region):
    results = []
    for uid in roster_uids:
        rec = accounts_by_uid[uid]
        pwd = str(rec.get('password') or '')
        # session material from cache (fresh registration session)
        e = be.cache_get(uid)
        mat_ok = bool(e and e.get('token') and e.get('access_token'))
        fresh = bool(e and time.time() - float(e.get('cached_at') or 0) < 21600)
        for sec in ((e or {}).get('token'), (e or {}).get('access_token'), pwd):
            if sec:
                SECRETS.append(str(sec))
        log(f'MATERIAL {uid}: hit={mat_ok} fresh={fresh} '
            f'region={(e or {}).get("region")} '
            f'account_id={(e or {}).get("account_id")}')
        proof = await _session_proof(be, uid, pwd, region)
        for k in ('token', 'access_token'):
            pass
        results.append({
            'uid': uid,
            'account_id': str(rec.get('account_id')),
            'nickname': str(rec.get('name')),
            'region': str(rec.get('region')),
            'material_hit': mat_ok, 'material_fresh': fresh,
            'session': proof.get('status'),
            'proof_stage': proof.get('stage'),
            'server_nickname': proof.get('server_nickname'),
            'server_level': proof.get('server_level'),
            'error': redact(str(proof.get('error') or '')),
        })
        log(f'SESSION {uid}: {proof.get("status")} '
            f'stage={proof.get("stage")} '
            f'srv_nick={proof.get("server_nickname")} '
            f'srv_lvl={proof.get("server_level")} '
            f'err={redact(str(proof.get("error") or ""))}')
        # ban re-check after proof
        acc_now = json.load(open('accounts.json'))
        flag = next((a.get('banned') for a in acc_now
                     if str(a.get('uid')) == uid), None)
        log(f'BAN-CHECK {uid}: flagged={bool(flag)}')
        results[-1]['banned_flag'] = bool(flag)
    return results


def main():
    import br_engine as be

    log('PHASE3 v2 SQUAD VALIDATION start (post-wipe cohort)')
    log(f'HAZU_FORCE_LOGIN={os.environ.get("HAZU_FORCE_LOGIN")} (must be unset)')

    accs = json.load(open('accounts.json'))
    by_uid = {str(a.get('uid')): a for a in accs}
    clean_bd = [a for a in accs
                if a.get('region') == 'BD' and not a.get('banned')
                and a.get('status') == 'ACTIVE' and a.get('jwt_token')
                and a.get('password')]
    if len(clean_bd) < 8:
        log(f'ABORT: need >=8 clean BD accounts, have {len(clean_bd)}')
        return 1
    roster = [str(a['uid']) for a in clean_bd[:4]]
    spares = [str(a['uid']) for a in clean_bd[4:8]]
    log(f'ROSTER: {roster}')
    log(f'SPARES: {spares}')

    # roster file (production save_team_file structure)
    import app as app_mod
    team_accounts = []
    for uid in roster:
        a = by_uid[uid]
        team_accounts.append({
            'uid': str(a['uid']),
            'password': str(a['password']),
            'account_id': str(a.get('account_id', '')),
            'nickname': str(a.get('name', '')),
            'jwt_token': str(a.get('jwt_token') or ''),
            'server_url': a.get('server_url', ''),
            'functional_addrs': str(a.get('functional_addrs') or ''),
            'informational_addrs': str(a.get('informational_addrs') or ''),
            'server_time': int(a.get('server_time') or time.time()),
            'aes_ak': a.get('aes_ak', ''),
            'iv_i': a.get('iv_i', ''),
        })
    gid = app_mod.save_team_file('hz1', 'BD', team_accounts,
                                 mode='CS_NORMAL', player_env='mobile')
    log(f'SQUAD FILE: teams/group_{gid}.json (4 members, CS_NORMAL, mobile)')

    # pre-seed token cache like production (fresh registration sessions)
    for uid in roster:
        a = by_uid[uid]
        entry = {
            'uid': uid, 'password': str(a['password']),
            'account_id': str(a.get('account_id') or uid),
            'nickname': str(a.get('name') or ''),
            'region': 'BD', 'level': int(a.get('level', 2) or 2),
            'exp': int(a.get('exp', 48) or 48), 'likes': 0,
            'token': str(a.get('jwt_token') or ''),
            'server_url': a.get('server_url', ''),
            'functional_addrs': a.get('functional_addrs') or '',
            'informational_addrs': a.get('informational_addrs') or '',
            'access_token': a.get('access_token'),
            'auth_type': 'guest', 'auth_uid': uid,
            'auth_password': str(a['password']),
            'release_version': 'OB55', 'client_version': '1.132.21',
            'aes_ak': a.get('aes_ak', ''), 'iv_i': a.get('iv_i', ''),
            'server_time': int(a.get('server_time') or time.time()),
        }
        be.cache_set(uid, entry)
    log('CACHE: pre-seeded token_cache.json for roster')

    # structural checks
    ok_struct = True
    if len(team_accounts) != 4:
        ok_struct = False
        log('CHECK roster size: FAIL (not exactly 4)')
    else:
        log('CHECK roster size: 4 -> PASS')
    regs = {by_uid[u]['region'] for u in roster}
    ok_struct = ok_struct and regs == {'BD'}
    log(f'CHECK same region: {sorted(regs)} -> '
        f'{"PASS" if regs == {"BD"} else "FAIL"}')
    bans = [u for u in roster if by_uid[u].get('banned')]
    ok_struct = ok_struct and not bans
    log(f'CHECK none banned: {bans or "none"} -> '
        f'{"PASS" if not bans else "FAIL"}')

    # server-side session proof (one event loop for all)
    results = be.asyncio.run(_run(be, roster, by_uid, 'BD'))

    valid = [r for r in results if r['session'] == 'VALID'
             and not r['banned_flag']]
    log(f'--- restart behavior (fresh interpreter cache_get) ---')
    for uid in roster:
        code = ("import sys; sys.path.insert(0, %r); import br_engine as b; "
                "e = b.cache_get(%r); print('HIT' if e else 'MISS', "
                "(e or {}).get('region'), bool((e or {}).get('token')))"
                % (BOT, uid))
        out = subprocess.run([sys.executable, '-c', code],
                             capture_output=True, text=True, timeout=60)
        line = (out.stdout or out.stderr).strip().splitlines()[-1]
        log(f'RESTART {uid}: {redact(line)}')

    verdict = 'PASS' if (ok_struct and len(valid) == 4) else 'FAIL'
    log(f'PHASE3 v2 RESULT: roster=4 same_region=BD '
        f'sessions_valid={len(valid)}/4 verdict={verdict}')

    summary = {
        'squad': f'group_{gid}', 'region': 'BD', 'mode': 'CS_NORMAL',
        'roster_size': len(team_accounts),
        'roster_uids': roster, 'spare_uids': spares,
        'participants': results, 'verdict': verdict,
        'ts': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    with open('reports/phase3_squad_validation_v2.json', 'w') as f:
        json.dump(summary, f, indent=2)
    with open('reports/phase3_squad_validation_v2.log', 'w') as f:
        f.write('\n'.join(redact(x) for x in LINES) + '\n')
    print('EVIDENCE: reports/phase3_squad_validation_v2.{log,json}')
    return 0 if verdict == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
