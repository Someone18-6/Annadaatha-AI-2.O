import json, os, sqlite3, uuid, datetime as dt
PATH = os.getenv("DB_PATH", "/data/annadata.db")

def conn():
    os.makedirs(os.path.dirname(PATH) or ".", exist_ok=True)
    c = sqlite3.connect(PATH); c.row_factory = sqlite3.Row
    c.executescript("""CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, lang TEXT, asked INTEGER DEFAULT 0, created TEXT, updated TEXT);
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, role TEXT, text TEXT, lang TEXT, ts TEXT);""")
    try: c.execute("ALTER TABLE conversations ADD COLUMN context TEXT")   # added later: remembered crop/symptoms per conversation
    except sqlite3.OperationalError: pass
    return c

def now(): return dt.datetime.utcnow().isoformat() + "Z"

def get_or_create(c, cid, lang):
    row = c.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone() if cid else None
    if row: return row
    cid = uuid.uuid4().hex
    c.execute("INSERT INTO conversations(id,lang,asked,created,updated) VALUES(?,?,?,?,?)", (cid, lang, 0, now(), now()))
    return c.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()

def add(c, cid, role, text, lang):
    c.execute("INSERT INTO messages(conv_id,role,text,lang,ts) VALUES(?,?,?,?,?)", (cid, role, text, lang, now()))
    c.execute("UPDATE conversations SET updated=? WHERE id=?", (now(), cid))

def get_context(row) -> dict:
    try: return json.loads(row["context"] or "{}")
    except (KeyError, ValueError): return {}

def set_context(c, cid, ctx: dict):
    c.execute("UPDATE conversations SET context=? WHERE id=?", (json.dumps(ctx, ensure_ascii=False), cid))
