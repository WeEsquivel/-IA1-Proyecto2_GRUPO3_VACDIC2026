package main

import (
	"context"
	"log"
	"net/http"
	"os"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type entradaHola struct {
	Nombre string `json:"nombre" jsonschema:"nombre de quien saluda"`
}

type salidaHola struct {
	Saludo string `json:"saludo"`
}

func hola(_ context.Context, _ *mcp.CallToolRequest, in entradaHola) (*mcp.CallToolResult, salidaHola, error) {
	nombre := in.Nombre
	if nombre == "" {
		nombre = "mundo"
	}
	return nil, salidaHola{Saludo: "Hola, " + nombre}, nil
}

func main() {
	servidor := mcp.NewServer(&mcp.Implementation{Name: "soporte", Version: "0.1.0"}, nil)
	mcp.AddTool(servidor, &mcp.Tool{Name: "hola", Description: "Devuelve un saludo"}, hola)

	manejador := mcp.NewStreamableHTTPHandler(
		func(*http.Request) *mcp.Server { return servidor },
		&mcp.StreamableHTTPOptions{JSONResponse: true},
	)

	mux := http.NewServeMux()
	mux.Handle("/mcp", manejador)

	puerto := os.Getenv("PUERTO")
	if puerto == "" {
		puerto = "8002"
	}
	srv := &http.Server{Addr: ":" + puerto, Handler: mux, ReadHeaderTimeout: 10 * time.Second}
	log.Printf("Servidor MCP de Soporte en http://localhost:%s/mcp", puerto)
	log.Fatal(srv.ListenAndServe())
}
