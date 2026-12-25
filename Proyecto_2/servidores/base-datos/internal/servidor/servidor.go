package servidor

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"math"
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgtype"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/modelcontextprotocol/go-sdk/auth"
	"github.com/modelcontextprotocol/go-sdk/mcp"

	"robotin/base-datos/internal/autenticacion"
)

const (
	maxFilas       = 200
	maxLongitudSQL = 4000
	maxDetalleLog  = 240
)

var (
	nombreValido       = regexp.MustCompile(`^([a-z_][a-z0-9_]*\.)?[a-z_][a-z0-9_]*$`)
	esquemasPermitidos = []string{"vistas", "farmacia"}
	palabrasProhibidas = map[string]bool{
		"insert":     true,
		"update":     true,
		"delete":     true,
		"merge":      true,
		"drop":       true,
		"alter":      true,
		"create":     true,
		"truncate":   true,
		"grant":      true,
		"revoke":     true,
		"copy":       true,
		"call":       true,
		"do":         true,
		"set":        true,
		"set_config": true,
		"reset":      true,
		"vacuum":     true,
		"analyze":    true,
		"reindex":    true,
		"lock":       true,
		"discard":    true,
		"execute":    true,
		"prepare":    true,
		"deallocate": true,
		"listen":     true,
		"notify":     true,
		"unlisten":   true,
		"cluster":    true,
		"comment":    true,
		"explain":    true,
		"into":       true,
	}
)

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

func truncarDetalle(detalle string) string {
	limpio := strings.Join(strings.Fields(detalle), " ")
	runes := []rune(limpio)
	if len(runes) <= maxDetalleLog {
		return limpio
	}
	return string(runes[:maxDetalleLog]) + "..."
}

// bitacora registra únicamente sub, rol, tool y detalle recortado (nunca el token).
func bitacora(req *mcp.CallToolRequest, tool, detalle string) {
	usuario, rol := "?", "?"
	if req != nil && req.Extra != nil && req.Extra.TokenInfo != nil {
		usuario = req.Extra.TokenInfo.UserID
		rol = autenticacion.RolDe(req.Extra.TokenInfo)
	}
	log.Printf("tool=%s sub=%s rol=%s detalle=%q", tool, usuario, rol, truncarDetalle(detalle))
}

type entradaDescribir struct {
	Nombre string `json:"nombre" jsonschema:"nombre de la vista o tabla permitida, por ejemplo v_catalogo_publico o farmacia.venta"`
}

type entradaSQL struct {
	SQL string `json:"sql" jsonschema:"una sola sentencia SELECT (o WITH ... SELECT), sin comentarios ni cláusulas de modificación"`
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
		Description: "Lista las vistas y tablas de los esquemas vistas y farmacia que este rol puede consultar.",
		Annotations: soloLectura,
	}, func(ctx context.Context, req *mcp.CallToolRequest, _ struct{}) (*mcp.CallToolResult, any, error) {
		bitacora(req, "listar_vistas", "")
		v, err := listarVistas(ctx, pool)
		return comoResultado(v, err)
	})

	mcp.AddTool(srv, &mcp.Tool{
		Name:        "describir_vista",
		Description: "Devuelve las columnas, tipos y si admiten NULL de una vista o tabla que este rol puede consultar.",
		Annotations: soloLectura,
	}, func(ctx context.Context, req *mcp.CallToolRequest, in entradaDescribir) (*mcp.CallToolResult, any, error) {
		bitacora(req, "describir_vista", in.Nombre)
		v, err := describirVista(ctx, pool, in.Nombre)
		return comoResultado(v, err)
	})

	mcp.AddTool(srv, &mcp.Tool{
		Name:        "consultar",
		Description: fmt.Sprintf("Ejecuta una sentencia SELECT (o WITH ... SELECT) de solo lectura, máximo %d filas, e indica si se truncó.", maxFilas),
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
	s.prompts(srv, rol)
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

// ---------- Consultas ----------

func listarVistas(ctx context.Context, pool *pgxpool.Pool) (map[string]any, error) {
	return filasLectura(ctx, pool, `
SELECT table_schema || '.' || table_name AS nombre,
       CASE table_type WHEN 'VIEW' THEN 'vista' ELSE 'tabla' END AS tipo,
       obj_description(format('%I.%I', table_schema, table_name)::regclass) AS descripcion
FROM information_schema.tables
WHERE table_schema IN ('vistas', 'farmacia')
  AND CASE WHEN has_schema_privilege(table_schema, 'USAGE')
           THEN has_table_privilege(format('%I.%I', table_schema, table_name), 'SELECT')
           ELSE false
      END
ORDER BY 1`)
}

func resolverVista(nombre string) ([]string, string, error) {
	n := strings.ToLower(strings.TrimSpace(nombre))
	if n == "" {
		return nil, "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "El nombre de la vista es obligatorio."}
	}
	if !nombreValido.MatchString(n) {
		return nil, "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Nombre de vista no válido."}
	}
	esquema, tabla, ok := strings.Cut(n, ".")
	if !ok {
		return esquemasPermitidos, n, nil
	}
	if esquema != "vistas" && esquema != "farmacia" {
		return nil, "", &errorTool{
			Codigo:  "PERMISO_DENEGADO",
			Mensaje: "Solo se permite describir vistas y tablas de los esquemas vistas y farmacia.",
		}
	}
	return []string{esquema}, tabla, nil
}

func describirVista(ctx context.Context, pool *pgxpool.Pool, nombre string) (map[string]any, error) {
	esquemas, tabla, err := resolverVista(nombre)
	if err != nil {
		return nil, err
	}
	for _, esquema := range esquemas {
		v, err := filasLectura(ctx, pool, `
SELECT column_name AS columna,
       data_type AS tipo,
       (is_nullable = 'YES') AS anulable
FROM information_schema.columns
WHERE table_schema = $1
  AND table_name = $2
  AND CASE WHEN has_schema_privilege($1, 'USAGE')
           THEN has_table_privilege(format('%I.%I', table_schema, table_name), 'SELECT')
           ELSE false
      END
ORDER BY ordinal_position`, esquema, tabla)
		if err != nil {
			return nil, err
		}
		if len(v["filas"].([]map[string]any)) > 0 {
			v["vista"] = esquema + "." + tabla
			return v, nil
		}
	}
	return nil, &errorTool{
		Codigo:  "NO_ENCONTRADO",
		Mensaje: fmt.Sprintf("La vista o tabla %s no existe o este rol no tiene permiso para verla.", strings.ToLower(strings.TrimSpace(nombre))),
	}
}

type tokenSQL struct {
	valor     string
	trasPunto bool
}

func esInicioIdent(ch byte) bool {
	return ch == '_' || (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z')
}

func esCaracterIdent(ch byte) bool {
	return esInicioIdent(ch) || (ch >= '0' && ch <= '9')
}

func esClausulaBloqueo(resto []tokenSQL) bool {
	if len(resto) == 0 {
		return false
	}
	switch resto[0].valor {
	case "update", "share":
		return true
	case "no":
		return len(resto) >= 3 && resto[1].valor == "key" && resto[2].valor == "update"
	case "key":
		return len(resto) >= 2 && resto[1].valor == "share"
	}
	return false
}

// validarSelect es la primera barrera antes de PostgreSQL: respeta literales y
// exige una sola sentencia SELECT/WITH de lectura sin comentarios ni bloqueos.
func validarSelect(sql string) (string, error) {
	q := strings.TrimSpace(sql)
	if q == "" {
		return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "La consulta está vacía."}
	}
	if len([]rune(q)) > maxLongitudSQL {
		return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: fmt.Sprintf("La consulta admite como máximo %d caracteres.", maxLongitudSQL)}
	}
	if !esInicioIdent(q[0]) {
		return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Solo se permiten consultas SELECT (o WITH ... SELECT)."}
	}

	var tokens []tokenSQL
	finSentencia := -1
	n := len(q)

	for i := 0; i < n; {
		ch := q[i]
		if ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' {
			i++
			continue
		}
		if finSentencia >= 0 {
			return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Solo se permite una sentencia por consulta."}
		}
		if ch == '-' && i+1 < n && q[i+1] == '-' {
			return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "No se permiten comentarios en la consulta."}
		}
		if ch == '/' && i+1 < n && q[i+1] == '*' {
			return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "No se permiten comentarios en la consulta."}
		}
		if ch == '$' {
			return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "No se permiten literales ni parámetros con $ en la consulta."}
		}
		// Cadena con escapes E'...'
		if (ch == 'e' || ch == 'E') && i+1 < n && q[i+1] == '\'' && (i == 0 || !esCaracterIdent(q[i-1])) {
			j := i + 2
			cerrado := false
			for j < n {
				if q[j] == '\\' {
					j += 2
					continue
				}
				if q[j] == '\'' {
					if j+1 < n && q[j+1] == '\'' {
						j += 2
						continue
					}
					j++
					cerrado = true
					break
				}
				j++
			}
			if !cerrado {
				return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Literal de texto sin cerrar."}
			}
			i = j
			continue
		}
		// Literal '...'
		if ch == '\'' {
			j := i + 1
			cerrado := false
			for j < n {
				if q[j] == '\'' {
					if j+1 < n && q[j+1] == '\'' {
						j += 2
						continue
					}
					j++
					cerrado = true
					break
				}
				j++
			}
			if !cerrado {
				return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Literal de texto sin cerrar."}
			}
			i = j
			continue
		}
		// Identificador "..."
		if ch == '"' {
			j := i + 1
			cerrado := false
			for j < n {
				if q[j] == '"' {
					if j+1 < n && q[j+1] == '"' {
						j += 2
						continue
					}
					j++
					cerrado = true
					break
				}
				j++
			}
			if !cerrado {
				return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Identificador entre comillas sin cerrar."}
			}
			i = j
			continue
		}
		if ch == ';' {
			finSentencia = i
			i++
			continue
		}
		if esInicioIdent(ch) {
			j := i + 1
			for j < n && esCaracterIdent(q[j]) {
				j++
			}
			despuesPunto := i > 0 && q[i-1] == '.'
			tokens = append(tokens, tokenSQL{valor: strings.ToLower(q[i:j]), trasPunto: despuesPunto})
			i = j
			continue
		}
		i++
	}

	if finSentencia >= 0 {
		q = strings.TrimSpace(q[:finSentencia])
	}
	if len(tokens) == 0 {
		return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "La consulta está vacía."}
	}
	if tokens[0].valor != "select" && tokens[0].valor != "with" {
		return "", &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "Solo se permiten consultas SELECT (o WITH ... SELECT)."}
	}
	for i, tok := range tokens {
		if tok.trasPunto {
			continue
		}
		if tok.valor == "for" && esClausulaBloqueo(tokens[i+1:]) {
			return "", &errorTool{
				Codigo:  "PERMISO_DENEGADO",
				Mensaje: "No se permiten cláusulas de bloqueo (FOR UPDATE / FOR SHARE) en consultas de solo lectura.",
			}
		}
		if palabrasProhibidas[tok.valor] {
			return "", &errorTool{
				Codigo:  "PERMISO_DENEGADO",
				Mensaje: fmt.Sprintf("Operación no permitida en consultas de solo lectura (%s).", strings.ToUpper(tok.valor)),
			}
		}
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

func filasLectura(ctx context.Context, pool *pgxpool.Pool, sql string, args ...any) (map[string]any, error) {
	if pool == nil {
		return nil, &errorTool{Codigo: "DEPENDENCIA_CAIDA", Mensaje: "La base de datos no está disponible."}
	}
	tx, err := pool.BeginTx(ctx, pgx.TxOptions{AccessMode: pgx.ReadOnly})
	if err != nil {
		return nil, clasificarError(err)
	}
	defer tx.Rollback(ctx)
	if _, err := tx.Exec(ctx, "SET LOCAL statement_timeout = '5s'"); err != nil {
		return nil, clasificarError(err)
	}
	return filas(ctx, tx, sql, args...)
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
			fila[cols[i]] = aJSONValor(v, descs[i].DataTypeOID)
		}
		out = append(out, fila)
	}
	if err := rows.Err(); err != nil {
		return nil, clasificarError(err)
	}
	return map[string]any{
		"columnas":    cols,
		"filas":       out,
		"total_filas": len(out),
		"truncado":    truncado,
	}, nil
}

func aJSONValor(v any, oid uint32) any {
	switch x := v.(type) {
	case pgtype.Numeric:
		if !x.Valid {
			return nil
		}
		f, err := x.Float64Value()
		if err != nil || !f.Valid || math.IsNaN(f.Float64) || math.IsInf(f.Float64, 0) {
			return nil
		}
		return f.Float64
	case float64:
		if math.IsNaN(x) || math.IsInf(x, 0) {
			return nil
		}
		return x
	case float32:
		if math.IsNaN(float64(x)) || math.IsInf(float64(x), 0) {
			return nil
		}
		return x
	case time.Time:
		if oid == pgtype.DateOID {
			return x.Format("2006-01-02")
		}
		return x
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
		case "57014":
			return &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: "La consulta excedió el tiempo máximo de 5 segundos. Intenta acotarla con WHERE o LIMIT."}
		case "42601", "42P01", "42702", "42703", "42803", "42804", "42883", "42P10", "42P18",
			"22P02", "22003", "22007", "22008", "22012":
			return &errorTool{Codigo: "ARGUMENTO_INVALIDO", Mensaje: pgErr.Message}
		}
		if strings.HasPrefix(pgErr.Code, "08") ||
			strings.HasPrefix(pgErr.Code, "28") ||
			strings.HasPrefix(pgErr.Code, "53") ||
			pgErr.Code == "57P01" || pgErr.Code == "57P02" || pgErr.Code == "57P03" {
			log.Printf("error de conexión/disponibilidad en PostgreSQL (%s): %s", pgErr.Code, pgErr.Message)
			return &errorTool{Codigo: "DEPENDENCIA_CAIDA", Mensaje: "No se pudo consultar la base de datos."}
		}
		log.Printf("error SQL no clasificado (%s): %s", pgErr.Code, pgErr.Message)
		return &errorTool{Codigo: "ERROR_INTERNO", Mensaje: "No se pudo completar la consulta."}
	}
	if errors.Is(err, context.Canceled) || errors.Is(err, context.DeadlineExceeded) {
		return &errorTool{Codigo: "ERROR_INTERNO", Mensaje: "La consulta fue cancelada o excedió el tiempo límite."}
	}
	log.Printf("error de conexión o lectura en PostgreSQL: %v", err)
	return &errorTool{Codigo: "DEPENDENCIA_CAIDA", Mensaje: "No se pudo consultar la base de datos."}
}
