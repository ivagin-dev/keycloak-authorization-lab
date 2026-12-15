"""Instrument the disposable local Compose stack, never a remote URL."""
import asyncio
import base64
import collections
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import secrets
import statistics
import subprocess
import sys
import time
from urllib.parse import urlsplit, parse_qs

from yarl import URL
import aiohttp
import jwt

BASE = 'http://localhost:8180'
ISS = BASE + '/auth/realms/university'
OIDC = ISS + '/protocol/openid-connect/'
RESULT = Path('results')
TEMP = Path(os.environ['RUNNER_TEMP']) / 'lab-sessions.json'
PHASE = sys.argv[1]
assert os.environ.get('COMPOSE_PROJECT_NAME') == 'guap-load'
assert os.environ.get('GITHUB_ACTIONS') == 'true'
clock = time.monotonic
tokens = {}
keys = {}
times = collections.defaultdict(list)
failures = collections.Counter()
samples = []
success = set()
pending = set()
delays = []
attempts = collections.Counter()
intervals = collections.Counter()


class Problem(Exception):
    pass


def percentiles(items):
    seq = sorted(items)
    def pct(p):
        return round(seq[math.ceil(p * len(seq)) - 1], 2)
    if not seq:
        return {'ok': 0}
    return dict(ok=len(seq), median_ms=pct(.5), p95_ms=pct(.95), p99_ms=pct(.99),
                maximum_ms=pct(1), mean_ms=round(statistics.mean(seq), 2))


async def request(client, method, url, stage, expected=200, **opts):
    if not url.startswith(OIDC) and not url.startswith(ISS + '/login-actions/'):
        raise Problem('unexpected_form_origin')
    async with client.request(method, URL(url, encoded=True), allow_redirects=False, **opts) as response:
        body = await response.text()
        if PHASE=='smoke':
            print(stage,response.status,'cookies present',sorted(client.cookie_jar.filter_cookies(URL(OIDC)).keys()))
        if response.status != expected:
            if PHASE=='smoke':
                for label in ('Cookie not found', 'Invalid username', 'Invalid parameter', 'expired', 'Invalid code',
                              'Session not active', 'Unexpected error', 'Invalid redirect', 'Invalid state',
                              'Session not found', 'restart login','invalid_request'):
                    if label.lower() in body.lower():
                        print('Keycloak message:',label)
            raise Problem(stage + '_http_' + str(response.status))
        return response.headers.get('Location', '') if expected == 302 else body


async def perform(index, refresh, pool):
    name = 'lab%06d' % index if index else 'student'
    async with aiohttp.ClientSession(connector=pool, connector_owner=False,
            cookie_jar=aiohttp.CookieJar(treat_as_secure_origin=BASE),
            trust_env=False, timeout=aiohttp.ClientTimeout(total=25)) as client:
        if refresh:
            if index not in tokens:
                raise Problem('no_session')
            fields = dict(grant_type='refresh_token', refresh_token=tokens[index])
        else:
            verifier = secrets.token_urlsafe(48)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
            state = secrets.token_hex(16)
            form = await request(client, 'GET', OIDC + 'auth', 'auth', params=dict(
                client_id='portal', redirect_uri=BASE+'/', response_type='code',
                code_challenge_method='S256', code_challenge=challenge, scope='openid', state=state))
            match = re.search(r'<form[^>]*action="([^"]+)"', form)
            if not match:
                raise Problem('no_form')
            callback = await request(client, 'POST', html.unescape(match[1]), 'form', 302,
                                     headers={'Origin':BASE, 'Referer':BASE+'/'},
                                     data=dict(username=name, password='Demo-Lab26!', credentialId=''))
            query = parse_qs(urlsplit(callback).query)
            if not callback.startswith(BASE+'/?') or query.get('state') != [state] or 'code' not in query:
                raise Problem('callback')
            fields = dict(grant_type='authorization_code', code=query['code'][0],
                          redirect_uri=BASE+'/', code_verifier=verifier)
        raw = await request(client, 'POST', OIDC+'token', 'token', data=dict(client_id='portal', **fields))
        doc = json.loads(raw)
        access = doc['access_token']
        user = jwt.decode(access, keys[jwt.get_unverified_header(access)['kid']], algorithms=['RS256'],
                          audience='portal-api', issuer=ISS, options={'require':['exp','sub','iat']})
        if user.get('preferred_username') != name or 'student' not in user['realm_access']['roles']:
            raise Problem('identity')
        if PHASE == 'smoke':
            async with client.get(BASE+'/api/news', allow_redirects=False,
                                  headers={'Authorization':'Bearer '+access}) as resp:
                if resp.status != 200:
                    raise Problem('api')
        if index <= 20000 or PHASE == 'smoke':
            tokens[index] = doc['refresh_token']


async def operation(index, refresh, pool, scheduled=None):
    kind = 'refresh' if refresh else 'login'
    attempts[kind] += 1
    begin = clock()
    if scheduled is not None:
        delays.append((begin - scheduled)*1000)
    try:
        await perform(index, refresh, pool)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, Problem) else type(exc).__name__
        failures[kind+':'+reason] += 1
        if sum(failures.values()) <= 3:
            print('Failed', kind, reason)
    else:
        end = clock()
        times[kind].append((end-begin)*1000)
        if not refresh:
            success.add(index)
        intervals[(int((end-start)/60),kind)] += 1


def sample():
    cmd = ['docker','stats','--no-stream','--format','{{.Name}} {{.CPUPerc}} {{.MemUsage}}']
    result = {}
    for line in subprocess.check_output(cmd, text=True, timeout=12).splitlines():
        name, cpu, mem, *_ = line.split()
        if name.startswith('guap-load-'):
            unit = re.search('[a-zA-Z]+',mem).group()
            mib = float(mem[:-len(unit)]) * {'B':1/1048576,'KiB':1/1024,'MiB':1,'GiB':1024}[unit]
            result[name.split('-')[-2]] = (float(cpu[:-1])/100, round(mib,2))
    return result


async def monitor():
    while True:
        try:
            samples.append([round(clock()-start,1),await asyncio.to_thread(sample)])
        except Exception as exc:
            print('stats',type(exc).__name__)
        await asyncio.sleep(8)


def report():
    seconds = clock()-start
    stats = {}
    for node in ('kc1','kc2','db','web'):
        values = [row[node] for _,row in samples if node in row]
        if values:
            stats[node] = dict(mean_cpu=round(statistics.mean(v[0] for v in values),3),
                               max_mib=max(v[1] for v in values))
    out = dict(phase=PHASE, elapsed_s=round(seconds,3), attempted=attempts, failures=failures,
               login=percentiles(times['login']), refresh=percentiles(times['refresh']),
               start_delay=percentiles(delays), unique_logins=len(success), resources=stats,
               completed_by_600s={k:sum(v for (m,t),v in intervals.items() if m<10 and t==k)
                                  for k in ('login','refresh')})
    print(json.dumps(out))
    out['minutes'] = [{k:intervals[m,k] for k in ('login','refresh')}
                      for m in range(math.ceil(seconds/60))]
    out['docker_stats'] = samples
    (RESULT/(PHASE+'.json')).write_text(json.dumps(out,indent=2))


async def main():
    global start
    if PHASE == 'peak':
        tokens.update({int(k):v for k,v in json.loads(TEMP.read_text()).items()})
    async with aiohttp.ClientSession() as c:
        async with c.get(OIDC+'certs',allow_redirects=False) as response:
            for jwk in (await response.json())['keys']:
                if jwk.get('alg') == 'RS256':
                    keys[jwk['kid']] = jwt.PyJWK.from_dict(jwk).key
    start = clock()
    mon = asyncio.create_task(monitor())
    async with aiohttp.TCPConnector(limit=80) as pool:
        if PHASE == 'smoke':
            await operation(0,False,pool)
            await operation(0,True,pool)
            await operation(100000,False,pool)
            await operation(100000,True,pool)
        elif PHASE == 'peak':
            # 5 evenly spaced operations per 60 ms, two refresh rounds per session.
            for j in range(50000):
                due = start + j*.012
                await asyncio.sleep(max(0,due-clock()))
                refresh = j%5 != 0
                index = 20001+j//5 if not refresh else 1+(4*(j//5)+j%5-1)%20000
                if len(pending) >= 80:
                    kind = 'refresh' if refresh else 'login'
                    attempts[kind] += 1
                    failures[kind+':client_limit'] += 1
                    continue
                task = asyncio.create_task(operation(index,refresh,pool,due))
                pending.add(task)
                task.add_done_callback(pending.discard)
            await asyncio.gather(*pending)
            await asyncio.sleep(max(0,600+start-clock()))
        else:
            ids = iter(range(1,20001) if PHASE=='warm' else range(30001,100001))
            async def worker():
                for index in ids:
                    if sum(failures.values()) > 1000:
                        return
                    await operation(index,False,pool)
                    if index%2500==0:
                        print('Progress',index,len(success),round(clock()-start,1),dict(failures))
            await asyncio.gather(*(worker() for _ in range(12)))
    mon.cancel()
    report()
    if PHASE=='smoke':
        assert not failures
    if PHASE=='warm':
        TEMP.write_text(json.dumps(tokens))
        TEMP.chmod(0o600)
        assert len(success) >= 19000
    if PHASE=='peak':
        TEMP.unlink()


if PHASE=='summary':
    total = 0
    for phase in ('warm','peak','remaining'):
        data = json.loads((RESULT/(phase+'.json')).read_text())
        total += data['unique_logins']
        print(phase, data['login'],data['refresh'],data['failures'])
    print('Distinct successful accounts:',total)
    assert total == 100000
else:
    asyncio.run(main())
