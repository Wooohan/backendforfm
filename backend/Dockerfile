FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update -y && apt-get install -y libpq5 && apt-get clean

# Install poetry
RUN pip install poetry && poetry config virtualenvs.in-project true

# Copy dependency files
COPY pyproject.toml poetry.lock* ./
RUN poetry install --no-root

# Copy application
COPY . .

EXPOSE 8000

CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
