package servidor

import (
	"context"
	"fmt"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func (s *Servicio) prompts(srv *mcp.Server) {
	srv.AddPrompt(&mcp.Prompt{
		Name:        "atencion_cliente",
		Description: "Guía para responder una consulta de un cliente usando solo el catálogo y las políticas",
		Arguments:   []*mcp.PromptArgument{{Name: "consulta", Description: "Pregunta del cliente", Required: true}},
	}, func(_ context.Context, req *mcp.GetPromptRequest) (*mcp.GetPromptResult, error) {
		consulta := req.Params.Arguments["consulta"]
		return mensaje(fmt.Sprintf(
			"Consulta del cliente: %s\n"+
				"Usa buscar_producto, consultar_precio o consultar_politica según corresponda. "+
				"Responde solo con lo que devuelvan las herramientas y cita el documento y la fila o sección. "+
				"Si no aparece, dilo con claridad y no des precios aproximados. "+
				"Si el producto requiere receta, indícalo.", consulta)), nil
	})

	srv.AddPrompt(&mcp.Prompt{
		Name:        "comparar_productos",
		Description: "Guía para comparar dos productos del catálogo",
		Arguments: []*mcp.PromptArgument{
			{Name: "producto_a", Description: "Primer producto", Required: true},
			{Name: "producto_b", Description: "Segundo producto", Required: true},
		},
	}, func(_ context.Context, req *mcp.GetPromptRequest) (*mcp.GetPromptResult, error) {
		a, b := req.Params.Arguments["producto_a"], req.Params.Arguments["producto_b"]
		return mensaje(fmt.Sprintf(
			"Compara %s con %s.\n"+
				"Llama a consultar_precio para cada uno y presenta presentación, categoría, laboratorio, precio y si requiere receta. "+
				"Cita la fila del catálogo de cada dato. Si uno no existe, dilo y no lo reemplaces por otro.", a, b)), nil
	})
}

func mensaje(texto string) *mcp.GetPromptResult {
	return &mcp.GetPromptResult{Messages: []*mcp.PromptMessage{{Role: "user", Content: &mcp.TextContent{Text: texto}}}}
}
