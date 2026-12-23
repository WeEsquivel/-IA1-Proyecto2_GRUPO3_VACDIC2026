package catalogo

import (
	"crypto/sha256"
	"encoding/csv"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"unicode"

	"golang.org/x/text/unicode/norm"
)

const NombreCatalogo = "catalogo.csv"

const maxFragmento = 1200

type Producto struct {
	Fila           int     `json:"fila"`
	Nombre         string  `json:"producto"`
	Presentacion   string  `json:"presentacion"`
	Categoria      string  `json:"categoria"`
	Laboratorio    string  `json:"laboratorio"`
	PrecioQ        float64 `json:"precio_q"`
	RequiereReceta bool    `json:"requiere_receta"`
}

type Fragmento struct {
	ID        string
	Documento string
	Seccion   string
	Texto     string
}

type Documento struct {
	ID     string `json:"id"`
	Titulo string `json:"titulo"`
	Tipo   string `json:"tipo"`
	Texto  string `json:"-"`
}

type Contenido struct {
	Productos  []Producto
	Fragmentos []Fragmento
	Documentos []Documento
	Huella     string
}

func Normalizar(s string) string {
	var b strings.Builder
	espacio := true
	for _, r := range norm.NFD.String(strings.ToLower(s)) {
		switch {
		case unicode.Is(unicode.Mn, r):
		case unicode.IsLetter(r) || unicode.IsDigit(r):
			b.WriteRune(r)
			espacio = false
		default:
			if !espacio {
				b.WriteByte(' ')
				espacio = true
			}
		}
	}
	return strings.TrimSpace(b.String())
}

func Cargar(dir string) (*Contenido, error) {
	productos, err := leerProductos(filepath.Join(dir, NombreCatalogo))
	if err != nil {
		return nil, err
	}
	c := &Contenido{Productos: productos}
	c.Documentos = append(c.Documentos, Documento{ID: strings.TrimSuffix(NombreCatalogo, ".csv"), Titulo: "Catálogo de productos", Tipo: "catalogo"})

	archivos, err := filepath.Glob(filepath.Join(dir, "*.md"))
	if err != nil {
		return nil, err
	}
	sort.Strings(archivos)
	huella := sha256.New()
	tabla, err := os.ReadFile(filepath.Join(dir, NombreCatalogo))
	if err != nil {
		return nil, err
	}
	huella.Write(tabla)
	for _, ruta := range archivos {
		datos, err := os.ReadFile(ruta)
		if err != nil {
			return nil, err
		}
		nombre := filepath.Base(ruta)
		fmt.Fprintf(huella, "%s\n%s", nombre, datos)
		id := strings.TrimSuffix(nombre, ".md")
		texto := string(datos)
		fragmentos := partir(nombre, id, texto)
		titulo := id
		if len(fragmentos) > 0 && fragmentos[0].Seccion != "" {
			titulo = fragmentos[0].Seccion
		}
		c.Documentos = append(c.Documentos, Documento{ID: id, Titulo: titulo, Tipo: "politica", Texto: texto})
		c.Fragmentos = append(c.Fragmentos, fragmentos...)
	}
	c.Huella = hex.EncodeToString(huella.Sum(nil))
	return c, nil
}

func leerProductos(ruta string) ([]Producto, error) {
	f, err := os.Open(ruta)
	if err != nil {
		return nil, fmt.Errorf("no se pudo abrir %s: %w", NombreCatalogo, err)
	}
	defer f.Close()
	lector := csv.NewReader(f)
	lector.FieldsPerRecord = -1
	lector.TrimLeadingSpace = true
	encabezado, err := lector.Read()
	if err != nil {
		return nil, fmt.Errorf("el catálogo está vacío: %w", err)
	}
	columnas := map[string]int{}
	for i, nombre := range encabezado {
		columnas[Normalizar(strings.TrimPrefix(nombre, "\ufeff"))] = i
	}
	for _, requerida := range []string{"producto", "precio q"} {
		if _, ok := columnas[requerida]; !ok {
			return nil, fmt.Errorf("al catálogo le falta la columna %q", requerida)
		}
	}
	campo := func(fila []string, nombre string) string {
		if i, ok := columnas[nombre]; ok && i < len(fila) {
			return strings.TrimSpace(fila[i])
		}
		return ""
	}
	var productos []Producto
	for {
		fila, err := lector.Read()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, fmt.Errorf("catálogo: %w", err)
		}
		linea, _ := lector.FieldPos(0)
		nombre := campo(fila, "producto")
		if nombre == "" {
			continue
		}
		precio, err := strconv.ParseFloat(strings.ReplaceAll(campo(fila, "precio q"), ",", "."), 64)
		if err != nil {
			return nil, fmt.Errorf("catálogo, fila %d: precio no válido", linea)
		}
		productos = append(productos, Producto{
			Fila: linea, Nombre: nombre, Presentacion: campo(fila, "presentacion"),
			Categoria: campo(fila, "categoria"), Laboratorio: campo(fila, "laboratorio"),
			PrecioQ: precio, RequiereReceta: esSi(campo(fila, "requiere receta")),
		})
	}
	return productos, nil
}

func esSi(s string) bool {
	switch Normalizar(s) {
	case "si", "true", "1", "t", "yes":
		return true
	}
	return false
}

// el precio no entra en el vector
func (p Producto) TextoIndexado() string {
	partes := []string{p.Nombre, p.Presentacion, p.Categoria, p.Laboratorio}
	var limpias []string
	for _, s := range partes {
		if s != "" {
			limpias = append(limpias, s)
		}
	}
	return strings.Join(limpias, ", ")
}

func partir(archivo, id, texto string) []Fragmento {
	var fragmentos []Fragmento
	seccion := ""
	var cuerpo []string
	cerrar := func() {
		contenido := strings.TrimSpace(strings.Join(cuerpo, "\n"))
		cuerpo = nil
		if contenido == "" {
			return
		}
		for _, parte := range trozos(contenido) {
			fragmentos = append(fragmentos, Fragmento{
				ID:        fmt.Sprintf("%s#%d", id, len(fragmentos)+1),
				Documento: archivo, Seccion: seccion, Texto: parte,
			})
		}
	}
	for _, linea := range strings.Split(strings.ReplaceAll(texto, "\r\n", "\n"), "\n") {
		if strings.HasPrefix(linea, "#") {
			cerrar()
			seccion = strings.TrimSpace(strings.TrimLeft(linea, "#"))
			continue
		}
		cuerpo = append(cuerpo, linea)
	}
	cerrar()
	return fragmentos
}

func trozos(texto string) []string {
	if len(texto) <= maxFragmento {
		return []string{texto}
	}
	var salida []string
	actual := ""
	for _, parrafo := range strings.Split(texto, "\n\n") {
		if actual != "" && len(actual)+len(parrafo) > maxFragmento {
			salida = append(salida, strings.TrimSpace(actual))
			actual = ""
		}
		actual += parrafo + "\n\n"
	}
	if strings.TrimSpace(actual) != "" {
		salida = append(salida, strings.TrimSpace(actual))
	}
	return salida
}

type Precio struct {
	Encontrado bool       `json:"encontrado"`
	Motivo     string     `json:"motivo,omitempty"`
	Resultados []Producto `json:"resultados"`
	Opciones   []string   `json:"presentaciones_disponibles"`
}

// sin nombre exacto no hay precio
func BuscarPrecio(productos []Producto, consulta, presentacion string) Precio {
	respuesta := Precio{Resultados: []Producto{}, Opciones: []string{}}
	q := Normalizar(consulta)
	if q == "" {
		respuesta.Motivo = "No se indicó el producto."
		return respuesta
	}
	var mismoNombre []Producto
	for _, p := range productos {
		n := Normalizar(p.Nombre)
		if n == q || contieneTokens(q, n) {
			mismoNombre = append(mismoNombre, p)
		}
	}
	if len(mismoNombre) == 0 {
		for _, p := range productos {
			if contieneTokens(Normalizar(p.Nombre), q) {
				mismoNombre = append(mismoNombre, p)
			}
		}
	}
	if len(mismoNombre) == 0 {
		respuesta.Motivo = "Ese producto no está en el catálogo."
		return respuesta
	}
	for _, p := range mismoNombre {
		respuesta.Opciones = append(respuesta.Opciones, p.Presentacion)
	}

	pedido := Normalizar(presentacion)
	if pedido == "" {
		pedido = sobrante(q, mismoNombre)
	}
	if pedido == "" {
		respuesta.Encontrado = true
		respuesta.Resultados = mismoNombre
		return respuesta
	}
	for _, p := range mismoNombre {
		if contieneTokens(Normalizar(p.Presentacion), pedido) {
			respuesta.Resultados = append(respuesta.Resultados, p)
		}
	}
	if len(respuesta.Resultados) == 0 {
		respuesta.Motivo = "Ese producto existe, pero no con esa presentación."
		return respuesta
	}
	respuesta.Encontrado = true
	return respuesta
}

func sobrante(q string, candidatos []Producto) string {
	for _, p := range candidatos {
		n := Normalizar(p.Nombre)
		if strings.HasPrefix(q, n) {
			return strings.TrimSpace(strings.TrimPrefix(q, n))
		}
	}
	return ""
}

func contieneTokens(a, b string) bool {
	if b == "" {
		return false
	}
	palabras := map[string]bool{}
	for _, t := range strings.Fields(a) {
		palabras[t] = true
	}
	for _, t := range strings.Fields(b) {
		if !palabras[t] {
			return false
		}
	}
	return true
}

func BuscarPorPalabras(productos []Producto, consulta string) []Producto {
	vistas := map[string]bool{}
	for _, t := range strings.Fields(Normalizar(consulta)) {
		if len(t) >= 4 {
			vistas[t] = true
		}
	}
	var salida []Producto
	for _, p := range productos {
		nombre := strings.Fields(Normalizar(p.Nombre))
		for _, t := range nombre {
			if vistas[t] {
				salida = append(salida, p)
				break
			}
		}
	}
	return salida
}
