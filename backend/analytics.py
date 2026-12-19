"""Bounded retrieval, deterministic aggregates and validated evidence references."""
import re
from collections import Counter

from .models import MapAnswer, AnswerFinding


def retrieve(rows, question, limit=40):
    tokens=set(re.findall(r'[\w’\-]{3,}', question.casefold()))-{'які','яка','який','подій','події','останні','годин','головні','доби','зафіксовано','тенденції','найбільша','концентрація','про','відомо','даних','остання','останню'}
    def rank(row):
        text=' '.join(str(row.get(k) or '') for k in ('summary','location_name','region_name','category')).casefold()
        location=' '.join(str(row.get(k) or '') for k in ('location_name','region_name')).casefold()
        return sum((5 if t in location else 1) for t in tokens if t in text)
    ranked=sorted(rows,key=rank,reverse=True)
    matched=[r for r in ranked if rank(r)>0]
    return (matched or ranked)[:limit], bool(matched)


def statistics(rows):
    return {'count':len(rows),'regions':dict(Counter(e['region_name'] or 'Невідомий регіон' for e in rows)),
            'categories':dict(Counter(e.get('category','monitoring') for e in rows)),
            'unlocated':sum(e['lat'] is None for e in rows),
            'independently_verified':0}


def local_answer(question, rows, stats, matched):
    top=sorted(stats['regions'].items(),key=lambda pair:pair[1],reverse=True)[:3]
    findings=[AnswerFinding(text=f"{e['location_name'] or 'Місце невідоме'}: {e['summary'][:450]}",event_ids=[e['id']]) for e in rows[:5]]
    return MapAnswer(answer=f"DEMO · локальний огляд без Claude. {'Знайдено текстові збіги з питанням.' if matched else 'Прямих текстових збігів немає; показано загальний огляд вибірки.'} У доступній вибірці {stats['count']} повідомлень. Регіони з найбільшою кількістю повідомлень: "+', '.join(f'{name} — {count}' for name,count in top)+'.',
        findings=findings,uncertainty='DEMO містить навчальні дані. Це детермінований пошук, не семантичний AI-аналіз. Повідомлення можуть дублювати одну подію; джерела незалежно не перевірені.')


def validate_references(answer, rows):
    available={e['id']:e for e in rows}
    ids=list(dict.fromkeys(i for finding in answer.findings for i in finding.event_ids))
    if any(i not in available for i in ids):
        raise ValueError('AI послався на запис поза вибіркою. Відповідь відхилено.')
    embedded={int(x) for x in re.findall(r'\[#(\d+)\]',answer.answer+' '+answer.uncertainty+' '.join(f.text for f in answer.findings))}
    if embedded-set(available):
        raise ValueError('AI повернув невідомі посилання на записи.')
    fields=('id','location_name','lat','lon','mgrs_coords','published_at','created_at','geo_accuracy','source_confidence')
    return [{k:available[i].get(k) for k in fields} for i in ids]
