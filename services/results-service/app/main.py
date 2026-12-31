"""Read route jobs by authenticated tenant and owner, never by UUID alone."""
from uuid import UUID
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy import select
from optiroute_core.config import signing_key
from optiroute_core.models import Job, open_engine, session_factory
from optiroute_core.security import current_user_dependency, MANAGERS

def build_app(engine=None):
    engine=engine or open_engine();signing_key()
    sessions=session_factory(engine)
    app=FastAPI(title="OptiRoute Results",version="2.0.0")
    def get_db():
        with sessions() as db: yield db
    current=current_user_dependency(get_db)
    @app.get("/health")
    def health(): return {"status":"ok"}
    @app.get("/api/v1/results/{job_id}")
    def get_job_status(job_id:UUID,db=Depends(get_db),actor=Depends(current)):
        q=select(Job).where(Job.id==job_id,Job.organization_id==actor.organization_id)
        if actor.role not in MANAGERS:
            q=q.where(Job.owner_user_id==actor.id)
        job=db.scalar(q)
        if not job or actor.role=="user":raise HTTPException(404,"Nie znaleziono zadania")
        return {"id":job.id,"status":job.status,"result":job.result}
    return app
app=build_app()
