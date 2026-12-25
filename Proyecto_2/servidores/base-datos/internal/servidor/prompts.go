package servidor

import (
	"context"
	"errors"
	"fmt"
	"strings"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const maxLongitudPregunta = 1000

func (s *Servicio) prompts(srv *mcp.Server, rol string) {
	srv.AddPrompt(&mcp.Prompt{
		Name:        "pregunta_a_sql",
		Description: "Convierte una pregunta en español en una consulta SELECT sobre las vistas permitidas.",
		Arguments:   []*mcp.PromptArgument{{Name: "pregunta", Description: "Pregunta del usuario", Required: true}},
	}, func(_ context.Context, req *mcp.GetPromptRequest) (*mcp.GetPromptResult, error) {
		pregunta := strings.TrimSpace(req.Params.Arguments["pregunta"])
		if pregunta == "" {
			return nil, errors.New("el argumento pregunta es obligatorio")
		}
		if len([]rune(pregunta)) > maxLongitudPregunta {
			return nil, fmt.Errorf("el argumento pregunta admite como máximo %d caracteres", maxLongitudPregunta)
		}

		pasos := "1. Usa listar_vistas (o el recurso bd://vistas) para ver qué puedes consultar.\n" +
			"2. Usa describir_vista (o bd://vistas/{nombre}) en las vistas que necesites.\n" +
			"3. Escribe UNA sentencia SELECT de solo lectura y ejecútala con consultar.\n"
		if rol == "gerente" {
			pasos += "4. Si necesitas revisar el plan de ejecución sin correr la consulta, usa explicar_consulta.\n" +
				"5. Responde en español y muestra el SQL que usaste."
		} else {
			pasos += "4. Responde en español y muestra el SQL que usaste."
		}

		contenido := fmt.Sprintf(
			"Responde esta pregunta con datos de la farmacia (rol: %s): %s\n\n%s\n"+
				"Si la información no está en las vistas permitidas, dilo: no intentes otras tablas.",
			rol, pregunta, pasos,
		)
		return &mcp.GetPromptResult{
			Messages: []*mcp.PromptMessage{{Role: "user", Content: &mcp.TextContent{Text: contenido}}},
		}, nil
	})
}
