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
import {
  crearClienteBdMcp,
  ErrorClienteBd,
  validarFechaCorte,
  type ProveedorClientes,
} from "./clienteBd.js";
import type { ConfigServidor } from "./config.js";
import { respuestaErrorTool } from "./errores.js";
import {
  ErrorValidacionKmeans,
  evaluarK,
  resumenSegmentacion,
  segmentarClientes,
  type ResultadoSegmentacion,
} from "./kmeans.js";

export interface EstadoMarketing {
  segmentacionActual: ResultadoSegmentacion | null;
}

export interface OpcionesServidorMcp {
  proveedorClientes?: ProveedorClientes | null;
  estado?: EstadoMarketing;
}

function crearEstadoInicial(): EstadoMarketing {
  return { segmentacionActual: null };
}

function enviarJson(res: ServerResponse, status: number, cuerpo: unknown, extraHeaders?: Record<string, string>) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    ...extraHeaders,
  });
  res.end(JSON.stringify(cuerpo));
}

function mapearErrorKmeans(err: unknown) {
  if (err instanceof ErrorValidacionKmeans) {
    return respuestaErrorTool("ARGUMENTO_INVALIDO", err.message);
  }
  if (err instanceof ErrorClienteBd) {
    return respuestaErrorTool(err.codigo, err.message);
  }
  console.error("[marketing] error inesperado en clustering");
  return respuestaErrorTool("ERROR_INTERNO", "No se pudo completar el análisis de segmentación.");
}

export function construirMcpParaUsuario(
  usuario: UsuarioToken,
  artefactos: ArtefactosMarketing = artefactosVacios(),
  opciones: OpcionesServidorMcp = {},
): McpServer {
  const server = new McpServer({
    name: "robotin-marketing",
    version: "1.0.0",
  });
  const estado = opciones.estado ?? crearEstadoInicial();
  const proveedor = opciones.proveedorClientes ?? null;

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

  // Tools de segmentación, resource y prompt visibles únicamente para gerente (contratos.md, sección 4).
  if (usuario.rol === "gerente") {
    server.registerTool(
      "evaluar_k",
      {
        title: "Evaluar K (K-means)",
        description: "Evalúa valores de K usando inercia y coeficiente de silueta sobre los clientes de la farmacia.",
        inputSchema: {
          k_min: z.number().int().min(2).max(12).default(2).describe("Valor mínimo de K a evaluar"),
          k_max: z.number().int().min(2).max(12).optional().describe("Valor máximo de K a evaluar (por defecto hasta 6)"),
          variables: z.array(z.string().min(1)).optional().describe("Subconjunto de variables numéricas a utilizar"),
          fecha_corte: z.string().optional().describe("Fecha máxima de ventas a incluir (YYYY-MM-DD)"),
          semilla: z.number().int().min(0).default(42).describe("Semilla para reproducibilidad"),
        },
      },
      async ({ k_min, k_max, variables, fecha_corte, semilla }) => {
        if (!proveedor) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            "BD_MCP_URL no está configurada en el servidor de Marketing.",
          );
        }
        try {
          const corte = validarFechaCorte(fecha_corte);
          const clientes = await proveedor.obtenerPerfilClientes(corte);
          const resultado = evaluarK(clientes, {
            kMin: k_min,
            kMax: k_max,
            variables,
            fechaCorte: corte,
            semilla,
          });
          return {
            content: [{ type: "text", text: JSON.stringify(resultado) }],
          };
        } catch (err) {
          return mapearErrorKmeans(err);
        }
      },
    );

    server.registerTool(
      "segmentar_clientes",
      {
        title: "Segmentar clientes (K-means)",
        description: "Ejecuta K-means sobre los clientes de la farmacia y guarda la segmentación activa en memoria.",
        inputSchema: {
          k: z.number().int().min(2).max(12).describe("Cantidad de segmentos a generar"),
          variables: z.array(z.string().min(1)).optional().describe("Subconjunto de variables numéricas a utilizar"),
          fecha_corte: z.string().optional().describe("Fecha máxima de ventas a incluir (YYYY-MM-DD)"),
          semilla: z.number().int().min(0).default(42).describe("Semilla para reproducibilidad"),
        },
      },
      async ({ k, variables, fecha_corte, semilla }) => {
        if (!proveedor) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            "BD_MCP_URL no está configurada en el servidor de Marketing.",
          );
        }
        try {
          const corte = validarFechaCorte(fecha_corte);
          const clientes = await proveedor.obtenerPerfilClientes(corte);
          const segmentacion = segmentarClientes(clientes, {
            k,
            variables,
            fechaCorte: corte,
            semilla,
          });
          estado.segmentacionActual = segmentacion;
          return {
            content: [{ type: "text", text: JSON.stringify(resumenSegmentacion(segmentacion)) }],
          };
        } catch (err) {
          return mapearErrorKmeans(err);
        }
      },
    );

    server.registerTool(
      "describir_segmento",
      {
        title: "Describir segmento",
        description: "Devuelve el perfil detallado de un segmento de la segmentación activa.",
        inputSchema: {
          segmento_id: z.number().int().min(0).describe("Identificador del segmento (0 a K-1)"),
        },
      },
      async ({ segmento_id }) => {
        const seg = estado.segmentacionActual;
        if (!seg) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            "Aún no hay una segmentación activa. Ejecute primero segmentar_clientes.",
          );
        }
        const perfil = seg.segmentos.find((s) => s.segmento_id === segmento_id);
        if (!perfil) {
          return respuestaErrorTool(
            "NO_ENCONTRADO",
            `No existe el segmento ${segmento_id} en la segmentación actual (0 a ${seg.k - 1}).`,
          );
        }
        return {
          content: [
            {
              type: "text",
              text: JSON.stringify({
                fecha_referencia: seg.fecha_referencia,
                fecha_corte: seg.fecha_corte,
                variables: seg.variables,
                ...perfil,
              }),
            },
          ],
        };
      },
    );

    server.registerTool(
      "segmento_de_cliente",
      {
        title: "Segmento de cliente",
        description: "Indica a qué segmento pertenece un cliente específico en la segmentación activa.",
        inputSchema: {
          cliente_id: z.number().int().min(1).describe("Identificador del cliente"),
        },
      },
      async ({ cliente_id }) => {
        const seg = estado.segmentacionActual;
        if (!seg) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            "Aún no hay una segmentación activa. Ejecute primero segmentar_clientes.",
          );
        }
        const asignacion = seg.asignaciones[cliente_id];
        if (!asignacion) {
          return respuestaErrorTool(
            "NO_ENCONTRADO",
            `El cliente ${cliente_id} no aparece en la segmentación actual.`,
          );
        }
        const perfil = seg.segmentos.find((s) => s.segmento_id === asignacion.segmento_id);
        return {
          content: [
            {
              type: "text",
              text: JSON.stringify({
                fecha_referencia: seg.fecha_referencia,
                fecha_corte: seg.fecha_corte,
                cliente_id: asignacion.cliente_id,
                nombre: asignacion.nombre,
                segmento_id: asignacion.segmento_id,
                etiqueta: perfil?.etiqueta ?? "Segmento",
                distancia_centroide: asignacion.distancia_centroide,
                valores_cliente: asignacion.valores,
                centroides_segmento: perfil?.centroides ?? null,
              }),
            },
          ],
        };
      },
    );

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
  opciones: OpcionesServidorMcp = {},
): Server {
  const estado = opciones.estado ?? crearEstadoInicial();
  const proveedorClientes =
    opciones.proveedorClientes !== undefined
      ? opciones.proveedorClientes
      : config.bdMcpUrl
        ? crearClienteBdMcp({ bdMcpUrl: config.bdMcpUrl, jwtSecreto: config.jwtSecreto })
        : null;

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

    const server = construirMcpParaUsuario(usuario, artefactos, {
      estado,
      proveedorClientes,
    });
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
