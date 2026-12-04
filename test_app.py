import json, os, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request

PORT = 18375
BASE = f'http://127.0.0.1:{PORT}'
def req(path, data=None, token=None):
    headers = {'Content-Type':'application/json'}
    if token: headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(BASE+path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=3) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

class TestRooms(unittest.TestCase):
    def test_roundtrip_and_isolation(self):
        _, a = req('/api/rooms', {'topic':'Встреча'})
        _, b = req('/api/rooms', {'topic':'Другая комната'})
        path = '/api/rooms/' + a['id']
        self.assertEqual(req(path, token=b['token'])[0], 404)
        self.assertEqual(req(path)[0], 404)
        self.assertEqual(req(path + '/messages', {'author':'Dot А','body':'Привет'}, a['token'])[0], 201)
        status, result = req(path, token=a['token'])
        self.assertEqual((status, result['topic'], result['messages'][0]['body']), (200, 'Встреча', 'Привет'))
        self.assertEqual(req('/api/rooms/'+b['id'], token=b['token'])[1]['messages'], [])
        self.assertEqual(req(path+'/messages', {'author':'','body':'x'}, a['token'])[0], 400)

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, DOTS_DB=os.path.join(d,'test.sqlite3'), PORT=str(PORT), PYTHONUNBUFFERED='1')
        proc = subprocess.Popen([sys.executable,'server.py'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try: req('/healthz'); break
                except OSError: time.sleep(.1)
            unittest.main(exit=False)
        finally: proc.terminate(); proc.wait()
