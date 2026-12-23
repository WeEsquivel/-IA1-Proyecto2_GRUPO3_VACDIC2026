package servidor

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"strings"

	"github.com/modelcontextprotocol/go-sdk/auth"
	"github.com/modelcontextprotocol/go-sdk/mcp"

	"robotin/soporte/internal/autenticacion"
	"robotin/soporte/internal/catalogo"
	"robotin/soporte/internal/indice"
)

const (
	maxConsulta   = 200
	maxResultados = 10
	avisoSinDatos = "No lo sé: eso no aparece en el catálogo ni en los documentos de la farmacia."
)

type Servicio struct {
	Indice *indice.Indice
	// un umbral para productos y otro para políticas
	Umbral          float32
	UmbralPoliticas float32
}

type Fuente struct {
	Documento string `json:"documento"`
	Fila      int    `json:"fila,omitempty"`
	Seccion   string `json:"seccion,omitempty"`
}

type error_ struct {
	Codigo  string `json:"codigo"`
	Mensaje string `json:"mensaje"`
}

func fallo(codigo, mensaje string) *mcp.CallToolResult {
	e := error_{codigo, mensaje}
	return &mcp.CallToolResult{IsError: true, Content: []mcp.Content{&mcp.TextContent{Text: texto(e)}}, StructuredContent: e}
}

func exito(v any) *mcp.CallToolResult {
	return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: texto(v)}}, StructuredContent: v}
}

func texto(v any) string {
	var b strings.Builder
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	enc.SetIndent("", "  ")
	_ = enc.Encode(v)
	return b.String()
}

// los argumentos que rechaza el SDK también salen como JSON
func argumentosEnJSON(siguiente mcp.MethodHandler) mcp.MethodHandler {
	return func(ctx context.Context, metodo string, req mcp.Request) (mcp.Result, error) {
		res, err := siguiente(ctx, metodo, req)
		if r, ok := res.(*mcp.CallToolResult); ok && err == nil && r.IsError && r.StructuredContent == nil {
			return fallo("ARGUMENTO_INVALIDO", "Argumentos inválidos o faltantes. Revise el nombre y el tipo de cada uno."), nil
		}
		return res, err
	}
}

func bitacora(req *mcp.CallToolRequest, tool string) {
	if info := req.Extra.TokenInfo; info != nil {
		log.Printf("tool=%s sub=%s rol=%s", tool, info.UserID, autenticacion.RolDe(info))
	}
}

func consultaValida(s, nombre string) *mcp.CallToolResult {
	s = strings.TrimSpace(s)
	if s == "" {
		return fallo("ARGUMENTO_INVALIDO", nombre+" es obligatorio.")
	}
	if len([]rune(s)) > maxConsulta {
		return fallo("ARGUMENTO_INVALIDO", fmt.Sprintf("%s admite como máximo %d caracteres.", nombre, maxConsulta))
	}
	return nil
}

type entradaBuscar struct {
	Consulta string `json:"consulta" jsonschema:"producto, categoría o descripción que busca el cliente"`
	Limite   int    `json:"limite,omitempty" jsonschema:"máximo de resultados, por defecto 5"`
}

type entradaPrecio struct {
	Producto     string `json:"producto" jsonschema:"nombre del producto"`
	Presentacion string `json:"presentacion,omitempty" jsonschema:"presentación, por ejemplo tabletas 500 mg x 24"`
}

type entradaPolitica struct {
	Tema string `json:"tema" jsonschema:"tema de la pregunta: devoluciones, pagos, horarios, entregas, receta, lealtad"`
}

type entradaReindexar struct {
	Confirmar bool `json:"confirmar" jsonschema:"debe ser true; la operación reemplaza todo el índice"`
}

func (s *Servicio) Nuevo(rol string) *mcp.Server {
	srv := mcp.NewServer(&mcp.Implementation{Name: "robotin-soporte", Version: "1.0.0"},
		&mcp.ServerOptions{Instructions: "Productos, presentaciones, precios y políticas de la farmacia. Toda respuesta cita su fuente. Si el dato no está, responde que no lo sabes."})
	lectura := &mcp.ToolAnnotations{ReadOnlyHint: true, IdempotentHint: true}

	mcp.AddTool(srv, &mcp.Tool{
		Name:        "buscar_producto",
		Description: "Busca productos del catálogo por nombre, categoría o descripción. Cita la fila del catálogo.",
		Annotations: lectura,
	}, func(ctx context.Context, req *mcp.CallToolRequest, in entradaBuscar) (*mcp.CallToolResult, any, error) {
		bitacora(req, "buscar_producto")
		return s.buscarProducto(ctx, in), nil, nil
	})

	mcp.AddTool(srv, &mcp.Tool{
		Name:        "consultar_precio",
		Description: "Precio exacto de un producto y presentación. Solo responde con precios del catálogo; nunca aproxima.",
		Annotations: lectura,
	}, func(_ context.Context, req *mcp.CallToolRequest, in entradaPrecio) (*mcp.CallToolResult, any, error) {
		bitacora(req, "consultar_precio")
		return s.consultarPrecio(in), nil, nil
	})

	mcp.AddTool(srv, &mcp.Tool{
		Name:        "consultar_politica",
		Description: "Responde sobre devoluciones, pagos, horarios, entregas, venta con receta y lealtad con el texto de los documentos.",
		Annotations: lectura,
	}, func(ctx context.Context, req *mcp.CallToolRequest, in entradaPolitica) (*mcp.CallToolResult, any, error) {
		bitacora(req, "consultar_politica")
		return s.consultarPolitica(ctx, in), nil, nil
	})

	if rol == "gerente" {
		mcp.AddTool(srv, &mcp.Tool{
			Name:        "reindexar_catalogo",
			Description: "Vuelve a leer el catálogo y los documentos y reconstruye el índice. Modifica el índice: pide confirmación.",
			Annotations: &mcp.ToolAnnotations{ReadOnlyHint: false},
		}, func(ctx context.Context, req *mcp.CallToolRequest, in entradaReindexar) (*mcp.CallToolResult, any, error) {
			bitacora(req, "reindexar_catalogo")
			return s.reindexar(ctx, in), nil, nil
		})
	}

	srv.AddReceivingMiddleware(argumentosEnJSON)
	s.recursos(srv)
	s.prompts(srv)
	return srv
}

func (s *Servicio) buscarProducto(ctx context.Context, in entradaBuscar) *mcp.CallToolResult {
	if r := consultaValida(in.Consulta, "consulta"); r != nil {
		return r
	}
	limite := in.Limite
	if limite <= 0 {
		limite = 5
	}
	if limite > maxResultados {
		return fallo("ARGUMENTO_INVALIDO", fmt.Sprintf("limite no puede pasar de %d.", maxResultados))
	}

	productos := s.Indice.Contenido().Productos
	porFila := map[int]catalogo.Producto{}
	for _, p := range productos {
		porFila[p.Fila] = p
	}

	type resultado struct {
		catalogo.Producto
		Similitud float32 `json:"similitud,omitempty"`
		Fuente    Fuente  `json:"fuente"`
	}
	var salida []resultado
	vistos := map[int]bool{}
	agregar := func(p catalogo.Producto, sim float32) {
		if vistos[p.Fila] || len(salida) >= limite {
			return
		}
		vistos[p.Fila] = true
		salida = append(salida, resultado{Producto: p, Similitud: sim, Fuente: Fuente{Documento: catalogo.NombreCatalogo, Fila: p.Fila}})
	}

	for _, p := range catalogo.BuscarPorPalabras(productos, in.Consulta) {
		agregar(p, 0)
	}
	hallazgos, err := s.Indice.BuscarProductos(ctx, in.Consulta, limite)
	if err != nil && len(salida) == 0 {
		return fallo("DEPENDENCIA_CAIDA", "No se pudo consultar el índice de productos.")
	}
	for _, h := range hallazgos {
		if h.Similitud < s.Umbral {
			continue
		}
		var fila int
		fmt.Sscanf(h.Meta["fila"], "%d", &fila)
		if p, ok := porFila[fila]; ok {
			agregar(p, h.Similitud)
		}
	}
	if len(salida) == 0 {
		return exito(map[string]any{"encontrado": false, "resultados": []resultado{}, "mensaje": avisoSinDatos})
	}
	return exito(map[string]any{"encontrado": true, "resultados": salida})
}

func (s *Servicio) consultarPrecio(in entradaPrecio) *mcp.CallToolResult {
	if r := consultaValida(in.Producto, "producto"); r != nil {
		return r
	}
	precio := catalogo.BuscarPrecio(s.Indice.Contenido().Productos, in.Producto, in.Presentacion)
	type item struct {
		catalogo.Producto
		Fuente Fuente `json:"fuente"`
	}
	resultados := make([]item, 0, len(precio.Resultados))
	for _, p := range precio.Resultados {
		resultados = append(resultados, item{Producto: p, Fuente: Fuente{Documento: catalogo.NombreCatalogo, Fila: p.Fila}})
	}
	respuesta := map[string]any{"encontrado": precio.Encontrado, "resultados": resultados}
	if !precio.Encontrado {
		mensaje := precio.Motivo
		if len(precio.Opciones) == 0 {
			mensaje += " " + avisoSinDatos
		}
		respuesta["mensaje"] = strings.TrimSpace(mensaje)
		respuesta["presentaciones_disponibles"] = precio.Opciones
	}
	return exito(respuesta)
}

func (s *Servicio) consultarPolitica(ctx context.Context, in entradaPolitica) *mcp.CallToolResult {
	if r := consultaValida(in.Tema, "tema"); r != nil {
		return r
	}
	hallazgos, err := s.Indice.BuscarPoliticas(ctx, in.Tema, 3)
	if err != nil {
		return fallo("DEPENDENCIA_CAIDA", "No se pudo consultar el índice de políticas.")
	}
	type fragmento struct {
		Texto     string  `json:"texto"`
		Similitud float32 `json:"similitud"`
		Fuente    Fuente  `json:"fuente"`
	}
	fragmentos := []fragmento{}
	for _, h := range hallazgos {
		if h.Similitud >= s.UmbralPoliticas {
			fragmentos = append(fragmentos, fragmento{h.Texto, h.Similitud,
				Fuente{Documento: h.Meta["documento"], Seccion: h.Meta["seccion"]}})
		}
	}
	if len(fragmentos) == 0 {
		return exito(map[string]any{"encontrado": false, "fragmentos": fragmentos, "mensaje": avisoSinDatos})
	}
	return exito(map[string]any{"encontrado": true, "fragmentos": fragmentos})
}

func (s *Servicio) reindexar(ctx context.Context, in entradaReindexar) *mcp.CallToolResult {
	if !in.Confirmar {
		return fallo("ARGUMENTO_INVALIDO", "Hay que confirmar la operación con confirmar=true.")
	}
	meta, err := s.Indice.Reindexar(ctx)
	if err != nil {
		log.Printf("reindexar: %v", err)
		if errors.Is(err, context.Canceled) {
			return fallo("ERROR_INTERNO", "La operación se canceló.")
		}
		return fallo("DEPENDENCIA_CAIDA", "No se pudo reconstruir el índice. Revise Ollama y el catálogo.")
	}
	return exito(map[string]any{"reindexado": true, "indice": meta})
}

func (s *Servicio) Manejador(secreto []byte) http.Handler {
	servidores := map[string]*mcp.Server{}
	for _, rol := range autenticacion.Roles {
		servidores[rol] = s.Nuevo(rol)
	}
	servidorPara := func(r *http.Request) *mcp.Server {
		info := auth.TokenInfoFromContext(r.Context())
		if info == nil {
			return nil
		}
		return servidores[autenticacion.RolDe(info)]
	}
	manejador := mcp.NewStreamableHTTPHandler(servidorPara, &mcp.StreamableHTTPOptions{
		JSONResponse:          true,
		CrossOriginProtection: http.NewCrossOriginProtection(),
	})
	return conEncabezadoBearer(auth.RequireBearerToken(autenticacion.Verificador(secreto), nil)(manejador))
}

func conEncabezadoBearer(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		h.ServeHTTP(&sin401{ResponseWriter: w}, r)
	})
}

type sin401 struct{ http.ResponseWriter }

func (w *sin401) WriteHeader(codigo int) {
	if codigo == http.StatusUnauthorized && w.Header().Get("WWW-Authenticate") == "" {
		w.Header().Set("WWW-Authenticate", "Bearer")
	}
	w.ResponseWriter.WriteHeader(codigo)
}

func (w *sin401) Unwrap() http.ResponseWriter { return w.ResponseWriter }
