FROM python:3.12-slim
WORKDIR /workspace
COPY workspace/ /workspace/
COPY bin/pay /usr/local/bin/pay
RUN chmod +x /usr/local/bin/pay && pay list >/dev/null && mkdir -p /workspace/submission
