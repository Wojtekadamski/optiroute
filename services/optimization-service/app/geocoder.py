"""Configurable compliant geocoder; public Nominatim is not a production default."""
import hashlib
import json
import os
from urllib.parse import urlparse
import httpx
import redis

def geocode_address(address):
    base=os.environ.get("GEOCODER_BASE_URL","").rstrip("/")
    if not base:
        raise RuntimeError("Geocoding provider not configured")
    parsed=urlparse(base)
    if parsed.scheme not in {"https","http"} or not parsed.hostname or parsed.hostname.lower()=="nominatim.openstreetmap.org":
        raise RuntimeError("Configure a private or licensed geocoding service")
    # Provider URL is admin configuration, not user input.
    cache=redis.from_url(os.environ.get("REDIS_URL","redis://redis:6379"),
                         socket_connect_timeout=2,socket_timeout=2)
    key="geocode:"+hashlib.sha256((base+"\0"+address).encode()).hexdigest()
    try:
        cached=cache.get(key)
        if cached:return tuple(json.loads(cached))
    except (redis.RedisError,ValueError):pass
    with httpx.Client(timeout=10.0,headers={"User-Agent":"OptiRoute/2.0"}) as client:
        response=client.get(base+"/search",params={"q":address,"format":"json","limit":1})
        response.raise_for_status()
        data=response.json()
    if not isinstance(data,list) or not data:return None
    lat,lon=float(data[0]["lat"]),float(data[0]["lon"])
    if not (-90<=lat<=90 and -180<=lon<=180):raise ValueError("Invalid coordinates")
    try:cache.setex(key,86400,json.dumps([lat,lon]))
    except redis.RedisError:pass
    return lat,lon
