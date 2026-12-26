FROM golang:1.25-alpine AS compilar
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY cmd ./cmd
COPY internal ./internal
RUN CGO_ENABLED=0 go build -o /base-datos ./cmd/base-datos

FROM alpine:3.22
RUN adduser -D -u 10001 app
WORKDIR /app
COPY --from=compilar /base-datos /usr/local/bin/base-datos
USER app
ENV PUERTO=8004
EXPOSE 8004
CMD ["base-datos"]
