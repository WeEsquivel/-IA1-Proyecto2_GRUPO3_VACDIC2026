import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { SECRETO_MIN_LARGO } from "./autenticacion.js";

export interface ConfigServidor {
  host: string;
  puerto: number;
  jwtSecreto: string;
  origenesPermitidos: string[];
  bdMcpUrl?: string;
  modelsDir?: string;
}

const ORIGENES_INSPECTOR = [
  "http://127.0.0.1:6274",
  "http://localhost:6274",
];

const DIR_ACTUAL = path.dirname(fileURLToPath(import.meta.url));
export const MODELOS_DIR_POR_DEFECTO = path.resolve(DIR_ACTUAL, "../../../models");

export function cargarEnv(archivo = ".env", env: NodeJS.ProcessEnv = process.env): void {
  let contenido: string;
  try {
    contenido = readFileSync(archivo, "utf8");
  } catch {
    return;
  }

  for (const lineaCruda of contenido.replace(/^\uFEFF/, "").split(/\r?\n/)) {
    const linea = lineaCruda.trim();
    if (!linea || linea.startsWith("#")) continue;
    const eq = linea.indexOf("=");
    if (eq <= 0) continue;
    const clave = linea.slice(0, eq).trim();
    if (!clave || env[clave]) continue;
    let valor = linea.slice(eq + 1).trim();
    if ((valor.startsWith('"') && valor.endsWith('"')) || (valor.startsWith("'") && valor.endsWith("'"))) {
      valor = valor.slice(1, -1);
    }
    env[clave] = valor;
  }
}

export function cargarConfig(env: NodeJS.ProcessEnv = process.env): ConfigServidor {
  const jwtSecreto = env.JWT_SECRETO?.trim() ?? "";
  if (jwtSecreto.length < SECRETO_MIN_LARGO) {
    throw new Error(`JWT_SECRETO es obligatorio y debe tener al menos ${SECRETO_MIN_LARGO} caracteres.`);
  }

  const puertoTexto = env.PUERTO?.trim() || "8003";
  const puerto = Number(puertoTexto);
  if (!Number.isInteger(puerto) || puerto < 1 || puerto > 65535) {
    throw new Error(`PUERTO inválido: ${puertoTexto}`);
  }

  const origenesRaw = env.ORIGENES_PERMITIDOS?.trim() ?? "";
  const origenesPermitidos = origenesRaw
    ? origenesRaw.split(",").map((o) => o.trim()).filter(Boolean)
    : ORIGENES_INSPECTOR;

  const bdRaw = env.BD_MCP_URL?.trim();
  let bdMcpUrl: string | undefined;
  if (bdRaw) {
    let parsed: URL;
    try {
      parsed = new URL(bdRaw);
    } catch {
      throw new Error(`BD_MCP_URL inválida: ${bdRaw}`);
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      throw new Error("BD_MCP_URL debe usar http:// o https://.");
    }
    bdMcpUrl = parsed.toString();
  }

  const modelsRaw = env.MODELOS_DIR?.trim() || env.MODELS_DIR?.trim();
  const modelsDir = modelsRaw ? path.resolve(modelsRaw) : MODELOS_DIR_POR_DEFECTO;

  return {
    host: env.HOST?.trim() || "0.0.0.0",
    puerto,
    jwtSecreto,
    origenesPermitidos,
    bdMcpUrl,
    modelsDir,
  };
}
