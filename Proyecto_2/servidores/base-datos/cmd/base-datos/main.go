package main

import (
"bufio"
"context"
"log"
"net/http"
"os"
"strings"
"time"

"robotin/base-datos/internal/autenticacion"
"robotin/base-datos/internal/bd"
"robotin/base-datos/internal/servidor"
)

func main() {
cargarEnv(".env")

secreto := []byte(requerida("JWT_SECRETO"))
if len(secreto) < autenticacion.LargoMinSecreto {
log.Fatalf("JWT_SECRETO debe tener al menos %d caracteres", autenticacion.LargoMinSecreto)
}

ctx := context.Background()
pools, err := bd.AbrirPools(ctx)
if err != nil {
log.Fatalf("no se pudo conectar a PostgreSQL: %v", err)
}
defer bd.CerrarPools(pools)

servicio := &servidor.Servicio{Pools: pools}
protegido := servicio.Manejador(secreto)

mux := http.NewServeMux()
mux.Handle("/mcp", registrar(protegido))

puerto := valor("PUERTO", "8004")
srv := &http.Server{Addr: ":" + puerto, Handler: mux, ReadHeaderTimeout: 10 * time.Second}
log.Printf("Servidor MCP de Base de datos en http://localhost:%s/mcp", puerto)
log.Fatal(srv.ListenAndServe())
}

func registrar(h http.Handler) http.Handler {
return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
rw := &respuesta{ResponseWriter: w, codigo: 200}
inicio := time.Now()
h.ServeHTTP(rw, r)
log.Printf("%s %s -> %d (%s)", r.Method, r.URL.Path, rw.codigo, time.Since(inicio).Round(time.Millisecond))
})
}

type respuesta struct {
http.ResponseWriter
codigo int
}

func (r *respuesta) WriteHeader(c int) { r.codigo = c; r.ResponseWriter.WriteHeader(c) }

func requerida(nombre string) string {
v := os.Getenv(nombre)
if v == "" {
log.Fatalf("falta la variable de entorno %s", nombre)
}
return v
}

func valor(nombre, porDefecto string) string {
if v := os.Getenv(nombre); v != "" {
return v
}
return porDefecto
}

func cargarEnv(archivo string) {
f, err := os.Open(archivo)
if err != nil {
return
}
defer f.Close()
s := bufio.NewScanner(f)
for s.Scan() {
linea := strings.TrimSpace(strings.TrimPrefix(s.Text(), "\uFEFF"))
if linea == "" || strings.HasPrefix(linea, "#") {
continue
}
if k, v, ok := strings.Cut(linea, "="); ok {
clave := strings.TrimSpace(k)
if os.Getenv(clave) == "" {
val := strings.Trim(strings.TrimSpace(v), "\"'")
os.Setenv(clave, val)
}
}
}
}
