package servidor

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"robotin/base-datos/internal/autenticacion"
)

var secretoHTTP = []byte("secreto-de-pruebas-solo-ci-con-mas-de-32-caracteres")

func intPtrTest(v int) *int { return &v }

func firmarParaRol(t *testing.T, rol string) string {
	t.Helper()
	op := autenticacion.OpcionesToken{Sub: "usuario-" + rol, Rol: rol, Minutos: 5}
	switch rol {
	case "cliente":
		op.ClienteID = intPtrTest(15)
	case "farmaceutico":
		op.SucursalID = intPtrTest(1)
	}
	tok, err := autenticacion.FirmarToken(op, secretoHTTP, time.Now())
	if err != nil {
		t.Fatalf("no se pudo firmar token para %s: %v", rol, err)
	}
	return tok
}

func nuevoServidorPrueba() *httptest.Server {
	svc := &Servicio{Pools: map[string]*pgxpool.Pool{}}
	return httptest.NewServer(svc.Manejador(secretoHTTP))
}

func enviarMCP(t *testing.T, client *http.Client, url, authHeader, sessionID, protoVersion string, cuerpo map[string]any) (int, http.Header, map[string]any, string) {
	t.Helper()
	raw, err := json.Marshal(cuerpo)
	if err != nil {
		t.Fatalf("marshal falló: %v", err)
	}
	req, err := http.NewRequest(http.MethodPost, url, bytes.NewReader(raw))
	if err != nil {
		t.Fatalf("NewRequest falló: %v", err)
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json, text/event-stream")
	if authHeader != "" {
		req.Header.Set("Authorization", authHeader)
	}
	if sessionID != "" {
		req.Header.Set("Mcp-Session-Id", sessionID)
	}
	if protoVersion != "" {
		req.Header.Set("Mcp-Protocol-Version", protoVersion)
	}
	resp, err := client.Do(req)
	if err != nil {
		t.Fatalf("solicitud HTTP falló: %v", err)
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(resp.Body)
	if err != nil {
		t.Fatalf("no se pudo leer cuerpo: %v", err)
	}
	rawBody := string(data)
	var out map[string]any
	if len(bytes.TrimSpace(data)) > 0 && strings.Contains(resp.Header.Get("Content-Type"), "application/json") {
		if err := json.Unmarshal(data, &out); err != nil {
			t.Fatalf("respuesta no JSON (status=%d): %s", resp.StatusCode, rawBody)
		}
	}
	return resp.StatusCode, resp.Header, out, rawBody
}

func TestHTTPRechazosAutenticacion(t *testing.T) {
	ts := nuevoServidorPrueba()
	defer ts.Close()
	tokValido := firmarParaRol(t, "gerente")
	partes := strings.Split(tokValido, ".")
	tokAlterado := partes[0] + "." + partes[1] + ".firma_invalida"
	tokNone := "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0.eyJzdWIiOiJ1Iiwicm9sIjoiZ2VyZW50ZSIsImV4cCI6OTk5OTk5OTk5OX0."
	tokAdmin := "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1Iiwicm9sIjoiYWRtaW4iLCJleHAiOjk5OTk5OTk5OTl9.invalid"
	tokVencido, err := autenticacion.FirmarToken(
		autenticacion.OpcionesToken{Sub: "gerente", Rol: "gerente", Minutos: 1},
		secretoHTTP,
		time.Now().Add(-5*time.Minute),
	)
	if err != nil {
		t.Fatalf("no se pudo firmar token vencido: %v", err)
	}

	casos := []struct {
		nombre string
		auth   string
	}{
		{"sin token", ""},
		{"esquema distinto", "Basic abc"},
		{"token alterado", "Bearer " + tokAlterado},
		{"token vencido", "Bearer " + tokVencido},
		{"algoritmo none", "Bearer " + tokNone},
		{"rol desconocido", "Bearer " + tokAdmin},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			status, headers, _, body := enviarMCP(t, ts.Client(), ts.URL, c.auth, "", "", map[string]any{
				"jsonrpc": "2.0",
				"id":      1,
				"method":  "tools/list",
			})
			if status != http.StatusUnauthorized {
				t.Fatalf("status esperado 401, obtenido %d", status)
			}
			if !strings.HasPrefix(headers.Get("WWW-Authenticate"), "Bearer") {
				t.Fatalf("falta encabezado WWW-Authenticate Bearer: %q", headers.Get("WWW-Authenticate"))
			}
			tok := strings.TrimPrefix(c.auth, "Bearer ")
			if tok != "" && c.auth != tok && strings.Contains(body, tok) {
				t.Fatalf("la respuesta 401 no debe filtrar el token: %q", body)
			}
			if strings.Contains(body, string(secretoHTTP)) {
				t.Fatalf("la respuesta 401 no debe filtrar el secreto")
			}
		})
	}
}

func TestHTTPOrigenNoPermitido(t *testing.T) {
	ts := nuevoServidorPrueba()
	defer ts.Close()
	tok := firmarParaRol(t, "gerente")

	req, err := http.NewRequest(http.MethodPost, ts.URL, bytes.NewBufferString(`{"jsonrpc":"2.0","id":1,"method":"tools/list"}`))
	if err != nil {
		t.Fatalf("NewRequest falló: %v", err)
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json, text/event-stream")
	req.Header.Set("Authorization", "Bearer "+tok)
	req.Header.Set("Origin", "https://sitio-no-autorizado.example")

	resp, err := ts.Client().Do(req)
	if err != nil {
		t.Fatalf("Do falló: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusForbidden {
		t.Fatalf("status esperado 403 por Origin externo, obtenido %d", resp.StatusCode)
	}
}

func TestCapacidadesResourcesYPromptPorRol(t *testing.T) {
	ts := nuevoServidorPrueba()
	defer ts.Close()

	esperadoTools := map[string][]string{
		"cliente":      {"consultar", "describir_vista", "listar_vistas"},
		"farmaceutico": {"consultar", "describir_vista", "listar_vistas"},
		"gerente":      {"consultar", "describir_vista", "explicar_consulta", "listar_vistas"},
	}

	for _, rol := range autenticacion.Roles {
		t.Run(rol, func(t *testing.T) {
			authHeader := "Bearer " + firmarParaRol(t, rol)
			status, headers, initResp, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, "", "", map[string]any{
				"jsonrpc": "2.0",
				"id":      1,
				"method":  "initialize",
				"params": map[string]any{
					"protocolVersion": "2025-03-26",
					"capabilities":    map[string]any{},
					"clientInfo":      map[string]any{"name": "prueba-go", "version": "1.0.0"},
				},
			})
			if status != http.StatusOK || initResp["error"] != nil {
				t.Fatalf("initialize falló: status=%d resp=%v", status, initResp)
			}
			sessionID := headers.Get("Mcp-Session-Id")
			protoVersion := "2025-03-26"
			if res, ok := initResp["result"].(map[string]any); ok {
				if pv, ok := res["protocolVersion"].(string); ok && pv != "" {
					protoVersion = pv
				}
			}

			// Notificación initialized (200 o 202 según modo de sesión).
			sInit, _, _, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0",
				"method":  "notifications/initialized",
			})
			if sInit != http.StatusOK && sInit != http.StatusAccepted {
				t.Fatalf("notifications/initialized status inesperado: %d", sInit)
			}

			// Tools por rol
			_, _, toolsResp, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 2, "method": "tools/list",
			})
			rawTools := toolsResp["result"].(map[string]any)["tools"].([]any)
			nombres := make([]string, 0, len(rawTools))
			for _, item := range rawTools {
				nombres = append(nombres, item.(map[string]any)["name"].(string))
			}
			slices.Sort(nombres)
			if !slices.Equal(nombres, esperadoTools[rol]) {
				t.Fatalf("tools inesperadas para %s: %v", rol, nombres)
			}

			// Resources y template
			_, _, resResp, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 3, "method": "resources/list",
			})
			rawResources := resResp["result"].(map[string]any)["resources"].([]any)
			if len(rawResources) != 1 || rawResources[0].(map[string]any)["uri"] != "bd://vistas" {
				t.Fatalf("resources inesperados: %v", rawResources)
			}

			_, _, tplResp, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 4, "method": "resources/templates/list",
			})
			rawTemplates := tplResp["result"].(map[string]any)["resourceTemplates"].([]any)
			if len(rawTemplates) != 1 || rawTemplates[0].(map[string]any)["uriTemplate"] != "bd://vistas/{nombre}" {
				t.Fatalf("templates inesperados: %v", rawTemplates)
			}

			// Esquema prohibido -> mcp.ResourceNotFoundError (go-sdk v1.9.1 devuelve -32602 "Resource not found")
			_, _, errProhibido, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 5, "method": "resources/read",
				"params": map[string]any{"uri": "bd://vistas/pg_catalog.pg_roles"},
			})
			errObj, ok := errProhibido["error"].(map[string]any)
			if !ok || errObj["code"] != float64(-32602) || errObj["message"] != "Resource not found" {
				t.Fatalf("se esperaba ResourceNotFoundError (-32602, Resource not found), obtenido: %v", errProhibido)
			}
			dataObj, ok := errObj["data"].(map[string]any)
			if !ok || dataObj["uri"] != "bd://vistas/pg_catalog.pg_roles" {
				t.Fatalf("falta data.uri esperado en ResourceNotFoundError: %v", errProhibido)
			}

			// Sin pool disponible -> no debe enmascararse como ResourceNotFoundError ni hacer panic
			_, _, errSinBD, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 6, "method": "resources/read",
				"params": map[string]any{"uri": "bd://vistas/vistas.v_catalogo"},
			})
			errSinBDObj, ok := errSinBD["error"].(map[string]any)
			if !ok || errSinBDObj["code"] == float64(-32602) || errSinBDObj["message"] == "Resource not found" {
				t.Fatalf("error de BD no debe devolverse como ResourceNotFoundError: %v", errSinBD)
			}

			// Prompts: listado, llamada válida y validación de argumento vacío
			_, _, promptsResp, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 7, "method": "prompts/list",
			})
			rawPrompts := promptsResp["result"].(map[string]any)["prompts"].([]any)
			if len(rawPrompts) != 1 || rawPrompts[0].(map[string]any)["name"] != "pregunta_a_sql" {
				t.Fatalf("prompts inesperados: %v", rawPrompts)
			}

			_, _, getPromptResp, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 8, "method": "prompts/get",
				"params": map[string]any{
					"name":      "pregunta_a_sql",
					"arguments": map[string]any{"pregunta": "¿Qué productos están disponibles?"},
				},
			})
			if getPromptResp["error"] != nil {
				t.Fatalf("prompts/get falló: %v", getPromptResp)
			}
			msgs := getPromptResp["result"].(map[string]any)["messages"].([]any)
			textoMsg := msgs[0].(map[string]any)["content"].(map[string]any)["text"].(string)
			for _, esperado := range []string{"listar_vistas", "describir_vista", "consultar", "bd://vistas", "¿Qué productos están disponibles?"} {
				if !strings.Contains(textoMsg, esperado) {
					t.Fatalf("falta %q en prompt de %s: %s", esperado, rol, textoMsg)
				}
			}
			tieneExplicar := strings.Contains(textoMsg, "explicar_consulta")
			if (rol == "gerente") != tieneExplicar {
				t.Fatalf("mención a explicar_consulta incorrecta para %s: %v", rol, tieneExplicar)
			}

			_, _, getPromptVacio, _ := enviarMCP(t, ts.Client(), ts.URL, authHeader, sessionID, protoVersion, map[string]any{
				"jsonrpc": "2.0", "id": 9, "method": "prompts/get",
				"params": map[string]any{
					"name":      "pregunta_a_sql",
					"arguments": map[string]any{"pregunta": "   "},
				},
			})
			if getPromptVacio["error"] == nil {
				t.Fatalf("se esperaba error al enviar pregunta vacía en prompts/get")
			}
		})
	}
}
