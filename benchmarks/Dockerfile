ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim
RUN pip install --no-cache-dir pytest==8.3.5 pytest-cov==6.1.1 coverage==7.8.2
COPY probe.py /opt/probe.py
USER 65534:65534
ENTRYPOINT ["python","/opt/probe.py"]
