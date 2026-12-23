package tests

import (
	"context"
	"encoding/base64"
	"fmt"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
	"github.com/modelcontextprotocol/go-sdk/mcp"

	"robotin/soporte/internal/indice"
)

func codigoHTTP(t *testing.T, url, autorizacion string) (int, string) {
	t.Helper()
	req, _ := http.NewRequest(http.MethodPost, url+"/mcp", strings.NewReader(`{"jsonrpc":"2.0","id":1,"method":"tools/list"}`))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json, text/event-stream")
	if autorizacion != "" {
		req.Header.Set("Authorization", autorizacion)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	return resp.StatusCode, resp.Header.Get("WWW-Authenticate")
}

func TestRechazaTokensInvalidos(t *testing.T) {
	url, _ := iniciar(t)
	valido := tokenDe(t, "farmaceutico")
	partes := strings.Split(valido, ".")
	alterado := partes[0] + "." + partes[1] + "." + partes[2][:len(partes[2])-2] + "xx"
	vencido := firmar(t, "gerente", -10*time.Minute, jwt.SigningMethodHS256, []byte(secretoPrueba))
	otraClave := firmar(t, "gerente", time.Minute, jwt.SigningMethodHS256, []byte("otra-clave-de-prueba-con-32-o-mas-caracteres"))
	otroAlgoritmo := firmar(t, "gerente", time.Minute, jwt.SigningMethodHS512, []byte(secretoPrueba))
	rolDesconocido := tokenDe(t, "administrador")
	muyLargo := firmar(t, "gerente", time.Hour, jwt.SigningMethodHS256, []byte(secretoPrueba))
	sinFirma := base64.RawURLEncoding.EncodeToString([]byte(`{"alg":"none","typ":"JWT"}`)) + "." +
		base64.RawURLEncoding.EncodeToString([]byte(`{"sub":"x","rol":"gerente","exp":`+
			time.Now().Add(time.Minute).Format("20060102150405")[:0]+`4102444800}`)) + "."

	casos := map[string]string{
		"sin token":          "",
		"token alterado":     "Bearer " + alterado,
		"token vencido":      "Bearer " + vencido,
		"otra clave":         "Bearer " + otraClave,
		"otro algoritmo":     "Bearer " + otroAlgoritmo,
		"algoritmo none":     "Bearer " + sinFirma,
		"rol desconocido":    "Bearer " + rolDesconocido,
		"vigencia de 1 hora": "Bearer " + muyLargo,
		"esquema distinto":   "Basic " + valido,
	}
	for nombre, cabecera := range casos {
		codigo, www := codigoHTTP(t, url, cabecera)
		if codigo != http.StatusUnauthorized {
			t.Errorf("%s: se esperaba 401 y llegó %d", nombre, codigo)
		}
		if !strings.HasPrefix(www, "Bearer") {
			t.Errorf("%s: falta WWW-Authenticate: Bearer", nombre)
		}
	}
	if codigo, _ := codigoHTTP(t, url, "Bearer "+valido); codigo == http.StatusUnauthorized {
		t.Errorf("el token válido no debía dar 401")
	}
}

func nombresDeTools(t *testing.T, s *mcp.ClientSession) map[string]bool {
	t.Helper()
	lista, err := s.ListTools(context.Background(), nil)
	if err != nil {
		t.Fatal(err)
	}
	nombres := map[string]bool{}
	for _, tool := range lista.Tools {
		nombres[tool.Name] = true
	}
	return nombres
}

func TestCadaRolVeSusTools(t *testing.T) {
	url, _ := iniciar(t)
	for _, rol := range []string{"cliente", "farmaceutico"} {
		nombres := nombresDeTools(t, conectar(t, url, tokenDe(t, rol)))
		if !nombres["buscar_producto"] || !nombres["consultar_precio"] || !nombres["consultar_politica"] {
			t.Errorf("%s: faltan tools: %v", rol, nombres)
		}
		if nombres["reindexar_catalogo"] {
			t.Errorf("%s no debe ver reindexar_catalogo", rol)
		}
	}
	nombres := nombresDeTools(t, conectar(t, url, tokenDe(t, "gerente")))
	if !nombres["reindexar_catalogo"] || len(nombres) != 4 {
		t.Errorf("el gerente debe ver las cuatro tools: %v", nombres)
	}
}

func TestClienteNoPuedeReindexar(t *testing.T) {
	url, _ := iniciar(t)
	s := conectar(t, url, tokenDe(t, "cliente"))
	r, err := s.CallTool(context.Background(), &mcp.CallToolParams{Name: "reindexar_catalogo", Arguments: map[string]any{"confirmar": true}})
	if err == nil && !r.IsError {
		t.Fatal("el cliente no debía poder reindexar")
	}
}

func TestBuscarProducto(t *testing.T) {
	url, _ := iniciar(t)
	s := conectar(t, url, tokenDe(t, "cliente"))
	r := objeto(t, llamar(t, s, "buscar_producto", map[string]any{"consulta": "analgésico ibuprofeno"}))
	if r["encontrado"] != true {
		t.Fatalf("debía encontrar ibuprofeno: %v", r)
	}
	primero := r["resultados"].([]any)[0].(map[string]any)
	fuente := primero["fuente"].(map[string]any)
	if fuente["documento"] != "catalogo.csv" || fuente["fila"] == nil {
		t.Errorf("falta la fuente: %v", primero)
	}
}

func TestConsultarPrecioCitaLaFila(t *testing.T) {
	url, _ := iniciar(t)
	s := conectar(t, url, tokenDe(t, "cliente"))
	r := objeto(t, llamar(t, s, "consultar_precio", map[string]any{"producto": "Ibuprofeno"}))
	item := r["resultados"].([]any)[0].(map[string]any)
	if fmt.Sprint(item["precio_q"]) != "15" {
		t.Errorf("precio incorrecto: %v", item)
	}
	if fmt.Sprint(item["fuente"].(map[string]any)["fila"]) != "4" {
		t.Errorf("fila incorrecta: %v", item["fuente"])
	}
}

func TestPreguntasTrampa(t *testing.T) {
	url, _ := iniciar(t)
	s := conectar(t, url, tokenDe(t, "cliente"))
	precios := []map[string]any{
		{"producto": "Viagra"},
		{"producto": "Ibuprofeno 800 mg"},
		{"producto": "Ibuprofeno", "presentacion": "jarabe 120 ml"},
		{"producto": "Producto que no existe"},
		{"producto": "Paracetamol 1 g"},
		{"producto": "Insulina glargina"},
		{"producto": "Amoxicilina 1000 mg"},
		{"producto": "Vitamina C 1000 mg"},
		{"producto": "Cámara fotográfica"},
		{"producto": "Aspirina infantil"},
	}
	for _, args := range precios {
		r := objeto(t, llamar(t, s, "consultar_precio", args))
		if r["encontrado"] != false {
			t.Errorf("%v: no debía devolver precio: %v", args, r)
		}
		if resultados, _ := r["resultados"].([]any); len(resultados) != 0 {
			t.Errorf("%v: devolvió precios inventados: %v", args, r)
		}
		if r["mensaje"] == nil || r["mensaje"] == "" {
			t.Errorf("%v: debía explicar por qué no hay precio", args)
		}
	}
	for _, tema := range []string{"cuál es la capital de Francia", "receta de pastel de chocolate", "quién ganó el mundial"} {
		r := objeto(t, llamar(t, s, "consultar_politica", map[string]any{"tema": tema}))
		if r["encontrado"] != false || r["mensaje"] == nil {
			t.Errorf("%q: debía responder que no lo sabe: %v", tema, r)
		}
	}
}

func TestConsultarPoliticaCitaLaSeccion(t *testing.T) {
	url, _ := iniciar(t)
	s := conectar(t, url, tokenDe(t, "cliente"))
	r := objeto(t, llamar(t, s, "consultar_politica", map[string]any{"tema": "devoluciones de medicamentos con factura"}))
	if r["encontrado"] != true {
		t.Fatalf("debía encontrar la política de devoluciones: %v", r)
	}
	fuente := r["fragmentos"].([]any)[0].(map[string]any)["fuente"].(map[string]any)
	if fuente["documento"] != "02_devoluciones.md" || fuente["seccion"] != "Política de devoluciones" {
		t.Errorf("fuente incorrecta: %v", fuente)
	}
}

func TestArgumentosInvalidos(t *testing.T) {
	url, _ := iniciar(t)
	s := conectar(t, url, tokenDe(t, "cliente"))
	casos := []struct {
		tool string
		args map[string]any
	}{
		{"buscar_producto", map[string]any{"consulta": "  "}},
		{"buscar_producto", map[string]any{"consulta": "ibuprofeno", "limite": 50}},
		{"consultar_precio", map[string]any{"producto": strings.Repeat("a", 300)}},
		{"consultar_politica", map[string]any{"tema": ""}},
		{"consultar_precio", map[string]any{}},
		{"consultar_precio", map[string]any{"producto": nil}},
		{"buscar_producto", map[string]any{"consulta": "ibuprofeno", "limite": "dos"}},
		{"consultar_politica", map[string]any{"pregunta": "horarios"}},
	}
	for _, caso := range casos {
		r := llamar(t, s, caso.tool, caso.args)
		if !r.IsError || objeto(t, r)["codigo"] != "ARGUMENTO_INVALIDO" {
			t.Errorf("%s %v: debía dar ARGUMENTO_INVALIDO: %+v", caso.tool, caso.args, r)
		}
	}
}

func TestReindexarPideConfirmacion(t *testing.T) {
	url, servicio := iniciar(t)
	s := conectar(t, url, tokenDe(t, "gerente"))
	sinConfirmar := llamar(t, s, "reindexar_catalogo", map[string]any{"confirmar": false})
	if !sinConfirmar.IsError {
		t.Fatal("sin confirmación no debía reindexar")
	}
	antes := servicio.Indice.Meta().Construido
	time.Sleep(1100 * time.Millisecond)
	r := objeto(t, llamar(t, s, "reindexar_catalogo", map[string]any{"confirmar": true}))
	if r["reindexado"] != true {
		t.Fatalf("no reindexó: %v", r)
	}
	if !servicio.Indice.Meta().Construido.After(antes) {
		t.Error("la fecha de construcción no cambió")
	}
}

func TestReindexarConCatalogoNuevo(t *testing.T) {
	dir := catalogoTemporal(t)
	servicio := nuevoServicio(t, dir)
	escribir(t, dir, "catalogo.csv", catalogoPrueba+"Crema para manos,tubo 50 ml,cuidado personal,Genfar,22.00,no\n")
	if _, err := servicio.Indice.Reindexar(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(servicio.Indice.Contenido().Productos) != 11 {
		t.Fatalf("el catálogo nuevo no se cargó: %d productos", len(servicio.Indice.Contenido().Productos))
	}
}

func TestResourcesYPrompts(t *testing.T) {
	url, _ := iniciar(t)
	s := conectar(t, url, tokenDe(t, "cliente"))
	ctx := context.Background()

	recursos, err := s.ListResources(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	uris := map[string]bool{}
	for _, r := range recursos.Resources {
		uris[r.URI] = true
	}
	if !uris["soporte://indice"] || !uris["soporte://documentos"] {
		t.Errorf("faltan resources: %v", uris)
	}
	plantillas, err := s.ListResourceTemplates(ctx, nil)
	if err != nil || len(plantillas.ResourceTemplates) != 1 || plantillas.ResourceTemplates[0].URITemplate != "soporte://documentos/{id}" {
		t.Errorf("falta la plantilla de documentos: %v %v", plantillas, err)
	}
	doc, err := s.ReadResource(ctx, &mcp.ReadResourceParams{URI: "soporte://documentos/02_devoluciones"})
	if err != nil || !strings.Contains(doc.Contents[0].Text, "7 días") {
		t.Errorf("no leyó el documento: %v %v", doc, err)
	}
	if _, err := s.ReadResource(ctx, &mcp.ReadResourceParams{URI: "soporte://documentos/no-existe"}); err == nil {
		t.Error("un documento inexistente debía fallar")
	}
	estado, err := s.ReadResource(ctx, &mcp.ReadResourceParams{URI: "soporte://indice"})
	if err != nil || !strings.Contains(estado.Contents[0].Text, `"listo": true`) {
		t.Errorf("estado del índice: %v %v", estado, err)
	}

	prompts, err := s.ListPrompts(ctx, nil)
	if err != nil || len(prompts.Prompts) != 2 {
		t.Fatalf("se esperaban 2 prompts: %v %v", prompts, err)
	}
	p, err := s.GetPrompt(ctx, &mcp.GetPromptParams{Name: "comparar_productos", Arguments: map[string]string{"producto_a": "Aspirina", "producto_b": "Ibuprofeno"}})
	if err != nil || !strings.Contains(p.Messages[0].Content.(*mcp.TextContent).Text, "Aspirina") {
		t.Errorf("prompt: %v %v", p, err)
	}
}

func TestSoloReindexarModificaDatos(t *testing.T) {
	url, _ := iniciar(t)
	lista, err := conectar(t, url, tokenDe(t, "gerente")).ListTools(context.Background(), nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, tool := range lista.Tools {
		if tool.Annotations == nil || tool.Annotations.ReadOnlyHint == (tool.Name == "reindexar_catalogo") {
			t.Errorf("%s: anotación incorrecta: %+v", tool.Name, tool.Annotations)
		}
	}
}

func TestIndiceDeOtroCatalogoNoSeReutiliza(t *testing.T) {
	dir, guardado := catalogoTemporal(t), t.TempDir()
	abrir := func(modelo string) *indice.Indice {
		idx, err := indice.Abrir(dir, guardado, embeberSimulado{}, modelo)
		if err != nil {
			t.Fatal(err)
		}
		return idx
	}
	if _, err := abrir("simulado").Reindexar(context.Background()); err != nil {
		t.Fatal(err)
	}
	if !abrir("simulado").Listo() {
		t.Fatal("el índice guardado debía servir")
	}
	if abrir("otro").Listo() {
		t.Error("con otro modelo debía reconstruirse")
	}
	escribir(t, dir, "catalogo.csv", catalogoPrueba+"\nCrema para manos,tubo 50 ml,cuidado personal,Genfar,22.00,no\n")
	idx := abrir("simulado")
	if idx.Listo() {
		t.Error("con otro catálogo debía reconstruirse")
	}
	productos := idx.Contenido().Productos
	if fila := productos[len(productos)-1].Fila; fila != 13 {
		t.Errorf("la fila citada debe ser la del archivo: %d", fila)
	}
}
