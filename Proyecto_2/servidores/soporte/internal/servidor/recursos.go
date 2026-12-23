package servidor

import (
	"context"
	"strings"

	"github.com/modelcontextprotocol/go-sdk/mcp"

	"robotin/soporte/internal/catalogo"
)

const prefijoDocumento = "soporte://documentos/"

func (s *Servicio) recursos(srv *mcp.Server) {
	srv.AddResource(&mcp.Resource{
		URI: "soporte://indice", Name: "indice", MIMEType: "application/json",
		Description: "Estado del índice vectorial: modelo, fecha de construcción y cantidad de fragmentos",
	}, func(_ context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
		estado := map[string]any{"listo": s.Indice.Listo(), "umbral_similitud": s.Umbral, "umbral_politicas": s.UmbralPoliticas}
		if m := s.Indice.Meta(); m != nil {
			estado["indice"] = m
		}
		return recurso(req.Params.URI, "application/json", texto(estado)), nil
	})

	srv.AddResource(&mcp.Resource{
		URI: "soporte://documentos", Name: "documentos", MIMEType: "application/json",
		Description: "Documentos que alimentan las respuestas: el catálogo y las políticas",
	}, func(_ context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
		return recurso(req.Params.URI, "application/json", texto(s.Indice.Contenido().Documentos)), nil
	})

	srv.AddResourceTemplate(&mcp.ResourceTemplate{
		URITemplate: prefijoDocumento + "{id}", Name: "documento", MIMEType: "text/markdown",
		Description: "Contenido de un documento; el catálogo se entrega como lista de filas",
	}, func(_ context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
		uri := req.Params.URI
		id := strings.TrimPrefix(uri, prefijoDocumento)
		contenido := s.Indice.Contenido()
		if id == strings.TrimSuffix(catalogo.NombreCatalogo, ".csv") {
			return recurso(uri, "application/json", texto(contenido.Productos)), nil
		}
		for _, d := range contenido.Documentos {
			if d.ID == id && d.Tipo == "politica" {
				return recurso(uri, "text/markdown", d.Texto), nil
			}
		}
		return nil, mcp.ResourceNotFoundError(uri)
	})
}

func recurso(uri, tipo, cuerpo string) *mcp.ReadResourceResult {
	return &mcp.ReadResourceResult{Contents: []*mcp.ResourceContents{{URI: uri, MIMEType: tipo, Text: cuerpo}}}
}
