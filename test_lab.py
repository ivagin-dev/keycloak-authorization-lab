import base64
import hashlib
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
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    if name == 'teacher':
        global teacher_page
        teacher_page = page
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
    # Only the test realm, demo feed and service list are included in the evidence.
    compose('ps', '--format', 'table {{.Service}}\\t{{.Status}}')
    messages = [
        'В пятницу в 16:00 состоится консультация по облачным приложениям.',
        'Защита лабораторных работ пройдёт во вторник в аудитории 305.',
        'Материалы к практикуму доступны в электронном курсе.',
    ]
    for message in messages:
        teacher_page.get_by_placeholder('Текст объявления').fill(message)
        teacher_page.get_by_role('button', name='Опубликовать').click()
        teacher_page.get_by_text(message, exact=True).wait_for()
    teacher_page.locator('article').nth(3).wait_for()
    image = teacher_page.screenshot(animations='disabled')
    print('Portal SHA256', hashlib.sha256(image).hexdigest())
    # Emit only the portal viewport, without credentials, headers or browser chrome.
    for index in range(0, len(image), 3000):
        print('Portal PNG', index, base64.b64encode(image[index:index+3000]).decode('ascii'))
    compose('stop','kc1')
    try:
        admin = login('admin')
        assert requests.get(api,headers=student).ok
        assert requests.delete(item,headers=admin).ok
        print('PASSED single replica, existing token and delete')
    finally:
        compose('start','kc1')
    browser.close()
