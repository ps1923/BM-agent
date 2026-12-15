FROM docker:27-cli AS cli
FROM python:3.12-slim
COPY --from=cli /usr/local/bin/docker /usr/local/bin/docker
WORKDIR /app
COPY judge/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY judge /app/judge
CMD ["python", "-m", "judge.worker"]

