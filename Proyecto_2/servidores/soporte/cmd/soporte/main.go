package main

import (
	"bufio"
	"context"
	"fmt"
	"log"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	"robotin/soporte/internal/autenticacion"
	"robotin/soporte/internal/indice"
	"robotin/soporte/internal/servidor"
)

func main() {
	cargarEnv(".env")

	servicio := nuevoServicio()
	if len(os.Args) > 1 {
		if os.Args[1] != "reindexar" {
			log.Fatalf("comando desconocido %q; use: soporte [reindexar]", os.Args[1])
		}
		meta, err := servicio.Indice.Reindexar(context.Background())
		if err != nil {
			log.Fatalf("no se pudo reindexar: %v", err)
		}
		fmt.Printf("Índice listo: %d productos y %d fragmentos con el modelo %s\n", meta.Productos, meta.Fragmentos, meta.Modelo)
		return
	}

	secreto := []byte(requerida("JWT_SECRETO"))
	if len(secreto) < autenticacion.LargoMinSecreto {
		log.Fatal("JWT_SECRETO debe tener al menos 32 caracteres")
	}

	if !servicio.Indice.Listo() {
		log.Print("no hay índice del catálogo actual; se construye ahora")
		if _, err := servicio.Indice.Reindexar(context.Background()); err != nil {
			log.Printf("no se pudo construir el índice: %v. Ejecute «soporte reindexar» cuando Ollama esté disponible", err)
		}
	}

	protegido := servicio.Manejador(secreto)

	mux := http.NewServeMux()
	mux.Handle("/mcp", registrar(protegido))

	puerto := valor("PUERTO", "8002")
	srv := &http.Server{Addr: ":" + puerto, Handler: mux, ReadHeaderTimeout: 10 * time.Second}
	log.Printf("Servidor MCP de Soporte en http://localhost:%s/mcp", puerto)
	log.Fatal(srv.ListenAndServe())
}

func nuevoServicio() *servidor.Servicio {
	modelo := valor("MODELO_EMBEDDINGS", "nomic-embed-text")
	embedder := indice.NuevoOllama(valor("OLLAMA_BASE_URL", "http://localhost:11434"), modelo)
	idx, err := indice.Abrir(valor("CATALOGO_DIR", "catalogo"), valor("INDICE_DIR", "indice_vectorial"), embedder, modelo)
	if err != nil {
		log.Fatalf("no se pudo abrir el índice: %v", err)
	}
	umbral := leerUmbral("UMBRAL_SIMILITUD", valor("UMBRAL_SIMILITUD", "0.6"))
	umbralPoliticas := leerUmbral("UMBRAL_POLITICAS", valor("UMBRAL_POLITICAS", "0.66"))
	return &servidor.Servicio{Indice: idx, Umbral: umbral, UmbralPoliticas: umbralPoliticas}
}

func leerUmbral(nombre, texto string) float32 {
	n, err := strconv.ParseFloat(texto, 32)
	if err != nil || n <= 0 || n >= 1 {
		log.Fatalf("%s debe ser un número entre 0 y 1", nombre)
	}
	return float32(n)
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
		linea := strings.TrimSpace(s.Text())
		if linea == "" || strings.HasPrefix(linea, "#") {
			continue
		}
		if k, v, ok := strings.Cut(linea, "="); ok && os.Getenv(strings.TrimSpace(k)) == "" {
			os.Setenv(strings.TrimSpace(k), strings.TrimSpace(v))
		}
	}
}
