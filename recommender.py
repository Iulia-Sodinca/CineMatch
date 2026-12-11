"""Indexed metadata retrieval, separate reference signals, stage-level profiling.
No network calls during warmed retrieval.
"""
from datetime import date
from time import perf_counter
from collections import defaultdict
from functools import lru_cache
import hashlib, os, tempfile, threading, re
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from catalog import ROOT, load_catalog, tokenize, STEMMER, STOP, read_metadata
from query import parse, norm, has, THEMES, PhraseIndex

MODEL='intfloat/multilingual-e5-small'
METHODS=['Hybrid','TF-IDF','Multilingual']

def canonical_provider(x):
    n=norm(x)
    return {'amazon prime video':'prime video','disney plus':'disney','apple tv plus':'apple tv','hbo max':'max','paramount plus':'paramount'}.get(n,n)

@lru_cache(maxsize=65536)
def _stem(token): return STEMMER.stem(token)

def preprocess(text): return [_stem(t) for t in tokenize(text) if t not in STOP]

def vectorizer(): return TfidfVectorizer(tokenizer=preprocess,token_pattern=None,ngram_range=(1,2),sublinear_tf=True)

def numeric(value,default=0):
    try:
        v=float(value)
        return v if np.isfinite(v) else default
    except (ValueError,TypeError): return default

class FastRecommender:
    def __init__(self,catalog=None,metadata=None,verbose=False):
        self.verbose=verbose
        self._progress('Loading catalog and metadata')
        self.catalog=load_catalog() if catalog is None else catalog.reset_index(drop=True).copy()
        self.meta=read_metadata() if metadata is None else metadata
        self.records=self.catalog.to_dict('records'); self.n=len(self.records)
        self.details=[self.meta.get(int(r['tmdb_id']),{}) if numeric(r.get('tmdb_id')) else {} for r in self.records]
        self.lock=threading.RLock(); self.model=None; self.embeddings=None
        self.titles=defaultdict(list); self.people=set(); self.genres=[]; self.cast=[]; self.directors=[]; self.keywords=[]; self.text=[]; self.plot=[]; self.theme_text=[]; self.title_names=[]; self.collections=[]
        self.gidx=defaultdict(list); self.cidx=defaultdict(list); self.didx=defaultdict(list); self.pidx=defaultdict(list)
        self._progress(f'Indexing {self.n:,} movies and their cast, genres and providers')
        for i,(r,d) in enumerate(zip(self.records,self.details)):
            title=norm(r['title']); self.titles[title].append(i); self.title_names.append(title)
            c={norm(x) for x in d.get('cast',[])}; di={norm(x) for x in d.get('directors',[])}; g={norm(x) for x in r['genres'].split(',') if x.strip()}; kw={norm(x) for x in d.get('keywords',[]) if x.strip()}
            self.people.update(c|di); self.cast.append(c); self.directors.append(di); self.genres.append(g); self.keywords.append(kw)
            for x in c: self.cidx[x].append(i)
            for x in di: self.didx[x].append(i)
            for x in g: self.gidx[x].append(i)
            for region,offers in d.get('providers',{}).items():
                for name in {canonical_provider(x) for key in ('flatrate','free','ads') for x in offers.get(key,[])}: self.pidx[(region,name)].append(i)
            words='; '.join(d.get('keywords',[])); plot=str(r['description']); self.plot.append(plot or 'movie')
            # Avoid letting titles dominate retrieval (especially movie-reference queries).
            self.text.append(f'{plot}. Genres: {r["genres"]}. Themes: {words}. {d.get("tagline") or ""}')
            self.theme_text.append(norm(r['title']+' '+plot+' '+words+' '+(d.get('tagline') or '')))
            self.collections.append(d.get('collection'))
            if (i+1)%250==0 or i+1==self.n: self._progress(f'Indexed {i+1:,}/{self.n:,} movies')
        self._progress('Building phrase indexes and numeric arrays')
        self.title_index=PhraseIndex(self.titles); self.people_index=PhraseIndex(self.people)
        for idx in (self.gidx,self.cidx,self.didx,self.pidx):
            for key,rows in idx.items(): idx[key]=np.asarray(rows,dtype=np.intp)
        self.years=np.array([numeric(r['year']) for r in self.records]); self.runtime=np.array([numeric(d.get('runtime'),np.nan) or np.nan for d in self.details]); self.votes=np.array([numeric(r.get('vote_count')) for r in self.records]); self.ratings=np.array([numeric(r.get('vote_average')) for r in self.records]); self.quality=(self.ratings*self.votes+650)/(self.votes+100)/10
        self.known=np.array([bool(d) for d in self.details]); self.metadata_count=int(self.known.sum())
        self.status_ok=np.array([not d.get('status') or d['status']=='Released' for d in self.details]); self.release_dates=np.array([d.get('release_date') or '' for d in self.details],dtype='U32')
        # Precompute each theme once, not 5000 regex scans per request.
        self._progress('Building theme exclusion masks')
        padded=[' '+text+' ' for text in self.theme_text]
        self.theme_masks={}
        for theme,aliases in THEMES.items():
            needles=[' '+norm(a)+' ' for a in aliases]
            self.theme_masks[theme]=np.array([any(a in text for a in needles) for text in padded])
            self._progress(f'Theme indexed: {theme}')
        self._progress('Building TF-IDF index (plot, genre and keywords)')
        self.vectorizer=vectorizer(); self.matrix=self.vectorizer.fit_transform(self.text)
        self._progress('Building plot-only TF-IDF index')
        self.plot_vectorizer=vectorizer(); self.plot_matrix=self.plot_vectorizer.fit_transform(self.plot)
        self._empty=np.array([],dtype=np.intp)
        self._progress(f'Index ready: {self.n:,} movies; {self.metadata_count:,} enriched')
    def _progress(self,message):
        if self.verbose: print('[CineMatch] '+message,flush=True)
    def prepare_embeddings(self):
        with self.lock:
            if self.model is None:
                self._progress('Loading multilingual E5 model on CPU (may download on first use)')
                from sentence_transformers import SentenceTransformer
                self.model=SentenceTransformer(MODEL,device='cpu')
            if self.embeddings is None:
                digest=hashlib.sha256((MODEL+'\n'+'\n'.join(self.text)).encode()).hexdigest()
                path=ROOT/'data'/('embeddings_v4_'+digest+'.npy')
                try:
                    arr=np.load(path,allow_pickle=False)
                    if arr.shape!=(self.n,self.model.get_sentence_embedding_dimension()) or not np.isfinite(arr).all(): raise ValueError('bad cache')
                except (OSError,ValueError):
                    self._progress(f'Encoding {self.n:,} movies; see batch progress below')
                    arr=self.model.encode(['passage: '+x for x in self.text],normalize_embeddings=True,batch_size=32,show_progress_bar=True)
                    try:
                        with tempfile.NamedTemporaryFile(dir=path.parent,suffix='.npy',delete=False) as f: tmp=f.name; np.save(f,arr)
                        os.replace(tmp,path)
                    except OSError:
                        pass  # read-only hosting can still use in-memory embeddings
                self.embeddings=arr
                self._progress(f'Embeddings ready: {arr.shape}')
            return self.embeddings
    def _mask(self,index,key):
        m=np.zeros(self.n,dtype=bool); m[index.get(key,self._empty)]=True; return m
    def _ref_features(self,refs):
        # Jaccard similarities calculated independently, with missing metadata contributing zero.
        def sim(a,b): return len(a&b)/len(a|b) if a and b else 0.
        genres=np.mean([[sim(self.genres[i],self.genres[j]) for i in range(self.n)] for j in refs],axis=0)
        keywords=np.mean([[sim(self.keywords[i],self.keywords[j]) for i in range(self.n)] for j in refs],axis=0)
        director=np.mean([[float(bool(self.directors[i]&self.directors[j])) for i in range(self.n)] for j in refs],axis=0)
        plot=cosine_similarity(self.plot_matrix[refs],self.plot_matrix).mean(axis=0)
        return plot,genres,keywords,director
    def recommend(self,query,method='Hybrid',k=5,genres=(),exclude_genres=(),min_year=0,max_year=2100,exclude_titles=(),region='RO',provider=None,min_rating=0,max_runtime=None,feature_length=True,diversity=True,diagnostics=None):
        if method not in METHODS: raise ValueError('Unknown method')
        if k<1: return []
        start=perf_counter(); last=start; times={}; diag=diagnostics if diagnostics is not None else {}
        def stage(name):
            nonlocal last
            now=perf_counter(); times[name]=round((now-last)*1000,3); last=now
        def finish(rows):
            diag['timings_ms']=times; diag['total_ms']=round((perf_counter()-start)*1000,3); return rows
        p=parse(query,self.title_index,self.people_index); diag.update(p); diag['metadata_coverage']=self.metadata_count; stage('parse')
        if p['intent']!='recommend': return finish([])
        # Resolve remakes conservatively: all exact-title matches are excluded, one reference per title selected by vote count (unless year was specified).
        refs=[]; exclude_refs=[]
        for name in p['references']:
            matches=self.titles[name]; exclude_refs.extend(matches)
            explicit=[i for i in matches if re.search(r'(?<!\d)'+str(int(self.years[i]))+r'(?!\d)',query)]
            refs.append(max(explicit or matches,key=lambda i:self.votes[i]))
        diag['resolved_references']=[{'title':self.records[i]['title'],'year':int(self.years[i])} for i in refs]
        provider_query=p['provider']; min_rating=max(min_rating,p['min_rating'] or 0); max_runtime=min(x for x in (max_runtime,p['max_runtime'],100000) if x is not None)
        required={norm(x) for x in p['include']}; excluded={norm(x) for x in list(exclude_genres)+p['exclude']}; sidebar={norm(x) for x in genres}; forbidden={norm(x) for x in exclude_titles}
        today=date.today(); mask=(self.years>=max(min_year,p['min_year']))&(self.years<=min(max_year,p['max_year'],today.year))&self.status_ok&((self.release_dates=='')|(self.release_dates<=today.isoformat()))
        if exclude_refs: mask[exclude_refs]=False
        for name in forbidden: mask[self.titles.get(name,[])]=False
        if feature_length: mask &= np.isnan(self.runtime)|(self.runtime>=60)
        if max_runtime<100000: mask &= np.isfinite(self.runtime)&(self.runtime<=max_runtime)
        if min_rating: mask &= (self.ratings>=min_rating)&(self.votes>=20)
        for g in required: mask &= self._mask(self.gidx,g)
        for g in excluded: mask &= ~self._mask(self.gidx,g)
        if sidebar:
            any_genre=np.zeros(self.n,dtype=bool)
            for g in sidebar: any_genre |= self._mask(self.gidx,g)
            mask &= any_genre
        for x in p['actors']: mask &= self._mask(self.cidx,x)
        for x in p['directors']: mask &= self._mask(self.didx,x)
        if p['excluded_people']: mask &= self.known
        for x in p['excluded_people']: mask &= ~(self._mask(self.cidx,x)|self._mask(self.didx,x))
        for theme in p['themes']: mask &= ~self.theme_masks[theme]
        for name in {x for x in (provider,provider_query) if x}:
            mask &= self._mask(self.pidx,(region,canonical_provider(name)))
        idx=np.flatnonzero(mask); diag['candidate_count']=len(idx)
        if p['themes']: diag['caveat']='Content exclusions are best-effort based on plot, tagline and keywords; absence is not guaranteed.'
        if provider or provider_query: diag['provider_caveat']='Streaming filters use a saved regional snapshot; check live offers.'
        if self.metadata_count<self.n: diag['metadata_caveat']='Some movies lack indexed metadata; missing values cannot confirm cast, runtime or provider constraints.'
        stage('filter')
        if not len(idx): diag['message']='No movies match all detected constraints in the available catalog.'; return finish([])
        text=p['semantic']; pure=not refs and not preprocess(text.replace(' and ',' ').replace(' both ',' '))
        if not refs and (p['actors'] or p['directors']) and not p['include'] and not p['soft_genres'] and len(preprocess(text))<=2: pure=True
        lex=np.zeros(self.n); sem=np.zeros(self.n); ref_plot=ref_genre=ref_keywords=ref_director=None
        if refs: ref_plot,ref_genre,ref_keywords,ref_director=self._ref_features(refs)
        stage('reference_features')
        if not pure and method in ('TF-IDF','Hybrid'):
            if text.strip(): lex=cosine_similarity(self.vectorizer.transform([text]),self.matrix)[0]
            if refs:
                reference=.45*ref_plot+.25*ref_genre+.20*ref_keywords+.10*ref_director
                lex=.85*reference+.15*lex
        stage('lexical')
        if not pure and method in ('Multilingual','Hybrid'):
            with self.lock:
                em=self.prepare_embeddings(); qv=self.model.encode(['query: '+text],normalize_embeddings=True,show_progress_bar=False)[0]; sem=em@qv
                if refs:
                    ref_sem=(em@em[refs].T).mean(axis=1)
                    reference=.45*ref_sem+.15*ref_plot+.20*ref_genre+.12*ref_keywords+.08*ref_director
                    sem=.85*reference+.15*sem
        stage('semantic')
        if pure: scores=self.quality.copy()
        elif method=='Hybrid':
            scores=np.zeros(self.n)
            for values,weight,positive in [(lex,.4,True),(sem,.6,False)]:
                order=idx[np.argsort(-values[idx],kind='stable')]; ranks=np.arange(1,len(order)+1); scores[order]+=weight*61/(60+ranks)*(values[order]>0 if positive else 1)
            scores=.90*scores+.10*self.quality
        elif method=='TF-IDF': scores=.90*lex+.10*self.quality
        else: scores=.90*sem+.10*self.quality
        for g in p['soft_genres']: scores[self.gidx.get(norm(g),self._empty)]+=.04
        for g in p['avoid_genres']: scores[self.gidx.get(norm(g),self._empty)]-=.12
        if refs and diversity:
            # Prefer alternatives over same-franchise sequels, without completely forbidding them.
            ref_collections={self.collections[i] for i in refs if self.collections[i]}
            if ref_collections:
                scores[np.array([c in ref_collections for c in self.collections])]-=.18
        stage('fusion')
        # Preserve the v3 rejection policy, except that hard-metadata-only queries can rank valid candidates by quality.
        hard=bool(required or refs or p['actors'] or p['directors'] or p['soft_genres'] or provider or provider_query or p['min_year'] or p['max_year']<2100 or p['max_runtime'] is not None or p['min_rating'] is not None)
        if not pure and not hard and ((method=='TF-IDF' and max(lex[idx])<=0) or (method!='TF-IDF' and max(sem[idx])<.65)):
            diag['message']='No confident match. Please describe your preferences more specifically.'; return finish([])
        ranked=idx[np.argsort(-scores[idx],kind='stable')]; chosen=[]; seen_collections=set(); seen_titles=set(); deferred=[]
        for i in ranked:
            c=self.collections[i]; title=self.title_names[i]
            if diversity and ((c and c in seen_collections) or title in seen_titles): deferred.append(i); continue
            chosen.append(i); seen_titles.add(title)
            if c: seen_collections.add(c)
            if len(chosen)>=k: break
        chosen=(chosen+deferred)[:k]; stage('diversity')
        query_terms=set(preprocess(text)); out=[]
        for i in chosen:
            r=self.records[i].copy(); d=self.details[i]; matched=[]
            matched.extend('Genre: '+g for g in p['include'] if norm(g) in self.genres[i]); matched.extend('Cast: '+x for x in d.get('cast',[]) if norm(x) in p['actors']); matched.extend('Director: '+x for x in d.get('directors',[]) if norm(x) in p['directors'])
            if p['min_year'] or p['max_year']<2100: matched.append('Release year: '+str(r['year']))
            if p['max_runtime'] is not None: matched.append('Runtime: '+str(d.get('runtime'))+' min')
            if provider or provider_query: matched.append('Saved availability: '+', '.join(dict.fromkeys(x for x in (provider,provider_query) if x)))
            if p['exclude']: matched.append('Excluded genres absent: '+', '.join(p['exclude']))
            if p['themes']: matched.append('No indexed match for excluded themes (not guaranteed)')
            keywords=[x for x in d.get('keywords',[]) if set(preprocess(x))&query_terms][:5]
            if keywords: matched.append('Matching catalog keywords: '+', '.join(keywords))
            if refs:
                shared=set.union(*(self.genres[j] for j in refs))&self.genres[i]
                if shared: matched.append('Shared reference genres: '+', '.join(sorted(shared)))
                if ref_director[i]>0: matched.append('Shares a reference director')
                overlap=set.union(*(self.keywords[j] for j in refs))&self.keywords[i]
                if overlap: matched.append('Shared reference keywords: '+', '.join(sorted(overlap)[:5]))
            r.update(similarity=float(scores[i]),rank_score=float(scores[i]),lexical_score=float(lex[i]),semantic_score=float(sem[i]),score_kind='Ranking score',matched_constraints='; '.join(matched),runtime=d.get('runtime'),keywords=d.get('keywords',[]),indexed_cast=d.get('cast',[]),indexed_directors=d.get('directors',[]),indexed_runtime=d.get('runtime'),indexed_providers=d.get('providers',{}).get(region,{}),indexed_metadata=bool(d))
            if refs: r['reference_components']={'plot':float(ref_plot[i]),'genre':float(ref_genre[i]),'keywords':float(ref_keywords[i]),'director':float(ref_director[i])}
            out.append(r)
        stage('explanations'); diag['message']=''; return finish(out)
