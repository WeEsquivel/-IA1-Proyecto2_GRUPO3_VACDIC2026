import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { z } from "zod";

const ItemReglaSchema = z.object({
  nombre: z.string().min(1),
  productos: z.array(z.number().int()),
  requiere_receta: z.boolean(),
  precio: z.number(),
  costo: z.number(),
});

const ReglaSchema = z.object({
  antecedentes: z.array(z.string()).min(1),
  consecuentes: z.array(z.string()).min(1),
  soporte: z.number(),
  confianza: z.number(),
  lift: z.number(),
});

const ComboSchema = z.object({
  items: z.array(z.string()),
  nombres: z.array(z.string()),
  soporte: z.number(),
  confianza: z.number(),
  lift: z.number(),
  margen_unitario: z.number(),
  puntaje: z.number(),
  requiere_receta: z.boolean(),
});

export const ReglasArtefactoSchema = z.object({
  generado: z.string(),
  parametros: z.record(z.string(), z.unknown()),
  items: z.record(z.string(), ItemReglaSchema),
  mas_vendidos: z.array(z.string()),
  reglas: z.array(ReglaSchema),
  combos: z.array(ComboSchema),
});

export const ReglasMetricasSchema = z.object({
  generado: z.string(),
  parametros: z.record(z.string(), z.unknown()),
  reglas: z.number(),
  fecha_corte: z.string().optional(),
  canastas_entrenamiento: z.number().optional(),
  canastas_prueba: z.number().optional(),
  reglas_de_entrenamiento: z.number().optional(),
  evaluacion: z.record(z.string(), z.unknown()).optional(),
}).passthrough();

export const AbandonoMetricasSchema = z.object({
  generado: z.string().optional(),
  fecha_corte: z.string().optional(),
  umbral: z.number().optional(),
  modelo: z.string().optional(),
  variables: z.array(z.string()).optional(),
}).passthrough();

export type ReglasArtefacto = z.infer<typeof ReglasArtefactoSchema>;
export type ReglasMetricas = z.infer<typeof ReglasMetricasSchema>;
export type AbandonoMetricas = z.infer<typeof AbandonoMetricasSchema>;

export interface SesionOnnx {
  inputNames?: readonly string[];
  outputNames?: readonly string[];
  run(feeds: Record<string, unknown>): Promise<Record<string, unknown>>;
}

export interface ArtefactosMarketing {
  cargadoEn: string;
  reglas: {
    disponible: boolean;
    datos: ReglasArtefacto | null;
    metricas: ReglasMetricas | null;
    motivo?: string;
  };
  abandono: {
    disponible: boolean;
    sesion: SesionOnnx | null;
    metricas: AbandonoMetricas | null;
    motivo?: string;
  };
  errores: string[];
}

export interface OpcionesCargaArtefactos {
  crearSesionOnnx?: (rutaModelo: string) => Promise<SesionOnnx>;
}

async function leerJson(ruta: string): Promise<unknown> {
  const texto = await readFile(ruta, "utf8");
  return JSON.parse(texto) as unknown;
}

async function cargadorOnnxPorDefecto(rutaModelo: string): Promise<SesionOnnx> {
  const modulo = "onnxruntime-node";
  const ort = (await import(modulo)) as {
    InferenceSession?: { create(ruta: string): Promise<SesionOnnx> };
  };
  if (!ort?.InferenceSession?.create) {
    throw new Error("onnxruntime-node no expone InferenceSession.create.");
  }
  return ort.InferenceSession.create(rutaModelo);
}

export function artefactosVacios(motivo = "Artefactos no cargados."): ArtefactosMarketing {
  return {
    cargadoEn: new Date().toISOString(),
    reglas: { disponible: false, datos: null, metricas: null, motivo },
    abandono: { disponible: false, sesion: null, metricas: null, motivo },
    errores: [],
  };
}

export async function cargarArtefactos(
  modelsDir: string,
  opciones: OpcionesCargaArtefactos = {},
): Promise<ArtefactosMarketing> {
  const errores: string[] = [];
  const cargadoEn = new Date().toISOString();

  // --- Reglas de asociación ---
  const rutaReglas = path.join(modelsDir, "reglas", "reglas.json");
  const rutaReglasMetricas = path.join(modelsDir, "reglas", "metrics.json");

  let reglasDatos: ReglasArtefacto | null = null;
  let reglasMetricas: ReglasMetricas | null = null;
  let reglasMotivo: string | undefined;

  if (!existsSync(rutaReglas)) {
    reglasMotivo = "Archivo reglas/reglas.json no encontrado.";
    errores.push(reglasMotivo);
  } else {
    try {
      const crudo = await leerJson(rutaReglas);
      const parsed = ReglasArtefactoSchema.safeParse(crudo);
      if (!parsed.success) {
        reglasMotivo = "reglas/reglas.json tiene un esquema inválido.";
        errores.push(reglasMotivo);
      } else {
        reglasDatos = parsed.data;
      }
    } catch {
      reglasMotivo = "No se pudo leer o parsear reglas/reglas.json.";
      errores.push(reglasMotivo);
    }
  }

  if (!existsSync(rutaReglasMetricas)) {
    errores.push("Archivo reglas/metrics.json no encontrado.");
  } else {
    try {
      const crudo = await leerJson(rutaReglasMetricas);
      const parsed = ReglasMetricasSchema.safeParse(crudo);
      if (!parsed.success) {
        errores.push("reglas/metrics.json tiene un esquema inválido.");
      } else {
        reglasMetricas = parsed.data;
      }
    } catch {
      errores.push("No se pudo leer o parsear reglas/metrics.json.");
    }
  }

  // --- Modelo de abandono (ONNX + metrics.json) ---
  const rutaModelo = path.join(modelsDir, "abandono", "modelo.onnx");
  const rutaAbandonoMetricas = path.join(modelsDir, "abandono", "metrics.json");

  let abandonoMetricas: AbandonoMetricas | null = null;
  let abandonoSesion: SesionOnnx | null = null;
  let abandonoMotivo: string | undefined;

  if (existsSync(rutaAbandonoMetricas)) {
    try {
      const crudo = await leerJson(rutaAbandonoMetricas);
      const parsed = AbandonoMetricasSchema.safeParse(crudo);
      if (!parsed.success) {
        errores.push("abandono/metrics.json tiene un esquema inválido.");
      } else {
        abandonoMetricas = parsed.data;
      }
    } catch {
      errores.push("No se pudo leer o parsear abandono/metrics.json.");
    }
  }

  if (!existsSync(rutaModelo)) {
    abandonoMotivo = "Archivo abandono/modelo.onnx no encontrado (pendiente del pipeline de abandono).";
  } else {
    const crearSesion = opciones.crearSesionOnnx ?? cargadorOnnxPorDefecto;
    try {
      abandonoSesion = await crearSesion(rutaModelo);
    } catch (err) {
      const esModuloAusente =
        err instanceof Error &&
        ("code" in err ? (err as { code?: string }).code === "ERR_MODULE_NOT_FOUND" : err.message.includes("onnxruntime-node"));
      abandonoMotivo = esModuloAusente
        ? "Dependencia onnxruntime-node no instalada."
        : "No se pudo inicializar abandono/modelo.onnx.";
      errores.push(abandonoMotivo);
    }
  }

  return {
    cargadoEn,
    reglas: {
      disponible: reglasDatos !== null,
      datos: reglasDatos,
      metricas: reglasMetricas,
      motivo: reglasMotivo,
    },
    abandono: {
      disponible: abandonoSesion !== null,
      sesion: abandonoSesion,
      metricas: abandonoMetricas,
      motivo: abandonoMotivo,
    },
    errores,
  };
}

export function resumenArtefactos(artefactos: ArtefactosMarketing) {
  return {
    cargado_en: artefactos.cargadoEn,
    reglas: {
      disponible: artefactos.reglas.disponible,
      cantidad_items: artefactos.reglas.datos ? Object.keys(artefactos.reglas.datos.items).length : 0,
      cantidad_reglas: artefactos.reglas.datos ? artefactos.reglas.datos.reglas.length : 0,
      cantidad_combos: artefactos.reglas.datos ? artefactos.reglas.datos.combos.length : 0,
      fecha_corte: artefactos.reglas.metricas?.fecha_corte ?? null,
      motivo: artefactos.reglas.motivo,
    },
    abandono: {
      disponible: artefactos.abandono.disponible,
      fecha_corte: artefactos.abandono.metricas?.fecha_corte ?? null,
      umbral: artefactos.abandono.metricas?.umbral ?? null,
      motivo: artefactos.abandono.motivo,
    },
    errores: artefactos.errores,
  };
}

function normalizarTexto(texto: string): string {
  return texto
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
}

export interface RelacionadoProducto {
  id: string;
  producto: string;
  requiere_receta: boolean;
  precio: number;
  soporte: number;
  confianza: number;
  lift: number;
}

export type ResultadoReglasProducto =
  | { encontrado: true; item_id: string; producto: string; relacionados: RelacionadoProducto[] }
  | { encontrado: false; motivo: "producto_no_encontrado" | "sin_reglas"; producto?: string };

export function buscarReglasProducto(
  datos: ReglasArtefacto,
  consulta: string,
  limite: number,
): ResultadoReglasProducto {
  const q = normalizarTexto(consulta);
  let itemId: string | undefined;

  if (Object.hasOwn(datos.items, consulta.trim())) {
    itemId = consulta.trim();
  } else {
    for (const [id, item] of Object.entries(datos.items)) {
      if (normalizarTexto(item.nombre) === q) {
        itemId = id;
        break;
      }
    }
  }

  if (!itemId) {
    return { encontrado: false, motivo: "producto_no_encontrado" };
  }

  const itemBase = datos.items[itemId];
  const candidatos = datos.reglas
    .filter((r) => r.antecedentes.includes(itemId))
    .sort((a, b) => b.confianza - a.confianza || b.lift - a.lift);

  const vistos = new Set<string>();
  const relacionados: RelacionadoProducto[] = [];

  for (const regla of candidatos) {
    for (const consId of regla.consecuentes) {
      if (consId === itemId || vistos.has(consId)) continue;
      const item = datos.items[consId];
      if (!item) continue;
      vistos.add(consId);
      // No se expone costo en respuestas accesibles a cliente/farmacéutico.
      relacionados.push({
        id: consId,
        producto: item.nombre,
        requiere_receta: item.requiere_receta,
        precio: item.precio,
        soporte: regla.soporte,
        confianza: regla.confianza,
        lift: regla.lift,
      });
      if (relacionados.length >= limite) break;
    }
    if (relacionados.length >= limite) break;
  }

  if (relacionados.length === 0) {
    return { encontrado: false, motivo: "sin_reglas", producto: itemBase.nombre };
  }

  return {
    encontrado: true,
    item_id: itemId,
    producto: itemBase.nombre,
    relacionados,
  };
}
