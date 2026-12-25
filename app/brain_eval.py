"""Ask this device's running service a kept list of questions: how often the right note comes back, and how fast.

Run it before and after a change to search and compare the two reports. The list says which notes answer which question,
so it is as private as the notes: it stays in this device's state folder and never enters the software repository."""
import json,statistics,time
import brain_settings as cfg

QUESTIONS=cfg.STATE/'search-questions.json'


def load(path):
    """[{"query": "...", "english_query": "...", "group": "...", "expect": ["beginning of the note's vault path", ...]}, ...]"""
    rows=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(rows,list) or not rows:raise ValueError('The question list is empty.')
    for number,row in enumerate(rows,1):
        if not (isinstance(row,dict) and isinstance(row.get('query'),str) and row['query'].strip() and isinstance(row.get('expect'),list)
                and row['expect'] and all(isinstance(part,str) and part.strip() for part in row['expect'])
                and all(isinstance(row.get(name,''),str) for name in ('english_query','group'))):
            raise ValueError(f'Question {number} needs a query and at least one expected note, all as text.')
    return rows


def _score(rows):
    return {'questions':len(rows),'found':sum(row['rank'] is not None for row in rows),
            'in_top_3':sum((row['rank'] or 99)<=3 for row in rows)}


async def measure(ask,rows,limit=8):
    answers=[]
    for row in rows:
        started=time.monotonic()
        value=await ask('brain_search',{'query':row['query'],'english_query':row.get('english_query',''),'limit':limit})
        seconds=round(time.monotonic()-started,2)
        paths=[hit['path'] for hit in value['results']]
        rank=next((place for place,path in enumerate(paths,1) if path.startswith(tuple(row['expect']))),None)
        answers.append({'group':row.get('group',''),'query':row['query'],'rank':rank,'seconds':seconds,'results':paths})
    times=sorted(row['seconds'] for row in answers)
    return {'status':'measured','version':cfg.VERSION,**_score(answers),
            'seconds':{'median':round(statistics.median(times),2),'p95':times[min(len(times)-1,int(len(times)*.95))],'slowest':times[-1]},
            'groups':{name:_score([row for row in answers if row['group']==name]) for name in dict.fromkeys(row['group'] for row in answers)},
            'answers':answers}
