import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { firmarTokenServicio } from "./autenticacion.js";
import type { CodigoError } from "./errores.js";

export const MAX_FILAS_BD = 200;
export const MAX_PAGINAS_BD = 100;

export interface ClientePerfil {
  cliente_id: number;
  nombre: string;
  municipio: string | null;
  afiliado_lealtad: boolean;
  recencia_dias: number;
  frecuencia: number;
  monto_total: number;
  ticket_promedio: number;
  unidades_totales: number;
  categorias_distintas: number;
  pct_receta: number;
  antiguedad_dias: number;
  tendencia_compras_90d: number;
  pct_uso_promocion: number;
  sucursal_habitual_id: number;
  ultima_compra: string | null;
  fecha_ref: string | null;
}

export interface ProveedorClientes {
  obtenerPerfilClientes(fechaCorte?: string): Promise<ClientePerfil[]>;
}

export interface ResultadoConsultarBd {
  columnas: string[];
  filas: Array<Record<string, unknown>>;
  total_filas?: number;
  truncado?: boolean;
}

export class ErrorClienteBd extends Error {
  constructor(
    public readonly codigo: CodigoError,
    message: string,
  ) {
    super(message);
    this.name = "ErrorClienteBd";
  }
}

const FECHA_ISO_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const CODIGOS_BD = new Set<CodigoError>([
  "ARGUMENTO_INVALIDO",
  "NO_ENCONTRADO",
  "PERMISO_DENEGADO",
  "NO_DISPONIBLE",
  "CONFLICTO",
  "DEPENDENCIA_CAIDA",
  "ERROR_INTERNO",
]);

export function validarFechaCorte(fecha?: string): string | undefined {
  if (fecha === undefined) return undefined;
  const limpia = fecha.trim();
  if (!limpia) return undefined;
  const coincidencia = FECHA_ISO_RE.exec(limpia);
  if (!coincidencia) {
    throw new ErrorClienteBd("ARGUMENTO_INVALIDO", "fecha_corte debe tener formato YYYY-MM-DD.");
  }
  const anio = Number(coincidencia[1]);
  const mes = Number(coincidencia[2]);
  const dia = Number(coincidencia[3]);
  const dt = new Date(Date.UTC(anio, mes - 1, dia));
  if (dt.getUTCFullYear() !== anio || dt.getUTCMonth() !== mes - 1 || dt.getUTCDate() !== dia) {
    throw new ErrorClienteBd("ARGUMENTO_INVALIDO", `fecha_corte no es una fecha válida: ${limpia}.`);
  }
  return limpia;
}

// Compatible con validarSelect de Base de datos (una sola sentencia WITH, sin comentarios ni $).
export function construirConsultaClientes(limit: number, offset: number, fechaCorte?: string): string {
  if (!Number.isInteger(limit) || limit < 1 || limit > MAX_FILAS_BD) {
    throw new ErrorClienteBd("ARGUMENTO_INVALIDO", `limit debe ser un entero entre 1 y ${MAX_FILAS_BD}.`);
  }
  if (!Number.isInteger(offset) || offset < 0) {
    throw new ErrorClienteBd("ARGUMENTO_INVALIDO", "offset debe ser un entero mayor o igual a 0.");
  }
  const corte = validarFechaCorte(fechaCorte);
  const exprFechaRef = corte ? `CAST('${corte}' AS date)` : "MAX(fecha)::date";

  return [
    `WITH ref AS (SELECT ${exprFechaRef} AS fecha_ref FROM farmacia.venta),`,
    "ventas_cli AS (",
    "SELECT v.cliente_id,",
    "COUNT(DISTINCT v.venta_id)::integer AS frecuencia,",
    "SUM(v.total)::double precision AS monto_total,",
    "AVG(v.total)::double precision AS ticket_promedio,",
    "MAX(v.fecha)::date AS ultima_compra",
    "FROM farmacia.venta v CROSS JOIN ref",
    "WHERE v.cliente_id IS NOT NULL AND v.fecha::date <= ref.fecha_ref",
    "GROUP BY v.cliente_id",
    "),",
    "tend_cli AS (",
    "SELECT v.cliente_id,",
    "COUNT(DISTINCT CASE WHEN v.fecha::date > (ref.fecha_ref - 90) THEN v.venta_id END)::double precision AS ult_90,",
    "COUNT(DISTINCT CASE WHEN v.fecha::date > (ref.fecha_ref - 180) AND v.fecha::date <= (ref.fecha_ref - 90) THEN v.venta_id END)::double precision AS prev_90",
    "FROM farmacia.venta v CROSS JOIN ref",
    "WHERE v.cliente_id IS NOT NULL AND v.fecha::date <= ref.fecha_ref",
    "GROUP BY v.cliente_id",
    "),",
    "suc_cli AS (",
    "SELECT DISTINCT ON (v.cliente_id) v.cliente_id, v.sucursal_id",
    "FROM farmacia.venta v CROSS JOIN ref",
    "WHERE v.cliente_id IS NOT NULL AND v.fecha::date <= ref.fecha_ref",
    "GROUP BY v.cliente_id, v.sucursal_id",
    "ORDER BY v.cliente_id, COUNT(DISTINCT v.venta_id) DESC, MAX(v.fecha)::date DESC, v.sucursal_id ASC",
    "),",
    "detalle_cli AS (",
    "SELECT v.cliente_id,",
    "SUM(dv.cantidad)::integer AS unidades_totales,",
    "COUNT(DISTINCT p.categoria)::integer AS categorias_distintas,",
    "COALESCE(SUM(CASE WHEN p.requiere_receta THEN dv.cantidad ELSE 0 END)::double precision / NULLIF(SUM(dv.cantidad), 0), 0) AS pct_receta,",
    "COUNT(DISTINCT CASE WHEN COALESCE(dv.descuento, 0) > 0 OR EXISTS (",
    "SELECT 1 FROM farmacia.promocion pr",
    "WHERE v.fecha::date >= pr.fecha_inicio AND v.fecha::date <= pr.fecha_fin",
    "AND (pr.sucursal_id IS NULL OR pr.sucursal_id = v.sucursal_id)",
    "AND ((pr.producto_id IS NOT NULL AND pr.producto_id = dv.producto_id) OR (pr.producto_id IS NULL AND pr.categoria IS NOT NULL AND pr.categoria = p.categoria))",
    ") THEN v.venta_id END)::integer AS ventas_con_promo",
    "FROM farmacia.venta v",
    "JOIN farmacia.detalle_venta dv ON dv.venta_id = v.venta_id",
    "JOIN farmacia.producto p ON p.producto_id = dv.producto_id",
    "CROSS JOIN ref",
    "WHERE v.cliente_id IS NOT NULL AND v.fecha::date <= ref.fecha_ref",
    "GROUP BY v.cliente_id",
    ")",
    "SELECT c.cliente_id, c.nombre, c.municipio, c.afiliado_lealtad,",
    "GREATEST(0, (ref.fecha_ref - vc.ultima_compra))::integer AS recencia_dias,",
    "vc.frecuencia,",
    "ROUND(vc.monto_total::numeric, 2)::double precision AS monto_total,",
    "ROUND(vc.ticket_promedio::numeric, 2)::double precision AS ticket_promedio,",
    "COALESCE(dc.unidades_totales, 0)::integer AS unidades_totales,",
    "COALESCE(dc.categorias_distintas, 0)::integer AS categorias_distintas,",
    "ROUND(COALESCE(dc.pct_receta, 0)::numeric, 4)::double precision AS pct_receta,",
    "GREATEST(0, (ref.fecha_ref - c.fecha_registro))::integer AS antiguedad_dias,",
    "ROUND(((COALESCE(tc.ult_90, 0) - COALESCE(tc.prev_90, 0)) / (COALESCE(tc.prev_90, 0) + 1.0))::numeric, 4)::double precision AS tendencia_compras_90d,",
    "ROUND(LEAST(1.0, GREATEST(0.0, COALESCE(dc.ventas_con_promo, 0)::double precision / NULLIF(vc.frecuencia, 0)))::numeric, 4)::double precision AS pct_uso_promocion,",
    "COALESCE(sc.sucursal_id, 0)::integer AS sucursal_habitual_id,",
    "vc.ultima_compra, ref.fecha_ref",
    "FROM farmacia.cliente c",
    "JOIN ventas_cli vc ON vc.cliente_id = c.cliente_id",
    "LEFT JOIN tend_cli tc ON tc.cliente_id = c.cliente_id",
    "LEFT JOIN suc_cli sc ON sc.cliente_id = c.cliente_id",
    "LEFT JOIN detalle_cli dc ON dc.cliente_id = c.cliente_id",
    "CROSS JOIN ref",
    "WHERE v.cliente_id IS NOT NULL AND v.fecha::date <= ref.fecha_ref",
    "GROUP BY v.cliente_id",
    ")",
    "SELECT c.cliente_id, c.nombre, c.municipio, c.afiliado_lealtad,",
    "GREATEST(0, (ref.fecha_ref - vc.ultima_compra))::integer AS recencia_dias,",
    "vc.frecuencia,",
    "ROUND(vc.monto_total::numeric, 2)::double precision AS monto_total,",
    "ROUND(vc.ticket_promedio::numeric, 2)::double precision AS ticket_promedio,",
    "COALESCE(dc.unidades_totales, 0)::integer AS unidades_totales,",
    "COALESCE(dc.categorias_distintas, 0)::integer AS categorias_distintas,",
    "ROUND(COALESCE(dc.pct_receta, 0)::numeric, 4)::double precision AS pct_receta,",
    "GREATEST(0, (ref.fecha_ref - c.fecha_registro))::integer AS antiguedad_dias,",
    "vc.ultima_compra, ref.fecha_ref",
    "FROM farmacia.cliente c",
    "JOIN ventas_cli vc ON vc.cliente_id = c.cliente_id",
    "LEFT JOIN detalle_cli dc ON dc.cliente_id = c.cliente_id",
    "CROSS JOIN ref",
    `ORDER BY c.cliente_id LIMIT ${limit} OFFSET ${offset}`,
  ].join(" ");
}

function aNumero(valor: unknown, defecto = 0): number {
  const n = typeof valor === "number" ? valor : Number(valor);
  return Number.isFinite(n) ? n : defecto;
}

function aTextoOpcional(valor: unknown): string | null {
  if (typeof valor !== "string") return null;
  const limpio = valor.trim();
  return limpio ? limpio : null;
}

function convertirFilaCliente(fila: Record<string, unknown>): ClientePerfil {
  const clienteId = Math.trunc(aNumero(fila.cliente_id, 0));
  if (clienteId <= 0) {
    throw new ErrorClienteBd("ERROR_INTERNO", "Base de datos devolvió un cliente_id inválido.");
  }
  const fechaRef = aTextoOpcional(fila.fecha_ref);
  const ultimaCompra = aTextoOpcional(fila.ultima_compra);
  return {
    cliente_id: clienteId,
    nombre: aTextoOpcional(fila.nombre) ?? `Cliente ${clienteId}`,
    municipio: aTextoOpcional(fila.municipio),
    afiliado_lealtad: Boolean(fila.afiliado_lealtad),
    recencia_dias: Math.max(0, aNumero(fila.recencia_dias)),
    frecuencia: Math.max(0, aNumero(fila.frecuencia)),
    monto_total: Math.max(0, aNumero(fila.monto_total)),
    ticket_promedio: Math.max(0, aNumero(fila.ticket_promedio)),
    unidades_totales: Math.max(0, aNumero(fila.unidades_totales)),
    categorias_distintas: Math.max(0, aNumero(fila.categorias_distintas)),
    pct_receta: Math.min(1, Math.max(0, aNumero(fila.pct_receta))),
    antiguedad_dias: Math.max(0, aNumero(fila.antiguedad_dias)),
    tendencia_compras_90d: aNumero(fila.tendencia_compras_90d, 0),
    pct_uso_promocion: Math.min(1, Math.max(0, aNumero(fila.pct_uso_promocion, 0))),
    sucursal_habitual_id: Math.max(0, Math.trunc(aNumero(fila.sucursal_habitual_id, 0))),
    ultima_compra: ultimaCompra ? ultimaCompra.slice(0, 10) : null,
    fecha_ref: fechaRef ? fechaRef.slice(0, 10) : null,
  };
}

export async function obtenerClientesPaginados(
  ejecutarConsulta: (sql: string) => Promise<ResultadoConsultarBd>,
  fechaCorte?: string,
  maxPaginas = MAX_PAGINAS_BD,
): Promise<ClientePerfil[]> {
  const corte = validarFechaCorte(fechaCorte);
  const clientes: ClientePerfil[] = [];
  let offset = 0;

  for (let pagina = 0; pagina < maxPaginas; pagina++) {
    const sql = construirConsultaClientes(MAX_FILAS_BD, offset, corte);
    const res = await ejecutarConsulta(sql);
    if (!Array.isArray(res.filas)) {
      throw new ErrorClienteBd("ERROR_INTERNO", "Respuesta inesperada del servidor de Base de datos.");
    }
    for (const fila of res.filas) {
      clientes.push(convertirFilaCliente(fila));
    }
    if (res.filas.length < MAX_FILAS_BD && !res.truncado) {
      return clientes;
    }
    offset += res.filas.length;
    if (res.filas.length === 0) {
      return clientes;
    }
  }

  throw new ErrorClienteBd("ERROR_INTERNO", "Se excedió el límite de paginación al consultar clientes.");
}

function extraerTextoMcp(contenido: unknown): string {
  if (!Array.isArray(contenido)) return "";
  for (const item of contenido) {
    if (
      typeof item === "object" &&
      item !== null &&
      "type" in item &&
      (item as { type?: unknown }).type === "text" &&
      "text" in item &&
      typeof (item as { text?: unknown }).text === "string"
    ) {
      return (item as { text: string }).text;
    }
  }
  return "";
}

function parsearErrorBd(texto: string): ErrorClienteBd {
  try {
    const parsed = JSON.parse(texto) as { codigo?: unknown; mensaje?: unknown };
    const codigo =
      typeof parsed.codigo === "string" && CODIGOS_BD.has(parsed.codigo as CodigoError)
        ? (parsed.codigo as CodigoError)
        : "ERROR_INTERNO";
    const mensaje =
      typeof parsed.mensaje === "string" && parsed.mensaje.trim()
        ? parsed.mensaje.trim()
        : "Base de datos rechazó la consulta.";
    return new ErrorClienteBd(codigo, mensaje);
  } catch {
    return new ErrorClienteBd("ERROR_INTERNO", "No se pudo interpretar el error de Base de datos.");
  }
}

export interface ConfigClienteBd {
  bdMcpUrl: string;
  jwtSecreto: string;
}

export function crearClienteBdMcp(config: ConfigClienteBd): ProveedorClientes {
  return {
    async obtenerPerfilClientes(fechaCorte?: string): Promise<ClientePerfil[]> {
      const corte = validarFechaCorte(fechaCorte);
      let url: URL;
      try {
        url = new URL(config.bdMcpUrl);
      } catch {
        throw new ErrorClienteBd("NO_DISPONIBLE", "BD_MCP_URL inválida en el servidor de Marketing.");
      }

      const token = firmarTokenServicio(config.jwtSecreto, {
        sub: "servicio:marketing",
        rol: "gerente",
        minutos: 5,
      });

      const transport = new StreamableHTTPClientTransport(url, {
        requestInit: { headers: { Authorization: `Bearer ${token}` } },
      });
      const client = new Client({ name: "robotin-marketing", version: "1.0.0" });

      try {
        await client.connect(transport);
        return await obtenerClientesPaginados(async (sql) => {
          const respuesta = await client.callTool({
            name: "consultar",
            arguments: { sql },
          });
          const texto = extraerTextoMcp(respuesta.content);
          if (respuesta.isError) {
            throw parsearErrorBd(texto);
          }
          try {
            return JSON.parse(texto) as ResultadoConsultarBd;
          } catch {
            throw new ErrorClienteBd("ERROR_INTERNO", "La respuesta de Base de datos no es JSON válido.");
          }
        }, corte);
      } catch (err) {
        if (err instanceof ErrorClienteBd) throw err;
        throw new ErrorClienteBd("DEPENDENCIA_CAIDA", "No se pudo conectar con el servidor de Base de datos.");
      } finally {
        await client.close().catch(() => {});
      }
    },
  };
}
