"""Independent PDF ink; never writes source PDFs."""
import math,json,time
from study_tools import identifier
COLORS={'#2255bb','#bb3333','#20804c','#202020','#e5b337','#fafafa'}
WIDTHS=(.0025,.004,.007)
SCHEMA="""
CREATE TABLE IF NOT EXISTS pdf_ink(
 book TEXT NOT NULL,signature TEXT NOT NULL,page INTEGER NOT NULL,id TEXT NOT NULL,
 color TEXT NOT NULL,width REAL NOT NULL,points TEXT NOT NULL,created INTEGER NOT NULL,
 PRIMARY KEY(book,signature,page,id)
);
CREATE INDEX IF NOT EXISTS pdf_ink_page ON pdf_ink(book,signature,page,created);
"""
def list_page(c,key,signature,page):
    out=[]
    for r in c.execute('SELECT id,color,width,points,created FROM pdf_ink WHERE book=? AND signature=? AND page=? ORDER BY created,id',(key,signature,page)):
        entry=dict(r);entry['points']=json.loads(entry['points']);out.append(entry)
    return out

def request(c,key,signature,obj):
    action,page,pages=obj.get('action'),obj.get('page'),obj.get('pages')
    if action not in ('get','put','remove') or type(page) is not int or type(pages) is not int or not 1<=page<=pages<=100000:raise ValueError('Некорректная страница рисунка')
    if action!='get':ident=identifier(obj.get('id'))
    if action=='put':
        color,width,points=obj.get('color'),obj.get('width'),obj.get('points')
        if not isinstance(color,str) or color not in COLORS or type(width) not in (int,float) or width not in WIDTHS or not isinstance(points,list) or not 2<=len(points)<=512:raise ValueError('Некорректный штрих')
        if any(not isinstance(point,list) or len(point)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in point) for point in points):raise ValueError('Некорректные координаты')
        encoded=json.dumps(points,separators=(',',':'),allow_nan=False)
        old=c.execute('SELECT color,width,points FROM pdf_ink WHERE book=? AND signature=? AND page=? AND id=?',(key,signature,page,ident)).fetchone()
        if old:
            if old['color']!=color or old['width']!=width or json.loads(old['points'])!=points:raise ValueError('ID штриха уже используется')
        else:
            if c.execute('SELECT count(*) FROM pdf_ink WHERE book=? AND signature=? AND page=?',(key,signature,page)).fetchone()[0]>=500:raise ValueError('Максимум 500 штрихов на страницу')
            if c.execute('SELECT count(*) FROM pdf_ink WHERE book=? AND signature=?',(key,signature)).fetchone()[0]>=10000:raise ValueError('Максимум 10000 штрихов на документ')
            c.execute('INSERT INTO pdf_ink VALUES(?,?,?,?,?,?,?,?)',(key,signature,page,ident,color,width,encoded,int(time.time()*1000)))
    elif action=='remove':c.execute('DELETE FROM pdf_ink WHERE book=? AND signature=? AND page=? AND id=?',(key,signature,page,ident))
    return {'strokes':list_page(c,key,signature,page)}
