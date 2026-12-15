"""Reader foreground time, stored as non-overlapping local wall-clock intervals."""
import datetime as dt

SCHEMA="""
CREATE TABLE IF NOT EXISTS reading_intervals(
    start_ms INTEGER PRIMARY KEY,
    end_ms INTEGER NOT NULL CHECK(end_ms>start_ms),
    book TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reading_intervals_end ON reading_intervals(end_ms);
CREATE INDEX IF NOT EXISTS reading_intervals_book ON reading_intervals(book,start_ms);
CREATE TABLE IF NOT EXISTS reading_pace(book TEXT NOT NULL,signature TEXT NOT NULL,ms INTEGER NOT NULL,fraction REAL NOT NULL,moves INTEGER NOT NULL,PRIMARY KEY(book,signature));
"""

def bounds(obj,now):
    start,end=obj.get('start_ms'),obj.get('end_ms')
    if (type(start) is not int or type(end) is not int or
        not now-120000<=start<end<=now+2000 or end-start>15000):
        raise ValueError('Недопустимый интервал чтения')
    return start,min(end,now)

def _insert(c,book,start,end):
    # Coalesce adjacent intervals for the same book to keep long sessions compact.
    left=c.execute('SELECT start_ms FROM reading_intervals WHERE end_ms=? AND book=?',(start,book)).fetchone()
    right=c.execute('SELECT end_ms FROM reading_intervals WHERE start_ms=? AND book=?',(end,book)).fetchone()
    if left:
        c.execute('DELETE FROM reading_intervals WHERE start_ms=?',(left[0],))
        start=left[0]
    if right:
        c.execute('DELETE FROM reading_intervals WHERE start_ms=?',(end,))
        end=right[0]
    c.execute('INSERT INTO reading_intervals VALUES(?,?,?)',(start,end,book))

def record(c,book,start,end):
    # Caller holds BEGIN IMMEDIATE. Count an overlapping instant at most once,
    # even with repeated requests, reordered delivery, or two reader tabs.
    if end<=start:return 0
    existing=c.execute('SELECT start_ms,end_ms FROM reading_intervals WHERE start_ms<? AND end_ms>? ORDER BY start_ms',(end,start)).fetchall()
    cursor=start;added=0
    for a,b in existing:
        if a>cursor:
            _insert(c,book,cursor,a);added+=a-cursor
        cursor=max(cursor,b)
    if cursor<end:
        _insert(c,book,cursor,end);added+=end-cursor
    return added

def summary(c,book,now):
    today=dt.datetime.fromtimestamp(now/1000).date()
    def midnight(day):return int(dt.datetime.combine(day,dt.time()).timestamp()*1000)
    first=today-dt.timedelta(days=27)
    # Civil-day boundaries, including 23/25-hour DST days.
    days=[first+dt.timedelta(days=i) for i in range(28)]
    edges=[midnight(d) for d in days]+[midnight(today+dt.timedelta(days=1))]
    values=[0]*28
    rows=c.execute('SELECT start_ms,end_ms FROM reading_intervals WHERE book=? AND end_ms>? AND start_ms<?',(book,edges[0],edges[-1]))
    for a,b in rows:
        for i in range(28):
            values[i]+=max(0,min(b,edges[i+1],now)-max(a,edges[i]))
    total,count=c.execute('SELECT coalesce(sum(end_ms-start_ms),0),count(*) FROM reading_intervals WHERE book=?',(book,)).fetchone()
    return {'total_ms':total,'today_ms':values[-1],'has_history':bool(count),
            'days':[{'day':d.isoformat(),'ms':v} for d,v in zip(days,values)]}


def pace_sample(obj,elapsed):
    import math
    fraction,moves=obj.get('pace_fraction',0),obj.get('pace_moves',0)
    if type(fraction) not in (int,float) or not math.isfinite(fraction) or not 0<=fraction<=1 or type(moves) is not int or not 0<=moves<=15 or bool(fraction)!=bool(moves):
        raise ValueError('Некорректная скорость чтения')
    return fraction,moves

def add_pace(c,book,signature,ms,fraction,moves):
    c.execute('INSERT INTO reading_pace VALUES(?,?,?,?,?) ON CONFLICT(book,signature) DO UPDATE SET ms=ms+excluded.ms,fraction=fraction+excluded.fraction,moves=moves+excluded.moves',(book,signature,ms,fraction,moves))

def pace_summary(c,book,signature):
    r=c.execute('SELECT ms,fraction,moves FROM reading_pace WHERE book=? AND signature=?',(book,signature)).fetchone()
    return dict(r) if r else None
