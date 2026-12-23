FROM golang:1.23

ENV GOPROXY https://goproxy.cn,direct
WORKDIR $GOPATH/src/github.com/pre/pre-benchmark-service-go
COPY . $GOPATH/src/github.com/pre/pre-benchmark-service-go
RUN go build .

EXPOSE 8000
ENTRYPOINT ["./pre-benchmark-service-go"]