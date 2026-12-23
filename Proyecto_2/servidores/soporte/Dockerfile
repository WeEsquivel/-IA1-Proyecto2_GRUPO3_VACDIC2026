FROM golang:1.25-alpine AS compilar
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY cmd ./cmd
COPY internal ./internal
RUN CGO_ENABLED=0 go build -o /soporte ./cmd/soporte

FROM alpine:3.22
RUN adduser -D -u 10001 app && mkdir -p /app/catalogo /app/indice_vectorial && chown -R app /app
WORKDIR /app
COPY --from=compilar /soporte /usr/local/bin/soporte
USER app
ENV PUERTO=8002
EXPOSE 8002
CMD ["soporte"]
