package servidor

import (
"context"
"strings"

"github.com/jackc/pgx/v5/pgxpool"
"github.com/modelcontextprotocol/go-sdk/mcp"
)

const prefijoVista = "bd://vistas/"

func (s *Servicio) recursos(srv *mcp.Server, pool *pgxpool.Pool) {
srv.AddResource(&mcp.Resource{
URI: "bd://vistas", Name: "vistas", MIMEType: "application/json",
Description: "Vistas y tablas que este rol puede consultar",
}, func(ctx context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
v, err := listarVistas(ctx, pool)
if err != nil {
return nil, err
}
return recurso(req.Params.URI, v), nil
})

srv.AddResourceTemplate(&mcp.ResourceTemplate{
URITemplate: prefijoVista + "{nombre}", Name: "vista", MIMEType: "application/json",
Description: "Columnas y tipos de una vista",
}, func(ctx context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
nombre := strings.TrimPrefix(req.Params.URI, prefijoVista)
v, err := describirVista(ctx, pool, nombre)
if err != nil {
return nil, mcp.ResourceNotFoundError(req.Params.URI)
}
return recurso(req.Params.URI, v), nil
})
}

func recurso(uri string, v any) *mcp.ReadResourceResult {
return &mcp.ReadResourceResult{
Contents: []*mcp.ResourceContents{{URI: uri, MIMEType: "application/json", Text: texto(v)}},
}
}
