import os
import importlib.util
import sys
import uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta
import pytest
import jwt
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"shared"))
# Synthetic keys for local tests only; no real providers or external accounts.
os.environ["JWT_SECRET"]="test-only-not-a-real-secret"*2
os.environ["DATABASE_URL"]="sqlite://"

from optiroute_core.models import Base, User, Organization, Request, RequestEvent, Job, session_factory
from optiroute_core.migrate import migrate
from optiroute_core.security import password_hash, create_token, ISSUER, AUDIENCE

def module(name, path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
auth=module("auth_app","services/auth-service/app/main.py")
upload=module("upload_app","services/upload-service/app/main.py")
results=module("results_app","services/results-service/app/main.py")
# Namespace for relative worker imports without overlapping the API packages.
worker_dir=ROOT/"services/optimization-service/app"
spec=importlib.util.spec_from_file_location("worker_app",worker_dir/"__init__.py",submodule_search_locations=[str(worker_dir)])
import types
pkg=types.ModuleType("worker_app");pkg.__path__=[str(worker_dir)];sys.modules["worker_app"]=pkg
worker=module("worker_app.main","services/optimization-service/app/main.py")

PW="A test password 2026"
def signup(client,email,company):
    r=client.post("/register",json={"name":"Test","surname":"Owner","email":email,
                  "password":PW,"organization_name":company})
    assert r.status_code==201,r.text
    return r.json()
def login(client,email,password=PW):
    r=client.post("/token",data={"username":email,"password":password})
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["access_token"]}
def member(client,owner,email,role):
    r=client.post("/admin/users",headers=owner,json={"name":"Test","surname":role,
                  "email":email,"password":PW,"role":role})
    assert r.status_code==201,r.text
    return r.json()["user"],login(client,email)
def create_order(client,headers,**extra):
    r=client.post("/requests",headers=headers,json={"title":"Serwis","location":"Testowa 1, Wrocław",**extra})
    assert r.status_code==201,r.text
    return r.json()

@pytest.fixture(scope="module")
def system(tmp_path_factory):
    root=tmp_path_factory.mktemp("upload")
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    migrate(engine);migrate(engine)
    queued=[]
    a=TestClient(auth.build_app(engine))
    u=TestClient(upload.build_app(engine,root=root,publisher=queued.append))
    r=TestClient(results.build_app(engine))
    alice=signup(a,"alice@example.com","Firma A")
    bob=signup(a,"bob@example.com","Firma B")
    ha=login(a,"alice@example.com");hb=login(a,"bob@example.com")
    customer,hc=member(a,ha,"client-a@example.com","user")
    driver,hd=member(a,ha,"driver-a@example.com","driver")
    coordinator,hcoord=member(a,ha,"coord-a@example.com","coordinator")
    bdriver,hbd=member(a,hb,"driver-b@example.com","driver")
    bclient,hbc=member(a,hb,"client-b@example.com","user")
    yield locals()
    engine.dispose()

def test_owner_signup_isolated_and_password_hash(system):
    s=system;a=s["a"]
    assert s["alice"]["organization_id"]!=s["bob"]["organization_id"]
    assert s["alice"]["role"]=="owner"
    assert a.get("/admin/users",headers=s["ha"]).status_code==200
    assert {u["email"] for u in a.get("/admin/users",headers=s["ha"]).json()}=={
        "alice@example.com","client-a@example.com","driver-a@example.com","coord-a@example.com"}
    with session_factory(s["engine"])() as db:
        user=db.scalar(select(User).where(User.email=="alice@example.com"))
        assert user.password.startswith("$argon2id$") and user.password!=PW
    assert a.post("/register",json={"name":"X","surname":"Y","email":"mallory@example.com",
                  "password":PW,"organization_name":"X","role":"owner"}).status_code==422

@pytest.mark.parametrize("endpoint",["/admin/users","/admin/requests","/admin/requests/export","/admin/jobs","/requests/mine","/requests/assigned"])
def test_anonymous_access_denied(system,endpoint):
    assert system["a"].get(endpoint).status_code==401

def test_manager_privileges_not_client_or_driver(system):
    a=system["a"]
    for h in [system["hc"],system["hd"]]:
        assert a.get("/admin/requests",headers=h).status_code==403
        assert a.get("/admin/requests/export",headers=h).status_code==403
        assert a.get("/admin/users",headers=h).status_code==403
    assert a.post("/admin/users",headers=system["hcoord"],json={
        "name":"New","surname":"User","email":"x@example.com","password":PW,"role":"driver"
    }).status_code==403
    assert a.post("/admin/users",headers=system["ha"],json={
        "name":"New","surname":"User","email":"x@example.com","password":PW,"role":"owner"
    }).status_code==422
    assert a.post("/admin/jobs",headers=system["ha"],json={"input_file_path":"/tmp/secret"}).status_code==405

def test_complete_work_order_flow_and_history(system):
    s=system;a=s["a"];hc=s["hc"];hd=s["hd"];ha=s["ha"];hq=s["hcoord"]
    order=create_order(a,hc,service_minutes=45,priority=3,scheduled_start="2027-01-02T09:00:00+01:00",
                       scheduled_end="2027-01-02T11:00:00+01:00")
    rid=order["id"]
    assert order["customer_id"]==s["customer"]["id"]
    assert order["organization_id"]==s["alice"]["organization_id"]
    # Foreign company has neither listing nor assignment/status/history access.
    assert rid not in [r["id"] for r in a.get("/admin/requests",headers=s["hb"]).json()]
    assert a.patch(f"/admin/requests/{rid}/assign",headers=s["hb"],json={"driver_id":s["bdriver"]["id"]}).status_code==404
    assert a.patch(f"/admin/requests/{rid}/assign",headers=ha,json={"driver_id":s["bdriver"]["id"]}).status_code==404
    assert a.patch(f"/admin/requests/{rid}/assign",headers=hq,json={"driver_id":s["driver"]["id"]}).status_code==200
    assert rid in [r["id"] for r in a.get("/requests/assigned",headers=hd).json()]
    assert rid not in [r["id"] for r in a.get("/requests/assigned",headers=s["hbd"]).json()]
    assert a.get(f"/requests/{rid}/history",headers=s["hbc"]).status_code==404
    assert a.patch(f"/requests/{rid}/status",headers=hd,json={"status":"completed"}).status_code==409
    assert a.patch(f"/requests/{rid}/status",headers=hd,json={"status":"in_progress"}).status_code==200
    assert a.patch(f"/requests/{rid}/status",headers=hc,json={"status":"cancelled"}).status_code==409
    assert a.patch(f"/requests/{rid}/status",headers=hd,json={"status":"completed"}).status_code==200
    assert a.get(f"/requests/{rid}/history",headers=hc).json()[-1]["status"]=="completed"
    states=[e["status"] for e in a.get(f"/requests/{rid}/history",headers=ha).json()]
    assert states==["to do","assigned","in_progress","completed"]
    assert a.delete(f"/admin/requests/{rid}",headers=ha).status_code==409

def test_coordinator_can_create_for_customer_or_point_and_cancel(system):
    s=system;a=s["a"]
    order=create_order(a,s["hcoord"],customer_id=s["customer"]["id"])
    assert order["customer_id"]==s["customer"]["id"]
    assert order["id"] in [r["id"] for r in a.get("/requests/mine",headers=s["hc"]).json()]
    point=create_order(a,s["hcoord"])
    assert point["customer_id"] is None
    assert a.delete(f"/admin/requests/{point['id']}",headers=s["hcoord"]).status_code==204
    assert any(r["id"]==point["id"] and r["status"]=="cancelled" for r in a.get("/admin/requests",headers=s["ha"]).json())
    assert a.post("/requests",headers=s["hcoord"],json={"title":"X","location":"X","customer_id":s["bclient"]["id"]}).status_code==404
    assert a.post("/requests",headers=s["hc"],json={"title":"X","location":"X","customer_id":s["bclient"]["id"]}).status_code==403

@pytest.mark.parametrize("payload",[
    {"title":" ","location":"X"},
    {"title":"X","location":" "},
    {"title":"X","location":"X","service_minutes":0},
    {"title":"X","location":"X","scheduled_start":"2027-01-02T10:00:00","scheduled_end":"2027-01-02T11:00:00"},
    {"title":"X","location":"X","scheduled_start":"2027-01-02T10:00:00Z"},
    {"title":"X","location":"X","organization_id":str(uuid.uuid4())},
])
def test_bad_request_fields(system,payload):
    assert system["a"].post("/requests",headers=system["hc"],json=payload).status_code==422

def test_legacy_rows_quarantined(system):
    s=system
    with session_factory(s["engine"])() as db:
        old=User(name="Old",surname="Test",email="legacy@example.com",password=password_hash(PW),role="admin")
        db.add(old);db.flush()
        req=Request(title="Legacy",location="PRIVATE historical",user_id=old.id,status="to do")
        db.add(req);db.flush();rid=str(req.id);db.commit()
    assert s["a"].post("/token",data={"username":"legacy@example.com","password":PW}).status_code==403
    assert rid not in [r["id"] for r in s["a"].get("/admin/requests",headers=s["ha"]).json()]

def test_upload_requires_auth_and_limits(system):
    s=system;u=s["u"]
    data={"file":("a.csv",b"Address\nA Street\nB Street\n","text/csv")}
    assert u.post("/api/v1/upload",files=data).status_code==401
    assert u.post("/api/v1/upload",files=data,headers=s["hc"]).status_code==403
    assert u.post("/api/v1/upload",files={"file":("x.csv",b"","text/csv")},headers=s["hd"]).status_code==422
    assert u.post("/api/v1/upload",files={"file":("x.csv",b"x"*1_000_001,"text/csv")},headers=s["hd"]).status_code==413
    assert u.post("/api/v1/upload",files={"file":("x.txt",b"a","text/plain")},headers=s["hd"]).status_code==415
    r=u.post("/api/v1/upload",files={"file":("../../anything.csv",b"A\nB\nC\n","text/csv")},headers=s["hd"])
    assert r.status_code==201,r.text
    job_id=uuid.UUID(r.json()["job_id"]);assert s["queued"][-1]==job_id
    assert (s["root"]/f"{job_id}.csv").is_file()
    assert s["r"].get(f"/api/v1/results/{job_id}").status_code==401
    assert s["r"].get(f"/api/v1/results/{job_id}",headers=s["hbd"]).status_code==404
    assert s["r"].get(f"/api/v1/results/{job_id}",headers=s["hc"]).status_code==404
    assert s["r"].get(f"/api/v1/results/{job_id}",headers=s["ha"]).status_code==200
    assert s["r"].get(f"/api/v1/results/{job_id}",headers=s["hd"]).json()["status"]=="PENDING"
    # Worker receives the canonical job ID; actual external APIs are mocked.
    def geocode(address):return None if address=="B" else (51.1,17.1)
    def optimize(jid,stops):return {"optimizedOrder":[1,0],"summary":{"travelTimeInSeconds":60},"geometry":[{"latitude":51.1,"longitude":17.1}]}
    assert worker.process_job(job_id,session_factory(s["engine"]),root=s["root"],geocode=geocode,optimize=optimize)
    result=s["r"].get(f"/api/v1/results/{job_id}",headers=s["hd"]).json()
    assert result["status"]=="COMPLETED"
    assert result["result"]["optimization_result"]["optimizedOrder"]==[2,0]
    assert not worker.process_job(job_id,session_factory(s["engine"]),root=s["root"],geocode=geocode,optimize=optimize)

def test_token_rotation_and_invalid_claims(system):
    s=system;a=s["a"]
    h=login(a,"coord-a@example.com")
    assert a.post("/me/password",headers=h,json={"old_password":PW,"new_password":"New strong password 2027"}).status_code==200
    assert a.get("/me",headers=h).status_code==401
    updated=login(a,"coord-a@example.com","New strong password 2027")
    assert a.get("/me",headers=updated).status_code==200
    claims={"sub":str(s["alice"]["id"]),"org":s["bob"]["organization_id"],"ver":0,
            "iat":datetime.now(timezone.utc),"exp":datetime.now(timezone.utc)+timedelta(minutes=1),"iss":ISSUER,"aud":AUDIENCE}
    forged=jwt.encode(claims,os.environ["JWT_SECRET"],algorithm="HS256")
    assert a.get("/me",headers={"Authorization":"Bearer "+forged}).status_code==401

def test_online_pilot_disables_public_signup(system,monkeypatch):
    monkeypatch.setenv("ALLOW_PUBLIC_SIGNUP","false")
    r=system["a"].post("/register",json={"name":"Test","surname":"User","email":"new@example.com",
                  "password":PW,"organization_name":"Another org"})
    assert r.status_code==403

def test_missing_secret_refuses_start(monkeypatch,system):
    monkeypatch.delenv("JWT_SECRET",raising=False)
    with pytest.raises(RuntimeError,match="JWT_SECRET"):
        auth.build_app(system["engine"])

def test_private_addresses_and_exports(system):
    s=system;a=s["a"]
    row=create_order(a,s["hbc"],description="TEST-PRIVATE-COMPANY-B")
    assert a.patch(f"/admin/requests/{row['id']}/assign",headers=s["hb"],
                   json={"driver_id":s["bdriver"]["id"]}).status_code==200
    assert a.get("/admin/requests/export",headers=s["ha"]).status_code==200
    assert all(r["id"]!=row["id"] for r in a.get("/admin/requests",headers=s["ha"]).json())
    views=a.get("/requests/mine",headers=s["hbc"]).json()
    assert next(r for r in views if r["id"]==row["id"])["courier_number"] is None

def test_dispatch_filters_and_summary(system):
    s=system;a=s["a"];ha=s["ha"]
    late=create_order(a,ha,title="Dyspozytornia późna",location="Ul. Test 80%",priority=3,service_minutes=60,
                      scheduled_start="2027-03-08T15:00:00+01:00",scheduled_end="2027-03-08T16:30:00+01:00")
    early=create_order(a,ha,title="Dyspozytornia rano",location="Ul. Test 80X",service_minutes=20,
                       scheduled_start="2027-03-08T08:30:00+01:00",scheduled_end="2027-03-08T09:30:00+01:00")
    outside=create_order(a,ha,title="Dyspozytornia noc",scheduled_start="2027-03-07T22:00:00+01:00",
                         scheduled_end="2027-03-08T00:00:00+01:00")
    pending=create_order(a,ha,title="Dyspozytornia bez terminu")
    foreign=create_order(a,s["hb"],title="Dyspozytornia obca",scheduled_start="2027-03-08T10:00:00+01:00",
                         scheduled_end="2027-03-08T11:00:00+01:00")
    assert a.patch(f"/admin/requests/{late['id']}/assign",headers=ha,json={"driver_id":s["driver"]["id"]}).status_code==200
    params={"start":"2027-03-08T00:00:00+01:00","end":"2027-03-09T00:00:00+01:00","sort":"schedule","search":"Dyspozytornia"}
    got=a.get("/admin/requests",headers=ha,params=params)
    assert got.status_code==200,got.text
    assert [r["id"] for r in got.json()]==[early["id"],late["id"]]
    assert [r["id"] for r in a.get("/admin/requests",headers=ha,params={**params,"driver_id":s["driver"]["id"]}).json()]==[late["id"]]
    assert [r["id"] for r in a.get("/admin/requests",headers=ha,params={**params,"unassigned":True}).json()]==[early["id"]]
    assert [r["id"] for r in a.get("/admin/requests",headers=ha,params={"search":"80%","status":"active"}).json()]==[late["id"]]
    assert [r["id"] for r in a.get("/admin/requests",headers=ha,params={"search":"Dyspozytornia","unscheduled":True}).json()]==[pending["id"]]
    for key in ["start","end"]:
        assert a.get("/admin/requests",headers=ha,params={key:params[key]}).status_code==422
    assert a.get("/admin/requests",headers=ha,params={**params,"unscheduled":True}).status_code==422
    assert a.get("/admin/requests",headers=ha,params={**params,"driver_id":s["bdriver"]["id"]}).status_code==404
    assert a.get("/admin/requests",headers=ha,params={**params,"driver_id":s["driver"]["id"],"unassigned":True}).status_code==422
    stats=a.get("/admin/dispatch",headers=ha,params=params).json()
    assert stats["counts"]=={"assigned":1,"to do":1}
    assert stats["unassigned"]=={"visits":1,"service_minutes":20}
    assert next(u for u in stats["drivers"] if u["id"]==s["driver"]["id"])["service_minutes"]==60
    assert all(u["id"]!=s["bdriver"]["id"] for u in stats["drivers"])
    assert a.get("/admin/dispatch",headers=s["hd"]).status_code==403
    assert a.get("/admin/dispatch",headers=s["hc"]).status_code==403
    export=a.get("/requests/assigned/export",headers=s["hd"],params=params)
    assert export.status_code==200 and "80%" in export.text and "80X" not in export.text
    assert foreign["id"] not in [r["id"] for r in got.json()]

def test_bulk_assign_atomic_release_and_idempotency(system):
    s=system;a=s["a"];ha=s["ha"];hd=s["hd"]
    orders=[create_order(a,s["hc"],title="Masowy "+str(n)) for n in range(2)]
    ids=[r["id"] for r in orders]
    foreign=create_order(a,s["hb"],title="Druga firma")
    endpoint="/admin/requests/bulk-assign"
    def assign(headers,request_ids,driver_id):
        return a.post(endpoint,headers=headers,json={"request_ids":request_ids,"driver_id":driver_id})
    assert assign(s["hc"],ids,s["driver"]["id"]).status_code==403
    assert assign(ha,ids+[foreign["id"]],s["driver"]["id"]).status_code==404
    assert assign(ha,ids,s["bdriver"]["id"]).status_code==404
    assert assign(ha,[ids[0],ids[0]],s["driver"]["id"]).status_code==422
    assert assign(ha,ids,s["driver"]["id"]).json()["updated"]==2
    assert assign(ha,ids,s["driver"]["id"]).json()["updated"]==0
    assert len(a.get(f"/requests/{ids[0]}/history",headers=ha).json())==2
    assert a.patch(f"/requests/{ids[1]}/status",headers=hd,json={"status":"in_progress"}).status_code==200
    assert assign(ha,ids,None).status_code==409
    active={r["id"] for r in a.get("/requests/assigned",headers=hd).json()}
    assert set(ids)<=active
    assert assign(ha,[ids[0]],None).json()["updated"]==1
    assert ids[0] not in {r["id"] for r in a.get("/requests/assigned",headers=hd).json()}
    customer_history=a.get(f"/requests/{ids[0]}/history",headers=s["hc"]).json()
    assert [e["action"] for e in customer_history]==["created","assigned","unassigned"]
    assert all("details" not in e and "actor_id" not in e for e in customer_history)
    assert a.get(f"/requests/{ids[0]}/history",headers=ha).json()[-1]["details"]["to_driver_id"] is None

def test_reschedule_history_and_access(system):
    s=system;a=s["a"];ha=s["ha"]
    r=create_order(a,s["hc"],title="Przeplanowana wizyta")
    path=f"/admin/requests/{r['id']}/schedule"
    body={"scheduled_start":"2027-03-09T12:00:00+01:00","scheduled_end":"2027-03-09T14:00:00+01:00","priority":3,"service_minutes":90}
    assert a.patch(path,headers=s["hb"],json=body).status_code==404
    assert a.patch(path,headers=s["hc"],json=body).status_code==403
    assert a.patch(path,headers=ha,json={**body,"scheduled_end":None}).status_code==422
    res=a.patch(path,headers=ha,json=body)
    assert res.status_code==200,res.text
    assert datetime.fromisoformat(res.json()["scheduled_start"])==datetime(2027,3,9,11,tzinfo=timezone.utc)
    assert a.patch(path,headers=ha,json=body).status_code==200
    history=a.get(f"/requests/{r['id']}/history",headers=ha).json()
    assert len(history)==2
    assert history[-1]["action"]=="rescheduled" and history[-1]["details"]["after"]["service_minutes"]==90
    client=a.get(f"/requests/{r['id']}/history",headers=s["hc"]).json()
    assert client[-1]["action"]=="rescheduled" and "details" not in client[-1]
    assert a.patch(f"/admin/requests/{r['id']}/assign",headers=ha,json={"driver_id":s["driver"]["id"]}).status_code==200
    assert a.patch(f"/requests/{r['id']}/status",headers=s["hd"],json={"status":"in_progress"}).status_code==200
    assert a.patch(path,headers=ha,json={**body,"priority":1}).status_code==409
