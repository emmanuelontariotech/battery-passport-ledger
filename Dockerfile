FROM python:3.12-slim

WORKDIR /code
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
ENV PYTHONDONTWRITEBYTECODE=1
EXPOSE 3000

CMD ["waitress-serve", "--listen=0.0.0.0:3000", "run:app"]
