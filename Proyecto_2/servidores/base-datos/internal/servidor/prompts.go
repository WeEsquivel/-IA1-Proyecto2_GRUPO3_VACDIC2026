package servidor

import (
"context"

"github.com/modelcontextprotocol/go-sdk/mcp"
)

func (s *Servicio) prompts(srv *mcp.Server) {
srv.AddPrompt(&mcp.Prompt{
Name:        "pregunta_a_sql",
Description: "Convierte una pregunta en español en una consulta SELECT sobre las vistas permitidas",
Arguments:   []*mcp.PromptArgument{{Name: "pregunta", Description: "La pregunta del usuario", Required: true}},
}, func(_ context.Context, req *mcp.GetPromptRequest) (*mcp.GetPromptResult, error) {
contenido := "Responde esta pregunta con datos de la farmacia: " + req.Params.Arguments["pregunta"] + "\n\n" +
"1. Usa listar_vistas para ver qué puedes consultar.\n" +
"2. Usa describir_vista en las vistas que necesites.\n" +
"3. Escribe UNA sentencia SELECT y ejecútala con consultar.\n" +
"4. Responde en español y muestra el SQL que usaste.\n" +
"Si la información no está en las vistas permitidas, dilo: no intentes otras tablas."
return &mcp.GetPromptResult{
Messages: []*mcp.PromptMessage{{Role: "user", Content: &mcp.TextContent{Text: contenido}}},
}, nil
})
}
