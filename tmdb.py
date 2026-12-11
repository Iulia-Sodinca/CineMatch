"""TMDB metadata only; recommendations remain local. Never log credentials."""
import os, time, re
import requests

BASE='https://api.themoviedb.org/3'
REGIONS={'Romania':'RO','United States':'US','United Kingdom':'GB','Germany':'DE','France':'FR','Italy':'IT','Spain':'ES','Canada':'CA','Australia':'AU','India':'IN'}

def get(path, token, **params):
    if not token: raise ValueError('Set TMDB_READ_TOKEN first.')
    for attempt in range(4):
        r=requests.get(BASE+path,headers={'Authorization':'Bearer '+token,'Accept':'application/json'},params=params,timeout=20)
        if r.status_code not in (429,500,502,503,504): break
        if attempt<3:
            try: delay=float(r.headers.get('Retry-After',2**attempt))
            except ValueError: delay=2**attempt
            time.sleep(min(60,max(0,delay)))
    r.raise_for_status(); return r.json()

def image_url(path, size='w342'):
    return 'https://image.tmdb.org/t/p/'+size+path if isinstance(path,str) and re.fullmatch(r'/[\w.-]+',path) else ''

def resolve(title, year, token):
    rows=get('/search/movie',token,query=title,year=year,include_adult='false',language='en-US').get('results',[])
    return next((r['id'] for r in rows if r.get('title','').casefold()==title.casefold() and r.get('release_date','')[:4]==str(year)),None)

def metadata(movie_id, token):
    return get(f'/movie/{int(movie_id)}',token,language='en-US',append_to_response='credits,videos,watch/providers')

def trailer_url(data):
    videos=[v for v in data.get('videos',{}).get('results',[]) if v.get('site')=='YouTube' and v.get('type')=='Trailer' and re.fullmatch(r'[\w-]{11}',v.get('key',''))]
    videos.sort(key=lambda v: bool(v.get('official')),reverse=True)
    return 'https://www.youtube.com/watch?v='+videos[0]['key'] if videos else ''

def providers(data, region):
    return data.get('watch/providers',{}).get('results',{}).get(region,{})
