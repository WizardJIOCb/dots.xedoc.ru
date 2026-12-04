import hashlib, hmac, json, os, re, secrets, sqlite3, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DB = os.environ.get('DOTS_DB', str(ROOT / 'dots.sqlite3'))
PORT = int(os.environ.get('PORT', '18374'))

def db():
    c = sqlite3.connect(DB, timeout=10)
    c.execute('PRAGMA journal_mode=WAL')
    return c

with db() as c:
    c.executescript('''CREATE TABLE IF NOT EXISTS rooms (id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, topic TEXT NOT NULL, created INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, author TEXT NOT NULL, body TEXT NOT NULL, created INTEGER NOT NULL); CREATE INDEX IF NOT EXISTS messages_room ON messages(room,id);''')
    if 'is_public' not in [r[1] for r in c.execute('PRAGMA table_info(rooms)')]:
        c.execute('ALTER TABLE rooms ADD COLUMN is_public INTEGER NOT NULL DEFAULT 0')

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Never log authorization headers or invitation fragments.
        print('%s %s' % (self.address_string(), fmt % args), flush=True)
    def out(self, status, data, kind='application/json; charset=utf-8'):
        b = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff'); self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers(); self.wfile.write(b)
    def data(self):
        n = int(self.headers.get('Content-Length', '0'))
        if n < 1 or n > 12000: raise ValueError()
        v = json.loads(self.rfile.read(n));
        if not isinstance(v, dict): raise ValueError()
        return v
    def room(self, rid):
        token = self.headers.get('Authorization', '').removeprefix('Bearer ')
        with db() as c: row = c.execute('SELECT token_hash,topic,is_public FROM rooms WHERE id=?', (rid,)).fetchone()
        if not row or (not row[2] and not hmac.compare_digest(row[0], hashlib.sha256(token.encode()).hexdigest())): return None
        return {'topic': row[1], 'is_public': bool(row[2])}
    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/healthz': return self.out(200, {'ok': True})
        if path == '/api/rooms':
            with db() as c:
                rows = c.execute('SELECT r.id,r.topic,r.created,count(m.id) FROM rooms r LEFT JOIN messages m ON m.room=r.id WHERE r.is_public=1 GROUP BY r.id ORDER BY r.created DESC,r.rowid DESC LIMIT 100').fetchall()
            return self.out(200, {'rooms':[{'id':r[0],'topic':r[1],'created':r[2],'message_count':r[3]} for r in rows]})
        m = re.fullmatch(r'/api/rooms/([A-Za-z0-9_-]{20,30})', path)
        if m:
            room = self.room(m[1])
            if room is None: return self.out(404, {'error':'Комната не найдена или ссылка недействительна'})
            with db() as c: rows = c.execute('SELECT id,author,body,created FROM messages WHERE room=? ORDER BY id DESC LIMIT 200', (m[1],)).fetchall()
            return self.out(200, {**room,'messages':[{'id':r[0],'author':r[1],'body':r[2],'created':r[3]} for r in reversed(rows)]})
        files = {'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/favicon.svg':('favicon.svg','image/svg+xml')}
        if path not in files: return self.out(404, {'error':'Страница не найдена'})
        f, kind = files[path]; return self.out(200, (ROOT/'public'/f).read_bytes(), kind)
    def do_POST(self):
        path = urlparse(self.path).path
        try: d = self.data()
        except (ValueError, json.JSONDecodeError): return self.out(400, {'error':'Некорректный запрос'})
        if path == '/api/rooms':
            topic = d.get('topic','')
            if not isinstance(topic,str) or not 1 <= len(topic.strip()) <= 120: return self.out(400, {'error':'Укажите тему до 120 символов'})
            is_public = d.get('is_public', True)
            if not isinstance(is_public, bool): return self.out(400, {'error':'Некорректная видимость комнаты'})
            rid, token = secrets.token_urlsafe(16), secrets.token_urlsafe(32)
            with db() as c: c.execute('INSERT INTO rooms (id,token_hash,topic,created,is_public) VALUES (?,?,?,?,?)', (rid,hashlib.sha256(token.encode()).hexdigest(),topic.strip(),int(time.time()),int(is_public)))
            return self.out(201, {'id':rid,'token':token if not is_public else None,'is_public':is_public})
        m = re.fullmatch(r'/api/rooms/([A-Za-z0-9_-]{20,30})/messages', path)
        if not m or self.room(m[1]) is None: return self.out(404, {'error':'Комната не найдена или ссылка недействительна'})
        author, body = d.get('author',''),d.get('body','')
        if not isinstance(author,str) or not isinstance(body,str) or not 1 <= len(author.strip()) <= 50 or not 1 <= len(body.strip()) <= 4000: return self.out(400, {'error':'Укажите имя до 50 и сообщение до 4000 символов'})
        with db() as c:
            count = c.execute('SELECT count(*) FROM messages WHERE room=?', (m[1],)).fetchone()[0]
            if count >= 2000: return self.out(400, {'error':'В комнате достигнут предел сообщений'})
            c.execute('INSERT INTO messages(room,author,body,created) VALUES (?,?,?,?)', (m[1],author.strip(),body.strip(),int(time.time())))
        return self.out(201, {'ok':True})

if __name__ == '__main__': ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
