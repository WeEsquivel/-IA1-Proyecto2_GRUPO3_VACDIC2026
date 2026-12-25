package autenticacion

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"time"

	"github.com/golang-jwt/jwt/v5"
	"github.com/modelcontextprotocol/go-sdk/auth"
)

const (
	Tolerancia      = 30 * time.Second
	DuracionMaxima  = 5 * time.Minute
	MinutosMaximos  = 5
	LargoMinSecreto = 32
)

var Roles = []string{"cliente", "farmaceutico", "gerente"}

type OpcionesToken struct {
	Sub        string
	Rol        string
	ClienteID  *int
	SucursalID *int
	Minutos    int
}

// Reclamos sigue docs/contratos.md (sección 2.2) y omite iat para evitar
// rechazos por desfase de reloj entre computadoras (igual que robotin/app/tokens.py).
type Reclamos struct {
	Rol        string `json:"rol"`
	ClienteID  *int   `json:"cliente_id,omitempty"`
	SucursalID *int   `json:"sucursal_id,omitempty"`
	jwt.RegisteredClaims
}

func EsTokenServicio(sub string) bool {
	return strings.HasPrefix(strings.TrimSpace(sub), "servicio:")
}

func FirmarToken(op OpcionesToken, secreto []byte, ahora time.Time) (string, error) {
	if len(secreto) < LargoMinSecreto {
		return "", fmt.Errorf("JWT_SECRETO debe tener al menos %d caracteres", LargoMinSecreto)
	}

	sub := strings.TrimSpace(op.Sub)
	if sub == "" {
		return "", errors.New("sub es obligatorio")
	}

	if !slices.Contains(Roles, op.Rol) {
		return "", fmt.Errorf("rol inválido %q: usa cliente, farmaceutico o gerente", op.Rol)
	}

	if op.Minutos < 1 || op.Minutos > MinutosMaximos {
		return "", fmt.Errorf("minutos debe estar entre 1 y %d", MinutosMaximos)
	}

	esServicio := EsTokenServicio(sub)

	if op.ClienteID != nil {
		if op.Rol != "cliente" || esServicio {
			return "", errors.New("cliente_id solo aplica a tokens de sesión con rol cliente")
		}
		if *op.ClienteID <= 0 {
			return "", errors.New("cliente_id debe ser un entero positivo")
		}
	} else if op.Rol == "cliente" && !esServicio {
		return "", errors.New("cliente_id es obligatorio para tokens de sesión con rol cliente")
	}

	if op.SucursalID != nil {
		if op.Rol != "farmaceutico" || esServicio {
			return "", errors.New("sucursal_id solo aplica a tokens de sesión con rol farmaceutico")
		}
		if *op.SucursalID <= 0 {
			return "", errors.New("sucursal_id debe ser un entero positivo")
		}
	} else if op.Rol == "farmaceutico" && !esServicio {
		return "", errors.New("sucursal_id es obligatorio para tokens de sesión con rol farmaceutico")
	}

	expira := ahora.Add(time.Duration(op.Minutos) * time.Minute)
	reclamos := Reclamos{
		Rol:        op.Rol,
		ClienteID:  op.ClienteID,
		SucursalID: op.SucursalID,
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   sub,
			ExpiresAt: jwt.NewNumericDate(expira),
		},
	}

	token := jwt.NewWithClaims(jwt.SigningMethodHS256, reclamos)
	firmado, err := token.SignedString(secreto)
	if err != nil {
		return "", errors.New("no se pudo firmar el token")
	}
	return firmado, nil
}

// VerificarToken valida HS256, expiración y límites con las mismas reglas que soporte.
func VerificarToken(tokenTexto string, secreto []byte) (*Reclamos, error) {
	if len(secreto) < LargoMinSecreto {
		return nil, fmt.Errorf("JWT_SECRETO debe tener al menos %d caracteres", LargoMinSecreto)
	}

	var r Reclamos
	_, err := jwt.ParseWithClaims(tokenTexto, &r, func(*jwt.Token) (any, error) { return secreto, nil },
		jwt.WithValidMethods([]string{"HS256"}),
		jwt.WithExpirationRequired(),
		jwt.WithLeeway(Tolerancia))
	if err != nil {
		return nil, errors.New("token no válido")
	}
	if r.Subject == "" || !slices.Contains(Roles, r.Rol) {
		return nil, errors.New("identidad no válida")
	}
	if time.Until(r.ExpiresAt.Time) > DuracionMaxima+Tolerancia {
		return nil, errors.New("vigencia mayor a 5 minutos")
	}
	return &r, nil
}

// Verificador adapta VerificarToken al middleware Bearer del SDK de MCP.
func Verificador(secreto []byte) auth.TokenVerifier {
	return func(_ context.Context, token string, _ *http.Request) (*auth.TokenInfo, error) {
		r, err := VerificarToken(token, secreto)
		if err != nil {
			return nil, fmt.Errorf("%w: %v", auth.ErrInvalidToken, err)
		}
		extra := map[string]any{"rol": r.Rol}
		if r.ClienteID != nil {
			extra["cliente_id"] = *r.ClienteID
		}
		if r.SucursalID != nil {
			extra["sucursal_id"] = *r.SucursalID
		}
		return &auth.TokenInfo{
			UserID:     r.Subject,
			Expiration: r.ExpiresAt.Time,
			Extra:      extra,
		}, nil
	}
}

func RolDe(info *auth.TokenInfo) string {
	rol, _ := info.Extra["rol"].(string)
	return rol
}
