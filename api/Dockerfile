FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.115.12 uvicorn==0.34.2 psycopg[binary]==3.2.9 pyjwt[crypto]==2.10.1
COPY main.py .
USER 1000
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000"]
