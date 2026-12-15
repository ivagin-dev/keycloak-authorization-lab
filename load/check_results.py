"""Consistency checks for the exported aggregate data. No network access."""
from pathlib import Path
import json
import sys

folder = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent / 'results'
total = 0
for name, logins, refreshes in [('smoke', 2, 2), ('warm', 20000, 0), ('peak', 10000, 40000),
                                 ('remaining', 70000, 0)]:
    data = json.loads((folder / (name + '.json')).read_text(encoding='utf-8'))
    assert data['phase'] == name
    assert data['unique_logins'] == data['login']['ok']
    if name != 'smoke':
        total += data['unique_logins']
    for kind, expected in [('login',logins),('refresh',refreshes)]:
        actual = data['attempted'].get(kind, 0)
        failed = sum(n for k,n in data['failures'].items() if k.startswith(kind+':'))
        ok = data[kind]['ok']
        assert actual == expected and ok + failed == actual
        assert ok == sum(m[kind] for m in data['minutes'])
        assert data['completed_by_600s'][kind] == sum(m[kind] for m in data['minutes'][:10])
        if ok:
            p = data[kind]
            assert p['median_ms'] <= p['p95_ms'] <= p['p99_ms'] <= p['maximum_ms']
        if expected:
            print(name, kind, 'ok', ok, 'failed', failed, 'within 600 s', data['completed_by_600s'][kind])
    assert not data['failures'], data['failures']
    if name == 'peak':
        assert data['start_delay']['ok'] == 50000
        assert data['elapsed_s'] >= 600
        assert 'kc1' in data['resources'] and 'kc2' in data['resources']
print('Unique successful accounts, excluding smoke:', total)
assert total == 100000
