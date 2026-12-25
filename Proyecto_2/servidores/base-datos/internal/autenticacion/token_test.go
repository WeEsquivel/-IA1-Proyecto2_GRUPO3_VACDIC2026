package autenticacion

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/auth"
)

var secretoPrueba = []byte("secreto-de-pruebas-solo-ci-con-mas-de-32-caracteres")

func intPtr(v int) *int { return &v }

func decodificarSegmento(t *testing.T, seg string) map[string]any {
	t.Helper()
	b, err := base64.RawURLEncoding.DecodeString(seg)
	if err != nil {
		t.Fatalf("segmento base64url inválido: %v", err)
	}
	var m map[string]any
	if err := json.Unmarshal(b, &m); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	return m
}

func construirJWTPrueba(t *testing.T, header, payload map[string]any, secreto []byte) string {
	t.Helper()
	hb, err := json.Marshal(header)
	if err != nil {
		t.Fatalf("no se pudo serializar header: %v", err)
	}
	pb, err := json.Marshal(payload)
	if err != nil {
		t.Fatalf("no se pudo serializar payload: %v", err)
	}
	h := base64.RawURLEncoding.EncodeToString(hb)
	p := base64.RawURLEncoding.EncodeToString(pb)
	if header["alg"] == "none" {
		return h + "." + p + "."
	}
	mac := hmac.New(sha256.New, secreto)
	mac.Write([]byte(h + "." + p))
	return h + "." + p + "." + base64.RawURLEncoding.EncodeToString(mac.Sum(nil))
}

func TestFirmarYVerificarTokensValidos(t *testing.T) {
	ahora := time.Now().Truncate(time.Second)

	casos := []struct {
		nombre string
		op     OpcionesToken
	}{
		{
			nombre: "sesion cliente",
			op:     OpcionesToken{Sub: "cliente15", Rol: "cliente", ClienteID: intPtr(15), Minutos: 5},
		},
		{
			nombre: "sesion farmaceutico",
			op:     OpcionesToken{Sub: "farm.zona1", Rol: "farmaceutico", SucursalID: intPtr(1), Minutos: 3},
		},
		{
			nombre: "sesion gerente",
			op:     OpcionesToken{Sub: "gerente", Rol: "gerente", Minutos: 5},
		},
		{
			nombre: "servicio medicina",
			op:     OpcionesToken{Sub: "servicio:medicina", Rol: "farmaceutico", Minutos: 5},
		},
		{
			nombre: "servicio marketing",
			op:     OpcionesToken{Sub: "servicio:marketing", Rol: "gerente", Minutos: 1},
		},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			tok, err := FirmarToken(c.op, secretoPrueba, ahora)
			if err != nil {
				t.Fatalf("error inesperado al firmar: %v", err)
			}

			partes := strings.Split(tok, ".")
			if len(partes) != 3 {
				t.Fatalf("se esperaban 3 segmentos JWT, se recibieron %d", len(partes))
			}

			header := decodificarSegmento(t, partes[0])
			if header["alg"] != "HS256" {
				t.Fatalf("alg inesperado: %v", header["alg"])
			}

			payload := decodificarSegmento(t, partes[1])
			if _, existeIat := payload["iat"]; existeIat {
				t.Fatalf("no debe incluirse el claim iat")
			}

			reclamos, err := VerificarToken(tok, secretoPrueba)
			if err != nil {
				t.Fatalf("el token generado no pasó verificación: %v", err)
			}
			if reclamos.Subject != c.op.Sub || reclamos.Rol != c.op.Rol {
				t.Fatalf("identidad inesperada: sub=%q rol=%q", reclamos.Subject, reclamos.Rol)
			}
			expEsperado := ahora.Add(time.Duration(c.op.Minutos) * time.Minute)
			if !reclamos.ExpiresAt.Time.Equal(expEsperado) {
				t.Fatalf("exp inesperado: %v != %v", reclamos.ExpiresAt.Time, expEsperado)
			}
			if c.op.ClienteID != nil && (reclamos.ClienteID == nil || *reclamos.ClienteID != *c.op.ClienteID) {
				t.Fatalf("cliente_id inesperado: %v", reclamos.ClienteID)
			}
			if c.op.SucursalID != nil && (reclamos.SucursalID == nil || *reclamos.SucursalID != *c.op.SucursalID) {
				t.Fatalf("sucursal_id inesperado: %v", reclamos.SucursalID)
			}
		})
	}
}

func TestFirmarTokenRechazos(t *testing.T) {
	ahora := time.Now()
	secretoCorto := []byte("muy-corto-1234567890")

	casos := []struct {
		nombre  string
		op      OpcionesToken
		secreto []byte
	}{
		{"secreto corto", OpcionesToken{Sub: "gerente", Rol: "gerente", Minutos: 5}, secretoCorto},
		{"sub vacio", OpcionesToken{Sub: "   ", Rol: "gerente", Minutos: 5}, secretoPrueba},
		{"rol invalido", OpcionesToken{Sub: "u", Rol: "admin", Minutos: 5}, secretoPrueba},
		{"minutos cero", OpcionesToken{Sub: "gerente", Rol: "gerente", Minutos: 0}, secretoPrueba},
		{"minutos mayor a 5", OpcionesToken{Sub: "gerente", Rol: "gerente", Minutos: 6}, secretoPrueba},
		{"cliente sin cliente_id", OpcionesToken{Sub: "cliente15", Rol: "cliente", Minutos: 5}, secretoPrueba},
		{"cliente con id cero", OpcionesToken{Sub: "cliente15", Rol: "cliente", ClienteID: intPtr(0), Minutos: 5}, secretoPrueba},
		{"farmaceutico sin sucursal_id", OpcionesToken{Sub: "farm.zona1", Rol: "farmaceutico", Minutos: 5}, secretoPrueba},
		{"gerente con cliente_id", OpcionesToken{Sub: "gerente", Rol: "gerente", ClienteID: intPtr(1), Minutos: 5}, secretoPrueba},
		{"cliente con sucursal_id", OpcionesToken{Sub: "cliente15", Rol: "cliente", ClienteID: intPtr(15), SucursalID: intPtr(1), Minutos: 5}, secretoPrueba},
		{"servicio con cliente_id", OpcionesToken{Sub: "servicio:x", Rol: "cliente", ClienteID: intPtr(1), Minutos: 5}, secretoPrueba},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			if _, err := FirmarToken(c.op, c.secreto, ahora); err == nil {
				t.Fatalf("se esperaba error en caso %q", c.nombre)
			} else if strings.Contains(err.Error(), string(c.secreto)) && len(c.secreto) > 0 {
				t.Fatalf("el error no debe exponer el secreto")
			}
		})
	}
}

func TestVerificarTokenRechazos(t *testing.T) {
	ahora := time.Now()
	otroSecreto := []byte("otro-secreto-distinto-de-prueba-1234567890")
	hs256 := map[string]any{"alg": "HS256", "typ": "JWT"}

	casos := []struct {
		nombre  string
		token   string
		secreto []byte
	}{
		{"secreto corto", construirJWTPrueba(t, hs256, map[string]any{"sub": "u", "rol": "gerente", "exp": ahora.Add(time.Minute).Unix()}, secretoPrueba), []byte("corto")},
		{"formato invalido", "no-es-un-jwt", secretoPrueba},
		{"otro secreto", construirJWTPrueba(t, hs256, map[string]any{"sub": "u", "rol": "gerente", "exp": ahora.Add(time.Minute).Unix()}, otroSecreto), secretoPrueba},
		{"vencido", construirJWTPrueba(t, hs256, map[string]any{"sub": "u", "rol": "gerente", "exp": ahora.Add(-2 * time.Minute).Unix()}, secretoPrueba), secretoPrueba},
		{"algoritmo none", construirJWTPrueba(t, map[string]any{"alg": "none", "typ": "JWT"}, map[string]any{"sub": "u", "rol": "gerente", "exp": ahora.Add(time.Minute).Unix()}, secretoPrueba), secretoPrueba},
		{"algoritmo hs384", construirJWTPrueba(t, map[string]any{"alg": "HS384", "typ": "JWT"}, map[string]any{"sub": "u", "rol": "gerente", "exp": ahora.Add(time.Minute).Unix()}, secretoPrueba), secretoPrueba},
		{"sin exp", construirJWTPrueba(t, hs256, map[string]any{"sub": "u", "rol": "gerente"}, secretoPrueba), secretoPrueba},
		{"sub vacio", construirJWTPrueba(t, hs256, map[string]any{"sub": "", "rol": "gerente", "exp": ahora.Add(time.Minute).Unix()}, secretoPrueba), secretoPrueba},
		{"rol desconocido", construirJWTPrueba(t, hs256, map[string]any{"sub": "u", "rol": "admin", "exp": ahora.Add(time.Minute).Unix()}, secretoPrueba), secretoPrueba},
		{"vigencia mayor a 5 min", construirJWTPrueba(t, hs256, map[string]any{"sub": "u", "rol": "gerente", "exp": ahora.Add(6 * time.Minute).Unix()}, secretoPrueba), secretoPrueba},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			if _, err := VerificarToken(c.token, c.secreto); err == nil {
				t.Fatalf("se esperaba rechazo en %q", c.nombre)
			}
		})
	}
}

func TestVerificadorYRolDe(t *testing.T) {
	verificador := Verificador(secretoPrueba)
	tok, err := FirmarToken(OpcionesToken{Sub: "cliente15", Rol: "cliente", ClienteID: intPtr(15), Minutos: 5}, secretoPrueba, time.Now())
	if err != nil {
		t.Fatalf("no se pudo firmar token: %v", err)
	}

	info, err := verificador(context.Background(), tok, nil)
	if err != nil {
		t.Fatalf("error inesperado en Verificador: %v", err)
	}
	if info.UserID != "cliente15" || RolDe(info) != "cliente" || info.Extra["cliente_id"] != 15 {
		t.Fatalf("TokenInfo inesperado: user=%q rol=%q extra=%v", info.UserID, RolDe(info), info.Extra)
	}

	if _, err := verificador(context.Background(), "token-invalido", nil); !errors.Is(err, auth.ErrInvalidToken) {
		t.Fatalf("se esperaba auth.ErrInvalidToken, obtenido %v", err)
	}
}
