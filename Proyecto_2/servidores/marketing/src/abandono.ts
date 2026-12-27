import type {
  AbandonoMetricas,
  ArtefactosMarketing,
  SesionOnnx,
} from "./artefactos.js";
import type { ClientePerfil } from "./clienteBd.js";
import type { CodigoError } from "./errores.js";
import type { ResultadoSegmentacion } from "./kmeans.js";

export const VARIABLES_ABANDONO_DEFECTO = [
  "recencia_dias",
  "frecuencia",
  "monto_total",
  "ticket_promedio",
  "unidades_totales",
  "categorias_distintas",
  "pct_receta",
  "antiguedad_dias",
  "afiliado_lealtad",
  "tendencia_compras_90d",
  "pct_uso_promocion",
  "sucursal_habitual_id",
  "segmento_kmeans",
] as const;

export type NivelRiesgo = "alto" | "medio" | "bajo";

export interface TensorEntradaOnnx {
  type: "float32";
  dims: readonly [number, number];
  data: Float32Array;
}

export type CrearTensorFn = (
  datos: Float32Array,
  dims: readonly [number, number],
) => unknown;

export class ErrorAbandono extends Error {
  constructor(
    public readonly codigo: CodigoError,
    message: string,
  ) {
    super(message);
    this.name = "ErrorAbandono";
  }
}

export interface ResultadoRiesgoCliente {
  datos_simulados: false;
  cliente_id: number;
  nombre: string;
  probabilidad: number;
  umbral: number;
  en_riesgo: boolean;
  nivel_riesgo: NivelRiesgo;
  segmento_id: number | null;
  etiqueta_segmento: string | null;
  fecha_referencia: string | null;
  fecha_corte: string | null;
  fecha_corte_modelo: string | null;
  modelo: string;
  variables_usadas: string[];
  valores_cliente: Record<string, number>;
  factores_riesgo: string[];
  advertencia?: string;
}

export interface ItemClienteEnRiesgo {
  cliente_id: number;
  nombre: string;
  municipio: string | null;
  probabilidad: number;
  nivel_riesgo: NivelRiesgo;
  recencia_dias: number;
  frecuencia: number;
  monto_total: number;
  segmento_id: number | null;
  etiqueta_segmento: string | null;
  factores_riesgo: string[];
}

export interface ResultadoClientesEnRiesgo {
  datos_simulados: false;
  fecha_referencia: string | null;
  fecha_corte: string | null;
  fecha_corte_modelo: string | null;
  modelo: string;
  umbral: number;
  total_evaluados: number;
  total_en_riesgo: number;
  variables_usadas: string[];
  clientes: ItemClienteEnRiesgo[];
  advertencia?: string;
}

export interface OpcionesInferenciaAbandono {
  crearTensor?: CrearTensorFn;
  segmentacion?: ResultadoSegmentacion | null;
  fechaCorte?: string;
}

let ctorTensorOnnx:
  | (new (type: string, data: Float32Array, dims: readonly number[]) => unknown)
  | null
  | undefined;

async function construirTensor(
  datos: Float32Array,
  dims: readonly [number, number],
  crearTensor?: CrearTensorFn,
): Promise<unknown> {
  if (crearTensor) {
    return crearTensor(datos, dims);
  }
  if (ctorTensorOnnx === undefined) {
    try {
      const modulo = "onnxruntime-node";
      const ort = (await import(modulo)) as {
        Tensor?: new (
          type: string,
          data: Float32Array,
          dims: readonly number[],
        ) => unknown;
      };
      ctorTensorOnnx = ort.Tensor ?? null;
    } catch {
      ctorTensorOnnx = null;
    }
  }
  if (ctorTensorOnnx) {
    return new ctorTensorOnnx("float32", datos, dims);
  }
  const tensorPlano: TensorEntradaOnnx = { type: "float32", dims, data: datos };
  return tensorPlano;
}

function redondear(valor: number, decimales = 4): number {
  if (!Number.isFinite(valor)) return 0;
  const f = 10 ** decimales;
  return Math.round(valor * f) / f;
}

interface SegmentacionModeloJson {
  variables?: string[];
  media?: number[];
  desviacion?: number[];
  centroides?: number[][];
}

function asignarSegmentoModelo(
  c: ClientePerfil,
  metricas: AbandonoMetricas | null,
): number {
  const seg = (metricas as Record<string, unknown> | null)?.segmentacion_kmeans as
    | SegmentacionModeloJson
    | undefined;
  if (
    !seg ||
    !Array.isArray(seg.variables) ||
    !Array.isArray(seg.media) ||
    !Array.isArray(seg.desviacion) ||
    !Array.isArray(seg.centroides) ||
    seg.centroides.length === 0
  ) {
    return 0;
  }
  const z = seg.variables.map((v, i) => {
    const raw = extraerValorFeature(c, v, null);
    const m = seg.media![i] ?? 0;
    const d = seg.desviacion![i] ?? 1;
    return (raw - m) / (Math.abs(d) > 1e-12 ? d : 1);
  });
  let mejorIdx = 0;
  let mejorDist = Number.POSITIVE_INFINITY;
  for (let k = 0; k < seg.centroides.length; k++) {
    const cent = seg.centroides[k];
    let dist = 0;
    for (let j = 0; j < z.length; j++) {
      const diff = z[j] - (cent[j] ?? 0);
      dist += diff * diff;
    }
    if (dist < mejorDist) {
      mejorDist = dist;
      mejorIdx = k;
    }
  }
  return mejorIdx;
}

function extraerValorFeature(c: ClientePerfil, variable: string, metricas: AbandonoMetricas | null = null): number {
  switch (variable) {
    case "recencia_dias":
      return c.recencia_dias;
    case "frecuencia":
      return c.frecuencia;
    case "monto_total":
      return c.monto_total;
    case "ticket_promedio":
      return c.ticket_promedio;
    case "unidades_totales":
      return c.unidades_totales;
    case "categorias_distintas":
      return c.categorias_distintas;
    case "pct_receta":
      return c.pct_receta;
    case "antiguedad_dias":
      return c.antiguedad_dias;
    case "afiliado_lealtad":
      return c.afiliado_lealtad ? 1 : 0;
    case "tendencia_compras_90d":
      return c.tendencia_compras_90d ?? 0;
    case "pct_uso_promocion":
      return c.pct_uso_promocion ?? 0;
    case "sucursal_habitual_id":
      return c.sucursal_habitual_id ?? 0;
    case "segmento_kmeans":
      return asignarSegmentoModelo(c, metricas);
    default:
      throw new ErrorAbandono(
        "ERROR_INTERNO",
        `El modelo de abandono solicita una variable no soportada: '${variable}'.`,
      );
  }
}

function extraerProbabilidadDesdeValor(valor: unknown): number | null {
  if (valor === null || valor === undefined) return null;

  if (typeof valor === "number") {
    return Number.isFinite(valor) ? valor : null;
  }

  if (valor instanceof Float32Array || valor instanceof Float64Array) {
    if (valor.length >= 2) return Number(valor[1]);
    if (valor.length === 1) return Number(valor[0]);
    return null;
  }

  if (Array.isArray(valor)) {
    if (valor.length === 0) return null;
    const primero = valor[0];
    if (typeof primero === "number") {
      return valor.length >= 2 ? Number(valor[1]) : Number(primero);
    }
    if (primero instanceof Map) {
      const p1 = primero.get(1) ?? primero.get("1");
      if (typeof p1 === "number") return p1;
    }
    if (typeof primero === "object" && primero !== null) {
      const mapa = primero as Record<string, unknown>;
      const p1 = mapa["1"];
      if (typeof p1 === "number") return p1;
    }
    return null;
  }

  if (typeof valor === "object" && "data" in valor) {
    const datos = (valor as { data?: unknown }).data;
    return extraerProbabilidadDesdeValor(datos);
  }

  return null;
}

function extraerProbabilidadPositiva(
  outputs: Record<string, unknown>,
  outputNames?: readonly string[],
): number {
  const claves = Object.keys(outputs);
  const candidatas: string[] = [];

  for (const k of claves) {
    if (k.toLowerCase().includes("prob")) candidatas.push(k);
  }
  if (outputNames) {
    for (const k of outputNames) {
      if (!candidatas.includes(k) && Object.hasOwn(outputs, k))
        candidatas.push(k);
    }
  }
  for (const k of claves) {
    if (!candidatas.includes(k)) candidatas.push(k);
  }

  for (const clave of candidatas) {
    const prob = extraerProbabilidadDesdeValor(outputs[clave]);
    if (prob !== null && Number.isFinite(prob) && prob >= 0 && prob <= 1) {
      return prob;
    }
  }

  throw new ErrorAbandono(
    "ERROR_INTERNO",
    "No se pudo extraer una probabilidad válida (0 a 1) desde la salida del modelo de abandono.",
  );
}

function clasificarRiesgo(probabilidad: number, umbral: number): NivelRiesgo {
  const corteAlto = Math.min(0.95, Math.max(umbral, 0.75));
  if (probabilidad >= corteAlto) return "alto";
  if (probabilidad >= umbral) return "medio";
  return "bajo";
}

function resolverUmbral(
  metricas: AbandonoMetricas | null,
  umbralOverride?: number,
): number {
  const candidato = umbralOverride ?? metricas?.umbral ?? 0.5;
  if (!Number.isFinite(candidato) || candidato <= 0 || candidato >= 1) {
    throw new ErrorAbandono(
      "ARGUMENTO_INVALIDO",
      "El umbral debe ser un número mayor que 0 y menor que 1.",
    );
  }
  return redondear(candidato, 4);
}

function resolverVariables(metricas: AbandonoMetricas | null): string[] {
  if (metricas?.variables && metricas.variables.length > 0) {
    return [...metricas.variables];
  }
  return [...VARIABLES_ABANDONO_DEFECTO];
}

function construirAdvertenciaFecha(
  fechaCorte?: string,
  fechaCorteModelo?: string | null,
): string | undefined {
  if (fechaCorte && fechaCorteModelo && fechaCorte !== fechaCorteModelo) {
    return `La fecha_corte solicitada (${fechaCorte}) difiere de la fecha_corte del modelo (${fechaCorteModelo}).`;
  }
  return undefined;
}

interface PromediosReferencia {
  recencia_dias: number;
  frecuencia: number;
  monto_total: number;
  ticket_promedio: number;
}

function calcularPromedios(clientes: ClientePerfil[]): PromediosReferencia {
  if (clientes.length === 0) {
    return {
      recencia_dias: 0,
      frecuencia: 0,
      monto_total: 0,
      ticket_promedio: 0,
    };
  }
  let sRec = 0;
  let sFrec = 0;
  let sMonto = 0;
  let sTicket = 0;
  for (const c of clientes) {
    sRec += c.recencia_dias;
    sFrec += c.frecuencia;
    sMonto += c.monto_total;
    sTicket += c.ticket_promedio;
  }
  const n = clientes.length;
  return {
    recencia_dias: sRec / n,
    frecuencia: sFrec / n,
    monto_total: sMonto / n,
    ticket_promedio: sTicket / n,
  };
}

function construirFactoresRiesgo(
  c: ClientePerfil,
  prom: PromediosReferencia,
): string[] {
  const factores: string[] = [];
  if (prom.recencia_dias > 0 && c.recencia_dias >= prom.recencia_dias * 1.25) {
    factores.push(
      `Recencia alta (${c.recencia_dias} días frente a ${redondear(prom.recencia_dias, 1)} promedio).`,
    );
  }
  if (prom.frecuencia > 0 && c.frecuencia <= prom.frecuencia * 0.7) {
    factores.push(
      `Baja frecuencia (${c.frecuencia} compras frente a ${redondear(prom.frecuencia, 1)} promedio).`,
    );
  }
  if (prom.monto_total > 0 && c.monto_total <= prom.monto_total * 0.65) {
    factores.push(
      `Gasto acumulado por debajo del promedio (Q${redondear(c.monto_total, 2)} frente a Q${redondear(prom.monto_total, 2)}).`,
    );
  }
  if (!c.afiliado_lealtad) {
    factores.push("No está afiliado al programa de lealtad.");
  }
  return factores;
}

async function predecirCliente(
  sesion: SesionOnnx,
  cliente: ClientePerfil,
  variables: string[],
  crearTensor?: CrearTensorFn,
  metricas: AbandonoMetricas | null = null,
): Promise<{ probabilidad: number; valores: Record<string, number> }> {
  const valores: Record<string, number> = {};
  const arreglo = new Float32Array(variables.length);
  variables.forEach((v, idx) => {
    const val = extraerValorFeature(cliente, v, metricas);
    valores[v] = redondear(val, v === "pct_receta" ? 4 : 2);
    arreglo[idx] = val;
  });

  const inputName = sesion.inputNames?.[0] ?? "float_input";
  const tensor = await construirTensor(
    arreglo,
    [1, arreglo.length],
    crearTensor,
  );
  const salida = await sesion.run({ [inputName]: tensor });
  const probabilidad = extraerProbabilidadPositiva(salida, sesion.outputNames);
  return { probabilidad: redondear(probabilidad, 4), valores };
}

function exigirModeloDisponible(artefactos: ArtefactosMarketing): {
  sesion: SesionOnnx;
  metricas: AbandonoMetricas | null;
} {
  if (!artefactos.abandono.disponible || !artefactos.abandono.sesion) {
    const detalle =
      artefactos.abandono.motivo ??
      "El modelo de abandono (models/abandono/modelo.onnx) no está cargado.";
    throw new ErrorAbandono("NO_DISPONIBLE", detalle);
  }
  return {
    sesion: artefactos.abandono.sesion,
    metricas: artefactos.abandono.metricas,
  };
}

function obtenerSegmentoAsignado(
  segmentacion: ResultadoSegmentacion | null | undefined,
  clienteId: number,
): { segmento_id: number | null; etiqueta_segmento: string | null } {
  if (!segmentacion) return { segmento_id: null, etiqueta_segmento: null };
  const asig = segmentacion.asignaciones[clienteId];
  if (!asig) return { segmento_id: null, etiqueta_segmento: null };
  const perfil = segmentacion.segmentos.find(
    (s) => s.segmento_id === asig.segmento_id,
  );
  return {
    segmento_id: asig.segmento_id,
    etiqueta_segmento: perfil?.etiqueta ?? null,
  };
}

export async function calcularRiesgoAbandono(
  artefactos: ArtefactosMarketing,
  clientes: ClientePerfil[],
  clienteId: number,
  opciones: OpcionesInferenciaAbandono = {},
): Promise<ResultadoRiesgoCliente> {
  const { sesion, metricas } = exigirModeloDisponible(artefactos);
  const cliente = clientes.find((c) => c.cliente_id === clienteId);
  if (!cliente) {
    throw new ErrorAbandono(
      "NO_ENCONTRADO",
      `No se encontró el cliente ${clienteId} con historial de compras.`,
    );
  }

  const variables = resolverVariables(metricas);
  const umbral = resolverUmbral(metricas);
  const { probabilidad, valores } = await predecirCliente(
    sesion,
    cliente,
    variables,
    opciones.crearTensor,
    metricas,
  );
  const promedios = calcularPromedios(clientes);
  const seg = obtenerSegmentoAsignado(
    opciones.segmentacion,
    cliente.cliente_id,
  );
  const fechaCorteModelo = metricas?.fecha_corte ?? null;
  const advertencia = construirAdvertenciaFecha(
    opciones.fechaCorte,
    fechaCorteModelo,
  );

  return {
    datos_simulados: false,
    cliente_id: cliente.cliente_id,
    nombre: cliente.nombre,
    probabilidad,
    umbral,
    en_riesgo: probabilidad >= umbral,
    nivel_riesgo: clasificarRiesgo(probabilidad, umbral),
    segmento_id: seg.segmento_id,
    etiqueta_segmento: seg.etiqueta_segmento,
    fecha_referencia: opciones.fechaCorte ?? cliente.fecha_ref ?? null,
    fecha_corte: opciones.fechaCorte ?? null,
    fecha_corte_modelo: fechaCorteModelo,
    modelo: metricas?.modelo ?? "ONNX (models/abandono/modelo.onnx)",
    variables_usadas: variables,
    valores_cliente: valores,
    factores_riesgo: construirFactoresRiesgo(cliente, promedios),
    ...(advertencia ? { advertencia } : {}),
  };
}

export async function calcularClientesEnRiesgo(
  artefactos: ArtefactosMarketing,
  clientes: ClientePerfil[],
  parametros: { umbral?: number; limite?: number } = {},
  opciones: OpcionesInferenciaAbandono = {},
): Promise<ResultadoClientesEnRiesgo> {
  const { sesion, metricas } = exigirModeloDisponible(artefactos);
  const umbral = resolverUmbral(metricas, parametros.umbral);
  const limite = parametros.limite ?? 20;
  if (!Number.isInteger(limite) || limite < 1 || limite > 200) {
    throw new ErrorAbandono(
      "ARGUMENTO_INVALIDO",
      "limite debe ser un entero entre 1 y 200.",
    );
  }

  const variables = resolverVariables(metricas);
  const promedios = calcularPromedios(clientes);
  const enRiesgo: ItemClienteEnRiesgo[] = [];

  for (const cliente of clientes) {
    const { probabilidad } = await predecirCliente(
      sesion,
      cliente,
      variables,
      opciones.crearTensor,
    );
    if (probabilidad < umbral) continue;
    const seg = obtenerSegmentoAsignado(
      opciones.segmentacion,
      cliente.cliente_id,
    );
    enRiesgo.push({
      cliente_id: cliente.cliente_id,
      nombre: cliente.nombre,
      municipio: cliente.municipio,
      probabilidad,
      nivel_riesgo: clasificarRiesgo(probabilidad, umbral),
      recencia_dias: cliente.recencia_dias,
      frecuencia: cliente.frecuencia,
      monto_total: redondear(cliente.monto_total, 2),
      segmento_id: seg.segmento_id,
      etiqueta_segmento: seg.etiqueta_segmento,
      factores_riesgo: construirFactoresRiesgo(cliente, promedios),
    });
  }

  enRiesgo.sort(
    (a, b) => b.probabilidad - a.probabilidad || b.monto_total - a.monto_total,
  );
  const fechaRef = opciones.fechaCorte ?? clientes[0]?.fecha_ref ?? null;
  const fechaCorteModelo = metricas?.fecha_corte ?? null;
  const advertencia = construirAdvertenciaFecha(
    opciones.fechaCorte,
    fechaCorteModelo,
  );

  return {
    datos_simulados: false,
    fecha_referencia: fechaRef,
    fecha_corte: opciones.fechaCorte ?? null,
    fecha_corte_modelo: fechaCorteModelo,
    modelo: metricas?.modelo ?? "ONNX (models/abandono/modelo.onnx)",
    umbral,
    total_evaluados: clientes.length,
    total_en_riesgo: enRiesgo.length,
    variables_usadas: variables,
    clientes: enRiesgo.slice(0, limite),
    ...(advertencia ? { advertencia } : {}),
  };
}

export function resumenModeloAbandono(artefactos: ArtefactosMarketing) {
  const m = artefactos.abandono.metricas;
  return {
    disponible: artefactos.abandono.disponible,
    cargado_en: artefactos.cargadoEn,
    modelo: m?.modelo ?? null,
    fecha_corte: m?.fecha_corte ?? null,
    umbral: m?.umbral ?? null,
    variables: m?.variables ?? [...VARIABLES_ABANDONO_DEFECTO],
    metricas: m ?? null,
    ...(artefactos.abandono.motivo
      ? { motivo: artefactos.abandono.motivo }
      : {}),
  };
}
