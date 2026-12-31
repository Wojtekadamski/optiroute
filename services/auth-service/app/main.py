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
from sqlalchemy import select, or_, func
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

class ScheduleChange(BaseModel):
    model_config=ConfigDict(extra="forbid")
    scheduled_start:datetime|None
    scheduled_end:datetime|None
    service_minutes:Annotated[int,Field(ge=1,le=480)]
    priority:Annotated[int,Field(ge=1,le=3)]

    @model_validator(mode="after")
    def window(self):
        if (self.scheduled_start is None)!=(self.scheduled_end is None):
            raise ValueError("Podaj początek i koniec okna")
        if self.scheduled_start is not None:
            if self.scheduled_start.utcoffset() is None or self.scheduled_end.utcoffset() is None:
                raise ValueError("Wymagana strefa czasowa")
            if self.scheduled_end <= self.scheduled_start:
                raise ValueError("Nieprawidłowe okno czasowe")
        return self

class BulkAssign(BaseModel):
    model_config=ConfigDict(extra="forbid")
    request_ids:Annotated[list[UUID],Field(min_length=1,max_length=100)]
    driver_id:Annotated[int,Field(gt=0)]|None
    @model_validator(mode="after")
    def unique(self):
        if len(set(self.request_ids))!=len(self.request_ids):
            raise ValueError("Powtarzające się zlecenie")
        return self

OrderStatus=Literal["to do","assigned","in_progress","completed","cancelled","active"]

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
    for key in ("scheduled_start","scheduled_end","created_at"):result[key]=utc_time(result[key])
    if actor is not None and actor.role=="user":result["courier_number"]=None
    return result

def changed(db,row,actor,status,action="status",details=None):
    db.add(RequestEvent(request_id=row.id,organization_id=actor.organization_id,
                        actor_id=actor.id,previous_status=row.status,status=status,
                        action=action,details=details))
    row.status=status

def utc_time(value):
    # SQLite drops offsets; the canonical DB stores timestamps in UTC.
    if value is None:return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

def schedule_view(row):
    return {"scheduled_start":utc_time(row.scheduled_start).isoformat() if row.scheduled_start else None,
            "scheduled_end":utc_time(row.scheduled_end).isoformat() if row.scheduled_end else None,
            "service_minutes":row.service_minutes,"priority":row.priority}

def day_filter(q,start,end,unscheduled=False):
    if (start is None)!=(end is None):
        raise HTTPException(422,"Podaj oba końce zakresu")
    if unscheduled and start is not None:
        raise HTTPException(422,"Wybierz zakres albo wizyty bez terminu")
    if unscheduled:return q.where(Request.scheduled_start.is_(None))
    if start is None:return q
    if start.utcoffset() is None or end.utcoffset() is None or end<=start or (end-start).total_seconds()>32*86400:
        raise HTTPException(422,"Nieprawidłowy zakres czasowy")
    return q.where(Request.scheduled_start<end.astimezone(timezone.utc),Request.scheduled_end>start.astimezone(timezone.utc))

def filter_orders(q,status,search,start,end,unscheduled=False):
    q=day_filter(q,start,end,unscheduled)
    if status=="active":q=q.where(Request.status.in_(["to do","assigned","in_progress"]))
    elif status:q=q.where(Request.status==status)
    if search and search.strip():
        term=search.strip().lower()
        q=q.where(or_(func.lower(Request.title).contains(term,autoescape=True),
                      func.lower(Request.location).contains(term,autoescape=True)))
    return q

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

    def page(db,q,limit,offset,sort="newest"):
        ordering=(Request.scheduled_start.asc().nulls_last(),Request.priority.desc(),Request.id) if sort=="schedule" else (Request.created_at.desc(),Request.id)
        return db.scalars(q.order_by(*ordering).limit(limit).offset(offset)).all()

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
                    scheduled_start=utc_time(data.scheduled_start),scheduled_end=utc_time(data.scheduled_end),
                    service_minutes=data.service_minutes,priority=data.priority,status="to do")
        db.add(row);db.flush()
        db.add(RequestEvent(request_id=row.id,organization_id=actor.organization_id,
                            actor_id=actor.id,status="to do",action="created"))
        db.commit()
        return request_view(row,actor)

    @app.get("/requests/mine")
    def mine(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),
             status:OrderStatus|None=None,search:str=Query("",max_length=120),start:datetime|None=None,end:datetime|None=None,
             unscheduled:bool=False,sort:Literal["newest","schedule"]="newest"):
        q=select(Request).where(Request.organization_id==actor.organization_id)
        if actor.role in MANAGERS:q=q.where(Request.user_id==actor.id)
        elif actor.role=="user":q=q.where(Request.customer_id==actor.id)
        else:raise HTTPException(403,"Brak uprawnień")
        q=filter_orders(q,status,search,start,end,unscheduled)
        return [request_view(r,actor) for r in page(db,q,limit,offset,sort)]

    @app.get("/requests/assigned")
    def assigned(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),
                 status:OrderStatus|None=None,search:str=Query("",max_length=120),start:datetime|None=None,end:datetime|None=None,
                 unscheduled:bool=False,sort:Literal["newest","schedule"]="schedule"):
        if actor.role!="driver":raise HTTPException(403,"Brak uprawnień")
        q=select(Request).where(Request.organization_id==actor.organization_id,Request.assigned_driver_id==actor.id)
        q=filter_orders(q,status,search,start,end,unscheduled)
        return [request_view(r,actor) for r in page(db,q,limit,offset,sort)]

    @app.get("/admin/requests")
    def all_requests(actor=Depends(current),db=Depends(get_db),limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0),
                     status:OrderStatus|None=None,search:str=Query("",max_length=120),start:datetime|None=None,end:datetime|None=None,
                     unscheduled:bool=False,driver_id:int|None=Query(None,gt=0),unassigned:bool=False,
                     sort:Literal["newest","schedule"]="newest"):
        require_manager(actor)
        q=select(Request).where(Request.organization_id==actor.organization_id)
        if driver_id is not None:
            if unassigned:raise HTTPException(422,"Wybierz jeden filtr pracownika")
            scoped_user(db,actor,driver_id,"driver")
            q=q.where(Request.assigned_driver_id==driver_id)
        elif unassigned:q=q.where(Request.assigned_driver_id.is_(None))
        q=filter_orders(q,status,search,start,end,unscheduled)
        return [request_view(r,actor) for r in page(db,q,limit,offset,sort)]

    @app.get("/admin/dispatch")
    def dispatch(actor=Depends(current),db=Depends(get_db),start:datetime|None=None,end:datetime|None=None,unscheduled:bool=False):
        require_manager(actor)
        q=day_filter(select(Request).where(Request.organization_id==actor.organization_id),start,end,unscheduled).subquery()
        counts=dict(db.execute(select(q.c.status,func.count()).group_by(q.c.status)).all())
        pending=db.execute(select(q.c.assigned_driver_id,func.count(),func.coalesce(func.sum(q.c.service_minutes),0))
            .where(q.c.status.in_(["assigned","in_progress","to do"])).group_by(q.c.assigned_driver_id)).all()
        workload={uid:{"visits":n,"service_minutes":m} for uid,n,m in pending}
        drivers=db.scalars(select(User).where(User.organization_id==actor.organization_id,User.role=="driver").order_by(User.id)).all()
        return {"counts":counts,"unassigned":workload.get(None,{"visits":0,"service_minutes":0}),
                "drivers":[{"id":u.id,"name":u.name+" "+u.surname,**workload.get(u.id,{"visits":0,"service_minutes":0})} for u in drivers]}

    @app.post("/admin/requests/bulk-assign")
    def bulk_assign(data:BulkAssign,actor=Depends(current),db=Depends(get_db)):
        require_manager(actor)
        driver=scoped_user(db,actor,data.driver_id,"driver") if data.driver_id is not None else None
        rows=db.scalars(select(Request).where(Request.organization_id==actor.organization_id,
               Request.id.in_(data.request_ids)).order_by(Request.id).with_for_update()).all()
        if len(rows)!=len(data.request_ids):raise HTTPException(404,"Nie znaleziono wszystkich zleceń")
        if any(row.status not in {"to do","assigned"} for row in rows):
            raise HTTPException(409,"Zaznacz tylko nowe lub przypisane zlecenia")
        target=driver.id if driver else None
        updated=0
        for row in rows:
            if row.assigned_driver_id==target and row.status==("assigned" if driver else "to do"):continue
            previous=row.assigned_driver_id
            row.assigned_driver_id=target;row.courier_number=driver.email if driver else None
            changed(db,row,actor,"assigned" if driver else "to do","assigned" if driver else "unassigned",
                    {"from_driver_id":previous,"to_driver_id":target})
            updated+=1
        db.commit()
        return {"updated":updated,"requests":[request_view(r,actor) for r in rows]}

    @app.patch("/admin/requests/{request_id}/schedule")
    def schedule(request_id:UUID,data:ScheduleChange,actor=Depends(current),db=Depends(get_db)):
        require_manager(actor)
        row=scoped_request(db,actor,request_id,lock=True)
        if row.status not in {"to do","assigned"}:raise HTTPException(409,"Nie można zmienić terminu rozpoczętego lub zamkniętego zlecenia")
        before=schedule_view(row)
        row.scheduled_start=utc_time(data.scheduled_start);row.scheduled_end=utc_time(data.scheduled_end)
        row.priority=data.priority;row.service_minutes=data.service_minutes
        after=schedule_view(row)
        if before!=after:changed(db,row,actor,row.status,"rescheduled",{"before":before,"after":after})
        db.commit()
        return request_view(row,actor)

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
        previous=row.assigned_driver_id
        if previous==driver.id and row.status=="assigned":return request_view(row,actor)
        row.assigned_driver_id=driver.id;row.courier_number=driver.email
        changed(db,row,actor,"assigned","assigned",{"from_driver_id":previous,"to_driver_id":driver.id});db.commit()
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
        return [{"status":e.status,"previous_status":e.previous_status,"created_at":utc_time(e.created_at),
                 "action":e.action,**({"actor_id":e.actor_id,"details":e.details} if actor.role in MANAGERS else {})} for e in events]

    @app.delete("/admin/requests/{request_id}",status_code=204)
    def cancel(request_id:UUID,actor=Depends(current),db=Depends(get_db)):
        require_manager(actor)
        row=scoped_request(db,actor,request_id,lock=True)
        if row.status not in {"to do","assigned"}:raise HTTPException(409,"Zlecenia nie można anulować")
        changed(db,row,actor,"cancelled");db.commit()
        return Response(status_code=204)

    def export_rows(db,q,max_rows=500):
        # Ephemeral per-response CSV; do not write private addresses to shared exports.
        rows=db.scalars(q.order_by(Request.scheduled_start.asc().nulls_last(),Request.priority.desc(),Request.id).limit(max_rows+1)).all()
        if len(rows)>max_rows:raise HTTPException(422,"Zbyt wiele wizyt. Zawęź zakres.")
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
    def export_assigned(actor=Depends(current),db=Depends(get_db),start:datetime|None=None,end:datetime|None=None,unscheduled:bool=False):
        if actor.role!="driver":raise HTTPException(403,"Brak uprawnień")
        q=select(Request).where(Request.organization_id==actor.organization_id,
                           Request.assigned_driver_id==actor.id,Request.status.in_(["assigned","in_progress"]))
        return export_rows(db,day_filter(q,start,end,unscheduled),100)

    @app.get("/geocode/search")
    def geocode_search(q:str=Query(min_length=3,max_length=200),actor=Depends(current)):
        # Public OSM Nominatim explicitly forbids autocomplete. Manual address
        # entry remains available while a compliant provider is configured.
        return []

    return app

app=build_app()
