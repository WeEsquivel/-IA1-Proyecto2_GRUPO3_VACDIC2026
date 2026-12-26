package servidor

import (
	"context"
	"errors"
	"math"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgtype"
)

func TestValidarSelectValidos(t *testing.T) {
	casos := []struct {
		nombre   string
		entrada  string
		esperado string
	}{
		{"select simple", "  SELECT * FROM vistas.v_catalogo_publico  ", "SELECT * FROM vistas.v_catalogo_publico"},
		{"punto y coma final", "SELECT producto FROM v_catalogo_publico;", "SELECT producto FROM v_catalogo_publico"},
		{"with cte", "WITH x AS (SELECT 1 AS n) SELECT * FROM x", "WITH x AS (SELECT 1 AS n) SELECT * FROM x"},
		{"simbolos dentro de texto", "SELECT 'a;b--c/*d*/' AS etiqueta WHERE nombre = 'O''Brien'", "SELECT 'a;b--c/*d*/' AS etiqueta WHERE nombre = 'O''Brien'"},
		{"cadena con escape", "SELECT E'it\\'s; ok\\\\' AS nota", "SELECT E'it\\'s; ok\\\\' AS nota"},
		{"identificador con comillas", "SELECT \"a;b\" FROM vistas.v_catalogo_publico", "SELECT \"a;b\" FROM vistas.v_catalogo_publico"},
		{"palabra reservada en texto", "SELECT * FROM vistas.v_catalogo_publico WHERE producto = 'delete update'", "SELECT * FROM vistas.v_catalogo_publico WHERE producto = 'delete update'"},
		{"substring con for", "SELECT substring(producto FROM 1 FOR 5) FROM vistas.v_catalogo_publico", "SELECT substring(producto FROM 1 FOR 5) FROM vistas.v_catalogo_publico"},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			got, err := validarSelect(c.entrada)
			if err != nil {
				t.Fatalf("error inesperado: %v", err)
			}
			if got != c.esperado {
				t.Fatalf("esperado %q, obtenido %q", c.esperado, got)
			}
		})
	}
}

func TestValidarSelectRechazos(t *testing.T) {
	casos := []struct {
		nombre  string
		entrada string
		codigo  string
	}{
		{"vacia", "   ", "ARGUMENTO_INVALIDO"},
		{"demasiado larga", "SELECT '" + strings.Repeat("a", maxLongitudSQL) + "'", "ARGUMENTO_INVALIDO"},
		{"prefijo engañoso selection", "selection FROM x", "ARGUMENTO_INVALIDO"},
		{"prefijo engañoso withdrawn", "withdrawn FROM x", "ARGUMENTO_INVALIDO"},
		{"no inicia con select", "VALUES (1, 2)", "ARGUMENTO_INVALIDO"},
		{"inicio con parentesis", "(SELECT 1)", "ARGUMENTO_INVALIDO"},
		{"multiples sentencias", "SELECT 1; SELECT 2", "ARGUMENTO_INVALIDO"},
		{"doble punto y coma", "SELECT 1;;", "ARGUMENTO_INVALIDO"},
		{"comentario linea", "SELECT 1 -- hola", "ARGUMENTO_INVALIDO"},
		{"comentario bloque", "SELECT /* hola */ 1", "ARGUMENTO_INVALIDO"},
		{"dollar quote", "SELECT $$hola$$", "ARGUMENTO_INVALIDO"},
		{"literal sin cerrar", "SELECT 'hola", "ARGUMENTO_INVALIDO"},
		{"escape sin cerrar", "SELECT E'hola\\'", "ARGUMENTO_INVALIDO"},
		{"identificador sin cerrar", "SELECT \"hola", "ARGUMENTO_INVALIDO"},
		{"delete directo", "DELETE FROM farmacia.venta", "ARGUMENTO_INVALIDO"},
		{"cte modificadora", "WITH d AS (DELETE FROM farmacia.venta RETURNING *) SELECT * FROM d", "PERMISO_DENEGADO"},
		{"cte con update", "WITH u AS (UPDATE farmacia.producto SET costo = 1 RETURNING *) SELECT * FROM u", "PERMISO_DENEGADO"},
		{"select into", "SELECT * INTO respaldo FROM vistas.v_sucursal", "PERMISO_DENEGADO"},
		{"for update", "SELECT * FROM farmacia.venta FOR UPDATE", "PERMISO_DENEGADO"},
		{"for share", "SELECT * FROM farmacia.venta FOR SHARE", "PERMISO_DENEGADO"},
		{"for no key update", "SELECT * FROM farmacia.venta FOR NO KEY UPDATE", "PERMISO_DENEGADO"},
		{"set_config", "SELECT set_config('statement_timeout', '0', true)", "PERMISO_DENEGADO"},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			_, err := validarSelect(c.entrada)
			if err == nil {
				t.Fatalf("se esperaba error en %q", c.nombre)
			}
			var e *errorTool
			if !errors.As(err, &e) || e.Codigo != c.codigo {
				t.Fatalf("código esperado %s, obtenido %v", c.codigo, err)
			}
		})
	}
}

func TestResolverVista(t *testing.T) {
	esquemas, tabla, err := resolverVista("v_catalogo_publico")
	if err != nil || tabla != "v_catalogo_publico" || len(esquemas) != 2 || esquemas[0] != "vistas" || esquemas[1] != "farmacia" {
		t.Fatalf("sin esquema inesperado: esquemas=%v tabla=%q err=%v", esquemas, tabla, err)
	}

	esquemas, tabla, err = resolverVista("  FARMACIA.Venta ")
	if err != nil || tabla != "venta" || len(esquemas) != 1 || esquemas[0] != "farmacia" {
		t.Fatalf("con esquema inesperado: esquemas=%v tabla=%q err=%v", esquemas, tabla, err)
	}

	for _, mal := range []string{"pg_catalog.pg_roles", "information_schema.tables", "public.pgcrypto"} {
		_, _, err := resolverVista(mal)
		var e *errorTool
		if !errors.As(err, &e) || e.Codigo != "PERMISO_DENEGADO" {
			t.Fatalf("para %q se esperaba PERMISO_DENEGADO, obtenido %v", mal, err)
		}
	}

	for _, inv := range []string{"", "   ", "vistas.a;drop", "a.b.c"} {
		_, _, err := resolverVista(inv)
		var e *errorTool
		if !errors.As(err, &e) || e.Codigo != "ARGUMENTO_INVALIDO" {
			t.Fatalf("para %q se esperaba ARGUMENTO_INVALIDO, obtenido %v", inv, err)
		}
	}
}

func TestAJSONValor(t *testing.T) {
	var num pgtype.Numeric
	if err := num.Scan("123.45"); err != nil {
		t.Fatalf("Scan falló: %v", err)
	}
	if got := aJSONValor(num, 0); got != 123.45 {
		t.Fatalf("numérico esperado 123.45, obtenido %v", got)
	}
	if got := aJSONValor(pgtype.Numeric{Valid: false}, 0); got != nil {
		t.Fatalf("numérico NULL esperado nil, obtenido %v", got)
	}
	var nanNum pgtype.Numeric
	if err := nanNum.Scan("NaN"); err == nil {
		if got := aJSONValor(nanNum, 0); got != nil {
			t.Fatalf("numeric NaN esperado nil, obtenido %v", got)
		}
	}
	if got := aJSONValor(math.NaN(), 0); got != nil {
		t.Fatalf("float NaN esperado nil, obtenido %v", got)
	}
	if got := aJSONValor(math.Inf(1), 0); got != nil {
		t.Fatalf("float Inf esperado nil, obtenido %v", got)
	}
	fecha := time.Date(2026, 12, 25, 0, 0, 0, 0, time.UTC)
	if got := aJSONValor(fecha, pgtype.DateOID); got != "2026-12-25" {
		t.Fatalf("fecha esperada 2026-12-25, obtenido %v", got)
	}
	if got := aJSONValor([]byte("hola"), 0); got != "hola" {
		t.Fatalf("bytes esperado 'hola', obtenido %v", got)
	}
}

func TestClasificarError(t *testing.T) {
	casos := []struct {
		nombre string
		err    error
		codigo string
	}{
		{"permiso denegado", &pgconn.PgError{Code: "42501", Message: "permission denied"}, "PERMISO_DENEGADO"},
		{"solo lectura", &pgconn.PgError{Code: "25006", Message: "read-only transaction"}, "PERMISO_DENEGADO"},
		{"timeout 5s", &pgconn.PgError{Code: "57014", Message: "canceling statement due to statement timeout"}, "ARGUMENTO_INVALIDO"},
		{"columna duplicada", &pgconn.PgError{Code: "42702", Message: "column reference is ambiguous"}, "ARGUMENTO_INVALIDO"},
		{"sintaxis", &pgconn.PgError{Code: "42601", Message: "syntax error"}, "ARGUMENTO_INVALIDO"},
		{"division por cero", &pgconn.PgError{Code: "22012", Message: "division by zero"}, "ARGUMENTO_INVALIDO"},
		{"auth pg oculta", &pgconn.PgError{Code: "28P01", Message: "password authentication failed"}, "DEPENDENCIA_CAIDA"},
		{"conexion perdida", &pgconn.PgError{Code: "08006", Message: "connection failure"}, "DEPENDENCIA_CAIDA"},
		{"sql no clasificado", &pgconn.PgError{Code: "XX000", Message: "internal boom"}, "ERROR_INTERNO"},
		{"cancelado", context.Canceled, "ERROR_INTERNO"},
		{"red", errors.New("dial tcp 10.0.0.2:5432: refused"), "DEPENDENCIA_CAIDA"},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			var e *errorTool
			res := clasificarError(c.err)
			if !errors.As(res, &e) || e.Codigo != c.codigo {
				t.Fatalf("esperado %s, obtenido %v", c.codigo, res)
			}
			if c.codigo == "DEPENDENCIA_CAIDA" && strings.Contains(e.Mensaje, "10.0.0.2") {
				t.Fatalf("no debe filtrar detalles internos de red: %q", e.Mensaje)
			}
		})
	}
}

func TestTruncarDetalle(t *testing.T) {
	largo := "SELECT   " + strings.Repeat("a", maxDetalleLog+20)
	got := truncarDetalle(largo)
	if !strings.HasSuffix(got, "...") || len([]rune(got)) != maxDetalleLog+3 {
		t.Fatalf("truncado inesperado: len=%d suffix=%q", len([]rune(got)), got[len(got)-5:])
	}
}
