# One image, one Flask app (main.py): the landing page plus the Financial
# Services (financial_services) and Manufacturing (manufacturing) demos,
# merged in as Blueprints -- so the whole thing is reachable from one Cloud
# Run service on one address, as a single process.
FROM python:3.12-slim
WORKDIR /app

COPY requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY financial_services/requirements.txt financial_services/requirements.txt
RUN pip install --no-cache-dir -r financial_services/requirements.txt

COPY manufacturing/requirements.txt manufacturing/requirements.txt
RUN pip install --no-cache-dir -r manufacturing/requirements.txt

COPY financial_services financial_services
COPY manufacturing manufacturing
COPY templates templates
COPY main.py main.py

ENV PORT=8080
CMD exec gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 8 --timeout 300 main:app
