import argparse, csv, random, uuid, platform, json
from datetime import datetime, timedelta
from itertools import islice
from pathlib import Path
from time import perf_counter
from pymongo import MongoClient
import pymongo

p=argparse.ArgumentParser()
p.add_argument('--full', action='store_true')
a=p.parse_args()
sizes=[10000,100000,500000] if a.full else [10000]
reps=30 if a.full else 5
run=uuid.uuid4().hex[:8]
out=Path(__file__).resolve().parent / (('full_' if a.full else 'pilot_')+run)
out.mkdir()
client=MongoClient('mongodb://localhost:27017',serverSelectionTimeoutMS=5000)
client.admin.command('ping')
db=client['ecommerce_research']
queries={'Q1':({'customer_id':1451},None),'Q2':({'customer_id':1451,'order_status':'Completed'},None),'Q3':({'customer_id':1451,'order_status':'Completed'},{'order_date':-1}),'Q4':({'order_status':'Completed'},None)}
strategies={'None':[], 'Single':[('customer_id',1)], 'Compound':[('customer_id',1),('order_status',1),('order_date',-1)]}
def orders(n,start=0,seed=42):
    r=random.Random(seed)
    for i in range(start,start+n):
        q=r.randint(1,5)
        yield {'_id':i+1,'order_id':i+1,'customer_id':r.randint(1000,1999),'product_id':r.randint(1,5000),'order_status':r.choice(['Completed','Pending','Cancelled','Shipped']),'order_date':datetime(2025,1,1)+timedelta(seconds=r.randint(0,31535999)),'quantity':q,'total_amount':round(q*r.uniform(10,500),2)}
def measure(c,f,s):
    cmd={'find':c.name,'filter':f}
    if s: cmd['sort']=s
    e=db.command('explain',cmd,verbosity='executionStats')
    st=e['executionStats']
    t=perf_counter(); cursor=c.find(f)
    if s: cursor=cursor.sort(list(s.items()))
    docs=list(cursor); ms=(perf_counter()-t)*1000
    ids={d['_id'] for d in docs}
    assert len(ids)==st['nReturned']
    if s: assert all(x['order_date']>=y['order_date'] for x,y in zip(docs,docs[1:]))
    return dict(server_ms=st['executionTimeMillis'],client_ms=ms,documents_examined=st['totalDocsExamined'],keys_examined=st['totalKeysExamined'],returned=st['nReturned']),ids,e

def save(name,rows):
    with (out/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
qr=[]; ir=[]; wr=[]
meta={'platform':platform.platform(),'machine':platform.machine(),'python':platform.python_version(),'pymongo':pymongo.version,'mongodb':client.server_info()['version'],'sizes':sizes,'repetitions':reps,'warmups':5,'database':db.name,'collections':[]}
for n in sizes:
    c=db.create_collection(f'orders_{n}_{run}'); meta['collections'].append(c.name)
    gen=orders(n)
    while batch:=list(islice(gen,5000)): c.insert_many(batch)
    assert c.count_documents({})==n
    print(f'Generated {n:,} documents: {c.name}',flush=True)
    expected={}; sequence=list(strategies); random.Random(n).shuffle(sequence)
    for strategy in sequence:
        print(f'Testing {n:,}: {strategy}',flush=True)
        for trial in range(1,4):
            c.drop_indexes(); t=perf_counter()
            if strategies[strategy]: c.create_index(strategies[strategy],name='research_index')
            build=(perf_counter()-t)*1000 if strategies[strategy] else 0
            stats=db.command('collStats',c.name)
            ir.append(dict(size=n,strategy=strategy,trial=trial,build_ms=build,index_bytes=sum(v for k,v in stats['indexSizes'].items() if k!='_id_')))
        for name,(f,s) in queries.items():
            for _ in range(5): measure(c,f,s)
            for trial in range(1,reps+1):
                result,ids,e=measure(c,f,s)
                if name not in expected: expected[name]=ids
                assert ids==expected[name]
                qr.append(dict(size=n,strategy=strategy,query=name,run=trial,**result))
                if trial==1: (out/f'explain_{n}_{strategy}_{name}.json').write_text(json.dumps(e,default=str,indent=2))
        for trial in range(1,6):
            extra=list(orders(1000,n,99)); t=perf_counter(); c.insert_many(extra); elapsed=(perf_counter()-t)*1000
            wr.append(dict(size=n,strategy=strategy,trial=trial,insert_ms=elapsed,documents=1000))
            c.delete_many({'_id':{'$gt':n}}); assert c.count_documents({})==n
        save('query_results.csv',qr); save('index_overhead.csv',ir); save('write_performance.csv',wr)
    c.drop_indexes(); c.create_index(strategies['Compound'],name='research_index')
(out/'environment.json').write_text(json.dumps(meta,indent=2))
print(f'Completed: {len(qr)} query measurements. Results: {out}',flush=True)
