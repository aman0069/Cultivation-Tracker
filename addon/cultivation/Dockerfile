ARG BUILD_FROM
FROM ${BUILD_FROM}

WORKDIR /app
COPY data/schema.sql /app/schema.sql
COPY addon/cultivation/server.py /app/server.py
COPY addon/cultivation/run.sh /app/run.sh
RUN chmod a+x /app/run.sh

CMD ["/app/run.sh"]
