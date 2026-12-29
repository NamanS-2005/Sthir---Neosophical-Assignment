FROM golang:1.26-alpine AS build
RUN CGO_ENABLED=0 GOBIN=/out go install -p=2 github.com/minio/minio@RELEASE.2025-10-15T17-29-55Z

FROM alpine:3.23
RUN addgroup -g 10002 storage && adduser -D -H -u 10002 -G storage storage \
    && mkdir -p /data && chown storage:storage /data
COPY --from=build /out/minio /usr/local/bin/minio
USER storage
EXPOSE 9000
ENTRYPOINT ["/usr/local/bin/minio"]
