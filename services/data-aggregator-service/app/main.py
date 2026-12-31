"""Environmental inputs remain internal until sources and calibration are verified."""
from fastapi import FastAPI, Query
app=FastAPI(title="OptiRoute Environment",version="2.0.0")
@app.get("/health")
def health():return {"status":"ok"}
@app.get("/api/v1/environment")
def get_environment_data(city:str=Query(min_length=1,max_length=160)):
    # The old OpenAQ v2 endpoint is retired; do not make unsupported calls or
    # present a default 1.0 multiplier as measured reality.
    return {"status":"unavailable","weather_modifier":None,"air_quality_modifier":None,
            "total_modifier":None,"reason":"Environmental provider integration pending"}
