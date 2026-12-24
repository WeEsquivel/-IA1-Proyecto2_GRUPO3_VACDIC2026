package tests

import (
	"os"
	"path/filepath"
	"testing"

	"robotin/soporte/internal/catalogo"
)

func cargar(t *testing.T) *catalogo.Contenido {
	t.Helper()
	c, err := catalogo.Cargar(catalogoTemporal(t))
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func TestPrecioExacto(t *testing.T) {
	c := cargar(t)
	casos := []struct {
		consulta, presentacion string
		precio                 float64
	}{
		{"Ibuprofeno", "", 15},
		{"ibuprofeno", "tabletas 400 mg x 20", 15},
		{"Ibuprofeno 400 mg", "", 15},
		{"acetaminofen", "", 10},
		{"ACETAMINOFÉN", "", 10},
		{"Amoxicilina", "", 55},
	}
	for _, caso := range casos {
		p := catalogo.BuscarPrecio(c.Productos, caso.consulta, caso.presentacion)
		if !p.Encontrado || len(p.Resultados) != 1 || p.Resultados[0].PrecioQ != caso.precio {
			t.Errorf("%q: se esperaba Q%.2f y llegó %+v", caso.consulta, caso.precio, p)
		}
	}
}

func TestPrecioNuncaSeInventa(t *testing.T) {
	c := cargar(t)
	trampas := []struct{ consulta, presentacion string }{
		{"Viagra", ""},
		{"Producto inexistente", ""},
		{"Ibuprofeno 800 mg", ""},
		{"Ibuprofeno", "jarabe 120 ml"},
		{"Paracetamol 1 g", ""},
		{"", ""},
		{"Tabletas", ""},
	}
	for _, caso := range trampas {
		p := catalogo.BuscarPrecio(c.Productos, caso.consulta, caso.presentacion)
		if p.Encontrado || len(p.Resultados) != 0 {
			t.Errorf("%q con %q no debía devolver precio: %+v", caso.consulta, caso.presentacion, p)
		}
	}
}

func TestPresentacionInexistenteListaLasReales(t *testing.T) {
	p := catalogo.BuscarPrecio(cargar(t).Productos, "Ibuprofeno 800 mg", "")
	if len(p.Opciones) != 1 || p.Opciones[0] != "tabletas 400 mg x 20" {
		t.Fatalf("debía listar las presentaciones reales: %+v", p)
	}
}

func TestNombreParcialDevuelveCadaPrecioExacto(t *testing.T) {
	p := catalogo.BuscarPrecio(cargar(t).Productos, "Suero", "")
	if !p.Encontrado || len(p.Resultados) != 2 {
		t.Fatalf("se esperaban dos productos: %+v", p)
	}
}

func TestFilaCitada(t *testing.T) {
	c := cargar(t)
	if c.Productos[0].Fila != 2 || c.Productos[9].Fila != 11 {
		t.Fatalf("la fila debe contar el encabezado como la 1: %d y %d", c.Productos[0].Fila, c.Productos[9].Fila)
	}
}

func TestCatalogoConColumnasEnOtroOrden(t *testing.T) {
	dir := t.TempDir()
	escribir(t, dir, "catalogo.csv", "precio_q,producto,presentacion,requiere_receta\n12.50,Gasa,caja x 10,no\n")
	c, err := catalogo.Cargar(dir)
	if err != nil || len(c.Productos) != 1 || c.Productos[0].PrecioQ != 12.5 || c.Productos[0].Nombre != "Gasa" {
		t.Fatalf("no leyó por encabezado: %v %+v", err, c)
	}
}

func TestCatalogoSinPrecioFalla(t *testing.T) {
	dir := t.TempDir()
	escribir(t, dir, "catalogo.csv", "producto,presentacion\nGasa,caja\n")
	if _, err := catalogo.Cargar(dir); err == nil {
		t.Fatal("debía rechazar un catálogo sin columna de precio")
	}
	if _, err := catalogo.Cargar(filepath.Join(dir, "no-existe")); err == nil {
		t.Fatal("debía fallar con un directorio inexistente")
	}
	_ = os.Remove(filepath.Join(dir, "catalogo.csv"))
}

func TestFragmentosPorSeccion(t *testing.T) {
	c := cargar(t)
	if len(c.Fragmentos) != 3 {
		t.Fatalf("se esperaban 3 fragmentos y hay %d", len(c.Fragmentos))
	}
	for _, f := range c.Fragmentos {
		if f.Documento == "" || f.Seccion == "" {
			t.Errorf("fragmento sin fuente: %+v", f)
		}
	}
}
