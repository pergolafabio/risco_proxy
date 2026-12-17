ARG BUILD_FROM
FROM $BUILD_FROM

RUN apk add --no-cache python3

WORKDIR /app
COPY proxy_addon.py /app/proxy_addon.py

CMD [ "python3", "-u", "/app/proxy_addon.py" ]
