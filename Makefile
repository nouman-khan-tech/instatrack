.PHONY: install test lint run check
install:
	python -m pip install -r requirements-dev.txt
test:
	python -m pytest -q
lint:
	python -m ruff check --isolated --select F,E9,I .
run:
	python -m streamlit run streamlit_app.py
check:
	python scripts/scheduled_check.py
