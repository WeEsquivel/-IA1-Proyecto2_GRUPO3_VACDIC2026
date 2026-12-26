import {
  createServer,
  type IncomingMessage,
  type Server,
  type ServerResponse,
} from "node:http";
import {
  McpServer,
  ResourceTemplate,
} from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { McpError } from "@modelcontextprotocol/sdk/types.js";
import { z } from "zod";
import {
  calcularClientesEnRiesgo,
  calcularRiesgoAbandono,
  ErrorAbandono,
  resumenModeloAbandono,
  type CrearTensorFn,
} from "./abandono.js";
import {
  artefactosVacios,
  buscarReglasProducto,
  type ArtefactosMarketing,
} from "./artefactos.js";
import {
  origenPermitido,
  verificarToken,
  type UsuarioToken,
} from "./autenticacion.js";
import { ErrorCampana, proponerCampana } from "./campanas.js";
import {
  crearClienteBdMcp,
  ErrorClienteBd,
  validarFechaCorte,
  type ProveedorClientes,
} from "./clienteBd.js";
import type { ConfigServidor } from "./config.js";
import { respuestaErrorTool } from "./errores.js";
import {
  CATALOGO_VARIABLES,
  ErrorValidacionKmeans,
  evaluarK,
  resumenSegmentacion,
  segmentarClientes,
  VARIABLES_SEGMENTACION_DEFECTO,
  type ResultadoSegmentacion,
} from "./kmeans.js";

export interface EstadoMarketing {
  segmentacionActual: ResultadoSegmentacion | null;
}

export interface OpcionesServidorMcp {
  proveedorClientes?: ProveedorClientes | null;
  estado?: EstadoMarketing;
  crearTensorOnnx?: CrearTensorFn;
}

function crearEstadoInicial(): EstadoMarketing {
  return { segmentacionActual: null };
}

function enviarJson(
  res: ServerResponse,
  status: number,
  cuerpo: unknown,
  extraHeaders?: Record<string, string>,
) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    ...extraHeaders,
  });
  res.end(JSON.stringify(cuerpo));
}

function mapearErrorMarketing(err: unknown, contexto: string) {
  if (err instanceof ErrorValidacionKmeans) {
    return respuestaErrorTool("ARGUMENTO_INVALIDO", err.message);
  }
  if (
    err instanceof ErrorClienteBd ||
    err instanceof ErrorAbandono ||
    err instanceof ErrorCampana
  ) {
    return respuestaErrorTool(err.codigo, err.message);
  }
  console.error(`[marketing] error inesperado en ${contexto}`);
  return respuestaErrorTool(
    "ERROR_INTERNO",
    `No se pudo completar ${contexto}.`,
  );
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
      description:
        "Devuelve productos relacionados según las reglas de asociación cargadas desde models/reglas.",
      inputSchema: {
        producto: z.string().min(1).describe("Nombre o ID del producto base"),
        limite: z
          .number()
          .int()
          .min(1)
          .max(10)
          .default(3)
          .describe("Máximo de sugerencias"),
      },
    },
    async ({ producto, limite }) => {
      if (!artefactos.reglas.disponible || !artefactos.reglas.datos) {
        return respuestaErrorTool(
          "NO_DISPONIBLE",
          "Las reglas de asociación no están disponibles en este momento.",
        );
      }

      const hallazgo = buscarReglasProducto(
        artefactos.reglas.datos,
        producto,
        limite,
      );
      if (!hallazgo.encontrado) {
        const mensaje =
          hallazgo.motivo === "sin_reglas"
            ? `No hay reglas de asociación para '${hallazgo.producto ?? producto.trim()}'.`
            : `No se encontró el producto '${producto.trim()}' en las reglas cargadas.`;
        return respuestaErrorTool("NO_ENCONTRADO", mensaje);
      }

      return {
        content: [
          {
            type: "text",
            text: JSON.stringify({
              datos_simulados: false,
              item_id: hallazgo.item_id,
              producto: hallazgo.producto,
              relacionados: hallazgo.relacionados,
            }),
          },
        ],
      };
    },
  );

  // Tools, resources y prompts exclusivos para gerente (contratos.md, sección 4).
  if (usuario.rol === "gerente") {
    server.registerTool(
      "evaluar_k",
      {
        title: "Evaluar K (K-means)",
        description:
          "Evalúa valores de K usando inercia y coeficiente de silueta sobre los clientes de la farmacia.",
        inputSchema: {
          k_min: z
            .number()
            .int()
            .min(2)
            .max(12)
            .default(2)
            .describe("Valor mínimo de K a evaluar"),
          k_max: z
            .number()
            .int()
            .min(2)
            .max(12)
            .optional()
            .describe("Valor máximo de K a evaluar (por defecto hasta 6)"),
          variables: z
            .array(z.string().min(1))
            .optional()
            .describe("Subconjunto de variables numéricas a utilizar"),
          fecha_corte: z
            .string()
            .optional()
            .describe("Fecha máxima de ventas a incluir (YYYY-MM-DD)"),
          semilla: z
            .number()
            .int()
            .min(0)
            .default(42)
            .describe("Semilla para reproducibilidad"),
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
          return mapearErrorMarketing(err, "evaluar_k");
        }
      },
    );

    server.registerTool(
      "segmentar_clientes",
      {
        title: "Segmentar clientes (K-means)",
        description:
          "Ejecuta K-means sobre los clientes de la farmacia y guarda la segmentación activa en memoria.",
        inputSchema: {
          k: z
            .number()
            .int()
            .min(2)
            .max(12)
            .describe("Cantidad de segmentos a generar"),
          variables: z
            .array(z.string().min(1))
            .optional()
            .describe("Subconjunto de variables numéricas a utilizar"),
          fecha_corte: z
            .string()
            .optional()
            .describe("Fecha máxima de ventas a incluir (YYYY-MM-DD)"),
          semilla: z
            .number()
            .int()
            .min(0)
            .default(42)
            .describe("Semilla para reproducibilidad"),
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
            content: [
              {
                type: "text",
                text: JSON.stringify(resumenSegmentacion(segmentacion)),
              },
            ],
          };
        } catch (err) {
          return mapearErrorMarketing(err, "segmentar_clientes");
        }
      },
    );

    server.registerTool(
      "describir_segmento",
      {
        title: "Describir segmento",
        description:
          "Devuelve el perfil detallado de un segmento de la segmentación activa.",
        inputSchema: {
          segmento_id: z
            .number()
            .int()
            .min(0)
            .describe("Identificador del segmento (0 a K-1)"),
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
        description:
          "Indica a qué segmento pertenece un cliente específico en la segmentación activa.",
        inputSchema: {
          cliente_id: z
            .number()
            .int()
            .min(1)
            .describe("Identificador del cliente"),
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
        const perfil = seg.segmentos.find(
          (s) => s.segmento_id === asignacion.segmento_id,
        );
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

    server.registerTool(
      "riesgo_abandono",
      {
        title: "Riesgo de abandono",
        description:
          "Calcula la probabilidad de abandono de un cliente usando el modelo ONNX cargado desde models/abandono.",
        inputSchema: {
          cliente_id: z
            .number()
            .int()
            .min(1)
            .describe("Identificador del cliente"),
          fecha_corte: z
            .string()
            .optional()
            .describe("Fecha máxima de ventas a incluir (YYYY-MM-DD)"),
        },
      },
      async ({ cliente_id, fecha_corte }) => {
        if (!artefactos.abandono.disponible) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            artefactos.abandono.motivo ??
              "El modelo de abandono (models/abandono/modelo.onnx) no está cargado.",
          );
        }
        if (!proveedor) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            "BD_MCP_URL no está configurada en el servidor de Marketing.",
          );
        }
        try {
          const corte = validarFechaCorte(fecha_corte);
          const clientes = await proveedor.obtenerPerfilClientes(corte);
          const resultado = await calcularRiesgoAbandono(
            artefactos,
            clientes,
            cliente_id,
            {
              crearTensor: opciones.crearTensorOnnx,
              segmentacion: estado.segmentacionActual,
              fechaCorte: corte,
            },
          );
          return {
            content: [{ type: "text", text: JSON.stringify(resultado) }],
          };
        } catch (err) {
          return mapearErrorMarketing(err, "riesgo_abandono");
        }
      },
    );

    server.registerTool(
      "clientes_en_riesgo",
      {
        title: "Clientes en riesgo de abandono",
        description:
          "Lista los clientes cuya probabilidad de abandono supera el umbral del modelo ONNX.",
        inputSchema: {
          umbral: z
            .number()
            .gt(0)
            .lt(1)
            .optional()
            .describe(
              "Umbral personalizado (0 a 1); por defecto el de metrics.json",
            ),
          limite: z
            .number()
            .int()
            .min(1)
            .max(200)
            .default(20)
            .describe("Máximo de clientes a devolver"),
          fecha_corte: z
            .string()
            .optional()
            .describe("Fecha máxima de ventas a incluir (YYYY-MM-DD)"),
        },
      },
      async ({ umbral, limite, fecha_corte }) => {
        if (!artefactos.abandono.disponible) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            artefactos.abandono.motivo ??
              "El modelo de abandono (models/abandono/modelo.onnx) no está cargado.",
          );
        }
        if (!proveedor) {
          return respuestaErrorTool(
            "NO_DISPONIBLE",
            "BD_MCP_URL no está configurada en el servidor de Marketing.",
          );
        }
        try {
          const corte = validarFechaCorte(fecha_corte);
          const clientes = await proveedor.obtenerPerfilClientes(corte);
          const resultado = await calcularClientesEnRiesgo(
            artefactos,
            clientes,
            { umbral, limite },
            {
              crearTensor: opciones.crearTensorOnnx,
              segmentacion: estado.segmentacionActual,
              fechaCorte: corte,
            },
          );
          return {
            content: [{ type: "text", text: JSON.stringify(resultado) }],
          };
        } catch (err) {
          return mapearErrorMarketing(err, "clientes_en_riesgo");
        }
      },
    );

    server.registerTool(
      "proponer_campana",
      {
        title: "Proponer campaña",
        description:
          "Genera una propuesta de campaña basada en reglas de asociación, combos, márgenes y segmentación activa.",
        inputSchema: {
          objetivo: z
            .string()
            .min(1)
            .describe(
              "Objetivo comercial (ej. retención, reactivación, venta cruzada, ticket promedio)",
            ),
          segmento_id: z
            .number()
            .int()
            .min(0)
            .optional()
            .describe("Segmento objetivo de la segmentación activa"),
          canal: z
            .enum(["whatsapp", "email", "sms", "sucursal", "app"])
            .optional()
            .describe("Canal sugerido"),
          max_combos: z
            .number()
            .int()
            .min(1)
            .max(5)
            .default(3)
            .describe("Cantidad máxima de combos recomendados"),
          incluir_receta: z
            .boolean()
            .default(false)
            .describe("Permitir combos con medicamentos que requieren receta"),
          descuento_max_pct: z
            .number()
            .min(0)
            .max(50)
            .default(15)
            .describe("Porcentaje máximo de descuento sugerido"),
        },
      },
      async ({
        objetivo,
        segmento_id,
        canal,
        max_combos,
        incluir_receta,
        descuento_max_pct,
      }) => {
        try {
          const propuesta = proponerCampana(
            artefactos,
            estado.segmentacionActual,
            {
              objetivo,
              segmentoId: segmento_id,
              canal,
              maxCombos: max_combos,
              incluirReceta: incluir_receta,
              descuentoMaxPct: descuento_max_pct,
            },
          );
          return {
            content: [{ type: "text", text: JSON.stringify(propuesta) }],
          };
        } catch (err) {
          return mapearErrorMarketing(err, "proponer_campana");
        }
      },
    );

    // 5 Resources / ResourceTemplate (contratos.md, sección 4).
    server.registerResource(
      "variables-marketing",
      "marketing://variables",
      {
        title: "Variables de segmentación y abandono",
        description:
          "Catálogo de variables numéricas utilizadas por K-means y el modelo de abandono.",
        mimeType: "application/json",
      },
      async (uri) => ({
        contents: [
          {
            uri: uri.href,
            mimeType: "application/json",
            text: JSON.stringify(
              {
                segmentacion: {
                  variables_por_defecto: VARIABLES_SEGMENTACION_DEFECTO,
                  catalogo: CATALOGO_VARIABLES,
                },
                abandono: {
                  disponible: artefactos.abandono.disponible,
                  variables:
                    artefactos.abandono.metricas?.variables ??
                    Object.keys(CATALOGO_VARIABLES),
                },
                fecha_corte_soportada: true,
              },
              null,
              2,
            ),
          },
        ],
      }),
    );

    server.registerResource(
      "segmentacion-actual",
      "marketing://segmentacion/actual",
      {
        title: "Segmentación actual",
        description: "Resumen de la segmentación K-means activa en memoria.",
        mimeType: "application/json",
      },
      async (uri) => {
        const seg = estado.segmentacionActual;
        const payload = seg
          ? { activa: true, ...resumenSegmentacion(seg) }
          : {
              activa: false,
              mensaje:
                "Aún no hay una segmentación activa. Ejecute segmentar_clientes.",
            };
        return {
          contents: [
            {
              uri: uri.href,
              mimeType: "application/json",
              text: JSON.stringify(payload, null, 2),
            },
          ],
        };
      },
    );

    server.registerResource(
      "segmento-detalle",
      new ResourceTemplate("marketing://segmentos/{id}", { list: undefined }),
      {
        title: "Detalle de segmento",
        description:
          "Perfil detallado de un segmento específico de la segmentación activa.",
        mimeType: "application/json",
      },
      async (uri, { id }) => {
        const idCrudo = Array.isArray(id) ? id[0] : String(id ?? "");
        if (!/^\d+$/.test(idCrudo)) {
          throw new McpError(
            -32602,
            "El identificador de segmento debe ser un entero mayor o igual a 0.",
          );
        }
        const seg = estado.segmentacionActual;
        if (!seg) {
          throw new McpError(
            -32002,
            "Aún no hay una segmentación activa. Ejecute segmentar_clientes.",
          );
        }
        const segmentoId = Number(idCrudo);
        const perfil = seg.segmentos.find((s) => s.segmento_id === segmentoId);
        if (!perfil) {
          throw new McpError(
            -32002,
            `No existe el segmento ${segmentoId} en la segmentación actual.`,
          );
        }
        return {
          contents: [
            {
              uri: uri.href,
              mimeType: "application/json",
              text: JSON.stringify(
                {
                  fecha_referencia: seg.fecha_referencia,
                  fecha_corte: seg.fecha_corte,
                  variables: seg.variables,
                  ...perfil,
                },
                null,
                2,
              ),
            },
          ],
        };
      },
    );

    server.registerResource(
      "modelos-abandono",
      "marketing://modelos-abandono",
      {
        title: "Modelo de abandono",
        description:
          "Estado, métricas, umbral y fecha de corte del modelo de abandono ONNX.",
        mimeType: "application/json",
      },
      async (uri) => ({
        contents: [
          {
            uri: uri.href,
            mimeType: "application/json",
            text: JSON.stringify(resumenModeloAbandono(artefactos), null, 2),
          },
        ],
      }),
    );

    server.registerResource(
      "reglas-asociacion",
      "marketing://reglas-asociacion",
      {
        title: "Reglas de asociación",
        description:
          "Reglas, combos, más vendidos y métricas cargadas desde models/reglas.",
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
                fecha_corte: artefactos.reglas.metricas?.fecha_corte ?? null,
                parametros: artefactos.reglas.datos?.parametros ?? null,
                mas_vendidos: artefactos.reglas.datos?.mas_vendidos ?? [],
                reglas: artefactos.reglas.datos?.reglas ?? [],
                combos: artefactos.reglas.datos?.combos ?? [],
                metricas: artefactos.reglas.metricas,
                ...(artefactos.reglas.motivo
                  ? { motivo: artefactos.reglas.motivo }
                  : {}),
              },
              null,
              2,
            ),
          },
        ],
      }),
    );

    // 3 Prompts (contratos.md, sección 4).
    server.registerPrompt(
      "plan_de_campanas",
      {
        title: "Plan de campañas",
        description:
          "Guía para proponer campañas basadas en combos, márgenes y segmentación.",
        argsSchema: {
          objetivo: z.string().min(1).describe("Objetivo de la campaña"),
          segmento_id: z
            .string()
            .optional()
            .describe("ID numérico del segmento objetivo (opcional)"),
          canal: z
            .string()
            .optional()
            .describe("Canal preferido (whatsapp, email, sms, sucursal o app)"),
        },
      },
      async ({ objetivo, segmento_id, canal }) => {
        const contextoSeg = segmento_id
          ? ` enfocándote en el segmento ${segmento_id}`
          : "";
        const contextoCanal = canal ? ` por el canal ${canal}` : "";
        return {
          messages: [
            {
              role: "user",
              content: {
                type: "text",
                text:
                  `Elabora una propuesta de campaña para la farmacia con objetivo "${objetivo}"${contextoSeg}${contextoCanal}.\n\n` +
                  "1. Consulta los recursos marketing://segmentacion/actual y marketing://reglas-asociacion.\n" +
                  "2. Llama a proponer_campana con los parámetros que correspondan y muestra precios, márgenes y descuentos reales.\n" +
                  "3. Respeta la exclusión de medicamentos con receta médica salvo solicitud explícita.\n" +
                  "4. Si el modelo de abandono no está disponible, indícalo sin inventar puntajes de riesgo.",
              },
            },
          ],
        };
      },
    );

    server.registerPrompt(
      "explicar_segmentacion",
      {
        title: "Explicar segmentación",
        description:
          "Guía para interpretar en lenguaje de negocio la segmentación K-means activa.",
        argsSchema: {
          enfoque: z
            .string()
            .optional()
            .describe(
              "Aspecto de negocio a priorizar (ej. valor, recencia, receta)",
            ),
        },
      },
      async ({ enfoque }) => {
        const extra = enfoque ? ` Pon especial atención en: ${enfoque}.` : "";
        return {
          messages: [
            {
              role: "user",
              content: {
                type: "text",
                text:
                  `Explica en español claro y de negocio la segmentación actual de clientes de la farmacia.${extra}\n\n` +
                  "1. Consulta marketing://variables y marketing://segmentacion/actual.\n" +
                  "2. Si no hay segmentación activa, ejecuta primero evaluar_k y luego segmentar_clientes.\n" +
                  "3. Usa describir_segmento en cada clúster para reportar tamaño, porcentaje, centroides, lealtad y municipios principales.\n" +
                  "4. Reporta inercia, silueta, variables y fecha de referencia.",
              },
            },
          ],
        };
      },
    );

    server.registerPrompt(
      "plan_de_retencion",
      {
        title: "Plan de retención",
        description:
          "Guía para diseñar acciones de retención apoyadas en el modelo de abandono y segmentos.",
        argsSchema: {
          umbral: z
            .string()
            .optional()
            .describe("Umbral personalizado de probabilidad (0 a 1)"),
          canal: z
            .string()
            .optional()
            .describe("Canal sugerido para contactar clientes en riesgo"),
        },
      },
      async ({ umbral, canal }) => {
        const avisoModelo = artefactos.abandono.disponible
          ? "El modelo de abandono está cargado y listo para inferencia."
          : "Aviso: el modelo de abandono (models/abandono/modelo.onnx) NO está disponible actualmente; infórmalo explícitamente y no inventes probabilidades ni clientes en riesgo.";
        const detalleUmbral = umbral ? ` usando umbral ${umbral}` : "";
        const detalleCanal = canal ? ` por ${canal}` : "";
        return {
          messages: [
            {
              role: "user",
              content: {
                type: "text",
                text:
                  `Diseña un plan de retención de clientes para la farmacia${detalleUmbral}${detalleCanal}.\n` +
                  `${avisoModelo}\n\n` +
                  "1. Revisa marketing://modelos-abandono para conocer disponibilidad, fecha de corte y umbral.\n" +
                  "2. Si el modelo está disponible, llama a clientes_en_riesgo y cruza resultados con describir_segmento o segmento_de_cliente.\n" +
                  "3. Llama a proponer_campana con objetivo 'retención' para respaldar las acciones con combos y márgenes reales.\n" +
                  "4. Separa claramente hallazgos con datos de recomendaciones operativas.",
              },
            },
          ],
        };
      },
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
        ? crearClienteBdMcp({
            bdMcpUrl: config.bdMcpUrl,
            jwtSecreto: config.jwtSecreto,
          })
        : null;

  return createServer(async (req: IncomingMessage, res: ServerResponse) => {
    const url = new URL(
      req.url ?? "/",
      `http://${req.headers.host ?? "localhost"}`,
    );

    if (url.pathname !== "/mcp") {
      enviarJson(res, 404, {
        codigo: "NO_ENCONTRADO",
        mensaje: "Solo existe el endpoint /mcp.",
      });
      return;
    }

    const origin =
      typeof req.headers.origin === "string" ? req.headers.origin : undefined;
    if (!origenPermitido(origin, config.origenesPermitidos)) {
      enviarJson(res, 403, {
        codigo: "PERMISO_DENEGADO",
        mensaje: "Origen no permitido.",
      });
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
        "Access-Control-Allow-Headers":
          "Content-Type, Authorization, Accept, mcp-session-id, mcp-protocol-version",
      });
      res.end();
      return;
    }

    const authHeader =
      typeof req.headers.authorization === "string"
        ? req.headers.authorization
        : undefined;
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
        {
          jsonrpc: "2.0",
          error: { code: -32000, message: "Método no permitido." },
          id: null,
        },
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
      crearTensorOnnx: opciones.crearTensorOnnx,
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
        enviarJson(
          res,
          500,
          { codigo: "ERROR_INTERNO", mensaje: "Error interno del servidor." },
          headersCors,
        );
      }
    }
  });
}
