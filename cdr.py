"""CDR intake. Direction codes describe the subscriber leg, never inferred from A/B alone."""
import csv
import io
import json
import re
from collections import defaultdict
from functools import lru_cache
from datetime import datetime, time, timedelta
from zipfile import ZipFile

from messages import EvidenceError


FIELDS = {
    "timestamp": "timestamp datetime calldatetime startdatetime callstartdatetime starttimestamp timestampms callstart eventtimestamp sessionstart",
    "date": "date calldate startdate eventdate callstartdate",
    "time": "time calltime starttime callstarttime eventtime",
    "kind": "calltype type eventtype recordtype servicetype typeofcall",
    "direction": "direction calldirection inout",
    "a": "aparty apartyno apartynumber ano anumber callingno callingnumber callingparty caller callingmsisdn originatingnumber originatingno",
    "b": "bparty bpartyno bpartynumber bno bnumber calledno callednumber calledparty callee receiver receivernumber recipient calledmsisdn destinationnumber destinationno terminatingno",
    "line": "msisdn subscriber subscribernumber subscriberno targetnumber targetno ownnumber ownno",
    "peer": "otherparty otherpartynumber contact remotenumber phone phonenumber",
    "duration": "duration durationsec durationsecs durationseconds callduration calldurationsec calldurationseconds durationinseconds durationinsec billedseconds billeddur billduration talktime calldur dur",
    "cell": "cellid cell celltowerid towerid firstcellid startcellid cellidfirst servingcellid cid firstcgi cgi servingcgi ecgi cellglobalid",
    "area": "lac locationareacode tac firstlac areacode locationcode",
    "network": "operator network plmn carrier serviceprovider telecomoperator tsp carriername provider",
    "imei": "imei imeino imeinumber",
    "imsi": "imsi imsino imsinumber",
    "lat": "towerlat towerlatitude celllatitude celllat sitelat sitelatitude firstcelllat latitude lat",
    "lon": "towerlon towerlong towerlongitude celllon celllong sitelon sitelong sitelongitude firstcelllon long celllongitude longitude lon lng",
    "note": "detail description",
}
LOOKUP = {name: key for key, names in FIELDS.items() for name in names.split()}
CODES = {v: k for k, group in {
    "Outgoing call": "moc mo out og outgoing outgoingcall dialled dialed voiceout outvoice mobileoriginated",
    "Incoming call": "mtc mt in ic incoming incomingcall received voicein incomingvoice mobileterminated",
    "Missed call": "missed missedcall unanswered",
    "SMS record": "sms smsin smsout mosms mtsms smsmo smsmt",
    "Data record": "data gprs internet",
}.items() for v in group.split()}


def key(value):
    return re.sub('[^a-z0-9]', '', value.lower())


def cell_text(value):
    if isinstance(value, datetime):
        return value.isoformat(' ')
    if isinstance(value, time):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(int(value.total_seconds()))
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return '' if value is None else str(value).strip()


def excel(data, ext):
    """Read data only. Never extract ZIP members to disk or evaluate workbook formulas."""
    if ext == 'xlsx':
        import openpyxl
        with ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            if ('xl/workbook.xml' not in names or len(names) > 256 or len(names) != len(set(names))
                    or sum(x.file_size for x in z.infolist()) > 16*1024**2
                    or any(n.lower().endswith('vbaproject.bin') for n in names)):
                raise EvidenceError('Invalid, oversized or macro-enabled workbook.')
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            if len(book.worksheets) > 12:
                raise EvidenceError('Use at most 12 worksheets.')
            for sheet in book.worksheets:
                if (sheet.max_column or 0)>128 or (sheet.max_row or 0)>5100:
                    raise EvidenceError('Trim unused Excel rows and columns before importing a copy.')
                sheet.reset_dimensions()
                for i, row in enumerate(sheet.iter_rows(), 1):
                    if any(c.data_type in ('f','e') for c in row):
                        raise EvidenceError('Use a values-only copy without formulas or cell errors.')
                    yield sheet.title, i, [cell_text(c.value) for c in row]
        finally:
            book.close()
    else:
        import xlrd
        if not data.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1') or len(data)>4*1024**2:
            raise EvidenceError('Use a valid .xls under 4 MB or export a CSV copy.')
        with xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True) as book:
            if book.nsheets>12:
                raise EvidenceError('Use at most 12 worksheets.')
            for j in range(book.nsheets):
                sheet = book.sheet_by_index(j)
                if sheet.ncols>128 or sheet.nrows>5100:
                    raise EvidenceError('Trim unused Excel rows and columns.')
                for i in range(sheet.nrows):
                    values=[]
                    for cell in sheet.row(i):
                        v=cell.value
                        if cell.ctype==xlrd.XL_CELL_ERROR:
                            raise EvidenceError('Check workbook cell errors.')
                        if cell.ctype==xlrd.XL_CELL_DATE:
                            dt=xlrd.xldate_as_datetime(v,book.datemode)
                            v=dt.time() if v<1 else dt
                        values.append(cell_text(v))
                    yield sheet.name, i+1, values
                book.unload_sheet(j)


def headers(row):
    cols=[LOOKUP.get(key(x)) for x in row]
    names=set(cols)
    tower={'cell','lat','lon'} <= names and not names.intersection({'kind','direction','a','b','timestamp','time'})
    call=('kind' in names and (any(key(x)=='calltype' for x in row) or names.intersection({'a','b','imei','imsi'}))
          or 'direction' in names and (names.intersection({'a','b','imei','imsi','line'}) or {'peer','duration'} <= names)
          or {'a','b'} <= names)
    if not (tower or call) or (any(key(x) in ('body','message','messagetext') for x in row)
                               and not any(key(x)=='calltype' for x in row)):
        return None
    return cols,tower


def csv_rows(text):
    for i,line in enumerate(io.StringIO(text),1):
        if i>30:
            break
        for sep in ',;\t|':
            if sep in line and headers(next(csv.reader([line],delimiter=sep))):
                source=io.StringIO(text,newline='')
                for _ in range(i-1):
                    next(source)
                reader=csv.reader(source,delimiter=sep,strict=True)
                while True:
                    start=i+reader.line_num
                    row=next(reader,None)
                    if row is None:
                        return
                    yield '',start,[v.strip() for v in row]
                return


def seconds(value):
    clean=value.strip()
    if re.fullmatch(r'\d{1,7}(?:\.0+)?',clean):
        return int(float(clean))
    m=re.fullmatch(r'(\d{1,7}(?:\.0+)?)\s*(?:s|sec|secs|seconds?)',clean,re.I)
    if m:
        return int(float(m[1]))
    if re.fullmatch(r'\d{1,3}:[0-5]\d:[0-5]\d',clean):
        h,m,s=map(int,clean.split(':'))
        return h*3600+m*60+s
    if re.fullmatch(r'\d{1,3}:[0-5]\d',clean):
        m,s=map(int,clean.split(':'))
        return m*60+s
    return None


def tower_coordinates(d):
    if not (d['lat'] or d['lon']):
        return None
    x,y=float(d['lat']),float(d['lon'])
    if not (-90<=x<=90 and -180<=y<=180 and (x or y)):
        raise ValueError()
    return [x,y]


def record(d, tower, zone):
    from ingest import parse_time
    coords=tower_coordinates(d)
    meta={'Cell ID':d['cell'],'Area code':d['area'],'Network':d['network']}
    base=dict(lat=None,lon=None,location='',source=d['network'],metadata=meta)
    cdr=dict(cell=d['cell'],area=d['area'],network=d['network'],coords=coords)
    if tower:
        if not coords or not d['cell']:
            raise ValueError()
        meta.update(Method='Cell site reference',Coordinates=coords)
        return dict(**base,time=None,original='',type='Cell site',detail=d['cell'],site=cdr)
    day=d['date'].removesuffix(' 00:00:00')
    stamp=d['timestamp'] or ' '.join(filter(None,[day,d['time']]))
    t=parse_time(stamp,zone)
    if not 2<=t.year<=9998:
        raise ValueError()
    code,leg=key(d['kind']),key(d['direction'])
    kind=CODES.get(code)
    direction=CODES.get(leg)
    if code in ('','voice','call','phone','calls','voicecall'):
        kind=direction
    elif leg and direction!=kind and kind not in ('SMS record','Data record','Missed call'):
        kind=None
    if not kind:
        kind='CDR review'
    duration=seconds(d['duration'])
    a,b=d['a'],d['b']
    line,peer=d['line'],d['peer']
    # A/B order varies by carrier. Only choose a counterpart for a known line.
    if line and not peer:
        peer=b if line==a else a if line==b else ''
    cdr.update(a=a,b=b,line=line,peer=peer,imei=d['imei'],imsi=d['imsi'],seconds=duration)
    meta.update({'Method':'Call detail record','A party':a,'B party':b,'Subscriber':line,
                 'Other party':peer,'IMEI':d['imei'],'IMSI':d['imsi'],'Duration':d['duration'],
                 'Original code':d['kind'],'Direction':d['direction'],'Tower coordinates':coords})
    if duration is None and d['duration']:
        meta['Duration note']='Unrecognized units. Excluded from totals.'
    if kind=='CDR review':
        meta['Review']='Unknown or conflicting code. Check the provider legend.'
    label=' / '.join(filter(None,[a,b])) or peer or line
    detail=' · '.join(filter(None,[label,d['note'],str(duration)+' s' if duration is not None else '',
                                  'Cell '+d['cell'] if d['cell'] else '',d['kind'] or d['direction']]))
    return dict(**base,time=t.isoformat(timespec='milliseconds' if t.microsecond else 'seconds'),
                original=stamp,type=kind,detail=detail or kind,cdr=cdr)


def read(ext, data, zone):
    if ext=='csv':
        text=data.decode('utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
        rows=csv_rows(text)
    else:
        rows=excel(data,ext)
    previous=None
    mapping=None
    events=[]
    errors=[]
    cells=0
    for sheet,i,row in rows:
        cells+=len(row)
        if cells>250000 or len(row)>128 or i>5100 or any(len(x)>4096 or '\0' in x for x in row):
            raise EvidenceError('Split the table or remove oversized cells.')
        if previous!=sheet:
            previous=sheet
            mapping=None
        if not any(row):
            continue
        ref=f'{sheet} · Row {i}' if sheet else f'Line {i}'
        if not mapping:
            mapping=headers(row)
            if not mapping:
                if i>30:
                    raise EvidenceError('CDR header missing on '+ref)
                errors.append(ref)
                continue
            cols,tower=mapping
            if any(cols.count(k)>1 for k in set(cols) if k):
                raise EvidenceError('Ambiguous CDR columns at '+ref+'. Keep one column per field.')
            header=row
            continue
        if len(events)+len(errors)>=5000:
            raise EvidenceError('Split the file into at most 5,000 records.')
        if len(row)>len(cols) and any(row[len(cols):]):
            raise EvidenceError('Extra columns at '+ref)
        d=defaultdict(str,((k,v) for k,v in zip(cols,row) if k))
        try:
            event=record(d,tower,zone)
        except (ValueError,OverflowError,OSError):
            errors.append(ref)
            continue
        event.update(ref=ref,raw=json.dumps([header,row],ensure_ascii=False))
        events.append(event)
    if not events and (ext!='csv' or errors or mapping):
        raise EvidenceError('No usable CDR rows. Check the date, time, call type and party columns.')
    return events,errors


def resolve_sites(events, undated):
    """Match within one case only. Never put site coordinates in the GPS fields."""
    sites=defaultdict(list)
    for e in undated:
        if 'site' in e and not e.get('failed'):
            sites[e['site']['cell']].append(e)
    cache={}
    lines=defaultdict(set)
    for e in events:
        d=e.get('cdr')
        if d and d.get('line'):
            lines[e.get('fid')].add(d['line'])
    for e in events:
        d=e.get('cdr')
        if not d or e.get('failed'):
            continue
        if len(lines[e.get('fid')])>1:
            d['issue']='Multiple subscriber numbers in one file. Verify the relevant line.'
        if not d['cell']:
            if d['coords']:
                d['basis']='Embedded site coordinates'
            continue
        k=d['cell'],d['area'],d['network']
        if k not in cache:
            matches=[s for s in sites[k[0]] if all(not d[a] or not s['site'][a] or
                     s['site'][a].casefold()==d[a].casefold() for a in ('area','network'))]
            cache[k]=matches[0] if len(matches)==1 else (False if matches else None)
        site=cache[k]
        if d['coords']:
            d['basis']='Embedded site coordinates'
            if site is False or (site and site['site']['coords']!=d['coords']):
                d['issue']='Conflicting or ambiguous tower references.'
        elif site:
            d.update(coords=site['site']['coords'],reference=site['id'],basis='Site reference')
        else:
            d['basis']='Ambiguous site' if site is False else 'No matching site'



# Review policy only. This does not estimate radio coverage.
SITE_REVIEW_KM = 100


@lru_cache(maxsize=4096)
def nearby_town(lat, lon):
    from ingest import tree, xyz, towns, distance
    _, index = tree.query(xyz(lat, lon))
    name, x, y, _ = towns[int(index)]
    return name if distance((lat, lon), (x, y)) <= 25 else ''


def compare_site(claim, event):
    """Called after file integrity, attribution and time window checks."""
    from ingest import city, distance
    d = event['cdr']
    if d.get('issue') or not d.get('coords') or event['type'] not in (
            'Outgoing call', 'Incoming call', 'SMS record', 'Data record'):
        return 'context'
    centre = city(claim['place'])
    if not centre:
        return 'context'
    km = round(distance(centre[:2], d['coords']), 1)
    d['near'] = nearby_town(*d['coords'])
    d['threshold'] = SITE_REVIEW_KM
    d.setdefault('distanceKm', {})[str(claim['id'])] = km
    return 'conflict' if km > SITE_REVIEW_KM else 'context'
