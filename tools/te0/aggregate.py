"""Disposable relation/invariant example. Not the product schema, not a Repository."""
import sqlite3
assert not __import__('sys').flags.optimize
db=sqlite3.connect(':memory:')
db.executescript("""
PRAGMA foreign_keys=ON;
CREATE TABLE task(id TEXT PRIMARY KEY, deadline INTEGER, estimate INTEGER, done INTEGER, rev INTEGER);
CREATE TABLE block(id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES task(id), begin INTEGER NOT NULL, finish INTEGER NOT NULL, CHECK(begin<finish));
CREATE TABLE proof(op TEXT PRIMARY KEY, payload TEXT, rev INTEGER);
INSERT INTO task VALUES ('report',2500,180,0,1);
""")
def apply(op,rev,body,fail=False):
    with db:
        db.execute('BEGIN IMMEDIATE')
        proof=db.execute('SELECT payload,rev FROM proof WHERE op=?',(op,)).fetchone()
        if proof:
            if proof[0]!=repr(body):raise ValueError('conflicting operation')
            return proof[1]
        if not db.execute("UPDATE task SET rev=rev+1 WHERE id='report' AND rev=?",(rev,)).rowcount:raise ValueError('stale')
        db.execute('DELETE FROM block')
        db.executemany("INSERT INTO block VALUES (?,'report',?,?)",body)
        if fail:raise InterruptedError
        db.execute('INSERT INTO proof VALUES (?,?,?)',(op,repr(body),rev+1))
        return rev+1
def state():
    return (tuple(db.execute('SELECT * FROM task')),tuple(db.execute('SELECT * FROM block ORDER BY id')),tuple(db.execute('SELECT * FROM proof')))
first=[('a',600,660),('b',1800,1920)]
second=[('a',750,810),first[1]]
assert apply('create',1,first)==2
old=state()
for args,exc in [(('move',2,second,True),InterruptedError),(('bad',2,[('a',2,2)]),sqlite3.IntegrityError),(('stale',1,second),ValueError),(('create',1,second),ValueError)]:
    try:apply(*args)
    except exc:assert state()==old
    else:raise AssertionError
assert apply('move',2,second)==3
assert apply('undo',3,first)==4
assert apply('move',2,second)==3 and state()[1]==old[1]
assert apply('redo',4,second)==5
assert state()[0]==(('report',2500,180,0,5),) and state()[1][1]==old[1][1] and len(state()[2])==4
db.close()
print('one task/two blocks: deadline, estimate, unaffected sibling preserved; stale, invalid, fault and duplicate conflict roll back; old retry after undo does not replay')
