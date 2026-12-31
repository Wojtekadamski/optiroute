FROM python:3.12-slim
WORKDIR /app
COPY shared/requirements.txt /app/shared-requirements.txt
COPY services/optimization-service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY shared/optiroute_core /app/optiroute_core
COPY services/optimization-service/app /app/app
CMD ["python", "-m", "app.main"]
