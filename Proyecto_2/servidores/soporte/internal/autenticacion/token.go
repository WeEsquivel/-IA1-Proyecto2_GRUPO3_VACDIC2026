package autenticacion

import (
	"context"
	"fmt"
	"net/http"
	"slices"
	"time"

	"github.com/golang-jwt/jwt/v5"
	"github.com/modelcontextprotocol/go-sdk/auth"
)

const (
	Tolerancia      = 30 * time.Second
	DuracionMaxima  = 5 * time.Minute
	LargoMinSecreto = 32
)

var Roles = []string{"cliente", "farmaceutico", "gerente"}

type reclamos struct {
	Rol string `json:"rol"`
	jwt.RegisteredClaims
}

func Verificador(secreto []byte) auth.TokenVerifier {
	return func(_ context.Context, token string, _ *http.Request) (*auth.TokenInfo, error) {
		var r reclamos
		_, err := jwt.ParseWithClaims(token, &r, func(*jwt.Token) (any, error) { return secreto, nil },
			jwt.WithValidMethods([]string{"HS256"}),
			jwt.WithExpirationRequired(),
			jwt.WithLeeway(Tolerancia))
		if err != nil {
			return nil, fmt.Errorf("%w: token no válido", auth.ErrInvalidToken)
		}
		if r.Subject == "" || !slices.Contains(Roles, r.Rol) {
			return nil, fmt.Errorf("%w: identidad no válida", auth.ErrInvalidToken)
		}
		if time.Until(r.ExpiresAt.Time) > DuracionMaxima+Tolerancia {
			return nil, fmt.Errorf("%w: vigencia mayor a 5 minutos", auth.ErrInvalidToken)
		}
		return &auth.TokenInfo{UserID: r.Subject, Expiration: r.ExpiresAt.Time, Extra: map[string]any{"rol": r.Rol}}, nil
	}
}

func RolDe(info *auth.TokenInfo) string {
	rol, _ := info.Extra["rol"].(string)
	return rol
}
