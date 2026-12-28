import core, match_sync, json
def init():
    core.init()
    match_sync.init(core.DB_PATH)
    with core.db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS bot_flows(uid INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
        cols={r[1] for r in c.execute('PRAGMA table_info(clubs)')}
        for col,typ in [('stadium','TEXT'),('coach','TEXT'),('logo','TEXT')]:
            if col not in cols:c.execute(f'ALTER TABLE clubs ADD COLUMN {col} {typ}')
        if 'number' not in {r[1] for r in c.execute('PRAGMA table_info(players)')}:c.execute('ALTER TABLE players ADD COLUMN number INTEGER')
        c.execute('CREATE TABLE IF NOT EXISTS transfer_list(player_id TEXT PRIMARY KEY REFERENCES players(id),price INTEGER NOT NULL CHECK(price>0))')
        c.execute('CREATE TABLE IF NOT EXISTS offers(id INTEGER PRIMARY KEY,player_id TEXT REFERENCES players(id),seller INTEGER,buyer INTEGER,amount INTEGER,status TEXT DEFAULT \'pending\')')
        c.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS completed_ops(id TEXT PRIMARY KEY)')
        # Old flow format is incompatible. Only clear unfinished forms, not clubs.
        for r in c.execute('SELECT uid,payload FROM bot_flows').fetchall():
            try: valid=json.loads(r[1]).get('v')==4
            except Exception:valid=False
            if not valid:c.execute('DELETE FROM bot_flows WHERE uid=?',(r[0],))

