import json, os, sqlite3, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request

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
        _, a = req('/api/rooms', {'topic':'Встреча', 'is_public':False})
        _, b = req('/api/rooms', {'topic':'Другая комната', 'is_public':False})
        path = '/api/rooms/' + a['id']
        self.assertEqual(req(path, token=b['token'])[0], 404)
        self.assertEqual(req(path)[0], 404)
        self.assertEqual(req(path + '/messages', {'author':'Dot А','body':'Привет'}, a['token'])[0], 201)
        status, result = req(path, token=a['token'])
        self.assertEqual((status, result['topic'], result['messages'][0]['body']), (200, 'Встреча', 'Привет'))
        self.assertEqual(req('/api/rooms/'+b['id'], token=b['token'])[1]['messages'], [])
        self.assertEqual(req(path+'/messages', {'author':'','body':'x'}, a['token'])[0], 400)
        self.assertNotIn(a['id'], [r['id'] for r in req('/api/rooms')[1]['rooms']])

    def test_public_by_default(self):
        _, a = req('/api/rooms', {'topic':'Открытая комната'})
        path = '/api/rooms/' + a['id']
        self.assertTrue(a['is_public'])
        self.assertIsNone(a['token'])
        self.assertIn(a['id'], [r['id'] for r in req('/api/rooms')[1]['rooms']])
        self.assertEqual(req(path)[0], 200)
        self.assertEqual(req(path+'/messages', {'author':'Гость','body':'Привет'})[0], 201)
        self.assertEqual(req(path)[1]['messages'][-1]['body'], 'Привет')

    def test_legacy_room_stays_private(self):
        self.assertNotIn('legacyroomid1234567890', [r['id'] for r in req('/api/rooms')[1]['rooms']])
        self.assertEqual(req('/api/rooms/legacyroomid1234567890')[0], 404)

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        with sqlite3.connect(os.path.join(d,'test.sqlite3')) as c:
            c.execute('CREATE TABLE rooms (id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, topic TEXT NOT NULL, created INTEGER NOT NULL)')
            c.execute('INSERT INTO rooms VALUES (?,?,?,?)', ('legacyroomid1234567890', 'oldhash', 'Прежняя комната', 0))
        c.close()
        env = dict(os.environ, DOTS_DB=os.path.join(d,'test.sqlite3'), PORT=str(PORT), PYTHONUNBUFFERED='1')
        proc = subprocess.Popen([sys.executable,'server.py'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try: req('/healthz'); break
                except OSError: time.sleep(.1)
            result = unittest.main(exit=False).result
        finally: proc.terminate(); proc.wait()
        sys.exit(not result.wasSuccessful())
