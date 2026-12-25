package bd

import (
"context"
"fmt"
"net"
"net/url"
"os"
"strconv"
"strings"
"time"

"github.com/jackc/pgx/v5/pgxpool"

"robotin/base-datos/internal/autenticacion"
)

var usuarioBD = map[string]string{
"cliente":      "robotin_cliente",
"farmaceutico": "robotin_farmaceutico",
"gerente":      "robotin_gerente",
}

// AbrirPools abre un pool por rol usando el usuario de PostgreSQL definido en roles.sql.
func AbrirPools(ctx context.Context) (map[string]*pgxpool.Pool, error) {
host := valor("BD_HOST", "localhost")
puerto := valor("BD_PUERTO", "5432")
nombre := valor("BD_NOMBRE", "farmacia")

if _, err := strconv.ParseUint(puerto, 10, 16); err != nil {
return nil, fmt.Errorf("BD_PUERTO inválido: %q", puerto)
}

pools := make(map[string]*pgxpool.Pool, len(autenticacion.Roles))
for _, rol := range autenticacion.Roles {
envClave := "BD_CLAVE_" + strings.ToUpper(rol)
clave := os.Getenv(envClave)
if clave == "" {
CerrarPools(pools)
return nil, fmt.Errorf("falta la variable de entorno %s", envClave)
}

usuario := usuarioBD[rol]
dsn := (&url.URL{
Scheme: "postgres",
User:   url.UserPassword(usuario, clave),
Host:   net.JoinHostPort(host, puerto),
Path:   "/" + nombre,
}).String()

cfg, err := pgxpool.ParseConfig(dsn)
if err != nil {
CerrarPools(pools)
return nil, fmt.Errorf("configuración inválida para %s", usuario)
}
cfg.MaxConns = 4
cfg.ConnConfig.RuntimeParams["application_name"] = "robotin-bd-" + rol

pool, err := pgxpool.NewWithConfig(ctx, cfg)
if err != nil {
CerrarPools(pools)
return nil, fmt.Errorf("no se pudo crear el pool para %s", usuario)
}

pingCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
err = pool.Ping(pingCtx)
cancel()
if err != nil {
pool.Close()
CerrarPools(pools)
return nil, fmt.Errorf("no se pudo conectar con %s: %w", usuario, err)
}

pools[rol] = pool
}
return pools, nil
}

func CerrarPools(pools map[string]*pgxpool.Pool) {
for _, p := range pools {
p.Close()
}
}

func valor(nombre, porDefecto string) string {
if v := os.Getenv(nombre); v != "" {
return v
}
return porDefecto
}
