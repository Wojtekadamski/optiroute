"""Worker: only scoped jobs and bounded canonical inputs."""
import csv
import logging
import os
from pathlib import Path
import uuid
import pika
from sqlalchemy import select
from optiroute_core.config import broker_url
from optiroute_core.models import Job, open_engine, session_factory
from .geocoder import geocode_address
from .optimizer import optimize_route_with_tomtom

logger=logging.getLogger(__name__)

def process_job(job_id, sessions, *, root=None, geocode=geocode_address, optimize=optimize_route_with_tomtom):
    root=Path(root or os.environ.get("UPLOAD_ROOT","/app/shared/uploads")).resolve()
    with sessions() as db:
        job=db.scalar(select(Job).where(Job.id==job_id).with_for_update())
        if not job or job.status!="PENDING" or not job.organization_id or not job.owner_user_id:
            return False # duplicate/legacy/unknown jobs never read or process data
        job.status="PROCESSING";db.commit()
        try:
            expected=root/f"{job_id}.csv"
            if not job.input_file_path or Path(job.input_file_path).resolve()!=expected or expected.is_symlink():
                raise ValueError("Invalid job input")
            if expected.stat().st_size>1_000_000:raise ValueError("Oversized input")
            with expected.open(encoding="utf-8",newline="") as file:
                rows=list(csv.reader(file,strict=True))
            if not 1<=len(rows)<=100 or any(len(row)!=1 or not row[0] or len(row[0])>500 for row in rows):
                raise ValueError("Invalid job data")
            stops=[]
            for row in rows:
                address=row[0]
                coords=geocode(address)
                stops.append({"address":address,"lat":coords[0],"lon":coords[1]} if coords else
                             {"address":address,"error":"Nie znaleziono współrzędnych"})
            valid_indices=[i for i,stop in enumerate(stops) if "error" not in stop]
            if len(valid_indices)<2:
                job.status="FAILED"
                job.result={"error":"Za mało poprawnych punktów do optymalizacji", "geocoding_summary":stops}
            else:
                result=optimize(str(job_id),[stops[i] for i in valid_indices])
                order=result.get("optimizedOrder") if isinstance(result,dict) else None
                if not isinstance(order,list) or any(type(i) is not int for i in order) or sorted(order)!=list(range(len(valid_indices))):
                    raise ValueError("Invalid optimization order")
                if not result.get("summary") or not result.get("geometry"):
                    raise ValueError("Incomplete route")
                # Provider indices refer to the filtered list, while UI receives
                # all geocoded rows. Preserve that exact mapping.
                result={**result,"optimizedOrder":[valid_indices[i] for i in order]}
                job.status="COMPLETED"
                job.result={"message":"Optymalizacja zakończona","geocoding_summary":stops,"optimization_result":result}
            db.commit()
            return job.status=="COMPLETED"
        except Exception:
            db.rollback()
            job=db.get(Job,job_id)
            if job:
                job.status="FAILED"
                job.result={"error":"Nie udało się przeliczyć trasy. Sprawdź adresy i dostępność dostawcy."}
                db.commit()
            # Do not log addresses, credentials or provider exception URLs.
            logger.warning("Route job failed (%s)",job_id)
            return False

def main():
    logging.basicConfig(level=logging.INFO)
    sessions=session_factory(open_engine())
    connection=pika.BlockingConnection(pika.URLParameters(broker_url()))
    channel=connection.channel();channel.queue_declare(queue="job_queue",durable=True)
    channel.basic_qos(prefetch_count=1)
    def callback(ch,method,properties,body):
        try: job_id=uuid.UUID(body.decode())
        except (ValueError,UnicodeError):
            ch.basic_ack(delivery_tag=method.delivery_tag);return
        try:process_job(job_id,sessions)
        except Exception:
            # Temporary DB errors are retried by broker. Durable recovery and
            # dead-letter reconciliation remain next-phase work.
            ch.basic_nack(delivery_tag=method.delivery_tag,requeue=True);return
        ch.basic_ack(delivery_tag=method.delivery_tag)
    channel.basic_consume(queue="job_queue",on_message_callback=callback)
    try:channel.start_consuming()
    finally:connection.close()

if __name__=="__main__":main()
