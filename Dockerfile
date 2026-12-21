FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Train the models at build time. Uses the synthetic demo data unless you
# add your own data/*.csv to the image (then change this line to --data data/yourfile.csv).
RUN python scripts/train_model.py --demo

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
# One worker keeps the in-memory model/rate-limit state simple; threads handle concurrency.
CMD gunicorn wsgi:app --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 4 --timeout 120
