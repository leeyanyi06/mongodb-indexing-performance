"""Supplementary local MongoDB experiment. Uses new collections and an isolated auth server."""
import argparse,csv,json,random,uuid,platform,shutil,subprocess,tempfile,secrets,time,socket,statistics
from pathlib import Path
from datetime import datetime,timedelta
from itertools import islice
from time import perf_counter
from pymongo import MongoClient
from pymongo.errors import OperationFailure
import pymongo

def orders(n,start=0,seed=42):
    r=random.Random(seed)
    for i in range(start,start+n):
        q=r.randint(1,5)
        yield {'_id':i+1,'order_id':i+1,'customer_id':r.randint(1000,1999),'product_id':r.randint(1,5000),'order_status':r.choice(['Completed','Pending','Cancelled','Shipped']),'order_date':datetime(2025,1,1)+timedelta(seconds=r.randint(0,31535999)),'quantity':q,'total_amount':round(q*r.uniform(10,500),2)}

def save(path,rows):
    if rows:
        with path.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def stages(obj):
    if isinstance(obj,dict):
        return ([obj['stage']] if 'stage' in obj else [])+[s for v in obj.values() for s in stages(v)]
    if isinstance(obj,list): return [s for v in obj for s in stages(v)]
    return []

def security(out):
    exe=shutil.which('mongod')
    if not exe: raise RuntimeError('mongod not found in PATH')
    rows=[]
    with tempfile.TemporaryDirectory(prefix='mongo_security_') as tmp:
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        proc=subprocess.Popen([exe,'--dbpath',tmp,'--bind_ip','127.0.0.1','--port',str(port),'--auth','--logpath',str(Path(tmp)/'server.log')],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            base=MongoClient('127.0.0.1',port,serverSelectionTimeoutMS=1000)
            for _ in range(30):
                if proc.poll() is not None: raise RuntimeError('Isolated mongod exited')
                try: base.admin.command('ping');break
                except pymongo.errors.PyMongoError: time.sleep(0.5)
            else: raise RuntimeError('Isolated mongod did not start')
            pw=secrets.token_urlsafe(24);rp=secrets.token_urlsafe(24)
            base.admin.command('createUser','lab_admin',pwd=pw,roles=['root']);base.close()
            admin=MongoClient('127.0.0.1',port,username='lab_admin',password=pw,authSource='admin')
            db=admin['security_lab'];db.command('createUser','report_reader',pwd=rp,roles=[{'role':'read','db':db.name}])
            schema={'bsonType':'object','required':list(next(orders(1))), 'properties':{k:{'bsonType':['int','long']} for k in ['_id','order_id','customer_id','product_id']}}
            schema['properties'].update(order_status={'enum':['Completed','Pending','Cancelled','Shipped']},order_date={'bsonType':'date'},quantity={'bsonType':['int','long'],'minimum':1},total_amount={'bsonType':['double','int','long','decimal'],'minimum':0})
            c=db.create_collection('orders',validator={'$jsonSchema':schema},validationLevel='strict',validationAction='error')
            c.insert_one(next(orders(1)))
            reader=MongoClient('127.0.0.1',port,username='report_reader',password=rp,authSource=db.name)
            rc=reader[db.name].orders
            def check(name,fn,expected):
                try: fn();actual=0
                except OperationFailure as e: actual=e.code
                rows.append({'test':name,'expected_code':expected,'actual_code':actual,'passed':actual==expected});save(out/'security_results.csv',rows)
            check('read-only retrieval',lambda: rc.find_one({'_id':1}) or (_ for _ in ()).throw(RuntimeError('Missing document')),0)
            check('read-only forbidden insert',lambda:rc.insert_one(next(orders(1,1))),13)
            invalid=next(orders(1,2));invalid['quantity']=-1
            check('invalid quantity rejected',lambda:c.insert_one(invalid),121)
            check('valid insert accepted',lambda:c.insert_one(next(orders(1,3))),0)
            reader.close();admin.close()
        finally:
            proc.terminate()
            try:proc.wait(timeout=20)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
    return rows

def main():
    p=argparse.ArgumentParser();p.add_argument('--pilot',action='store_true');a=p.parse_args()
    run=uuid.uuid4().hex[:8];out=Path(__file__).resolve().parent/f'supplement_{run}';out.mkdir()
    sizes=[10000] if a.pilot else [10000,100000,500000];reps=3 if a.pilot else 30
    client=MongoClient('mongodb://127.0.0.1:27017',serverSelectionTimeoutMS=5000);client.admin.command('ping');db=client[f'ecommerce_supplement_{run}']
    meta={'sizes':sizes,'repetitions':reps,'warmups':5,'platform':platform.platform(),'python':platform.python_version(),'pymongo':pymongo.version,'mongodb':client.server_info()['version'],'database':db.name,'pilot':a.pilot};(out/'environment.json').write_text(json.dumps(meta,indent=2))
    try: security(out)
    except Exception as e: (out/'security_error.txt').write_text(str(e));print('Security test incomplete:',e,flush=True)
    configs={'None':[], 'Single':[('customer_id',1)],'Compound':[('customer_id',1),('order_status',1),('order_date',-1)],'Status':[('order_status',1)]}
    qr=[];wr=[];ix=[];f={'order_status':'Completed'}
    for n in sizes:
        print(f'Preparing {n:,} documents',flush=True);cols={};expected=None
        for name,keys in configs.items():
            c=db.create_collection(f'orders_{n}_{name}');cols[name]=c;gen=orders(n)
            while batch:=list(islice(gen,5000)):c.insert_many(batch)
            assert c.count_documents({})==n
            t=perf_counter()
            if keys:c.create_index(keys,name='research_index')
            build=(perf_counter()-t)*1000 if keys else 0
            ix.append(dict(size=n,strategy=name,build_ms=build,index_bytes=sum(v for k,v in db.command('collStats',c.name)['indexSizes'].items() if k!='_id_')))
        save(out/'index_overhead.csv',ix)
        rng=random.Random(n+42)
        for trial in range(-4,reps+1):
            seq=list(configs);rng.shuffle(seq)
            for name in seq:
                c=cols[name];e=db.command('explain',{'find':c.name,'filter':f},verbosity='executionStats');st=e['executionStats'];t=perf_counter();docs=list(c.find(f));ms=(perf_counter()-t)*1000;ids={d['_id'] for d in docs}
                assert len(ids)==st['nReturned']
                if expected is None:expected=ids
                assert ids==expected
                if trial>0:qr.append(dict(size=n,strategy=name,trial=trial,client_ms=ms,server_ms=st['executionTimeMillis'],documents_examined=st['totalDocsExamined'],keys_examined=st['totalKeysExamined'],returned=len(ids),plan='|'.join(stages(e['queryPlanner']['winningPlan']))))
                if trial==1:(out/f'explain_{n}_{name}_Q4.json').write_text(json.dumps(e,default=str,indent=2))
            if trial>0:save(out/'q4_results.csv',qr)
        extra=list(orders(1000,n,99))
        for trial in range(-4,reps+1):
            seq=['None','Single','Compound'];rng.shuffle(seq)
            for name in seq:
                c=cols[name];t=perf_counter();c.insert_many(extra);ms=(perf_counter()-t)*1000
                if trial>0:wr.append(dict(size=n,strategy=name,trial=trial,insert_ms=ms,documents=1000))
                assert c.delete_many({'_id':{'$gt':n}}).deleted_count==1000
                assert c.count_documents({})==n
            if trial>0:save(out/'write_results.csv',wr)
        print(f'Finished {n:,}',flush=True)
    for rows,field,filename in [(qr,'client_ms','q4_summary.csv'),(wr,'insert_ms','write_summary.csv')]:
        summary=[]
        for n in sizes:
            for name in configs:
                subset=[r for r in rows if r['size']==n and r['strategy']==name];v=[r[field] for r in subset]
                if v:summary.append(dict(size=n,strategy=name,count=len(v),mean_ms=statistics.mean(v),median_ms=statistics.median(v),sd_ms=statistics.stdev(v)))
        save(out/filename,summary)
    print(f'Completed: {len(qr)} Q4 and {len(wr)} insertion measurements. Results: {out}',flush=True)
if __name__=='__main__':main()
