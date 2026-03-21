FROM apache/airflow:3.0.6

ENV PYTHONUNBUFFERED=1 \
    AIRFLOW_HOME=/opt/airflow

USER root

RUN apt-get update \
  && apt-get install -y --no-install-recommends vim \
  && apt-get autoremove -yqq --purge \
  && apt-get clean \
  && rm -rf /var/lib/apt/lists/*


RUN mkdir -p /logs \
  && chown -R airflow: "${AIRFLOW_HOME}" /logs

USER airflow

RUN pip install --no-cache-dir -m requirements.txt

# Definir diretório de trabalho
WORKDIR /opt/airflow