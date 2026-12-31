"""Generate a fresh local-only .env without printing secrets or overwriting one."""
from pathlib import Path
import os
import secrets
pg=secrets.token_hex(24)
mq=secrets.token_hex(24)
jwt=secrets.token_hex(32)
path=Path(__file__).resolve().parents[1]/".env"
try:
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
except FileExistsError:
    raise SystemExit(".env already exists; left unchanged")
with os.fdopen(fd,"w",encoding="utf-8") as file:
    file.write(f"POSTGRES_PASSWORD={pg}\nRABBITMQ_PASSWORD={mq}\nJWT_SECRET={jwt}\n"
               f"DATABASE_URL=postgresql://optiroute:{pg}@postgres:5432/optiroute\n"
               f"RABBITMQ_URL=amqp://optiroute:{mq}@rabbitmq:5672/\n"
               "GEOCODER_BASE_URL=\nTOMTOM_API_KEY=\nOPENWEATHERMAP_API_KEY=\n")
print("Local .env created. Keep it private; provider credentials remain unset.")
