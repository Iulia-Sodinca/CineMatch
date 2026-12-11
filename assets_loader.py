"""Load a private, precomputed catalog bundle on a fresh cloud instance."""
from pathlib import Path
from urllib.parse import quote
import re, shutil, tempfile, zipfile
import requests
from catalog import ROOT, METADATA_PATH

MAX_BYTES=150*1024*1024
EMBEDDING=re.compile(r'embeddings_v4_[0-9a-f]{64}\.npy\Z')

def unpack_bundle(bundle,destination):
    destination=Path(destination); destination.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(bundle) as z:
        members=z.infolist(); names=[x.filename for x in members]
        if len(names)!=3 or len(set(names))!=3 or not {'catalog.csv','metadata_v3.jsonl'}<=set(names) or len([n for n in names if EMBEDDING.fullmatch(n)])!=1 or sum(x.file_size for x in members)>MAX_BYTES:
            raise ValueError('Invalid catalog bundle')
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            for m in members:
                with z.open(m) as source, open(Path(tmp)/m.filename,'wb') as out: shutil.copyfileobj(source,out)
            # Write catalog last so partially installed data is not accepted on restart.
            for name in sorted(names,key=lambda n:n=='catalog.csv'): (Path(tmp)/name).replace(destination/name)

def provision(url,key,bucket,object_name):
    data=ROOT/'data'; catalog=data/'catalog.csv'
    if catalog.is_file() and METADATA_PATH.is_file() and any(data.glob('embeddings_v4_*.npy')): return
    if not (url and key and bucket and object_name):
        if catalog.is_file() and METADATA_PATH.is_file(): return # local regeneration allowed
        raise FileNotFoundError('Catalog and enriched metadata are required.')
    if not url.startswith('https://'): raise ValueError('HTTPS required')
    headers={'apikey':key}
    if not key.startswith('sb_secret_'): headers['Authorization']='Bearer '+key
    endpoint=url.rstrip('/')+'/storage/v1/object/authenticated/'+quote(bucket,safe='')+'/'+quote(object_name,safe='/')
    with tempfile.TemporaryDirectory() as tmp:
        bundle=Path(tmp)/'bundle.zip'
        with requests.get(endpoint,headers=headers,stream=True,timeout=(15,120)) as r:
            r.raise_for_status(); size=0
            with bundle.open('wb') as f:
                for chunk in r.iter_content(1024*1024):
                    size+=len(chunk)
                    if size>MAX_BYTES: raise ValueError('Catalog bundle too large')
                    f.write(chunk)
        unpack_bundle(bundle,data)
