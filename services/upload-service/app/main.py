"""Authenticated bounded CSV upload; queue jobs only for a verified tenant."""
import csv
import io
import os
from pathlib import Path
import tempfile
import uuid
import pika
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException
from optiroute_core.config import broker_url, signing_key
from optiroute_core.models import Job, open_engine, session_factory
from optiroute_core.security import current_user_dependency, MANAGERS

MAX_BYTES=1_000_000
MAX_ROWS=100
MAX_ADDRESS=500

def parse_csv(raw:bytes):
    try:
        text=raw.decode("utf-8-sig")
        rows=csv.reader(io.StringIO(text,newline=""),strict=True)
        addresses=[]
        for row in rows:
            if not row or not any(c.strip() for c in row):continue
            if len(row)>10:raise ValueError("Too many fields")
            address=", ".join(c.strip() for c in row if c.strip())
            if not addresses and address.casefold() in {"adres","address"}:continue
            if not address or len(address)>MAX_ADDRESS or any(ord(c)<32 for c in address):
                raise ValueError("Invalid address")
            addresses.append(address)
            if len(addresses)>MAX_ROWS:raise ValueError("Too many stops")
        if not addresses:raise ValueError("Empty file")
        return addresses
    except (UnicodeError,csv.Error,ValueError):
        raise HTTPException(422,"Nieprawidłowy CSV (UTF-8, maks. 100 adresów)")

def publish_job(job_id):
    connection=pika.BlockingConnection(pika.URLParameters(broker_url()))
    try:
        channel=connection.channel()
        channel.queue_declare(queue="job_queue",durable=True)
        channel.confirm_delivery()
        channel.basic_publish(exchange="",routing_key="job_queue",body=str(job_id),
                              mandatory=True,properties=pika.BasicProperties(delivery_mode=2))
    finally: connection.close()

def build_app(engine=None, *, root=None, publisher=publish_job):
    engine=engine or open_engine();signing_key()
    sessions=session_factory(engine)
    root=Path(root or os.environ.get("UPLOAD_ROOT","/app/shared/uploads")).resolve()
    app=FastAPI(title="OptiRoute Upload",version="2.0.0")
    def get_db():
        with sessions() as db: yield db
    current=current_user_dependency(get_db)

    @app.get("/health")
    def health(): return {"status":"ok"}

    @app.post("/api/v1/upload",status_code=201)
    def create_upload_job(file:UploadFile=File(...),db=Depends(get_db),actor=Depends(current)):
        if actor.role not in MANAGERS|{"driver"}:raise HTTPException(403,"Brak uprawnień do planowania tras")
        try:
            if not (file.filename or "").lower().endswith(".csv"):raise HTTPException(415,"Wymagany CSV")
            raw=file.file.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES:raise HTTPException(413,"Plik za duży")
            addresses=parse_csv(raw)
        finally:file.file.close()
        job_id=uuid.uuid4()
        root.mkdir(parents=True,exist_ok=True)
        target=root/f"{job_id}.csv"
        temp=None
        try:
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",newline="",dir=root,delete=False) as out:
                temp=Path(out.name);csv.writer(out).writerows([[address] for address in addresses])
            os.replace(temp,target);temp=None
            job=Job(id=job_id,organization_id=actor.organization_id,owner_user_id=actor.id,status="PENDING",input_file_path=str(target))
            db.add(job);db.commit()
        except Exception:
            db.rollback()
            if temp:temp.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise HTTPException(500,"Nie udało się zapisać zadania")
        try: publisher(job_id)
        except Exception:
            job.status="FAILED";job.result={"error":"Kolejka niedostępna"};db.commit()
            raise HTTPException(503,"Kolejka jest niedostępna")
        return {"job_id":str(job_id)}
    return app
app=build_app()
