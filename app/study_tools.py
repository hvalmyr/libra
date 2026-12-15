"""Local study entries and undirected annotation links."""
import re, uuid, time

SCHEMA="""
CREATE TABLE IF NOT EXISTS study_entries(
 book TEXT NOT NULL,id TEXT NOT NULL,signature TEXT NOT NULL,kind TEXT NOT NULL,
 unit INTEGER NOT NULL,source TEXT NOT NULL,front TEXT NOT NULL,back TEXT NOT NULL,
 revision TEXT NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(book,id)
);
CREATE TABLE IF NOT EXISTS study_links(
 a_book TEXT NOT NULL,a_id TEXT NOT NULL,b_book TEXT NOT NULL,b_id TEXT NOT NULL,
 PRIMARY KEY(a_book,a_id,b_book,b_id)
);
CREATE INDEX IF NOT EXISTS study_links_reverse ON study_links(b_book,b_id);
"""

def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',value):raise ValueError('Некорректный ID')
    return value

def clean(value,limit,required=False):
    if not isinstance(value,str) or len(value)>limit or (required and not value.strip()):raise ValueError('Некорректное поле учебной записи')
    value.encode('utf-8')
    return value.strip()

def entries(c,key):
    return [dict(row) for row in c.execute('SELECT id,signature,kind,unit,source,front,back,revision,updated FROM study_entries WHERE book=? ORDER BY updated DESC,id',(key,))]

def mutate(c,key,signature,is_ebook,obj,conflict):
    action=obj.get('action')
    if action=='get':return {'entries':entries(c,key)}
    if action not in ('put','remove'):raise ValueError('Некорректная операция')
    ident=identifier(obj.get('id'))
    old=c.execute('SELECT signature,kind,unit,source,revision FROM study_entries WHERE book=? AND id=?',(key,ident)).fetchone()
    if 'expected' not in obj or obj['expected']!=(old['revision'] if old else None):raise conflict('Запись изменилась в другом окне. Открой её заново.')
    if action=='remove':
        c.execute('DELETE FROM study_entries WHERE book=? AND id=?',(key,ident))
    else:
        kind,unit=obj.get('kind'),obj.get('unit')
        if kind not in ('term','card') or type(unit) is not int or not (0<=unit<=100000 if is_ebook else 1<=unit<=100000):raise ValueError('Некорректный тип или позиция')
        source=clean(obj.get('source'),4000)
        front=clean(obj.get('front'),1000,True);back=clean(obj.get('back'),10000,True)
        if old:
            if (kind,unit,source)!=(old['kind'],old['unit'],old['source']):raise ValueError('Источник записи неизменяем')
            sig=old['signature']
        else:
            if c.execute('SELECT count(*) FROM study_entries WHERE book=?',(key,)).fetchone()[0]>=1000:raise ValueError('Максимум 1000 учебных записей на книгу')
            sig=signature
        c.execute('INSERT INTO study_entries VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(book,id) DO UPDATE SET front=excluded.front,back=excluded.back,revision=excluded.revision,updated=excluded.updated',(key,ident,sig,kind,unit,source,front,back,uuid.uuid4().hex,int(time.time()*1000)))
    return {'entries':entries(c,key)}

def pair(key,ident,target,target_id):
    ident=identifier(ident);target_id=identifier(target_id)
    a,b=sorted(((key,ident),(target,target_id)))
    if a==b:raise ValueError('Нельзя связать заметку с самой собой')
    return (*a,*b)

def require_note(c,key,ident):
    identifier(ident)
    if not c.execute('SELECT 1 FROM annotations WHERE book=? AND id=?',(key,ident)).fetchone():raise ValueError('Заметка не найдена')

def links(c,key,ident):
    require_note(c,key,ident)
    rows=c.execute('SELECT b_book AS book,b_id AS id FROM study_links WHERE a_book=? AND a_id=? UNION ALL SELECT a_book,a_id FROM study_links WHERE b_book=? AND b_id=?',(key,ident,key,ident)).fetchall()
    return {(r['book'],r['id']) for r in rows}

def change_link(c,key,ident,target,target_id,action):
    require_note(c,key,ident);require_note(c,target,target_id)
    values=pair(key,ident,target,target_id)
    if action=='link':
        if len(links(c,key,ident))>=100 or len(links(c,target,target_id))>=100:
            if not c.execute('SELECT 1 FROM study_links WHERE a_book=? AND a_id=? AND b_book=? AND b_id=?',values).fetchone():raise ValueError('Максимум 100 связей на заметку')
        c.execute('INSERT OR IGNORE INTO study_links VALUES(?,?,?,?)',values)
    elif action=='unlink':c.execute('DELETE FROM study_links WHERE a_book=? AND a_id=? AND b_book=? AND b_id=?',values)
    else:raise ValueError('Некорректная операция')

def remove_links(c,key,ident):
    c.execute('DELETE FROM study_links WHERE (a_book=? AND a_id=?) OR (b_book=? AND b_id=?)',(key,ident,key,ident))
