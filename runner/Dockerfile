ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim
ENV PATH=/opt/venv/bin:$PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
COPY backend/fixture-requirements.txt /opt/requirements.txt
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /opt/requirements.txt
COPY backend/refyn/_fixture_probe.py backend/refyn/_coverage_report.py runner/entry.py /opt/
USER 65534:65534
ENTRYPOINT ["/opt/venv/bin/python","-I","/opt/entry.py"]
