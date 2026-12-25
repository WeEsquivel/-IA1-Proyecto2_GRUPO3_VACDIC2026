package servidor

import (
"context"
"encoding/json"
"errors"
"fmt"
"log"
"net/http"
"regexp"
"strings"

"github.com/jackc/pgx/v5"
"github.com/jackc/pgx/v5/pgconn"
"github.com/jackc/pgx/v5/pgtype"
"github.com/jackc/pgx/v5/pgxpool"
"github.com/modelcontextprotocol/go-sdk/auth"
"github.com/modelcontextprotocol/go-sdk/mcp"

"robotin/base-datos/internal/autenticacion"
)

const maxFilas = 200

var nombreValido = regexp.MustCompile(`^([a-z_][a-z0-9_]*\.)?[a-z_][a-z0-9_]*$`)

type Servicio struct {
Pools map[string]*pgxpool.Pool
}

type errorTool struct {
Codigo  string `json:"codigo"`
Mensaje string `json:"mensaje"`
}

func (e *errorTool) Error() string { return e.Mensaje }

func fallo(codigo, mensaje string) *mcp.CallToolResult {
e := errorTool{Codigo: codigo, Mensaje: mensaje}
return &mcp.CallToolResult{
IsError:           true,
Content:           []mcp.Content{&mcp.TextContent{Text: texto(e)}},
StructuredContent: e,
}
}

func exito(v any) *mcp.CallToolResult {
return &mcp.CallToolResult{
Content:           []mcp.Content{&mcp.TextContent{Text: texto(v)}},
StructuredContent: v,
}
}

func texto(v any) string {
var b strings.Builder
enc := json.NewEncoder(&b)
enc.SetEscapeHTML(false)
enc.SetIndent("", "  ")
_ = enc.Encode(v)
return b.String()
}

func comoResultado(v any, err error) (*mcp.CallToolResult, any, error) {
if err != nil {
var e *errorTool
if errors.As(err, &e) {
return fallo(e.Codigo, e.Mensaje), nil, nil
}
return fallo("ERROR_INTERNO", "No se pudo completar la consulta."), nil, nil
}
return exito(v), nil, nil
}

// argumentosEnJSON asegura que los rechazos de esquema del SDK salgan con el formato JSON de contratos.md.
func argumentosEnJSON(siguiente mcp.MethodHandler) mcp.MethodHandler {
return func(ctx context.Context, metodo string, req mcp.Request) (mcp.Result, error) {
res, err := siguiente(ctx, metodo, req)
if r, ok := res.(*mcp.CallToolResult); ok && err == nil && r.IsError && r.StructuredContent == nil {
return fallo("ARGUMENTO_INVALIDO", "Argumentos inválidos o faltantes. Revise el nombre y el tipo de cada uno."), nil
}
return res, err
}
}

// bitacora registra únicamente sub, rol, tool y detalle de la llamada (nunca el token).
func bitacora(req *mcp.CallToolRequest, tool, detalle string) {
usuario, rol := "?", "?"
if req != nil && req.Extra != nil && req.Extra.TokenInfo != nil {
usuario = req.Extra.TokenInfo.UserID
rol = autenticacion.RolDe(req.Extra.TokenInfo)
}
log.Printf("tool=%s sub=%s rol=%s detalle=%q", tool, usuario, rol, strings.Join(strings.Fields(detalle), " "))
}

type entradaDescribir struct {
Nombre string `json:"nombre" jsonschema:"nombre de la vista, por ejemplo v_catalogo_publico o vistas.v_catalogo"`
}

type entradaSQL struct {
SQL string `json:"sql" jsonschema:"una sola sentencia SELECT (o WITH ... SELECT)"`
}

// Nuevo arma el servidor MCP para un rol usando únicamente el pool de PostgreSQL de ese rol.
func (s *Servicio) Nuevo(rol string) *mcp.Server {
pool := s.Pools[rol]
srv := mcp.NewServer(
&mcp.Implementation{Name: "robotin-base-de-datos", Version: "1.0.0"},
&mcp.ServerOptions{Instructions: "Consultas de solo lectura sobre la base de la farmacia. Rol de esta sesión: " + rol},
)
soloLectura := &mcp.ToolAnnotations{ReadOnlyHint: true, IdempotentHint: true}

mcp.AddTool(srv, &mcp.Tool{
Name:        "listar_vistas",
Description: "Lista las vistas y tablas que este rol puede consultar, con su descripción.",
Annotations: soloLectura,
}, func(ctx context.Context, req *mcp.CallToolRequest, _ struct{}) (*mcp.CallToolResult, any, error) {
bitacora(req, "listar_vistas", "")
v, err := listarVistas(ctx, pool)
return comoResultado(v, err)
})

mcp.AddTool(srv, &mcp.Tool{
Name:        "describir_vista",
Description: "Devuelve las columnas y tipos de una vista o tabla que este rol puede consultar.",
Annotations: soloLectura,
}, func(ctx context.Context, req *mcp.CallToolRequest, in entradaDescribir) (*mcp.CallToolResult, any, error) {
bitacora(req, "describir_vista", in.Nombre)
v, err := describirVista(ctx, pool, in.Nombre)
return comoResultado(v, err)
})

mcp.AddTool(srv, &mcp.Tool{
Name:        "consultar",
Description: fmt.Sprintf("Ejecuta una sentencia SELECT de solo lectura y devuelve hasta %d filas.", maxFilas),
Annotations: soloLectura,
}, func(ctx context.Context, req *mcp.CallToolRequest, in entradaSQL) (*mcp.CallToolResult, any, error) {
bitacora(req, "consultar", in.SQL)
v, err := consultar(ctx, pool, in.SQL)
return comoResultado(v, err)
})

if rol == "gerente" {
mcp.AddTool(srv, &mcp.Tool{
Name:        "explicar_consulta",
Description: "Muestra el plan de ejecución (EXPLAIN) de una sentencia SELECT, sin ejecutarla.",
Annotations: soloLectura,
}, func(ctx context.Context, req *mcp.CallToolRequest, in entradaSQL) (*mcp.CallToolResult, any, error) {
bitacora(req, "explicar_consulta", in.SQL)
v, err := explicar(ctx, pool, in.SQL)
return comoResultado(v, err)
})
}

srv.AddReceivingMiddleware(argumentosEnJSON)
s.recursos(srv, pool)
s.prompts(srv)
return srv
}

func (s *Servicio) Manejador(secreto []byte) http.Handler {
servidores := make(map[string]*mcp.Server, len(autenticacion.Roles))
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

// ---------- Consultas (base adaptada del ejemplo; refinamiento en Issue #23) ----------

func listarVistas(ctx context.Context, pool *pgxpool.Pool) (map[string]any, error) {
return filas(ctx, pool, `
SELECT table_schema || '.' || table_name AS nombre,
       CASE table_type WHEN 'VIEW' THEN 'vista' ELSE 'tabla' END AS tipo,
       obj_description(format('%I.%I', table_schema, table_name)::regclass) AS descripcion
FROM information_schema.tables
WHERE table_schema IN ('vistas', 'farmacia')
  AND has_table_privilege(format('%I.%I', table_schema, table_name), 'SELECT')
ORDER BY 1`)
}

func describirVista(ctx context.Context, pool *pgxpool.Pool, nombre string) (map[string]any, error) {
nombre = strings.ToLower(strings.TrimSpace(nombre))
if !nombreValido.MatchString(nombre) {
return nil, &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Nombre de vista no válido."}
}
esquema, tabla, ok := strings.Cut(nombre, ".")
if !ok {
esquema, tabla = "vistas", nombre
}
v, err := filas(ctx, pool, `
SELECT column_name AS columna, data_type AS tipo
FROM information_schema.columns
WHERE table_schema = $1 AND table_name = $2
ORDER BY ordinal_position`, esquema, tabla)
if err != nil {
return nil, err
}
if len(v["filas"].([]map[string]any)) == 0 {
return nil, &errorTool{
Codigo:  "NO_ENCONTRADO",
Mensaje: fmt.Sprintf("La vista %s no existe o este rol no tiene permiso para verla.", nombre),
}
}
return v, nil
}

// validarSelect es un primer filtro; la seguridad real la dan el usuario de
// PostgreSQL del rol y la transacción READ ONLY.
func validarSelect(sql string) (string, error) {
q := strings.TrimSpace(sql)
q = strings.TrimSpace(strings.TrimSuffix(q, ";"))
l := strings.ToLower(q)
switch {
case q == "":
return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "La consulta está vacía."}
case strings.Contains(q, ";"):
return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Solo se permite una sentencia."}
case strings.Contains(q, "--") || strings.Contains(q, "/*"):
return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "No se permiten comentarios en la consulta."}
case !strings.HasPrefix(l, "select") && !strings.HasPrefix(l, "with"):
return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Solo se permiten consultas SELECT."}
}
return q, nil
}

func consultar(ctx context.Context, pool *pgxpool.Pool, sql string) (map[string]any, error) {
q, err := validarSelect(sql)
if err != nil {
return nil, err
}
return filasLectura(ctx, pool, fmt.Sprintf("SELECT * FROM (%s) AS consulta LIMIT %d", q, maxFilas+1))
}

func explicar(ctx context.Context, pool *pgxpool.Pool, sql string) (map[string]any, error) {
q, err := validarSelect(sql)
if err != nil {
return nil, err
}
return filasLectura(ctx, pool, "EXPLAIN "+q)
}

func filasLectura(ctx context.Context, pool *pgxpool.Pool, sql string) (map[string]any, error) {
tx, err := pool.BeginTx(ctx, pgx.TxOptions{AccessMode: pgx.ReadOnly})
if err != nil {
return nil, clasificarError(err)
}
defer tx.Rollback(ctx)
if _, err := tx.Exec(ctx, "SET LOCAL statement_timeout = '5s'"); err != nil {
return nil, clasificarError(err)
}
return filas(ctx, tx, sql)
}

type consultor interface {
Query(ctx context.Context, sql string, args ...any) (pgx.Rows, error)
}

func filas(ctx context.Context, db consultor, sql string, args ...any) (map[string]any, error) {
rows, err := db.Query(ctx, sql, args...)
if err != nil {
return nil, clasificarError(err)
}
defer rows.Close()

descs := rows.FieldDescriptions()
cols := make([]string, 0, len(descs))
for _, f := range descs {
cols = append(cols, f.Name)
}

out := []map[string]any{}
truncado := false
for rows.Next() {
if len(out) == maxFilas {
truncado = true
break
}
vals, err := rows.Values()
if err != nil {
return nil, clasificarError(err)
}
fila := make(map[string]any, len(cols))
for i, v := range vals {
fila[cols[i]] = aJSON(v)
}
out = append(out, fila)
}
if err := rows.Err(); err != nil {
return nil, clasificarError(err)
}
return map[string]any{"columnas": cols, "filas": out, "truncado": truncado}, nil
}

func aJSON(v any) any {
switch x := v.(type) {
case pgtype.Numeric:
if !x.Valid {
return nil
}
f, err := x.Float64Value()
if err != nil || !f.Valid {
return nil
}
return f.Float64
case []byte:
return string(x)
default:
return x
}
}

func clasificarError(err error) error {
var pgErr *pgconn.PgError
if errors.As(err, &pgErr) {
switch pgErr.Code {
case "42501", "25006":
return &errorTool{Codigo: "PERMISO_DENEGADO", Mensaje: pgErr.Message}
case "42601", "42P01", "42703":
return &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: pgErr.Message}
default:
return &errorTool{Codigo: "ERROR_INTERNO", Mensaje: pgErr.Message}
}
}
log.Printf("error de conexión o lectura en PostgreSQL: %v", err)
return &errorTool{Codigo: "DEPENDENCIA_CAIDA", Mensaje: "No se pudo consultar la base de datos."}
}
