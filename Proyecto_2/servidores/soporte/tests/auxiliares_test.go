package tests

import (
	"context"
	"crypto/sha256"
	"math"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
	"github.com/modelcontextprotocol/go-sdk/mcp"

	"robotin/soporte/internal/catalogo"
	"robotin/soporte/internal/indice"
	"robotin/soporte/internal/servidor"
)

const secretoPrueba = "clave-de-prueba-con-mas-de-32-caracteres"

const catalogoPrueba = `producto,presentacion,categoria,laboratorio,precio_q,requiere_receta
Acetaminofén,tabletas 500 mg x 24,analgésico,Genfar,10.00,no
Aspirina,tabletas 500 mg x 20,analgésico,Bayer,28.00,no
Ibuprofeno,tabletas 400 mg x 20,analgésico,Pfizer,15.00,no
Loratadina,tabletas 10 mg x 10,antialérgico,Genfar,16.00,no
Amoxicilina,cápsulas 500 mg x 21,antibiótico,Genfar,55.00,sí
Metformina,tabletas 850 mg x 30,crónicos,Pfizer,35.00,sí
Suero oral,sobre 1 L,gastrointestinal,Genfar,9.00,no
Suero Antigamma,ampolla 10 ml,especialidades,Stark Industries Farma,250.00,sí
Vitamina C,tabletas efervescentes x 10,vitaminas,Genfar,38.00,no
Bloqueador solar,tubo 120 ml,cuidado personal,Pfizer,120.00,no
`

const devoluciones = `# Política de devoluciones

- Se aceptan devoluciones dentro de los 7 días siguientes a la compra, con la factura.
- No se aceptan devoluciones de medicamentos que requieren receta.
`

const horarios = `# Horarios y sucursales

Farmacias Robotín tiene cuatro sucursales en Guatemala: Zona 1, Zona 10, Quetzaltenango y Escuintla.
Zona 10 abre de 8:00 a 22:00 de lunes a viernes.
`

const pagos = `# Formas de pago

Se aceptan efectivo, tarjeta de crédito y tarjeta de débito en todas las sucursales.
`

type embeberSimulado struct{}

func (embeberSimulado) vector(texto string) []float32 {
	v := make([]float32, 2048)
	for _, palabra := range strings.Fields(catalogo.Normalizar(texto)) {
		if len(palabra) < 4 {
			continue
		}
		h := sha256.Sum256([]byte(palabra))
		v[(int(h[0])<<8|int(h[1]))%2048] += 1
	}
	var norma float64
	for _, x := range v {
		norma += float64(x * x)
	}
	if norma == 0 {
		v[0] = 1
		return v
	}
	for i := range v {
		v[i] /= float32(math.Sqrt(norma))
	}
	return v
}

func (e embeberSimulado) Documento(_ context.Context, t string) ([]float32, error) {
	return e.vector(t), nil
}
func (e embeberSimulado) Consulta(_ context.Context, t string) ([]float32, error) {
	return e.vector(t), nil
}

func escribir(t *testing.T, dir, nombre, contenido string) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(dir, nombre), []byte(contenido), 0o644); err != nil {
		t.Fatal(err)
	}
}

func catalogoTemporal(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	escribir(t, dir, "catalogo.csv", catalogoPrueba)
	escribir(t, dir, "02_devoluciones.md", devoluciones)
	escribir(t, dir, "01_horarios_y_sucursales.md", horarios)
	escribir(t, dir, "04_formas_de_pago.md", pagos)
	return dir
}

func nuevoServicio(t *testing.T, dir string) *servidor.Servicio {
	t.Helper()
	idx, err := indice.Abrir(dir, filepath.Join(t.TempDir(), "indice"), embeberSimulado{}, "simulado")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := idx.Reindexar(context.Background()); err != nil {
		t.Fatal(err)
	}
	return &servidor.Servicio{Indice: idx, Umbral: 0.45, UmbralPoliticas: 0.45}
}

func iniciar(t *testing.T) (string, *servidor.Servicio) {
	t.Helper()
	servicio := nuevoServicio(t, catalogoTemporal(t))
	srv := httptest.NewServer(servicio.Manejador([]byte(secretoPrueba)))
	t.Cleanup(srv.Close)
	return srv.URL, servicio
}

func firmar(t *testing.T, rol string, vigencia time.Duration, metodo jwt.SigningMethod, clave any) string {
	t.Helper()
	ahora := time.Now()
	token, err := jwt.NewWithClaims(metodo, jwt.MapClaims{
		"sub": "usuario:prueba", "rol": rol, "iat": ahora.Unix(), "exp": ahora.Add(vigencia).Unix(),
	}).SignedString(clave)
	if err != nil {
		t.Fatal(err)
	}
	return token
}

func tokenDe(t *testing.T, rol string) string {
	return firmar(t, rol, 5*time.Minute, jwt.SigningMethodHS256, []byte(secretoPrueba))
}

type conToken struct {
	token string
	base  http.RoundTripper
}

func (c conToken) RoundTrip(r *http.Request) (*http.Response, error) {
	r = r.Clone(r.Context())
	r.Header.Set("Authorization", "Bearer "+c.token)
	return c.base.RoundTrip(r)
}

func conectar(t *testing.T, url, token string) *mcp.ClientSession {
	t.Helper()
	cliente := mcp.NewClient(&mcp.Implementation{Name: "prueba", Version: "1"}, nil)
	transporte := &mcp.StreamableClientTransport{
		Endpoint:             url + "/mcp",
		HTTPClient:           &http.Client{Transport: conToken{token, http.DefaultTransport}},
		DisableStandaloneSSE: true,
	}
	ctx, cancelar := context.WithTimeout(context.Background(), 15*time.Second)
	t.Cleanup(cancelar)
	sesion, err := cliente.Connect(ctx, transporte, nil)
	if err != nil {
		t.Fatalf("no se pudo conectar: %v", err)
	}
	t.Cleanup(func() { sesion.Close() })
	return sesion
}

func llamar(t *testing.T, s *mcp.ClientSession, nombre string, args map[string]any) *mcp.CallToolResult {
	t.Helper()
	ctx, cancelar := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancelar()
	r, err := s.CallTool(ctx, &mcp.CallToolParams{Name: nombre, Arguments: args})
	if err != nil {
		t.Fatalf("%s: %v", nombre, err)
	}
	return r
}

func objeto(t *testing.T, r *mcp.CallToolResult) map[string]any {
	t.Helper()
	m, ok := r.StructuredContent.(map[string]any)
	if !ok {
		t.Fatalf("la respuesta no trae contenido estructurado: %+v", r)
	}
	return m
}
