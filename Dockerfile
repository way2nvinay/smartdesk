FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    DATA_DIR=/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY kb ./kb

EXPOSE 8501

# Rebuild the knowledge-base index at start-up, then serve the chat UI.
CMD ["sh", "-c", "python -m smartdesk.ingest && streamlit run src/smartdesk/app.py --server.port=8501 --server.address=0.0.0.0 --server.headless=true"]
