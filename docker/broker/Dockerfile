FROM eclipse-mosquitto:2.1.4-alpine@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4

COPY docker/broker/mosquitto.conf /mosquitto/config/mosquitto.conf
COPY docker/broker/entrypoint.sh /usr/local/bin/broker-entrypoint.sh

ENTRYPOINT ["/bin/sh", "/usr/local/bin/broker-entrypoint.sh"]
