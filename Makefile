.PHONY: install ingest run test docker-build docker-run

install:
	pip install -r requirements.txt
	pip install -e .

ingest:
	python -m smartdesk.ingest

run:
	streamlit run src/smartdesk/app.py

test:
	pytest -q

docker-build:
	docker build -t smartdesk:latest .

docker-run:
	docker run --rm -p 8501:8501 --env-file .env -v "$(PWD)/data:/data" smartdesk:latest
