FROM python:3.12-slim
WORKDIR /app
COPY shared/requirements.txt /app/shared-requirements.txt
COPY services/results-service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY shared/optiroute_core /app/optiroute_core
COPY services/results-service/app /app/app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
