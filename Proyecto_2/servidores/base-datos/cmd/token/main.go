package main

import (
	"flag"
	"fmt"
	"os"
	"strings"
	"time"

	"robotin/base-datos/internal/autenticacion"
)

func main() {
	rol := flag.String("rol", "", "Rol del token: cliente, farmaceutico o gerente (obligatorio)")
	sub := flag.String("sub", "prueba", "Usuario o servicio (ej. cliente15, farm.zona1, servicio:marketing)")
	clienteID := flag.Int("cliente", 0, "ID del cliente (obligatorio para sesión con rol cliente)")
	sucursalID := flag.Int("sucursal", 0, "ID de la sucursal (obligatorio para sesión con rol farmaceutico)")
	minutos := flag.Int("minutos", autenticacion.MinutosMaximos, "Vigencia en minutos (1 a 5)")
	flag.Parse()

	var clienteSet, sucursalSet bool
	flag.Visit(func(f *flag.Flag) {
		if f.Name == "cliente" {
			clienteSet = true
		}
		if f.Name == "sucursal" {
			sucursalSet = true
		}
	})

	op := autenticacion.OpcionesToken{
		Sub:     *sub,
		Rol:     strings.TrimSpace(*rol),
		Minutos: *minutos,
	}
	if clienteSet {
		v := *clienteID
		op.ClienteID = &v
	}
	if sucursalSet {
		v := *sucursalID
		op.SucursalID = &v
	}

	secreto := []byte(os.Getenv("JWT_SECRETO"))
	token, err := autenticacion.FirmarToken(op, secreto, time.Now())
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: %v\n", err)
		os.Exit(1)
	}

	fmt.Println(token)
}
