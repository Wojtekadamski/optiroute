"""OptiRoute company-scoped accounts and work orders (phase 1)."""
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID
import csv
import os
import io
from fastapi import FastAPI, HTTPException, Depends, Query, Response
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from optiroute_core.config import signing_key
from optiroute_core.models import Organization, User, Request, RequestEvent, Job, open_engine, session_factory
from optiroute_core.security import (password_hash, password_valid, create_token, current_user_dependency,
                                     require_owner, require_manager, MANAGERS)

Text = Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=160)]
Password = Annotated[str, Field(min_length=12,max_length=128)]
class AccountCreate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    name:Text
    surname:Text
    email:EmailStr
    password:Password

class CompanySignup(AccountCreate):
    organization_name:Text

class TeamCreate(AccountCreate):
    role:Literal["coordinator","driver","user"]="user"

class PasswordChange(BaseModel):
    old_password:Annotated[str,Field(min_length=1,max_length=128)]
    new_password:Password

class RequestCreate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    title:Text
    description:Annotated[str,Field(max_length=4000)]|None=None
    location:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=500)]
    customer_id:int|None=None
    scheduled_start:datetime|None=None
    scheduled_end:datetime|None=None
    service_minutes:Annotated[int,Field(ge=1,le=480)]=30
    priority:Annotated[int,Field(ge=1,le=3)]=2
    @model_validator(mode="after")
    def window(self):
        if (self.scheduled_start is None)!=(self.scheduled_end is None):
            raise ValueError("Podaj początek i koniec okna")
        if self.scheduled_start and self.scheduled_end:
            if self.scheduled_start.utcoffset() is None or self.scheduled_end.utcoffset() is None:
                raise ValueError("Wymagana strefa czasowa")
            if self.scheduled_end <= self.scheduled_start:
                raise ValueError("Nieprawidłowe okno czasowe")
        return self

class Assign(BaseModel):
    model_config=ConfigDict(extra="forbid")
    driver_id:int|None=None
    courier_number:EmailStr|None=None # compatibility with old panel
    @model_validator(mode="after")
    def one(self):
        if (self.driver_id is None)==(self.courier_number is None):
            raise ValueError("Wybierz jednego pracownika")
        return self

class StatusChange(BaseModel):
    status:Literal["in_progress","completed","cancelled"]

def email_normal(value):
    return str(value).strip().lower()

def user_view(user):
    return {"id":user.id,"name":user.name,"surname":user.surname,"email":user.email,
            "role":user.role,"organization_id":user.organization_id,"created_at":user.created_at}

def request_view(row, actor=None):
    result={key:getattr(row,key) for key in ("id","title","description","location","status","courier_number",
        "user_id","customer_id","assigned_driver_id","scheduled_start","scheduled_end","service_minutes",
        "priority","created_at","organization_id")}
    if actor is not None and actor.role=="user":result["courier_number"]=None
    return result

def changed(db,row,actor,status):
    db.add(RequestEvent(request_id=row.id,organization_id=actor.organization_id,
                        actor_id=actor.id,previous_status=row.status,status=status))
    row.status=status

def build_app(engine=None):
    engine=engine or open_engine()
    signing_key()  # fail closed before accepting traffic
    sessions=session_factory(engine)
    app=FastAPI(title="OptiRoute Company API",version="2.0.0")
    def get_db():
        with sessions() as db:
            yield db
    current= current_user_dependency(get_db)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Validation errors can include the submitted password; do not echo it.
        return JSONResponse(status_code=422,content={"detail":"Nieprawidłowe dane wejściowe"})


    def scoped_user(db,actor,uid,role=None):
        q=select(User).where(User.id==uid,User.organization_id==actor.organization_id)
        if role:q=q.where(User.role==role)
        found=db.scalar(q)
        if not found: raise HTTPException(404,"Nie znaleziono użytkownika")
        return found

    def scoped_request(db,actor,rid, lock=False):
        q=select(Request).where(Request.id==rid,Request.organization_id==actor.organization_id)
        if lock:q=q.with_for_update()
        row=db.scalar(q)
        if not row:raise HTTPException(404,"Nie znaleziono zlecenia")
        return row

    def can_view(row,actor):
        return actor.role in MANAGERS or (actor.role=="driver" and row.assigned_driver_id==actor.id) or (
            actor.role=="user" and row.customer_id==actor.id)

    def page(db,q,limit,offset):
        return db.scalars(q.order_by(Request.created_at.desc(),Request.id).limit(limit).offset(offset)).all()

    @app.get("/health")
    def health(): return {"status":"ok"}

    @app.post("/register",status_code=201)
    def register(data:CompanySignup,db=Depends(get_db)):
        # Online pilot disables anonymous company creation; controlled bootstrap
        # adds owners on the host. Local tests enable signup explicitly.
        if os.environ.get("ALLOW_PUBLIC_SIGNUP","true").lower()!="true":
            raise HTTPException(403,"Rejestracja firm jest wyłączona w trybie pilotażowym")
        # Public signup creates a new isolated organization, never joins another.
        org=Organization(name=data.organization_name)
        db.add(org)
        db.flush()
        user=User(name=data.name,surname=data.surname,email=email_normal(data.email),password=password_hash(data.password),
                  role="owner",organization_id=org.id)
        db.add(user)
        try:db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409,"Nie można utworzyć konta")
        return user_view(user)

    @app.post("/token")
    def login(form:OAuth2PasswordRequestForm=Depends(),db=Depends(get_db)):
        user=db.scalar(select(User).where(User.email==email_normal(form.username)))
        if not user or len(form.password)>128 or not password_valid(form.password,user.password):
            raise HTTPException(401,"Błędny email lub hasło")
        token=create_token(user)
        if user.password.startswith(("$2a$","$2b$","$2y$")):
            user.password=password_hash(form.password);db.commit()
        return {**user_view(user),"access_token":token,"token_type":"bearer"}

    @app.get("/me")
    def me(actor=Depends(current),db=Depends(get_db)):
        org=db.get(Organization,actor.organization_id)
        return {**user_view(actor),"organization_name":org.name if org else None}

    @app.post("/me/password")
    def change_password(data:PasswordChange,actor=Depends(current),db=Depends(get_db)):
        if not password_valid(data.old_password,actor.password):
            raise HTTPException(400,"Stare hasło jest niepoprawne")
        actor.password=password_hash(data.new_password)
        actor.token_version+=1
        db.commit()
        return {"message":"Hasło zmienione; zaloguj się ponownie"}

    @app.get("/admin/users")
    def team(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0)):
        require_manager(actor)
        rows=db.scalars(select(User).where(User.organization_id==actor.organization_id)
                        .order_by(User.id).limit(limit).offset(offset)).all()
        return [user_view(u) for u in rows]

    @app.post("/admin/users",status_code=201)
    def create_team_member(data:TeamCreate,actor=Depends(current),db=Depends(get_db)):
        require_owner(actor)
        user=User(name=data.name,surname=data.surname,email=email_normal(data.email),
                  password=password_hash(data.password),role=data.role,organization_id=actor.organization_id)
        db.add(user)
        try: db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409,"Nie można utworzyć konta")
        return {"message":"Użytkownik utworzony","user":user_view(user)}

    @app.get("/admin/jobs")
    def list_jobs(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0)):
        require_manager(actor)
        rows=db.scalars(select(Job).where(Job.organization_id==actor.organization_id)
                        .order_by(Job.created_at.desc()).limit(limit).offset(offset)).all()
        return [{"id":x.id,"status":x.status,"created_at":x.created_at} for x in rows]

    @app.post("/requests",status_code=201)
    def create_request(data:RequestCreate,actor=Depends(current),db=Depends(get_db)):
        if actor.role=="driver":raise HTTPException(403,"Pracownik nie tworzy zleceń")
        if actor.role=="user":
            if data.customer_id not in (None,actor.id):
                raise HTTPException(403,"Klient może tworzyć tylko własne zlecenia")
            customer_id=actor.id
        else:
            customer_id=data.customer_id
            if customer_id is not None:scoped_user(db,actor,customer_id,"user")
        row=Request(title=data.title,description=data.description,location=data.location,
                    user_id=actor.id,customer_id=customer_id,organization_id=actor.organization_id,
                    scheduled_start=data.scheduled_start,scheduled_end=data.scheduled_end,
                    service_minutes=data.service_minutes,priority=data.priority,status="to do")
        db.add(row);db.flush()
        db.add(RequestEvent(request_id=row.id,organization_id=actor.organization_id,
                            actor_id=actor.id,status="to do"))
        db.commit()
        return request_view(row,actor)

    @app.get("/requests/mine")
    def mine(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0)):
        q=select(Request).where(Request.organization_id==actor.organization_id)
        if actor.role in MANAGERS:q=q.where(Request.user_id==actor.id)
        elif actor.role=="user":q=q.where(Request.customer_id==actor.id)
        else:raise HTTPException(403,"Brak uprawnień")
        return [request_view(r,actor) for r in page(db,q,limit,offset)]

    @app.get("/requests/assigned")
    def assigned(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0)):
        if actor.role!="driver":raise HTTPException(403,"Brak uprawnień")
        q=select(Request).where(Request.organization_id==actor.organization_id,Request.assigned_driver_id==actor.id)
        return [request_view(r,actor) for r in page(db,q,limit,offset)]

    @app.get("/admin/requests")
    def all_requests(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0)):
        require_manager(actor)
        q=select(Request).where(Request.organization_id==actor.organization_id)
        return [request_view(r,actor) for r in page(db,q,limit,offset)]

    @app.patch("/admin/requests/{request_id}/assign")
    def assign(request_id:UUID,data:Assign,actor=Depends(current),db=Depends(get_db)):
        require_manager(actor)
        row=scoped_request(db,actor,request_id,lock=True)
        if row.status not in {"to do","assigned"}:raise HTTPException(409,"Zlecenie nie może być przypisane")
        if data.driver_id is not None:driver=scoped_user(db,actor,data.driver_id,"driver")
        else:
            driver=db.scalar(select(User).where(User.email==email_normal(data.courier_number),
                                User.organization_id==actor.organization_id,User.role=="driver"))
            if not driver:raise HTTPException(404,"Nie znaleziono pracownika")
        row.assigned_driver_id=driver.id;row.courier_number=driver.email
        changed(db,row,actor,"assigned");db.commit()
        return request_view(row,actor)

    @app.patch("/requests/{request_id}/status")
    def update_status(request_id:UUID,data:StatusChange,actor=Depends(current),db=Depends(get_db)):
        row=scoped_request(db,actor,request_id,lock=True)
        if not can_view(row,actor):raise HTTPException(404,"Nie znaleziono zlecenia")
        allowed=(
            {"assigned":{"in_progress"},"in_progress":{"completed"}}.get(row.status,set()) if actor.role=="driver" else
            ({"cancelled"} if row.status in {"to do","assigned"} else set()) if actor.role in MANAGERS else
            ({"cancelled"} if row.status=="to do" else set())
        )
        if data.status not in allowed:raise HTTPException(409,"Niedozwolona zmiana statusu")
        changed(db,row,actor,data.status);db.commit();return request_view(row,actor)

    @app.get("/requests/{request_id}/history")
    def history(request_id:UUID,actor=Depends(current),db=Depends(get_db)):
        row=scoped_request(db,actor,request_id)
        if not can_view(row,actor):raise HTTPException(404,"Nie znaleziono zlecenia")
        events=db.scalars(select(RequestEvent).where(RequestEvent.request_id==row.id,
                         RequestEvent.organization_id==actor.organization_id).order_by(RequestEvent.created_at,RequestEvent.id)).all()
        return [{"status":e.status,"previous_status":e.previous_status,"created_at":e.created_at} for e in events]

    @app.delete("/admin/requests/{request_id}",status_code=204)
    def cancel(request_id:UUID,actor=Depends(current),db=Depends(get_db)):
        require_manager(actor)
        row=scoped_request(db,actor,request_id,lock=True)
        if row.status not in {"to do","assigned"}:raise HTTPException(409,"Zlecenia nie można anulować")
        changed(db,row,actor,"cancelled");db.commit()
        return Response(status_code=204)

    def export_rows(db,q):
        # Ephemeral per-response CSV; do not write private addresses to shared exports.
        rows=db.scalars(q.order_by(Request.created_at).limit(500)).all()
        out=io.StringIO();writer=csv.writer(out)
        for row in rows:
            address=row.location
            if address.lstrip().startswith(("=","+","-","@","\t","\r")):address="'"+address
            writer.writerow([address])
        return Response(out.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=requests.csv"})

    @app.get("/admin/requests/export")
    def export_all(actor=Depends(current),db=Depends(get_db)):
        require_manager(actor)
        return export_rows(db,select(Request).where(Request.organization_id==actor.organization_id,
                           Request.status.in_(["to do","assigned"])))

    @app.get("/requests/assigned/export")
    def export_assigned(actor=Depends(current),db=Depends(get_db)):
        if actor.role!="driver":raise HTTPException(403,"Brak uprawnień")
        return export_rows(db,select(Request).where(Request.organization_id==actor.organization_id,
                           Request.assigned_driver_id==actor.id,Request.status.in_(["assigned","in_progress"])))

    @app.get("/geocode/search")
    def geocode_search(q:str=Query(min_length=3,max_length=200),actor=Depends(current)):
        # Public OSM Nominatim explicitly forbids autocomplete. Manual address
        # entry remains available while a compliant provider is configured.
        return []

    return app

app=build_app()
