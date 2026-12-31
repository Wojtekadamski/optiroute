"""Additive PostgreSQL migration. Existing unscoped rows stay quarantined.

One migration process runs before APIs/workers. No inference of existing tenants.
"""
from sqlalchemy import inspect, text
from .models import Base, open_engine

ADDITIONS = {
    "users": {
        "organization_id": "UUID REFERENCES organizations(id)",
        "token_version": "INTEGER NOT NULL DEFAULT 0",
    },
    "requests": {
        "organization_id": "UUID REFERENCES organizations(id)",
        "customer_id": "INTEGER REFERENCES users(id)",
        "assigned_driver_id": "INTEGER REFERENCES users(id)",
        "scheduled_start": "TIMESTAMPTZ",
        "scheduled_end": "TIMESTAMPTZ",
        "service_minutes": "INTEGER NOT NULL DEFAULT 30",
        "priority": "INTEGER NOT NULL DEFAULT 2",
    },
    "request_events": {
        "action": "VARCHAR(32) NOT NULL DEFAULT 'status'",
        "details": "JSON",
    },
    "jobs": {
        "organization_id": "UUID REFERENCES organizations(id)",
        "owner_user_id": "INTEGER REFERENCES users(id)",
    },
}

def migrate(engine):
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            # Serialize concurrent startup/migration attempts.
            conn.execute(text("SELECT pg_advisory_xact_lock(724392116)"))
        Base.metadata.create_all(conn)
        for table, fields in ADDITIONS.items():
            existing = {c["name"] for c in inspect(conn).get_columns(table)}
            for name, definition in fields.items():
                if name not in existing:
                    if conn.dialect.name != "postgresql":
                        raise RuntimeError("Legacy migration needs PostgreSQL; do not overwrite existing data")
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
        for table, cols in {"users":["organization_id"], "requests":["organization_id"],
                            "jobs":["organization_id","owner_user_id"]}.items():
            for col in cols:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_{col} ON {table} ({col})"))

if __name__ == "__main__":
    migrate(open_engine())
    print("OptiRoute schema ready; unassigned legacy records remain isolated.")
