FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY templates templates
COPY server.py .
# Configure with environment variables (NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD, NEO4J_COMPOSITE_DB,
# ANTHROPIC_API_KEY, optional DEMO_AS_OF_DATE / BLOOM_URL). Chat history is held in memory, so one worker.
ENV PORT=8080
CMD exec gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 8 --timeout 300 server:app
