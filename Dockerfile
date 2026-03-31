FROM python:3.14-slim

ENV TZ="Europe/Moscow"

WORKDIR /bot

COPY . .

RUN pip install -r requirements.txt

CMD ["python", "./main.py"]