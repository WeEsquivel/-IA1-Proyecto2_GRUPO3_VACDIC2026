import type { ClientePerfil } from "./clienteBd.js";

export type VariableSegmentacion =
  | "recencia_dias"
  | "frecuencia"
  | "monto_total"
  | "ticket_promedio"
  | "unidades_totales"
  | "categorias_distintas"
  | "pct_receta"
  | "antiguedad_dias";

export const CATALOGO_VARIABLES: Record<VariableSegmentacion, { descripcion: string; unidad: string }> = {
  recencia_dias: { descripcion: "Días transcurridos desde la última compra", unidad: "días" },
  frecuencia: { descripcion: "Cantidad de ventas distintas del cliente", unidad: "compras" },
  monto_total: { descripcion: "Monto acumulado gastado por el cliente", unidad: "GTQ" },
  ticket_promedio: { descripcion: "Monto promedio por venta", unidad: "GTQ" },
  unidades_totales: { descripcion: "Total de unidades compradas", unidad: "unidades" },
  categorias_distintas: { descripcion: "Número de categorías distintas adquiridas", unidad: "categorías" },
  pct_receta: { descripcion: "Proporción de unidades que requieren receta (0 a 1)", unidad: "proporción" },
  antiguedad_dias: { descripcion: "Días desde la fecha de registro del cliente", unidad: "días" },
};

export const VARIABLES_SEGMENTACION_DEFECTO: VariableSegmentacion[] = [
  "recencia_dias",
  "frecuencia",
  "monto_total",
  "ticket_promedio",
  "categorias_distintas",
  "pct_receta",
];

const VARIABLES_PERMITIDAS = new Set<string>(Object.keys(CATALOGO_VARIABLES));
const MAX_K = 12;
const MAX_ITERACIONES = 100;
const N_INIT_DEFECTO = 10;
const MAX_MUESTRA_SILUETA = 2000;

export class ErrorValidacionKmeans extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ErrorValidacionKmeans";
  }
}

export interface EvaluacionKPunto {
  k: number;
  inercia: number;
  silueta: number;
  silueta_muestreada: boolean;
  reduccion_inercia_pct: number | null;
}

export interface ResultadoEvaluacionK {
  fecha_referencia: string | null;
  fecha_corte: string | null;
  total_clientes: number;
  variables: VariableSegmentacion[];
  resultados: EvaluacionKPunto[];
  k_sugerido: number;
  criterio: string;
}

export interface PerfilSegmento {
  segmento_id: number;
  etiqueta: string;
  tamano: number;
  porcentaje: number;
  centroides: Record<VariableSegmentacion, number>;
  centroides_z: Record<VariableSegmentacion, number>;
  medias_generales: Record<VariableSegmentacion, number>;
  tasa_lealtad: number;
  municipios_principales: Array<{ municipio: string; clientes: number }>;
  clientes_ejemplo: number[];
}

export interface AsignacionCliente {
  cliente_id: number;
  nombre: string;
  segmento_id: number;
  distancia_centroide: number;
  valores: Record<VariableSegmentacion, number>;
}

export interface ResultadoSegmentacion {
  ejecutado_en: string;
  fecha_referencia: string | null;
  fecha_corte: string | null;
  k: number;
  total_clientes: number;
  variables: VariableSegmentacion[];
  semilla: number;
  inercia: number;
  silueta: number;
  silueta_muestreada: boolean;
  iteraciones: number;
  segmentos: PerfilSegmento[];
  asignaciones: Record<number, AsignacionCliente>;
}

export interface OpcionesEvaluarK {
  kMin?: number;
  kMax?: number;
  variables?: string[];
  fechaCorte?: string;
  semilla?: number;
}

export interface OpcionesSegmentar {
  k: number;
  variables?: string[];
  fechaCorte?: string;
  semilla?: number;
}

function redondear(valor: number, decimales = 4): number {
  if (!Number.isFinite(valor)) return 0;
  const factor = 10 ** decimales;
  return Math.round(valor * factor) / factor;
}

function mulberry32(semilla: number): () => number {
  let a = semilla >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function validarVariables(variables?: string[]): VariableSegmentacion[] {
  if (!variables || variables.length === 0) {
    return [...VARIABLES_SEGMENTACION_DEFECTO];
  }
  const unicas: VariableSegmentacion[] = [];
  const vistas = new Set<string>();
  for (const cruda of variables) {
    const v = cruda.trim();
    if (!VARIABLES_PERMITIDAS.has(v)) {
      throw new ErrorValidacionKmeans(
        `Variable no permitida: '${v}'. Permitidas: ${Object.keys(CATALOGO_VARIABLES).join(", ")}.`,
      );
    }
    if (!vistas.has(v)) {
      vistas.add(v);
      unicas.push(v as VariableSegmentacion);
    }
  }
  if (unicas.length < 2) {
    throw new ErrorValidacionKmeans("Debe indicar al menos 2 variables distintas para K-means.");
  }
  return unicas;
}

function distanciaCuadrada(a: number[], b: number[]): number {
  let suma = 0;
  for (let j = 0; j < a.length; j++) {
    const d = a[j] - b[j];
    suma += d * d;
  }
  return suma;
}

function estandarizar(matriz: number[][]): {
  datosZ: number[][];
  medias: number[];
  desviaciones: number[];
} {
  const n = matriz.length;
  const d = matriz[0].length;
  const medias = new Array<number>(d).fill(0);
  const desviaciones = new Array<number>(d).fill(0);

  for (let i = 0; i < n; i++) {
    for (let j = 0; j < d; j++) {
      medias[j] += matriz[i][j];
    }
  }
  for (let j = 0; j < d; j++) {
    medias[j] /= n;
  }

  for (let i = 0; i < n; i++) {
    for (let j = 0; j < d; j++) {
      const diff = matriz[i][j] - medias[j];
      desviaciones[j] += diff * diff;
    }
  }
  for (let j = 0; j < d; j++) {
    desviaciones[j] = Math.sqrt(desviaciones[j] / n);
  }

  const datosZ = matriz.map((fila) =>
    fila.map((v, j) => (desviaciones[j] === 0 ? 0 : (v - medias[j]) / desviaciones[j])),
  );

  return { datosZ, medias, desviaciones };
}

function inicializarKmeansPlusPlus(puntos: number[][], k: number, rng: () => number): number[][] {
  const n = puntos.length;
  const elegidos = new Set<number>();
  const primero = Math.floor(rng() * n);
  elegidos.add(primero);
  const centroides: number[][] = [[...puntos[primero]]];

  while (centroides.length < k) {
    const pesos = new Array<number>(n).fill(0);
    let total = 0;
    for (let i = 0; i < n; i++) {
      if (elegidos.has(i)) continue;
      let minDist = Infinity;
      for (const c of centroides) {
        const dist = distanciaCuadrada(puntos[i], c);
        if (dist < minDist) minDist = dist;
      }
      pesos[i] = minDist;
      total += minDist;
    }

    let elegido = -1;
    if (total === 0) {
      for (let i = 0; i < n; i++) {
        if (!elegidos.has(i)) {
          elegido = i;
          break;
        }
      }
    } else {
      let umbral = rng() * total;
      for (let i = 0; i < n; i++) {
        umbral -= pesos[i];
        if (umbral <= 0 && !elegidos.has(i)) {
          elegido = i;
          break;
        }
      }
      if (elegido === -1) {
        for (let i = n - 1; i >= 0; i--) {
          if (!elegidos.has(i)) {
            elegido = i;
            break;
          }
        }
      }
    }

    elegidos.add(elegido);
    centroides.push([...puntos[elegido]]);
  }

  return centroides;
}

interface CorridaKmeans {
  asignaciones: number[];
  centroidesZ: number[][];
  inercia: number;
  iteraciones: number;
  distancias: number[];
}

function ejecutarUnaCorrida(puntos: number[][], k: number, rng: () => number): CorridaKmeans {
  const n = puntos.length;
  const d = puntos[0].length;
  let centroides = inicializarKmeansPlusPlus(puntos, k, rng);
  let asignaciones = new Array<number>(n).fill(-1);
  let iteraciones = 0;

  for (let iter = 1; iter <= MAX_ITERACIONES; iter++) {
    iteraciones = iter;
    let cambio = false;
    const conteos = new Array<number>(k).fill(0);
    const nuevas = new Array<number>(n);

    for (let i = 0; i < n; i++) {
      let mejorCluster = 0;
      let mejorDist = Infinity;
      for (let c = 0; c < k; c++) {
        const dist = distanciaCuadrada(puntos[i], centroides[c]);
        if (dist < mejorDist) {
          mejorDist = dist;
          mejorCluster = c;
        }
      }
      nuevas[i] = mejorCluster;
      conteos[mejorCluster]++;
      if (nuevas[i] !== asignaciones[i]) {
        cambio = true;
      }
    }

    // Reasigna cualquier clúster vacío al punto más alejado de un clúster con más de un elemento.
    for (let c = 0; c < k; c++) {
      if (conteos[c] > 0) continue;
      let peorIdx = -1;
      let peorDist = -1;
      for (let i = 0; i < n; i++) {
        const actual = nuevas[i];
        if (conteos[actual] <= 1) continue;
        const dist = distanciaCuadrada(puntos[i], centroides[actual]);
        if (dist > peorDist) {
          peorDist = dist;
          peorIdx = i;
        }
      }
      if (peorIdx >= 0) {
        conteos[nuevas[peorIdx]]--;
        nuevas[peorIdx] = c;
        conteos[c]++;
        centroides[c] = [...puntos[peorIdx]];
        cambio = true;
      }
    }

    const sumas = Array.from({ length: k }, () => new Array<number>(d).fill(0));
    for (let i = 0; i < n; i++) {
      const c = nuevas[i];
      for (let j = 0; j < d; j++) {
        sumas[c][j] += puntos[i][j];
      }
    }

    centroides = sumas.map((s, c) =>
      conteos[c] > 0 ? s.map((v) => v / conteos[c]) : centroides[c],
    );
    asignaciones = nuevas;

    if (!cambio) break;
  }

  let inercia = 0;
  const distancias = new Array<number>(n);
  for (let i = 0; i < n; i++) {
    const d2 = distanciaCuadrada(puntos[i], centroides[asignaciones[i]]);
    inercia += d2;
    distancias[i] = Math.sqrt(d2);
  }

  return { asignaciones, centroidesZ: centroides, inercia, iteraciones, distancias };
}

function ejecutarMejorKmeans(puntos: number[][], k: number, semilla: number, nInit = N_INIT_DEFECTO): CorridaKmeans {
  let mejor: CorridaKmeans | null = null;
  for (let intento = 0; intento < nInit; intento++) {
    const rng = mulberry32(semilla + intento * 9973);
    const corrida = ejecutarUnaCorrida(puntos, k, rng);
    if (!mejor || corrida.inercia < mejor.inercia) {
      mejor = corrida;
    }
  }
  return mejor!;
}

function calcularSilueta(puntos: number[][], asignaciones: number[], k: number): { valor: number; muestreada: boolean } {
  const n = puntos.length;
  if (n <= 1 || k <= 1 || k >= n) return { valor: 0, muestreada: false };

  let indices: number[];
  let muestreada = false;
  if (n > MAX_MUESTRA_SILUETA) {
    muestreada = true;
    indices = [];
    const paso = n / MAX_MUESTRA_SILUETA;
    for (let i = 0; i < MAX_MUESTRA_SILUETA; i++) {
      indices.push(Math.floor(i * paso));
    }
  } else {
    indices = Array.from({ length: n }, (_, i) => i);
  }

  const m = indices.length;
  const sumaPorCluster = new Array<number>(k);
  const contPorCluster = new Array<number>(k);
  let sumaSilueta = 0;

  for (let ii = 0; ii < m; ii++) {
    const i = indices[ii];
    const ci = asignaciones[i];
    sumaPorCluster.fill(0);
    contPorCluster.fill(0);

    for (let jj = 0; jj < m; jj++) {
      if (ii === jj) continue;
      const j = indices[jj];
      const cj = asignaciones[j];
      sumaPorCluster[cj] += Math.sqrt(distanciaCuadrada(puntos[i], puntos[j]));
      contPorCluster[cj]++;
    }

    if (contPorCluster[ci] === 0) {
      continue;
    }
    const a = sumaPorCluster[ci] / contPorCluster[ci];
    let b = Infinity;
    for (let c = 0; c < k; c++) {
      if (c === ci || contPorCluster[c] === 0) continue;
      const prom = sumaPorCluster[c] / contPorCluster[c];
      if (prom < b) b = prom;
    }
    if (!Number.isFinite(b) || Math.max(a, b) === 0) {
      continue;
    }
    sumaSilueta += (b - a) / Math.max(a, b);
  }

  return { valor: redondear(sumaSilueta / m, 4), muestreada };
}

function inferirFechaReferencia(clientes: ClientePerfil[], fechaCorte?: string): string | null {
  if (fechaCorte) return fechaCorte;
  for (const c of clientes) {
    if (c.fecha_ref) return c.fecha_ref;
  }
  return null;
}

function etiquetarSegmento(centroidesZ: Record<VariableSegmentacion, number>): string {
  const zRec = centroidesZ.recencia_dias ?? 0;
  const zFrec = centroidesZ.frecuencia ?? 0;
  const zMonto = centroidesZ.monto_total ?? 0;
  const zTicket = centroidesZ.ticket_promedio ?? 0;
  const zReceta = centroidesZ.pct_receta ?? 0;
  const zAnt = centroidesZ.antiguedad_dias ?? 0;

  if (zRec >= 0.7 && zMonto <= -0.2) return "Inactivos de bajo gasto";
  if (zRec >= 0.7) return "En riesgo de abandono";
  if (zMonto >= 0.6 && zFrec >= 0.5 && zRec <= 0.2) return "Alto valor y frecuentes";
  if (zMonto >= 0.6 && zTicket >= 0.4) return "Alto ticket";
  if (zFrec >= 0.6 && zRec <= 0.2) return "Recurrentes regulares";
  if (zReceta >= 0.8) return "Orientados a receta médica";
  if (zAnt <= -0.7) return "Clientes recientes";
  if (zMonto <= -0.4 && zFrec <= -0.4) return "Ocasionales de bajo gasto";
  return "Segmento intermedio";
}

function extraerValoresCliente(c: ClientePerfil): Record<VariableSegmentacion, number> {
  return {
    recencia_dias: c.recencia_dias,
    frecuencia: c.frecuencia,
    monto_total: c.monto_total,
    ticket_promedio: c.ticket_promedio,
    unidades_totales: c.unidades_totales,
    categorias_distintas: c.categorias_distintas,
    pct_receta: c.pct_receta,
    antiguedad_dias: c.antiguedad_dias,
  };
}

export function evaluarK(clientes: ClientePerfil[], opciones: OpcionesEvaluarK = {}): ResultadoEvaluacionK {
  if (clientes.length < 3) {
    throw new ErrorValidacionKmeans("Se requieren al menos 3 clientes con compras para evaluar K.");
  }
  const variables = validarVariables(opciones.variables);
  const kMin = opciones.kMin ?? 2;
  const kMax = opciones.kMax ?? Math.min(6, Math.max(2, clientes.length - 1));
  const semilla = opciones.semilla ?? 42;

  if (!Number.isInteger(kMin) || kMin < 2 || kMin > MAX_K) {
    throw new ErrorValidacionKmeans(`k_min debe ser un entero entre 2 y ${MAX_K}.`);
  }
  if (!Number.isInteger(kMax) || kMax < kMin || kMax > MAX_K) {
    throw new ErrorValidacionKmeans(`k_max debe ser un entero entre ${kMin} y ${MAX_K}.`);
  }
  if (kMax >= clientes.length) {
    throw new ErrorValidacionKmeans(
      `k_max (${kMax}) debe ser menor que la cantidad de clientes disponibles (${clientes.length}).`,
    );
  }

  const matriz = clientes.map((c) => {
    const vals = extraerValoresCliente(c);
    return variables.map((v) => vals[v]);
  });
  const { datosZ } = estandarizar(matriz);

  const resultados: EvaluacionKPunto[] = [];
  let inerciaPrevia: number | null = null;
  let kSugerido = kMin;
  let mejorSilueta = -Infinity;

  for (let k = kMin; k <= kMax; k++) {
    const corrida = ejecutarMejorKmeans(datosZ, k, semilla + k * 31);
    const silueta = calcularSilueta(datosZ, corrida.asignaciones, k);
    const reduccion =
      inerciaPrevia !== null && inerciaPrevia > 0
        ? redondear(((inerciaPrevia - corrida.inercia) / inerciaPrevia) * 100, 2)
        : null;

    resultados.push({
      k,
      inercia: redondear(corrida.inercia, 4),
      silueta: silueta.valor,
      silueta_muestreada: silueta.muestreada,
      reduccion_inercia_pct: reduccion,
    });

    if (silueta.valor > mejorSilueta) {
      mejorSilueta = silueta.valor;
      kSugerido = k;
    }
    inerciaPrevia = corrida.inercia;
  }

  return {
    fecha_referencia: inferirFechaReferencia(clientes, opciones.fechaCorte),
    fecha_corte: opciones.fechaCorte ?? null,
    total_clientes: clientes.length,
    variables,
    resultados,
    k_sugerido: kSugerido,
    criterio: "Mayor silueta promedio",
  };
}

export function segmentarClientes(
  clientes: ClientePerfil[],
  opciones: OpcionesSegmentar,
): ResultadoSegmentacion {
  if (clientes.length < 3) {
    throw new ErrorValidacionKmeans("Se requieren al menos 3 clientes con compras para segmentar.");
  }
  const variables = validarVariables(opciones.variables);
  const { k } = opciones;
  const semilla = opciones.semilla ?? 42;

  if (!Number.isInteger(k) || k < 2 || k > MAX_K) {
    throw new ErrorValidacionKmeans(`k debe ser un entero entre 2 y ${MAX_K}.`);
  }
  if (k >= clientes.length) {
    throw new ErrorValidacionKmeans(
      `k (${k}) debe ser menor que la cantidad de clientes disponibles (${clientes.length}).`,
    );
  }

  const todosValores = clientes.map((c) => extraerValoresCliente(c));
  const matriz = todosValores.map((vals) => variables.map((v) => vals[v]));
  const { datosZ, medias, desviaciones } = estandarizar(matriz);

  const corrida = ejecutarMejorKmeans(datosZ, k, semilla + k * 31);
  const silueta = calcularSilueta(datosZ, corrida.asignaciones, k);

  const indicesPorCluster = Array.from({ length: k }, () => [] as number[]);
  for (let i = 0; i < clientes.length; i++) {
    indicesPorCluster[corrida.asignaciones[i]].push(i);
  }

  // Orden estable de segmentos: mayor monto_total promedio primero, luego tamaño.
  const orden = Array.from({ length: k }, (_, c) => c).sort((a, b) => {
    const promMonto = (clusterId: number) => {
      const idxs = indicesPorCluster[clusterId];
      if (idxs.length === 0) return -1;
      let suma = 0;
      for (const i of idxs) suma += clientes[i].monto_total;
      return suma / idxs.length;
    };
    const diff = promMonto(b) - promMonto(a);
    if (Math.abs(diff) > 1e-9) return diff;
    return indicesPorCluster[b].length - indicesPorCluster[a].length;
  });

  const remapeo = new Map<number, number>();
  orden.forEach((viejoId, nuevoId) => remapeo.set(viejoId, nuevoId));

  const todasClaves = Object.keys(CATALOGO_VARIABLES) as VariableSegmentacion[];
  const segmentos: PerfilSegmento[] = [];

  for (let nuevoId = 0; nuevoId < orden.length; nuevoId++) {
    const viejoId = orden[nuevoId];
    const idxs = indicesPorCluster[viejoId];
    const tamano = idxs.length;
    const centroides = {} as Record<VariableSegmentacion, number>;
    const centroidesZ = {} as Record<VariableSegmentacion, number>;

    variables.forEach((v, j) => {
      const z = corrida.centroidesZ[viejoId][j];
      const dec = v === "pct_receta" ? 4 : 2;
      centroidesZ[v] = redondear(z, 3);
      centroides[v] = redondear(z * desviaciones[j] + medias[j], dec);
    });

    const mediasGenerales = {} as Record<VariableSegmentacion, number>;
    for (const clave of todasClaves) {
      let suma = 0;
      for (const i of idxs) suma += todosValores[i][clave];
      const dec = clave === "pct_receta" ? 4 : 2;
      mediasGenerales[clave] = tamano > 0 ? redondear(suma / tamano, dec) : 0;
    }

    let leales = 0;
    const contMunicipios = new Map<string, number>();
    for (const i of idxs) {
      if (clientes[i].afiliado_lealtad) leales++;
      const muni = clientes[i].municipio;
      if (muni) contMunicipios.set(muni, (contMunicipios.get(muni) ?? 0) + 1);
    }

    const municipiosPrincipales = [...contMunicipios.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 3)
      .map(([municipio, cantidad]) => ({ municipio, clientes: cantidad }));

    const ejemplos = [...idxs]
      .sort((a, b) => corrida.distancias[a] - corrida.distancias[b])
      .slice(0, 5)
      .map((i) => clientes[i].cliente_id);

    segmentos.push({
      segmento_id: nuevoId,
      etiqueta: etiquetarSegmento(centroidesZ),
      tamano,
      porcentaje: redondear((tamano / clientes.length) * 100, 2),
      centroides,
      centroides_z: centroidesZ,
      medias_generales: mediasGenerales,
      tasa_lealtad: tamano > 0 ? redondear(leales / tamano, 4) : 0,
      municipios_principales: municipiosPrincipales,
      clientes_ejemplo: ejemplos,
    });
  }

  const asignaciones: Record<number, AsignacionCliente> = {};
  for (let i = 0; i < clientes.length; i++) {
    const c = clientes[i];
    const nuevoId = remapeo.get(corrida.asignaciones[i])!;
    asignaciones[c.cliente_id] = {
      cliente_id: c.cliente_id,
      nombre: c.nombre,
      segmento_id: nuevoId,
      distancia_centroide: redondear(corrida.distancias[i], 4),
      valores: todosValores[i],
    };
  }

  return {
    ejecutado_en: new Date().toISOString(),
    fecha_referencia: inferirFechaReferencia(clientes, opciones.fechaCorte),
    fecha_corte: opciones.fechaCorte ?? null,
    k,
    total_clientes: clientes.length,
    variables,
    semilla,
    inercia: redondear(corrida.inercia, 4),
    silueta: silueta.valor,
    silueta_muestreada: silueta.muestreada,
    iteraciones: corrida.iteraciones,
    segmentos,
    asignaciones,
  };
}

export function resumenSegmentacion(seg: ResultadoSegmentacion) {
  return {
    ejecutado_en: seg.ejecutado_en,
    fecha_referencia: seg.fecha_referencia,
    fecha_corte: seg.fecha_corte,
    k: seg.k,
    total_clientes: seg.total_clientes,
    variables: seg.variables,
    semilla: seg.semilla,
    inercia: seg.inercia,
    silueta: seg.silueta,
    silueta_muestreada: seg.silueta_muestreada,
    iteraciones: seg.iteraciones,
    segmentos: seg.segmentos.map((s) => ({
      segmento_id: s.segmento_id,
      etiqueta: s.etiqueta,
      tamano: s.tamano,
      porcentaje: s.porcentaje,
      centroides: s.centroides,
    })),
  };
}
