import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { z } from "zod";
import {
  artefactosVacios,
  buscarReglasProducto,
  type ArtefactosMarketing,
} from "./artefactos.js";
import { origenPermitido, verificarToken, type UsuarioToken } from "./autenticacion.js";
import type { ConfigServidor } from "./config.js";
import { respuestaErrorTool } from "./errores.js";

function enviarJson(res: ServerResponse, status: number, cuerpo: unknown, extraHeaders?: Record<string, string>) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    ...extraHeaders,
  });
  res.end(JSON.stringify(cuerpo));
}

export function construirMcpParaUsuario(
  usuario: UsuarioToken,
  artefactos: ArtefactosMarketing = artefactosVacios(),
): McpServer {
  const server = new McpServer({
    name: "robotin-marketing",
    version: "1.0.0",
  });

  // Tool visible para cliente, farmaceutico y gerente (contratos.md, sección 4).
  server.registerTool(
    "productos_relacionados",
    {
      title: "Productos relacionados",
      description: "Devuelve productos relacionados según las reglas de asociación cargadas desde models/reglas.",
      inputSchema: {
        producto: z.string().min(1).describe("Nombre o ID del producto base"),
        limite: z.number().int().min(1).max(10).default(3).describe("Máximo de sugerencias"),
      },
    },
    async ({ producto, limite }) => {
      if (!artefactos.reglas.disponible || !artefactos.reglas.datos) {
        return respuestaErrorTool(
          "NO_DISPONIBLE",
          "Las reglas de asociación no están disponibles en este momento.",
        );
      }

      const hallazgo = buscarReglasProducto(artefactos.reglas.datos, producto, limite);
      if (!hallazgo.encontrado) {
        const mensaje =
          hallazgo.motivo === "sin_reglas"
            ? `No hay reglas de asociación para '${hallazgo.producto ?? producto.trim()}'.`
            : `No se encontró el producto '${producto.trim()}' en las reglas cargadas.`;
        return respuestaErrorTool("NO_ENCONTRADO", mensaje);
      }

      const resultado = {
        datos_simulados: false,
        item_id: hallazgo.item_id,
        producto: hallazgo.producto,
        relacionados: hallazgo.relacionados,
      };

      return {
        content: [{ type: "text", text: JSON.stringify(resultado) }],
      };
    },
  );

  // Resource y prompt visibles únicamente para gerente (contratos.md, sección 4).
  if (usuario.rol === "gerente") {
    server.registerResource(
      "reglas-asociacion",
      "marketing://reglas-asociacion",
      {
        title: "Reglas de asociación",
        description: "Reglas, combos y métricas cargadas desde models/reglas.",
        mimeType: "application/json",
      },
      async (uri) => ({
        contents: [
          {
            uri: uri.href,
            mimeType: "application/json",
            text: JSON.stringify(
              {
                disponible: artefactos.reglas.disponible,
                generado: artefactos.reglas.datos?.generado ?? null,
                parametros: artefactos.reglas.datos?.parametros ?? null,
                reglas: artefactos.reglas.datos?.reglas ?? [],
                combos: artefactos.reglas.datos?.combos ?? [],
                metricas: artefactos.reglas.metricas,
                ...(artefactos.reglas.motivo ? { motivo: artefactos.reglas.motivo } : {}),
              },
              null,
              2,
            ),
          },
        ],
      }),
    );

    server.registerPrompt(
      "plan_de_campanas",
      {
        title: "Plan de campañas",
        description: "Plantilla breve de campaña promocional basada en las reglas y segmentos.",
        argsSchema: {
          objetivo: z.string().min(1).describe("Objetivo de la campaña"),
        },
      },
      async ({ objetivo }) => ({
        messages: [
          {
            role: "user",
            content: {
              type: "text",
              text: `Elabora una propuesta breve de campaña para la farmacia enfocada en: ${objetivo}.`,
            },
          },
        ],
      }),
    );
  }

  return server;
}

export function crearServidorHttp(
  config: ConfigServidor,
  artefactos: ArtefactosMarketing = artefactosVacios(),
): Server {
  return createServer(async (req: IncomingMessage, res: ServerResponse) => {
    const url = new URL(req.url ?? "/", `http://${req.headers.host ?? "localhost"}`);

    if (url.pathname !== "/mcp") {
      enviarJson(res, 404, { codigo: "NO_ENCONTRADO", mensaje: "Solo existe el endpoint /mcp." });
      return;
    }

    const origin = typeof req.headers.origin === "string" ? req.headers.origin : undefined;
    if (!origenPermitido(origin, config.origenesPermitidos)) {
      enviarJson(res, 403, { codigo: "PERMISO_DENEGADO", mensaje: "Origen no permitido." });
      return;
    }

    const headersCors: Record<string, string> = origin
      ? {
          "Access-Control-Allow-Origin": origin,
          Vary: "Origin",
        }
      : {};

    if (req.method === "OPTIONS") {
      res.writeHead(204, {
        ...headersCors,
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization, Accept, mcp-session-id, mcp-protocol-version",
      });
      res.end();
      return;
    }

    const authHeader = typeof req.headers.authorization === "string" ? req.headers.authorization : undefined;
    const usuario = verificarToken(authHeader, config.jwtSecreto);
    if (!usuario) {
      enviarJson(
        res,
        401,
        { codigo: "PERMISO_DENEGADO", mensaje: "Token ausente o inválido." },
        { ...headersCors, "WWW-Authenticate": "Bearer" },
      );
      return;
    }

    if (req.method !== "POST") {
      enviarJson(
        res,
        405,
        { jsonrpc: "2.0", error: { code: -32000, message: "Método no permitido." }, id: null },
        { ...headersCors, Allow: "POST, OPTIONS" },
      );
      return;
    }

    // Registra únicamente sub y rol (nunca el token).
    console.info(`[marketing] POST /mcp sub=${usuario.sub} rol=${usuario.rol}`);

    for (const [k, v] of Object.entries(headersCors)) {
      res.setHeader(k, v);
    }

    const server = construirMcpParaUsuario(usuario, artefactos);
    const transport = new StreamableHTTPServerTransport({
      sessionIdGenerator: undefined,
      enableJsonResponse: true,
    });

    res.on("close", () => {
      void transport.close();
      void server.close();
    });

    try {
      await server.connect(transport);
      await transport.handleRequest(req, res);
    } catch {
      if (!res.headersSent) {
        enviarJson(res, 500, { codigo: "ERROR_INTERNO", mensaje: "Error interno del servidor." }, headersCors);
      }
    }
  });
}
