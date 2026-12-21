"""Offline place lookup. Search results are references, never device observations."""
from pathlib import Path
import json
import math
import sqlite3
import unicodedata
from functools import lru_cache
from contextlib import closing
from threading import Lock
import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent / 'models'
regions = json.loads((ROOT/'regions.json').read_text())
aliases = {'kanyakumari':'kanniyakumari','mangalore':'mangaluru','hubli':'hubballi','baroda':'vadodara','vizag':'visakhapatnam','bombay':'mumbai','bangalore':'bengaluru','gurgaon':'gurugram',
           'madras':'chennai','calcutta':'kolkata','portblair':'srivijayapuram',
           'panjim':'panaji','pondicherry':'puducherry','mysore':'mysuru',
           'allahabad':'prayagraj','trivandrum':'thiruvananthapuram',
           'cochin':'kochi','simla':'shimla','banaras':'varanasi'}
def connect():
    return sqlite3.connect((ROOT/'places.db').as_uri()+'?mode=ro&immutable=1',uri=True)

def fold(value):
    return ''.join(x for x in unicodedata.normalize('NFKD',value.lower()) if x.isascii() and x.isalnum())

def search(query, region=''):
    key=fold(query[:90])
    if len(key)<2:return []
    with closing(connect()) as db:
        def find(k):
            return db.execute("""SELECT name,state,lat,lon,pop FROM places WHERE key>=? AND key<?
             AND (?='' OR state=?) ORDER BY (key=?) DESC,pop DESC,key,state,id LIMIT 15""",
             (k,k+'{',region,region,k)).fetchall()
        rows=find(aliases.get(key,key))
        if not rows and key in aliases:rows=find(key)
    return [dict(name=n,region=regions[s],lat=a,lon=b) for n,s,a,b,_ in rows]

lock=Lock()
@lru_cache(maxsize=1)
def spatial():
    with closing(connect()) as db:
        coords=np.fromiter(db.execute("SELECT id,lat,lon FROM places"),
                           dtype=[('id','i8'),('lat','f8'),('lon','f8')])
    lat,lon=np.radians(coords['lat']),np.radians(coords['lon'])
    points=np.column_stack((np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)))
    return cKDTree(points),coords['id'].copy()

@lru_cache(maxsize=16384)
def info(idx):
    with closing(connect()) as db:
        return db.execute("SELECT name,state FROM places WHERE id=?",(idx,)).fetchone()

def annotate(events):
    points=[e for e in events if e.get('lat') is not None and e.get('lon') is not None
            and 6<=e['lat']<=38 and 68<=e['lon']<=98]
    if not points:return
    with lock:tree,ids=spatial()
    lat,lon=np.radians(np.array([(e['lat'],e['lon']) for e in points])).T
    xyz=np.column_stack((np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)))
    distances,indices=tree.query(xyz)
    for e,d,i in zip(points,distances,indices):
        km=12742*math.asin(min(1,d/2))
        if km>20:continue
        name,state=info(int(ids[i]))
        e['locality']=name
        e['region']=regions[state]
        e['localKm']=round(km,2)
        if e.get('derived') and (not e.get('nearby') or e.get('nearKm',0)>8):
            e['location']='Near '+name
