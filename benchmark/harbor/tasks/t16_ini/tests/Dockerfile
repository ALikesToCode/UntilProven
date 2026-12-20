FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76
WORKDIR /app
COPY . /tests/
RUN chmod 700 /tests && chmod 600 /tests/* && chmod 700 /tests/test.sh
