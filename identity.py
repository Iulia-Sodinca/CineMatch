from pathlib import Path
from streamlit.components.v1 import declare_component
from storage import visitor_key

component=declare_component('cinematch_visitor',path=str(Path(__file__).resolve().parent/'visitor_component'))

def get_visitor():
    value=component(key='cinematch_visitor',default=None)
    if not isinstance(value,dict) or not value.get('enabled'): return None
    return visitor_key(value.get('visitor_id'))
