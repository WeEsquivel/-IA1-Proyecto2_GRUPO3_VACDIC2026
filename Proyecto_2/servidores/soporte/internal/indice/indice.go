package indice

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/philippgille/chromem-go"

	"robotin/soporte/internal/catalogo"
)

const (
	coleccionProductos = "productos"
	coleccionPoliticas = "politicas"
	archivoMeta        = "meta.json"
)

// nomic usa un prefijo distinto para documentos y consultas
type Embedder interface {
	Documento(ctx context.Context, texto string) ([]float32, error)
	Consulta(ctx context.Context, texto string) ([]float32, error)
}

type Ollama struct {
	Base    string
	Modelo  string
	Cliente *http.Client
}

func NuevoOllama(base, modelo string) *Ollama {
	return &Ollama{Base: strings.TrimRight(base, "/"), Modelo: modelo, Cliente: &http.Client{Timeout: 180 * time.Second}}
}

func (o *Ollama) Documento(ctx context.Context, t string) ([]float32, error) {
	return o.embeber(ctx, "search_document: "+t)
}

func (o *Ollama) Consulta(ctx context.Context, t string) ([]float32, error) {
	return o.embeber(ctx, "search_query: "+t)
}

func (o *Ollama) embeber(ctx context.Context, texto string) ([]float32, error) {
	cuerpo, _ := json.Marshal(map[string]any{"model": o.Modelo, "input": texto})
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, o.Base+"/api/embed", bytes.NewReader(cuerpo))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := o.Cliente.Do(req)
	if err != nil {
		return nil, fmt.Errorf("no se pudo llamar a Ollama: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("Ollama respondió %d", resp.StatusCode)
	}
	var datos struct {
		Embeddings [][]float32 `json:"embeddings"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&datos); err != nil {
		return nil, err
	}
	if len(datos.Embeddings) == 0 || len(datos.Embeddings[0]) == 0 {
		return nil, errors.New("Ollama no devolvió el vector")
	}
	return datos.Embeddings[0], nil
}

type Meta struct {
	Modelo     string    `json:"modelo"`
	Construido time.Time `json:"construido"`
	Productos  int       `json:"productos"`
	Fragmentos int       `json:"fragmentos"`
	Documentos int       `json:"documentos"`
	Huella     string    `json:"huella"`
}

type Hallazgo struct {
	Similitud float32
	Meta      map[string]string
	Texto     string
}

type Indice struct {
	catalogoDir string
	dir         string
	emb         Embedder
	modelo      string

	mu        sync.RWMutex
	db        *chromem.DB
	contenido *catalogo.Contenido
	meta      *Meta
}

func Abrir(catalogoDir, indiceDir string, emb Embedder, modelo string) (*Indice, error) {
	contenido, err := catalogo.Cargar(catalogoDir)
	if err != nil {
		return nil, err
	}
	db, err := chromem.NewPersistentDB(filepath.Join(indiceDir, "vectores"), false)
	if err != nil {
		return nil, err
	}
	i := &Indice{catalogoDir: catalogoDir, dir: indiceDir, emb: emb, modelo: modelo, db: db, contenido: contenido}
	if datos, err := os.ReadFile(filepath.Join(indiceDir, archivoMeta)); err == nil {
		var m Meta
		if json.Unmarshal(datos, &m) == nil && m.Modelo == modelo && m.Huella == contenido.Huella && i.db.GetCollection(coleccionProductos, nil) != nil {
			i.meta = &m
		}
	}
	return i, nil
}

func (i *Indice) Listo() bool {
	i.mu.RLock()
	defer i.mu.RUnlock()
	return i.meta != nil
}

func (i *Indice) Meta() *Meta {
	i.mu.RLock()
	defer i.mu.RUnlock()
	if i.meta == nil {
		return nil
	}
	copia := *i.meta
	return &copia
}

func (i *Indice) Contenido() *catalogo.Contenido {
	i.mu.RLock()
	defer i.mu.RUnlock()
	return i.contenido
}

func sinEmbeber(context.Context, string) ([]float32, error) {
	return nil, errors.New("las consultas se vectorizan fuera de chromem")
}

func (i *Indice) Reindexar(ctx context.Context) (Meta, error) {
	contenido, err := catalogo.Cargar(i.catalogoDir)
	if err != nil {
		return Meta{}, err
	}
	productos := make([]chromem.Document, 0, len(contenido.Productos))
	for _, p := range contenido.Productos {
		v, err := i.emb.Documento(ctx, p.TextoIndexado())
		if err != nil {
			return Meta{}, err
		}
		productos = append(productos, chromem.Document{
			ID: "catalogo:" + strconv.Itoa(p.Fila), Embedding: v, Content: p.TextoIndexado(),
			Metadata: map[string]string{"documento": catalogo.NombreCatalogo, "fila": strconv.Itoa(p.Fila)},
		})
	}
	politicas := make([]chromem.Document, 0, len(contenido.Fragmentos))
	for _, f := range contenido.Fragmentos {
		v, err := i.emb.Documento(ctx, f.Seccion+"\n"+f.Texto)
		if err != nil {
			return Meta{}, err
		}
		politicas = append(politicas, chromem.Document{
			ID: f.ID, Embedding: v, Content: f.Texto,
			Metadata: map[string]string{"documento": f.Documento, "seccion": f.Seccion},
		})
	}

	i.mu.Lock()
	defer i.mu.Unlock()
	for nombre, documentos := range map[string][]chromem.Document{coleccionProductos: productos, coleccionPoliticas: politicas} {
		if err := i.db.DeleteCollection(nombre); err != nil {
			return Meta{}, err
		}
		col, err := i.db.CreateCollection(nombre, nil, sinEmbeber)
		if err != nil {
			return Meta{}, err
		}
		if len(documentos) > 0 {
			if err := col.AddDocuments(ctx, documentos, 1); err != nil {
				return Meta{}, err
			}
		}
	}
	meta := Meta{Modelo: i.modelo, Construido: time.Now().UTC().Truncate(time.Second),
		Productos: len(productos), Fragmentos: len(politicas), Documentos: len(contenido.Documentos),
		Huella: contenido.Huella}
	datos, _ := json.MarshalIndent(meta, "", "  ")
	if err := os.WriteFile(filepath.Join(i.dir, archivoMeta), datos, 0o644); err != nil {
		return Meta{}, err
	}
	i.contenido = contenido
	i.meta = &meta
	return meta, nil
}

var ErrSinIndice = errors.New("el índice todavía no se ha construido")

func (i *Indice) BuscarProductos(ctx context.Context, texto string, n int) ([]Hallazgo, error) {
	return i.buscar(ctx, coleccionProductos, texto, n)
}

func (i *Indice) BuscarPoliticas(ctx context.Context, texto string, n int) ([]Hallazgo, error) {
	return i.buscar(ctx, coleccionPoliticas, texto, n)
}

func (i *Indice) buscar(ctx context.Context, nombre, texto string, n int) ([]Hallazgo, error) {
	if !i.Listo() {
		return nil, ErrSinIndice
	}
	vector, err := i.emb.Consulta(ctx, texto)
	if err != nil {
		return nil, err
	}
	i.mu.RLock()
	defer i.mu.RUnlock()
	col := i.db.GetCollection(nombre, nil)
	if col == nil || col.Count() == 0 {
		return nil, nil
	}
	if n > col.Count() {
		n = col.Count()
	}
	resultados, err := col.QueryEmbedding(ctx, vector, n, nil, nil)
	if err != nil {
		return nil, err
	}
	salida := make([]Hallazgo, 0, len(resultados))
	for _, r := range resultados {
		salida = append(salida, Hallazgo{Similitud: r.Similarity, Meta: r.Metadata, Texto: r.Content})
	}
	return salida, nil
}
