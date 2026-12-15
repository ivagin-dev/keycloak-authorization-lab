import time
import subprocess
import requests
from playwright.sync_api import sync_playwright


def compose(*args):
    subprocess.run(['docker', 'compose', *args], check=True)


def wait(check, timeout=180):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            result = check()
            if result:
                return result
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError('Timeout: ' + str(check))

base = 'http://localhost:8180'
api = base + '/api/news'
wait(lambda: requests.get(api,timeout=3).status_code == 401)
assert requests.get(api,headers={'Authorization':'Bearer invalid'}).status_code == 401
compose('logs','kc2')


def login(name):
    page = browser.new_page()
    page.goto(base)
    page.locator('#username').fill(name)
    page.locator('#password').fill('Demo-Lab26!')
    with page.expect_response(lambda r: r.url == api) as event:
        page.locator('#kc-login').click()
    assert event.value.status == 200
    page.locator('h1').wait_for()
    print('PASSED login', name)
    return {'Authorization':event.value.request.header_value('authorization')}


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    student = login('student')
    teacher = login('teacher')
    data = {'message':'Практикум в 15:00'}
    assert requests.post(api, headers=student, json=data).status_code == 403
    r = requests.post(api, headers=teacher, json=data)
    assert r.status_code == 201
    item = api + '/' + str(r.json()['id'])
    assert requests.delete(item, headers=teacher).status_code == 403
    assert r.json() in requests.get(api, headers=student).json()
    print('PASSED 401 403 201 403 200')
    compose('stop','kc1')
    try:
        admin = login('admin')
        assert requests.get(api,headers=student).ok
        assert requests.delete(item,headers=admin).ok
        print('PASSED single replica, existing token and delete')
    finally:
        compose('start','kc1')
    browser.close()
