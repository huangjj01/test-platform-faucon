FROM golang:1.24 AS build

ENV GOPROXY=https://proxy.golang.org,direct
WORKDIR /src/benchmark-service
COPY vendor/benchmark-service/go.mod vendor/benchmark-service/go.sum ./
RUN go mod download
COPY vendor/benchmark-service/ ./
RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -o /out/kafka-job ./cmd/kafka-job

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/kafka-job /kafka-job
USER nonroot:nonroot
ENTRYPOINT ["/kafka-job"]
