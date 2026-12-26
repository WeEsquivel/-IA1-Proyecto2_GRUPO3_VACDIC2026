package servidor

import (
	"context"
	"errors"
	"net/url"
	"strings"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const prefijoVista = "bd://vistas/"

func (s *Servicio) recursos(srv *mcp.Server, pool *pgxpool.Pool) {
	srv.AddResource(&mcp.Resource{
		URI:         "bd://vistas",
		Name:        "vistas",
		MIMEType:    "application/json",
		Description: "Vistas y tablas de los esquemas vistas y farmacia que este rol puede consultar.",
	}, func(ctx context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
		v, err := listarVistas(ctx, pool)
		if err != nil {
			return nil, err
		}
		return recurso(req.Params.URI, v), nil
	})

	srv.AddResourceTemplate(&mcp.ResourceTemplate{
		URITemplate: prefijoVista + "{nombre}",
		Name:        "vista",
		MIMEType:    "application/json",
		Description: "Columnas, tipos y nulabilidad de una vista o tabla permitida para este rol.",
	}, func(ctx context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
		uri := req.Params.URI
		if !strings.HasPrefix(uri, prefijoVista) {
			return nil, mcp.ResourceNotFoundError(uri)
		}
		nombreCrudo := strings.TrimPrefix(uri, prefijoVista)
		nombre, err := url.PathUnescape(nombreCrudo)
		if err != nil {
			return nil, mcp.ResourceNotFoundError(uri)
		}
		v, err := describirVista(ctx, pool, nombre)
		if err != nil {
			var e *errorTool
			if errors.As(err, &e) && (e.Codigo == "NO_ENCONTRADO" || e.Codigo == "ARGUMENTO_INVALIDO" || e.Codigo == "PERMISO_DENEGADO") {
				return nil, mcp.ResourceNotFoundError(uri)
			}
			return nil, err
		}
		return recurso(uri, v), nil
	})
}

func recurso(uri string, v any) *mcp.ReadResourceResult {
	return &mcp.ReadResourceResult{
		Contents: []*mcp.ResourceContents{{URI: uri, MIMEType: "application/json", Text: texto(v)}},
	}
}
