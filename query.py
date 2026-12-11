"""Transparent rule-based intent, entity and constraint parsing (not an LLM)."""
import re, unicodedata
from datetime import date
from functools import lru_cache

_NON_ALNUM = re.compile(r'[^a-z0-9]+')

@lru_cache(maxsize=262144)
def norm(s):
    value = str(s).lower()
    if not value.isascii():
        value = ''.join(c for c in unicodedata.normalize('NFKD', value) if not unicodedata.combining(c))
    return _NON_ALNUM.sub(' ', value).strip()
def has(s,term): return (' '+norm(term)+' ') in (' '+s+' ')
GENRES={'Science Fiction':['science fiction','sci fi','sf','stiintifico fantastic'], 'Romance':['romance','romantic','romantica','romantică','iubire'], 'Comedy':['comedy','comedies','comedie','comedii'], 'Horror':['horror','groaza','horrorr'], 'Thriller':['thriller','thrillers'], 'Animation':['animation','animated','animat','animate','animatie'], 'Family':['family movie','family film','for children','family friendly','pentru copii'], 'Action':['action','actiune'], 'War':['war','razboi'], 'Crime':['crime'], 'Mystery':['mystery','mister'], 'History':['historical','history'], 'Drama':['drama','drame'], 'Adventure':['adventure'], 'Fantasy':['fantasy'], 'Documentary':['documentary'], 'Western':['western'], 'Music':['musical']}
THEMES={'aliens':['alien','aliens','extraterrestrial','extraterrestrials','alien invasion','extraterrestrial life','alien species','ufo'], 'supernatural':['supernatural','ghost','ghosts','demon','demons','haunting','possession','paranormal','exorcism','poltergeist','witchcraft','spirit possession'], 'superheroes':['superhero','superheroes','super hero','super powers','comic book'], 'ghosts':['ghost','ghosts','haunted','haunting','fantome','apparition','poltergeist','vengeful spirit'], 'demons':['demon','demons','demonic','possession','exorcism','devil','satan'], 'death':['death','dying','dies','died','dead','die','deceased','fatal illness','terminal illness','funeral','bereavement','grief','widow','widower','killed','murder','suicide','after the loss of','loses her husband','loses his wife'], 'graphic violence':['graphic violence','gore','gory','torture','splatter','dismemberment','brutal murder','bloodbath'], 'space':['outer space','space travel','spaceship','space station','astronaut','space exploration','set in space','space']}
EXPANSIONS=[
(('question what is real','what is real','reality bending'),'psychological mystery distorted reality unreliable perception illusion identity',[],[]),
(('playing god',),'scientific ethics dangerous experiments artificial life unintended consequences',[],[]),
(('follow their dreams','achieve my goals','motivation'),'ambition perseverance personal growth overcoming obstacles achievement',['Drama'],[]),
(('comforting','terrible day','stressful day'),'heartwarming uplifting kindness supportive friendship feel good',['Comedy','Family','Romance'],['Horror','Thriller']),
(('relaxing','does not require much concentration','low stakes','low concentration'),'gentle low stakes easygoing everyday life light comedy',['Comedy','Family'],['Horror','Thriller','War']),
(('rainy sunday','rainy afternoon'),'cozy indoor comfort charming whimsical adventure nostalgic atmosphere',['Comedy','Family','Romance'],['Horror']),
(('cozy','nostalgic'),'nostalgic warm small town community childhood memories cozy atmosphere',['Comedy','Romance','Family'],['Horror','Thriller']),
(('make me cry','sad','trist'),'emotional moving bittersweet loss love relationships sacrifice',['Drama','Romance'],[]),
(('laugh until','funny'),'hilarious lighthearted comedy humor',['Comedy'],[]),
(('hopeful about humanity','optimistic','uplifting',),'hope kindness compassion resilience human connection',['Drama','Family'],[]),
(('unsettling','disturbing','halloween'),'psychological suspense eerie disturbing horror',['Horror','Thriller'],[]),
(('first date',),'charming lighthearted romance comedy',['Romance','Comedy'],['Horror']),
(('intellectually challenging',),'philosophical complex narrative moral dilemma thought provoking',[],[]),
(('shocking ending','unexpected ending','unexpected plot twist','final neasteptat'),'twist ending mystery suspense unreliable narrator',[],[]),
(('calatorii in timp',),'time travel temporal paradox',[],[]),
(('psihologic',),'psychological suspense',[],[]),
(('nostalgic',),'nostalgia childhood memories friendship',[],[])]
PROVIDERS=['Netflix','Amazon Prime Video','Prime Video','Disney Plus','Disney+','Max','HBO Max','Apple TV+','Apple TV Plus','Hulu','SkyShowtime','Paramount+','Paramount Plus','MUBI']
NEG=r'\b(?:without|excluding|exclude|not|no|fara|nu|does not involve|does not include)\b'

def normalized_query(query):
    return norm(query).replace('horrorr','horror').replace('movei','movie')

class PhraseIndex:
    """Exact normalized phrase lookup, O(query tokens * maximum phrase length)."""
    def __init__(self, names):
        self.names=set(names)
        self.lengths=sorted({len(x.split()) for x in self.names if x},reverse=True)
    def matches(self, query):
        tokens=normalized_query(query).split()
        return {phrase for n in self.lengths if n<=len(tokens) for i in range(len(tokens)-n+1)
                if (phrase:=' '.join(tokens[i:i+n])) in self.names}

def split_negation(q):
    # These are preference idioms, not content exclusions.
    q=re.sub(r'\bdoes not require much concentration\b','easy to follow low concentration',q)
    parts=re.split(NEG,q); positive=[parts[0]]; negative=[]
    for chunk in parts[1:]:
        split=re.split(r'\b(?:but with|but starring|but directed by|but set in|but released|and with|dar cu)\b',chunk,maxsplit=1)
        negative.append(split[0]); positive.extend(split[1:])
    return ' '.join(positive),' '.join(negative)

def temporal_constraints(q,p,today=None):
    today=today or date.today()
    def lower(y): p['min_year']=max(p['min_year'],y)
    def upper(y): p['max_year']=min(p['max_year'],y)
    def span(a,b): lower(a); upper(b)
    # Consume ranges and decades before looking for individual years.
    def interval(m):
        span(int(m[1]),int(m[2])); return ' '
    q=re.sub(r'\b(?:between|from|intre|din) (\d{4}) (?:and|to|through|si|pana in) (\d{4})\b',interval,q)
    q=re.sub(r'\b(\d{4}) (?:to|through) (\d{4})\b',interval,q)
    def decade(m):
        phase=m[1]; raw=m[2]; y=int(raw)
        if len(raw)==2: y+=1900 if y>=30 else 2000
        a,b=(0,3) if phase=='early' else (4,6) if phase=='mid' else (7,9) if phase=='late' else (0,9)
        span(y+a,y+b); return ' '
    q=re.sub(r'\b(?:the |anii )?(?:(early|mid|late) )?(\d{3}0|\d0) ?s\b',decade,q)
    q=re.sub(r'\banii (\d{3}0|\d0)\b',lambda m: (span(int(m[1])+(1900 if len(m[1])==2 and int(m[1])>=30 else 2000 if len(m[1])==2 else 0),int(m[1])+(1900 if len(m[1])==2 and int(m[1])>=30 else 2000 if len(m[1])==2 else 0)+9) or ' '),q)
    for m in re.finditer(r'\b(after|before|since|in|from|released in|released after|released before|dupa|inainte de|din) (?:the year )?(\d{4})\b',q):
        op,y=m[1],int(m[2]);
        if op.endswith('after') or op=='dupa': lower(y+1)
        elif op.endswith('before') or op=='inainte de': upper(y-1)
        elif op=='since': lower(y)
        else: span(y,y)
    numbers={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,'fifteen':15,'twenty':20}
    for m in re.finditer(r'\b(?:last|past) (\d+|[a-z]+) years\b',q):
        n=int(m[1]) if m[1].isdigit() else numbers.get(m[1]);
        if n and n>0: lower(today.year-n+1)
    m=re.search(r'\b(?:at least|more than|over) (\d+|[a-z]+) years old\b',q)
    if m:
        n=int(m[1]) if m[1].isdigit() else numbers.get(m[1]);
        if n: upper(today.year-n-(m[0].startswith(('more than','over'))))

def parse(query, titles, people):
    q=normalized_query(query)
    if isinstance(titles,PhraseIndex): titles=titles.matches(q)
    if isinstance(people,PhraseIndex): people=people.matches(q)
    p=dict(intent='recommend',message='',include=[],exclude=[],themes=[],actors=[],directors=[],excluded_people=[],references=[],min_year=0,max_year=2100,max_runtime=None,min_rating=None,provider=None,semantic='',soft_genres=[],avoid_genres=[],language='ro' if re.search(r'\b(recomanda|vreau|film|ceva|fara|calatorii|iubire)\b',q) and re.search(r'\b(recomanda|vreau|ceva|fara|calatorii|iubire|despre|asemanator)\b',q) else 'en')
    if not q or (len(q.split())==1 and q not in ('horror','comedy','thriller','romance','action','drama','fantasy','animation')) or q in ('movie','film','movies') or 'don t know what i want' in q:
        p.update(intent='clarify',message='Tell me a genre, mood, plot or movie you like.'); return p
    if re.search(r'\b(capital of|pizza recipe|weather forecast|solve equation|write code|how to bake|stock price|exchange rate|translate this|what time is it|how to cook|football score)\b',q):
        p.update(intent='reject',message='I specialize in movie recommendations. Describe a movie or mood instead.'); return p
    # Split negated spans; conjunctions introducing a new positive clause terminate scope.
    positive,negative=split_negation(q)
    for genre,aliases in GENRES.items():
        if any(has(negative,a) for a in aliases): p['exclude'].append(genre)
        elif any(has(positive,a) for a in aliases): p['include'].append(genre)
    for theme,aliases in THEMES.items():
        if any(has(negative,a) for a in aliases): p['themes'].append(theme)
    if re.search(r'\b(?:similar to|like|loved|liked|enjoyed|atmosphere of|asemanator cu|in the style of)\b',positive):
        rest=positive
        for name in sorted(titles,key=len,reverse=True):
            if (len(name)>=4 or re.search(r'\b(?:like|loved|liked|similar to) '+re.escape(name)+r'\b',rest)) and has(rest,name):
                # Avoid matching unrelated one-word titles in request boilerplate.
                if name in {'movie','movies','film','something','love','next','both','watch','like','enjoyed','similar','what','want','the','but','easy','understand'}: continue
                if len(name.split())==1 and not re.search(r'\b(?:similar to|like|loved|liked|enjoyed|asemanator cu|both|and|of) '+re.escape(name)+r'\b',rest): continue
                p['references'].append(name); rest=re.sub(r'(?<!\w)'+re.escape(name)+r'(?!\w)',' ',rest)
        if not p['references'] and re.search(r'\b(similar to|asemanator cu|movies like|movie like|in the style of)\b',positive): p.update(intent='clarify',message='I could not identify the reference movie in this catalog. Try its exact title.'); return p
    for name in sorted(people,key=len,reverse=True):
        if len(name.split())<2: continue
        if has(negative,name): p['excluded_people'].append(name)
        elif has(positive,name):
            prefix=positive[:positive.find(name)]; role=list(re.finditer(r'\b(directed by|director|starring|featuring|with|actor|regizat de|cu)\b',prefix)); last=role[-1].group() if role else ''
            if last in ('directed by','director','regizat de'): p['directors'].append(name)
            elif last or not p['references']: p['actors'].append(name)
    if re.search(r'\b(starring|directed by|featuring)\b',positive) and not (p['actors'] or p['directors']): p.update(intent='clarify',message='The requested person is not indexed. Check spelling or enrich the catalog.'); return p
    # Title/people words are entity mentions, not independent genre cues.
    genre_text=positive
    for name in p['references']+p['actors']+p['directors']:
        genre_text=re.sub(r'(?<!\w)'+re.escape(name)+r'(?!\w)',' ',genre_text)
    p['include']=[g for g in p['include'] if any(has(genre_text,a) for a in GENRES[g])]
    temporal_constraints(genre_text,p)
    m=re.search(r'\b(under|less than|at most|up to|max|sub|maximum|cel mult) (\d+) (?:de )?(?:minutes|mins|min|minute)\b',positive)
    if m: p['max_runtime']=int(m[2])-(m[1] in ('under','less than','sub'))
    m=re.search(r'\b(?:rating|rated|nota|scor) (?:of |at least |above |over |minimum |minim )?(\d+(?: \d)?)(?: out of 10| 10)?\b',positive)
    if m:
        val=float(m[1].replace(' ','.')); p['min_rating']=val if 0<=val<=10 else None
    if 'highly rated' in positive or 'critically acclaimed' in positive: p['min_rating']=max(7.0,p['min_rating'] or 0)
    for provider in PROVIDERS:
        if re.search(r'\b(?:on|available on|streaming on|pe) '+re.escape(norm(provider))+r'\b',positive): p['provider']=provider; break
    expansions=[]
    for triggers,text,prefer,avoid in EXPANSIONS:
        if any(has(positive,t) for t in triggers): expansions.append(text); p['soft_genres']+=prefer; p['avoid_genres']+=avoid
    clean=positive
    for name in p['references']+p['actors']+p['directors']: clean=re.sub(r'(?<!\w)'+re.escape(name)+r'(?!\w)',' ',clean)
    clean=re.sub(r'\b(?:recommend|recomanda mi|i want|i would like|movie|movies|film|films|something|please|starring|directed by|featuring|similar to|what should i watch next|i loved|i liked|i enjoyed|asemanator cu|released|after|before|from|in|under|minutes|highly rated|critically acclaimed)\b',' ',clean)
    clean=re.sub(r'\b\d+\b',' ',clean)
    # Keep the user's positive wording, but do not add expansion phrases that conflict with an exclusion.
    if 'death' in p['themes']:
        expansions=[re.sub(r'\b(?:loss|sacrifice|grief|bereavement|death)\b',' ',x) for x in expansions]
    for theme in p['themes']:
        for alias in THEMES[theme]:
            expansions=[re.sub(r'(?<!\w)'+re.escape(norm(alias))+r'(?!\w)',' ',x) for x in expansions]
    p['original_semantic']=' '.join(clean.split())
    p['expansion']=' '.join(' '.join(expansions).split())
    p['semantic']=' '.join((clean+' '+p['expansion']).split())
    if p['include']: p['semantic']+=' '+ ' '.join(p['include'])
    p['soft_genres']=list(dict.fromkeys(x for x in p['soft_genres'] if x not in p['exclude']))
    p['avoid_genres']=list(dict.fromkeys(x for x in p['avoid_genres'] if x not in p['include']))
    return p
