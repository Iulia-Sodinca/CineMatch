import streamlit as st
from tmdb import image_url, resolve, metadata, trailer_url, providers

@st.cache_data(ttl=86400,max_entries=4000,show_spinner=False)
def lookup(title,year,token):
    return resolve(title,year,token)

@st.cache_data(ttl=3600,max_entries=2000,show_spinner=False)
def details(mid,token):
    return metadata(mid,token)

def render_movie(r,i,region,token):
    mid=r.get('tmdb_id'); data={}; error=False
    if token:
        try:
            mid=int(mid) if mid else lookup(r['title'],r['year'],token)
            if mid: data=details(mid,token)
        except Exception: error=True
    poster=image_url(data.get('poster_path') or r.get('poster_path'))
    left,right=st.columns([1,3])
    with left:
        if poster: st.image(poster,use_container_width=True)
        else: st.caption('Poster unavailable')
    with right:
        st.subheader(f"{i}. {r['title']} ({r['year'] or 'unknown year'})")
        st.caption(r['genres']); st.write(r['description'] or 'No description available.')
        rating=data.get('vote_average',r.get('vote_average')); votes=data.get('vote_count',r.get('vote_count'))
        if rating and votes: st.caption(f'TMDB audience rating: {float(rating):.1f}/10 ({int(votes):,} votes)')
        cast=[p.get('name') for p in data.get('credits',{}).get('cast',[])[:5] if p.get('name')]
        directors=[p['name'] for p in data.get('credits',{}).get('crew',[]) if p.get('job')=='Director' and p.get('name')]
        if r.get("runtime"): st.caption(f"Runtime: {r['runtime']} min")
        if r.get("matched_constraints"): st.caption("Why this matches: "+r["matched_constraints"])
        if not cast: cast=r.get('indexed_cast',[])[:5]
        if not directors: directors=r.get('indexed_directors',[])
        if cast: st.write('**Cast:** '+', '.join(cast))
        if directors: st.write('**Director:** '+', '.join(dict.fromkeys(directors)))
        trailer=trailer_url(data)
        if trailer: st.link_button('Watch trailer',trailer)
        else: st.caption('Trailer unavailable from TMDB')
        st.markdown(f'**Where to watch ({region})**')
        offers=providers(data,region)
        shown=False
        for key,label in [('flatrate','Subscription'),('free','Free'),('ads','Free with ads'),('rent','Rent'),('buy','Buy')]:
            names=[p['provider_name'] for p in offers.get(key,[]) if p.get('provider_name')]
            if names: st.write(label+': '+', '.join(dict.fromkeys(names))); shown=True
        if not shown: st.caption('No availability information returned for this region.' if data else 'Live availability unavailable.')
        if offers.get('link','').startswith('https://www.themoviedb.org/'): st.link_button('Check current offers',offers['link'])
        st.caption('Streaming availability data: JustWatch via TMDB. Offers can change.')
        if mid: st.link_button('Movie details on TMDB',f'https://www.themoviedb.org/movie/{int(mid)}')
        if error: st.caption('Live metadata temporarily unavailable; showing catalog information.')
    st.divider()
