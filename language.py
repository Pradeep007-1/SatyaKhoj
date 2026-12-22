"""Conservative English, Roman Hindi and Hindi message cues. Text is never a GPS fix."""
import re
from functools import lru_cache

CITIES=dict(zip('दिल्ली मुंबई बेंगलुरु चेन्नई हैदराबाद कोलकाता पुणे जयपुर जोधपुर उदयपुर अहमदाबाद लखनऊ पटना भोपाल नोएडा आगरा इंदौर सूरत कानपुर नागपुर कोच्चि मैसूर गुरुग्राम चंडीगढ़ वाराणसी गोवा'.split(),
                'delhi mumbai bengaluru chennai hyderabad kolkata pune jaipur jodhpur udaipur ahmedabad lucknow patna bhopal noida agra indore surat kanpur nagpur kochi mysuru gurugram chandigarh varanasi goa'.split()))

CITIES.update({
    'नाशिक':'nashik','नासिक':'nashik','अमृतसर':'amritsar','वडोदरा':'vadodara',
    'गाज़ियाबाद':'ghaziabad','गाजियाबाद':'ghaziabad','रायपुर':'raipur','रांची':'ranchi',
    'देहरादून':'dehradun','गुवाहाटी':'guwahati','प्रयागराज':'prayagraj','इलाहाबाद':'prayagraj',
    'बंगलुरु':'bengaluru','बैंगलोर':'bengaluru','गुड़गांव':'gurugram','बनारस':'varanasi',
    'विशाखापत्तनम':'visakhapatnam','मैसूरु':'mysuru','चण्डीगढ़':'chandigarh',
})

CITY_NAMES = sorted(CITIES,key=len,reverse=True)

def clean(s):
    s=s.casefold().replace('’',"'")
    if re.search('[\u0900-\u097f]',s):
        for src in CITY_NAMES:s=s.replace(src,CITIES[src])
    return ' '.join(s.split())

def phone(s):
    if re.search(r'(?:kisi ko|koi|maine).{0,35}(?:nahi|nhi|nai).{0,12}(?:kiya|kia|lagaya)|(?:मैंने|किसी को).{0,35}(?:कॉल|फोन|फ़ोन).{0,12}नहीं',s):
        if re.search(r'call|phone|कॉल|फोन|फ़ोन',s):return False
    if re.search(r"\b(?:kal|parso|incoming|call aaya|called it|called her a|called him a)\b|कल |(?:मुझे|उसका|उनका) (?:फोन|कॉल)",s):return 'skip'

    if re.search(r'\b(?:incoming|charger|battery|missed|received|waiting|answered|called (?:off|it|this|that|out|a cab|a taxi)|called .{0,40} mine|called me|phone number|function|variable|ringtone|picked up|never got|expecting|on a call)\b|(?:फोन|कॉल) (?:आया|आई)|(?:call|phone) (?:aaya|aya|aayi|aai|utha)',s):
        return 'skip'
    if re.search(r"\b(?:he|she|they|mum|dad|you|[\w]+ ne) (?:just |already )?(?:called|dialled|phoned|rang|call|phone)\b|(?:उसने|उन्होंने| ने )",s) and not re.search(r'\bi (?:just )?(?:called|phoned|rang|dialled)',s):
        return 'skip'
    if re.search(r"\bno (?:outgoing )?(?:phone )?calls? from me\b|(?:kisi ko|koi|maine).{0,35}(?:call|phone).{0,12}(?:nahi|nhi|nai)|(?:मैंने|किसी को).{0,35}(?:कॉल|फोन).{0,12}नहीं",s):return False
    if re.search(r"\b(?:not|never|no|didn't|haven't|nahi|nhi|nobody)\b|नहीं",s):return None
    if re.search(r'(?:^|\b(?:maine|mene|main|abhi|just)\b.{0,40})(?:call|phone|ring) (?:kiya|kia|ki|lagaya|lagayi|kri|kara|kar diya)\b|(?:कॉल|फोन|फ़ोन) (?:किया|की|लगाया)',s):return True
    if re.match(r"^(?:i )?(?:just )?(?:got off the (?:line|phone)|hung up|finished the call) after (?:dialling|dialing|phoning|calling) \w",s):
        return True
    if re.search(r'^(?:i |just |abhi |already |i just |just now ){0,4}(?:phoned|rang|dialed|dialled|called|tried calling|gave .{1,40} a ring)\b',s):return True
    return None

@lru_cache(maxsize=512)
def centres(s):
    from ingest import index,aliases
    k=aliases.get(s,s)
    return index.get(k,[])

def presence(s,target):
    from ingest import distance
    key=clean(target)
    if re.search(r'\b(?:looking for|searching for|searching hotels|browsing|considering|researching|ticket|flight to|from the|heading|going|booked|booking|planning|meeting with|touch with|on my way|leaving|used to|travelling|driving|flying|wish|thinking|someone in|my (?:brother|mother|sister|dad|friend)|he is|she is|mera bhai|meri behen|yesterday|last (?:year|week|month|night)|hours? ago)\b',s):return 'skip'
    if re.search(r'^(?:i am |i.m )?not (?:in|at|inside) '+re.escape(key)+r'\b|'+re.escape(key)+r' (?:mein|me|में) (?:nahi|nhi|नहीं)',s):return False
    if re.search(r"\b(?:not|never|nowhere|outside|nahi|nhi)\b|नहीं",s):return None
    if not centres(key):return None
    # A vehicle's position alone does not establish where the speaker is.
    arrival=re.match(r"^(?:(?:my|the) )?(?:train|bus|metro) (?:just )?(?:arrived (?:at|in)|got to|reached) ([a-z]+(?: [a-z]+)?)[,.! ]+(?:i'm |i am )?(?:getting off|stepping off|alighting)\b",s)
    if arrival:s="i arrived in "+arrival[1]
    if re.search(r'\b(?:mera|meri|uska|uski|woh|vo|they|dad|mum|mother|brother|sister|she|he)\b|मेरी |मेरा |वह |वो ',s) and not re.search(r"^(?:i |i'm|mai |main |मैं )",s):
        return 'skip'
    if not re.search(r"^(?:i |i'm |currently |still |typing this |just |reached |arrived |landed |landed |checked in |right now |main |mai |abhi |मैं|अभी)|(?:pah[uoa]n?ch|poh[oau]n?ch|mein hu|me hu|mein hoon|me hoon|se bhej raha|में हूँ|में हूं|पहुँच|पहुंच)",s):return None
    for m in re.finditer(r'(?<!\w)([a-z]+(?: [a-z]+)?)(?= (?:pah|poh|mein|me |se bhej|campus se|में|पहुँच|पहुंच|airport|station))|(?:\b(?:in|at|inside|reached|from|landed|arrived) )([a-z]+(?: [a-z]+)?)',s):
        name=m[1] or m[2]
        if not centres(name):name=next((w for w in name.split() if centres(w)),name)
        if not centres(name):continue
        if centres(key)==centres(name):return True
        # Ambiguous names are a lead only if all indexed centres are distant.
        if all(distance(a[:2],b[:2])>50 for a in centres(key) for b in centres(name)):return False
    return None

def context(s):
    if re.search(r'\b(?:19|20)\d\d\b|\b(?:last night|last month|earlier this week|years? ago|ages ago|last year|kal|parso|karunga|jaunga|jaungi|karenge|tonight i will)\b|कल |करूँगा|करूंगा|जाऊंगा',s):return True
    return False
