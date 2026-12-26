import type { ArtefactosMarketing, ReglasArtefacto } from "./artefactos.js";
import type { CodigoError } from "./errores.js";
import type { PerfilSegmento, ResultadoSegmentacion } from "./kmeans.js";

export type EnfoqueCampana =
  | "retencion"
  | "reactivacion"
  | "venta_cruzada"
  | "ticket_promedio"
  | "fidelizacion";

export type CanalCampana = "whatsapp" | "email" | "sms" | "sucursal" | "app";

export class ErrorCampana extends Error {
  constructor(
    public readonly codigo: CodigoError,
    message: string,
  ) {
    super(message);
    this.name = "ErrorCampana";
  }
}

export interface ParametrosCampana {
  objetivo: string;
  segmentoId?: number;
  canal?: CanalCampana;
  maxCombos?: number;
  incluirReceta?: boolean;
  descuentoMaxPct?: number;
}

export interface ComboPropuesto {
  items: string[];
  nombres: string[];
  soporte: number;
  confianza: number;
  lift: number;
  requiere_receta: boolean;
  precio_referencia: number;
  costo_referencia: number;
  margen_unitario: number;
  descuento_sugerido_pct: number;
  precio_con_descuento: number;
  margen_estimado_con_descuento: number;
  puntaje: number;
}

export interface PropuestaCampana {
  datos_simulados: false;
  objetivo: string;
  enfoque: EnfoqueCampana;
  canal: CanalCampana;
  fecha_referencia: string | null;
  estado_fuentes: {
    reglas_disponibles: boolean;
    segmentacion_activa: boolean;
    modelo_abandono_disponible: boolean;
  };
  audiencia: {
    disponible: boolean;
    seleccion_automatica: boolean;
    segmento_id: number | null;
    etiqueta: string | null;
    tamano: number | null;
    porcentaje: number | null;
    tasa_lealtad: number | null;
    municipios_principales: Array<{ municipio: string; clientes: number }>;
    nota?: string;
  };
  combos_recomendados: ComboPropuesto[];
  productos_destacados: Array<{
    item_id: string;
    nombre: string;
    precio: number;
    requiere_receta: boolean;
  }>;
  acciones_sugeridas: string[];
  notas_cumplimiento: string[];
}

function normalizar(texto: string): string {
  return texto
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
}

function redondear(valor: number, decimales = 2): number {
  if (!Number.isFinite(valor)) return 0;
  const f = 10 ** decimales;
  return Math.round(valor * f) / f;
}

export function clasificarEnfoque(objetivo: string): EnfoqueCampana {
  const t = normalizar(objetivo);
  if (t.includes("reactiv") || t.includes("inactiv") || t.includes("recuper"))
    return "reactivacion";
  if (t.includes("retenc") || t.includes("aband") || t.includes("fuga"))
    return "retencion";
  if (t.includes("ticket") || t.includes("margen") || t.includes("ingreso"))
    return "ticket_promedio";
  if (t.includes("fidel") || t.includes("lealtad") || t.includes("vip"))
    return "fidelizacion";
  return "venta_cruzada";
}

function elegirSegmento(
  seg: ResultadoSegmentacion,
  enfoque: EnfoqueCampana,
): PerfilSegmento {
  const candidatos = [...seg.segmentos];
  if (enfoque === "reactivacion" || enfoque === "retencion") {
    candidatos.sort(
      (a, b) =>
        (b.medias_generales.recencia_dias ?? 0) -
          (a.medias_generales.recencia_dias ?? 0) || b.tamano - a.tamano,
    );
  } else if (enfoque === "fidelizacion") {
    candidatos.sort(
      (a, b) =>
        (b.medias_generales.monto_total ?? 0) -
          (a.medias_generales.monto_total ?? 0) || b.tamano - a.tamano,
    );
  } else {
    candidatos.sort(
      (a, b) =>
        b.tamano * (b.medias_generales.ticket_promedio ?? 1) -
        a.tamano * (a.medias_generales.ticket_promedio ?? 1),
    );
  }
  return candidatos[0];
}

const DESCUENTO_DESEADO: Record<EnfoqueCampana, number> = {
  reactivacion: 15,
  retencion: 12,
  fidelizacion: 10,
  venta_cruzada: 8,
  ticket_promedio: 5,
};

const CANAL_POR_ENFOQUE: Record<EnfoqueCampana, CanalCampana> = {
  reactivacion: "whatsapp",
  retencion: "whatsapp",
  fidelizacion: "app",
  venta_cruzada: "sucursal",
  ticket_promedio: "sucursal",
};

function calcularComboPropuesto(
  combo: ReglasArtefacto["combos"][number],
  items: ReglasArtefacto["items"],
  enfoque: EnfoqueCampana,
  descuentoMaxPct: number,
): ComboPropuesto {
  let precioRef = 0;
  let costoRef = 0;
  for (const id of combo.items) {
    const item = items[id];
    if (!item) continue;
    precioRef += item.precio;
    costoRef += item.costo;
  }

  let descuento = 0;
  if (precioRef > 0 && combo.margen_unitario > 0 && descuentoMaxPct > 0) {
    // Mantiene al menos 30% del margen unitario original.
    const maxSeguroPct = Math.max(
      0,
      Math.floor(((0.7 * combo.margen_unitario) / precioRef) * 100),
    );
    descuento = Math.min(
      descuentoMaxPct,
      maxSeguroPct,
      DESCUENTO_DESEADO[enfoque],
    );
  }

  const precioDesc = redondear(precioRef * (1 - descuento / 100), 2);
  const margenDesc = redondear(precioDesc - costoRef, 2);

  return {
    items: combo.items,
    nombres: combo.nombres,
    soporte: combo.soporte,
    confianza: combo.confianza,
    lift: combo.lift,
    requiere_receta: combo.requiere_receta,
    precio_referencia: redondear(precioRef, 2),
    costo_referencia: redondear(costoRef, 2),
    margen_unitario: redondear(combo.margen_unitario, 2),
    descuento_sugerido_pct: descuento,
    precio_con_descuento: precioDesc,
    margen_estimado_con_descuento: margenDesc,
    puntaje: combo.puntaje,
  };
}

function construirAcciones(
  enfoque: EnfoqueCampana,
  canal: CanalCampana,
  audiencia: PropuestaCampana["audiencia"],
  combos: ComboPropuesto[],
): string[] {
  const destino = audiencia.disponible
    ? `segmento ${audiencia.segmento_id} (${audiencia.etiqueta}, ${audiencia.tamano} clientes)`
    : "clientes elegibles";
  const acciones: string[] = [];

  if (enfoque === "reactivacion") {
    acciones.push(
      `Enviar recordatorio por ${canal} al ${destino} con vigencia de 7 días para incentivar el regreso.`,
    );
  } else if (enfoque === "retencion") {
    acciones.push(
      `Activar contacto preventivo por ${canal} dirigido al ${destino} antes de que aumente la recencia.`,
    );
  } else if (enfoque === "fidelizacion") {
    acciones.push(
      `Ofrecer beneficio exclusivo o puntos dobles por ${canal} al ${destino}.`,
    );
  } else if (enfoque === "ticket_promedio") {
    acciones.push(
      `Destacar combos de mayor margen en ${canal} para el ${destino}.`,
    );
  } else {
    acciones.push(
      `Habilitar sugerencia de combo complementario por ${canal} para el ${destino}.`,
    );
  }

  if (combos.length > 0) {
    const principal = combos[0];
    acciones.push(
      `Priorizar el combo "${principal.nombres.join(" + ")}" (lift ${principal.lift}, descuento sugerido ${principal.descuento_sugerido_pct}%).`,
    );
  }
  acciones.push(
    "Medir conversión, ticket promedio y margen real durante las 2 semanas posteriores al lanzamiento.",
  );
  return acciones;
}

export function proponerCampana(
  artefactos: ArtefactosMarketing,
  segmentacion: ResultadoSegmentacion | null,
  params: ParametrosCampana,
): PropuestaCampana {
  const objetivo = params.objetivo.trim();
  if (!objetivo) {
    throw new ErrorCampana(
      "ARGUMENTO_INVALIDO",
      "El argumento objetivo es obligatorio.",
    );
  }

  const maxCombos = params.maxCombos ?? 3;
  if (!Number.isInteger(maxCombos) || maxCombos < 1 || maxCombos > 5) {
    throw new ErrorCampana(
      "ARGUMENTO_INVALIDO",
      "max_combos debe ser un entero entre 1 y 5.",
    );
  }

  const descuentoMaxPct = params.descuentoMaxPct ?? 15;
  if (
    !Number.isFinite(descuentoMaxPct) ||
    descuentoMaxPct < 0 ||
    descuentoMaxPct > 50
  ) {
    throw new ErrorCampana(
      "ARGUMENTO_INVALIDO",
      "descuento_max_pct debe estar entre 0 y 50.",
    );
  }

  const incluirReceta = params.incluirReceta ?? false;
  const reglasDatos = artefactos.reglas.disponible
    ? artefactos.reglas.datos
    : null;

  if (!reglasDatos && !segmentacion) {
    throw new ErrorCampana(
      "NO_DISPONIBLE",
      "No hay reglas de asociación ni una segmentación activa para proponer una campaña.",
    );
  }

  if (params.segmentoId !== undefined) {
    if (!segmentacion) {
      throw new ErrorCampana(
        "NO_DISPONIBLE",
        "Aún no hay una segmentación activa. Ejecute segmentar_clientes antes de filtrar por segmento_id.",
      );
    }
    const existe = segmentacion.segmentos.some(
      (s) => s.segmento_id === params.segmentoId,
    );
    if (!existe) {
      throw new ErrorCampana(
        "NO_ENCONTRADO",
        `No existe el segmento ${params.segmentoId} en la segmentación actual (0 a ${segmentacion.k - 1}).`,
      );
    }
  }

  const enfoque = clasificarEnfoque(objetivo);
  const canal = params.canal ?? CANAL_POR_ENFOQUE[enfoque];

  let audiencia: PropuestaCampana["audiencia"];
  if (segmentacion) {
    const seleccionado =
      params.segmentoId !== undefined
        ? segmentacion.segmentos.find(
            (s) => s.segmento_id === params.segmentoId,
          )!
        : elegirSegmento(segmentacion, enfoque);
    audiencia = {
      disponible: true,
      seleccion_automatica: params.segmentoId === undefined,
      segmento_id: seleccionado.segmento_id,
      etiqueta: seleccionado.etiqueta,
      tamano: seleccionado.tamano,
      porcentaje: seleccionado.porcentaje,
      tasa_lealtad: seleccionado.tasa_lealtad,
      municipios_principales: seleccionado.municipios_principales,
    };
  } else {
    audiencia = {
      disponible: false,
      seleccion_automatica: false,
      segmento_id: null,
      etiqueta: null,
      tamano: null,
      porcentaje: null,
      tasa_lealtad: null,
      municipios_principales: [],
      nota: "No hay segmentación activa; ejecute segmentar_clientes para focalizar la audiencia.",
    };
  }

  const combosRecomendados: ComboPropuesto[] = [];
  const productosDestacados: PropuestaCampana["productos_destacados"] = [];

  if (reglasDatos) {
    const filtrados = reglasDatos.combos
      .filter((c) => incluirReceta || !c.requiere_receta)
      .sort((a, b) => {
        if (enfoque === "ticket_promedio") {
          return b.margen_unitario - a.margen_unitario || b.puntaje - a.puntaje;
        }
        if (enfoque === "venta_cruzada") {
          return b.lift - a.lift || b.confianza - a.confianza;
        }
        return b.puntaje - a.puntaje || b.margen_unitario - a.margen_unitario;
      })
      .slice(0, maxCombos);

    for (const combo of filtrados) {
      combosRecomendados.push(
        calcularComboPropuesto(
          combo,
          reglasDatos.items,
          enfoque,
          descuentoMaxPct,
        ),
      );
    }

    for (const id of reglasDatos.mas_vendidos) {
      const item = reglasDatos.items[id];
      if (!item) continue;
      if (!incluirReceta && item.requiere_receta) continue;
      productosDestacados.push({
        item_id: id,
        nombre: item.nombre,
        precio: item.precio,
        requiere_receta: item.requiere_receta,
      });
      if (productosDestacados.length >= 5) break;
    }
  }

  const notas: string[] = [];
  if (!incluirReceta) {
    notas.push("Se excluyeron combos y productos que requieren receta médica.");
  } else {
    notas.push(
      "Se incluyen productos con receta médica; valide restricciones regulatorias antes de promocionar.",
    );
  }
  if (!artefactos.abandono.disponible) {
    notas.push(
      "El modelo de abandono no está disponible; no se incluyen puntajes individuales de riesgo.",
    );
  }
  if (reglasDatos && combosRecomendados.length === 0) {
    notas.push(
      "No se encontraron combos elegibles bajo los filtros indicados.",
    );
  }

  return {
    datos_simulados: false,
    objetivo,
    enfoque,
    canal,
    fecha_referencia:
      segmentacion?.fecha_referencia ??
      artefactos.reglas.metricas?.fecha_corte ??
      null,
    estado_fuentes: {
      reglas_disponibles: reglasDatos !== null,
      segmentacion_activa: segmentacion !== null,
      modelo_abandono_disponible: artefactos.abandono.disponible,
    },
    audiencia,
    combos_recomendados: combosRecomendados,
    productos_destacados: productosDestacados,
    acciones_sugeridas: construirAcciones(
      enfoque,
      canal,
      audiencia,
      combosRecomendados,
    ),
    notas_cumplimiento: notas,
  };
}
