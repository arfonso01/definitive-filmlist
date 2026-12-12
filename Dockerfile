# Backend RSS: sirve los 4 datasets como feeds y gestiona su scraping.
# Los datasets viven en un volumen editable (/data); la configuración va por
# variables de entorno (-e), el .env se lee de la raíz del repo.
FROM python:3.14-slim

WORKDIR /app

# Dependencias de runtime (pin-eadas en requirements.txt).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Backend (servicio + worker de scraping, por separado).
COPY app.py scraping.py ./

# Favicon servido en /favicon.ico.
COPY favicon.ico ./

# Originales de los datasets: se copiarán al volumen editable en el primer arranque.
COPY top1000/         /origen/top1000/
COPY top1000_series/  /origen/top1000_series/
COPY top100_current/  /origen/top100_current/
COPY best_por_anio/   /origen/best_por_anio/

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# DATA_DIR: donde se leen y escriben los datasets y el estado del scraping.
ENV DATA_DIR=/data
ENV PORT=8738
EXPOSE 8738

VOLUME /data

ENTRYPOINT ["/entrypoint.sh"]
