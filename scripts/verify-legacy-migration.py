"""CI-only PostgreSQL migration check in a random isolated schema."""
import uuid
from sqlalchemy import create_engine, text
from optiroute_core.config import database_url
from optiroute_core.migrate import migrate

url=database_url()
name="migration_test_"+uuid.uuid4().hex
base=create_engine(url)
with base.begin() as conn:conn.execute(text(f"CREATE SCHEMA {name}"))
test=create_engine(url,connect_args={"options":f"-csearch_path={name}"})
try:
    with test.begin() as conn:
        conn.execute(text("CREATE TABLE users (id SERIAL PRIMARY KEY,name VARCHAR,surname VARCHAR,email VARCHAR UNIQUE,password VARCHAR,role VARCHAR,created_at TIMESTAMPTZ)"))
        conn.execute(text("CREATE TABLE requests (id UUID PRIMARY KEY,title VARCHAR,description VARCHAR,location VARCHAR,status VARCHAR,courier_number VARCHAR,user_id INTEGER,created_at TIMESTAMPTZ)"))
        conn.execute(text("CREATE TABLE jobs (id UUID PRIMARY KEY,status VARCHAR,input_file_path VARCHAR,created_at TIMESTAMPTZ,result JSON)"))
        conn.execute(text("INSERT INTO users(name,surname,email,password,role) VALUES ('Old','Fixture','old@example.com','synthetic','admin')"))
        conn.execute(text("INSERT INTO requests(id,title,location,status,user_id) VALUES (:id,'Fixture','Synthetic', 'to do',1)"),{"id":uuid.uuid4()})
        conn.execute(text("INSERT INTO jobs(id,status,input_file_path) VALUES (:id,'PENDING','synthetic')"),{"id":uuid.uuid4()})
    migrate(test);migrate(test)
    with test.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users WHERE organization_id IS NULL"))==1
        assert conn.scalar(text("SELECT count(*) FROM requests WHERE organization_id IS NULL"))==1
        assert conn.scalar(text("SELECT count(*) FROM jobs WHERE organization_id IS NULL"))==1
        assert conn.scalar(text("SELECT count(*) FROM organizations"))==0
        assert conn.scalar(text("SELECT token_version FROM users"))==0
    # Recreate the prior version of the event table on this disposable CI schema.
    with test.begin() as conn:
        conn.execute(text("ALTER TABLE request_events DROP COLUMN action, DROP COLUMN details"))
    migrate(test);migrate(test)
    with test.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM information_schema.columns WHERE table_schema=:schema AND table_name='request_events' AND column_name IN ('action','details')"),{"schema":name})==2
    print("LEGACY_MIGRATION_QUARANTINE_PASS")
finally:
    test.dispose()
    with base.begin() as conn:conn.execute(text(f"DROP SCHEMA {name} CASCADE"))
    base.dispose()
