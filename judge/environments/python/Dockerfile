FROM python:3.12-slim
WORKDIR /opt/lab
COPY runner.py /opt/lab/runner.py
USER 65534:65534
ENTRYPOINT ["python", "-I", "-B", "/opt/lab/runner.py"]

