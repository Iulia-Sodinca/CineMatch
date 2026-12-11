import os
import uuid
import pandas as pd
import streamlit as st
from catalog import ROOT
from recommender import FastRecommender
from storage import Store
from identity import get_visitor
from assets_loader import provision
from movie_cards import render_movie
from tmdb import REGIONS

st.set_page_config(page_title='CineMatch',page_icon='🎬',layout='wide')

def secret(name, default=''):
    try: return str(st.secrets.get(name,os.getenv(name,default)))
    except Exception: return os.getenv(name,default)

@st.cache_resource(show_spinner=False)
def engine(url,key,bucket,object_name):
    provision(url,key,bucket,object_name)
    e=FastRecommender(verbose=True)
    if not e.n or e.metadata_count!=e.n: raise ValueError('Complete catalog metadata required.')
    return e

@st.cache_resource
def database(url,key): return Store(path=ROOT/'data'/'public_feedback.sqlite3',url=url,key=key)

def stars(n): return '★'*n+'☆'*(5-n)+f'  {n}/5'

def formatted_rating(value): return '—' if value is None else f'{float(value):.2f}/5'

def new_id(): return str(uuid.uuid4())

def app_rating(store,visitor,profile):
    if not (store and visitor and profile.get('used')): return
    st.subheader('Rate CineMatch')
    st.caption('Your overall experience. One rating per anonymous browser profile; you can update it later.')
    current=profile.get('rating')
    with st.form('overall_'+visitor):
        rating=st.radio('Overall rating',range(1,6),index=current-1 if current else None,format_func=stars,horizontal=True,key='overall_value_'+visitor)
        if st.form_submit_button('Save app rating'):
            if rating is None: st.warning('Choose a star rating first.')
            else:
                try:
                    store.rate_app(visitor,rating); profile['rating']=rating; st.success('Your app rating was saved. Thank you!')
                except Exception: st.error('Could not save your rating. Please try again.')
    if profile.get('rating'): st.caption(f"Your saved app rating: {profile['rating']}/5")

url=secret('SUPABASE_URL'); key=secret('SUPABASE_KEY'); token=secret('TMDB_READ_TOKEN'); public=secret('PUBLIC_DEPLOYMENT').lower()=='true'
store=None
try:
    if public and not (url and key): raise ValueError('Cloud storage required')
    store=database(url,key)
except Exception: pass

st.title('🎬 CineMatch')
st.caption('Find your next favorite movie. Tell us what you feel like watching.')
if store is None: st.warning('Feedback is temporarily unavailable. Movie recommendations are still available.')
if store and not store.url: st.caption('Local development feedback — not public usage statistics.')
page=st.sidebar.radio('Explore',['Discover movies','Public statistics','About'])
st.caption('Optional feedback: a random browser identifier recognizes returning visitors. No searches, names, email addresses or IP addresses are stored in the feedback database. You can stop sharing at any time; past records remain.')
visitor=get_visitor()
if 'messages' not in st.session_state: st.session_state.messages=[]
if 'rated' not in st.session_state: st.session_state.rated={}
if st.session_state.get('visitor')!=visitor or 'sid' not in st.session_state:
    st.session_state.visitor=visitor; st.session_state.sid=new_id(); st.session_state.registered=False; st.session_state.profile={}; st.session_state.rated={}
profile=st.session_state.profile
if visitor and store and not st.session_state.registered:
    try:
        store.register(visitor,st.session_state.sid); profile=store.profile(visitor); st.session_state.profile=profile; st.session_state.registered=True
    except Exception: st.sidebar.warning('Feedback connection unavailable. Please try again later.')
tracking=bool(visitor and store and st.session_state.registered)

if page=='Discover movies':
    try:
        with st.spinner('Preparing the movie catalog…'):
            e=engine(url,key,secret('CATALOG_BUCKET'),secret('CATALOG_OBJECT','catalog_bundle.zip'))
    except Exception:
        st.error('The movie catalog is temporarily unavailable. Please try again later.'); st.stop()
    df=e.catalog
    with st.sidebar:
        st.caption(f'{e.n:,} movies to discover')
        region=REGIONS[st.selectbox('Streaming country',list(REGIONS))]
        provider=st.selectbox('Streaming service (subscription/free)', ['Any','Netflix','Amazon Prime Video','Disney+','Max','Apple TV+','SkyShowtime','Hulu','Paramount+','MUBI'])
        min_rating=st.slider('Minimum movie rating (TMDB)',0.0,10.0,0.0,0.5)
        duration=st.slider('Maximum runtime (minutes; 300 = any)',60,300,300)
        k=st.slider('Number of movies',1,10,5)
        with st.expander('More filters'):
            all_genres=sorted({g.strip() for s in df.genres for g in s.split(',') if g.strip()})
            genres=st.multiselect('Include genres (any)',all_genres)
            exclude=st.multiselect('Exclude genres',all_genres)
            lo,hi=int(df.year.min()),int(df.year.max())
            years=st.slider('Release years',lo,hi,(lo,hi)) if lo<hi else (lo,hi)
            feature=st.checkbox('Prefer feature-length movies (60+ min)',True)
            diverse=st.checkbox('Diversify franchises',True)
        if st.button('Clear conversation'):
            st.session_state.messages=[]; st.rerun()
    st.info('Try “A clever mystery with an unexpected ending”, “Movies like Interstellar” or “O comedie sub 100 de minute”. Each query is independent.')
    if not tracking: st.caption('Enable anonymous feedback above before making a request if you would like to contribute to the public ratings.')
    q=st.chat_input('Describe a movie you would enjoy…',max_chars=500)
    if q and q.strip():
        diag={}; results=None
        try:
            with st.spinner('Finding movies for you…'):
                results=e.recommend(q,'Hybrid',k,genres,exclude,*years,region=region,provider=None if provider=='Any' else provider,min_rating=min_rating,max_runtime=None if duration==300 else duration,feature_length=feature,diversity=diverse,diagnostics=diag)
        except Exception: st.error('Recommendations are temporarily unavailable. Please try again.')
        if results is not None:
            eid=None
            if results and tracking:
                try:
                    eid=new_id(); store.record(eid,visitor,st.session_state.sid); profile['used']=True
                except Exception: eid=None; st.warning('Recommendations succeeded, but anonymous feedback could not be recorded.')
            st.session_state.messages.append(dict(query=q,results=results,id=eid,visitor=visitor if eid else None,diagnostics=diag,region=region))
    for msg in st.session_state.messages:
        with st.chat_message('user'): st.text(msg['query'])
        with st.chat_message('assistant'):
            diag=msg['diagnostics']
            for name in ('caveat','provider_caveat','metadata_caveat'):
                if diag.get(name): st.caption(diag[name])
            if not msg['results']: st.write(diag.get('message') or 'No matching movies. Try a broader description or change filters.')
            for i,r in enumerate(msg['results'],1): render_movie(r,i,msg['region'],token)
            eid=msg['id']
            if eid and tracking and msg['visitor']==visitor:
                current=st.session_state.rated.get(eid)
                with st.form('recommendation_rating_'+eid):
                    rating=st.radio('How helpful were these recommendations?',range(1,6),index=current-1 if current else None,format_func=stars,horizontal=True,key='rating_'+eid)
                    if st.form_submit_button('Save recommendation rating'):
                        if rating is None: st.warning('Choose a star rating first.')
                        else:
                            try:
                                store.rate_request(eid,visitor,rating); st.session_state.rated[eid]=rating; st.success('Rating saved. Thank you!')
                            except Exception: st.error('Rating could not be saved. Please try again.')
                if eid in st.session_state.rated: st.caption(f"Your saved recommendation rating: {st.session_state.rated[eid]}/5")
    if tracking: app_rating(store,visitor,profile)

elif page=='Public statistics':
    st.header('Public feedback dashboard')
    st.caption('Genuine opted-in usage from this public release. No demo figures or development benchmark results are included.')
    st.caption('A user is a distinct anonymous browser profile, not a verified person. Shared browsers count once; different devices, cleared storage and private browsing may count separately.')
    if store is None: st.error('Statistics temporarily unavailable.'); st.stop()
    if st.button('Refresh statistics'): pass
    try: s=store.stats()
    except Exception: st.error('Statistics temporarily unavailable.'); st.stop()
    a,b,c=st.columns(3); a.metric('Unique visitors',f"{s['visitors']:,}"); b.metric('Unique users with recommendations',f"{s['active_users']:,}"); c.metric('Sessions',f"{s['sessions']:,}")
    a,b,c=st.columns(3); a.metric('Recommendation requests',f"{s['requests']:,}"); b.metric('Overall app ratings',f"{s['app_ratings']:,}"); c.metric('Average app rating',formatted_rating(s['app_average']))
    st.caption('Overall app rating is weighted equally per rating browser profile; updating a rating replaces the prior value.')
    a,b,c=st.columns(3); a.metric('Recommendation ratings',f"{s['request_ratings']:,}"); b.metric('Unique recommendation raters',f"{s['request_raters']:,}"); c.metric('Average recommendation rating',formatted_rating(s['request_average']))
    if not s['visitors']: st.info('No opted-in visits recorded yet.')
    else:
        st.subheader('Overall app rating distribution')
        st.bar_chart(pd.Series({f'{i} ★':s['app_distribution'].get(str(i),0) for i in range(1,6)},name='Ratings'))
        st.subheader('Recommendation rating distribution')
        st.bar_chart(pd.Series({f'{i} ★':s['request_distribution'].get(str(i),0) for i in range(1,6)},name='Ratings'))
        if s['daily']:
            st.subheader('Daily requests and distinct active browser profiles (UTC)')
            st.line_chart(pd.DataFrame(s['daily']).set_index('day')[['requests','active_users']])
    totals={k:v for k,v in s.items() if k not in ('daily','app_distribution','request_distribution')}
    st.download_button('Download aggregate statistics',pd.DataFrame([totals]).to_csv(index=False),'cinematch_statistics.csv','text/csv')
    if tracking: app_rating(store,visitor,profile)
else:
    st.header('About CineMatch')
    st.write('CineMatch is an academic, non-commercial movie discovery project. It combines lexical TF-IDF and multilingual Transformer retrieval with structured filters for genres, cast, directors, release years, runtime and streaming services. It supports English and Romanian queries; recommendations and explanations come from movie metadata.')
    st.write('Streaming filters use a saved regional availability snapshot, while movie cards check current offers when possible. Thematic exclusions are best-effort, not guarantees. Always check content information yourself when avoiding sensitive themes.')
    st.subheader('Privacy and ratings')
    st.write('Opting in stores a random ID in browser storage. The feedback database stores a hashed form of that ID, random session and request IDs, timestamps and optional 1–5 star ratings. It does not store query text, names, email addresses or IP addresses. Hosting providers may keep their own operational logs. The public dashboard shows aggregates only.')
    st.write('No account is required. User counts represent browser profiles, not verified people; clearing storage, changing browsers or devices, or opting out and back in can create a new profile. Stopping sharing deletes the local identifier and stops future recording, but does not delete already collected records. Ratings are voluntary and not verified against real-world identities.')
    st.caption('This app is not a streaming service. We link to third-party trailers and availability information.')

st.divider()
logo=ROOT/'assets'/'tmdb_logo.png'
if logo.exists(): st.image(str(logo),width=120)
st.caption('This product uses the TMDB API but is not endorsed or certified by TMDB.')
st.markdown('Movie data and images: [TMDB](https://www.themoviedb.org/). Streaming availability data: [JustWatch](https://www.justwatch.com/).')
