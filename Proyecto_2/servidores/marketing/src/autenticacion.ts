import { createHmac, timingSafeEqual } from "node:crypto";

export type Rol = "cliente" | "farmaceutico" | "gerente";

export interface UsuarioToken {
  sub: string;
  rol: Rol;
  cliente_id?: number;
  sucursal_id?: number;
  exp: number;
}

export interface OpcionesTokenServicio {
  sub?: string;
  rol?: Rol;
  minutos?: number;
  ahoraS?: number;
}

export const SECRETO_MIN_LARGO = 32;
export const DURACION_MAX_TOKEN_S = 5 * 60;
export const TOLERANCIA_RELOJ_S = 30;

const ROLES_VALIDOS = new Set<string>(["cliente", "farmaceutico", "gerente"]);
const BASE64URL_RE = /^[A-Za-z0-9_-]+$/;

function decodificarBase64Url(segmento: string): Buffer | null {
  if (!segmento || !BASE64URL_RE.test(segmento)) return null;
  return Buffer.from(segmento, "base64url");
}

function esObjetoPlano(valor: unknown): valor is Record<string, unknown> {
  return typeof valor === "object" && valor !== null && !Array.isArray(valor);
}

function codificarBase64Url(obj: object): string {
  return Buffer.from(JSON.stringify(obj), "utf8").toString("base64url");
}

export function verificarToken(
  encabezadoAuth: string | undefined,
  secreto: string,
  ahoraS: number = Math.floor(Date.now() / 1000),
): UsuarioToken | null {
  if (!encabezadoAuth || secreto.length < SECRETO_MIN_LARGO) return null;

  const coincidencia = /^Bearer\s+(\S+)$/i.exec(encabezadoAuth.trim());
  if (!coincidencia) return null;

  const partes = coincidencia[1].split(".");
  if (partes.length !== 3) return null;

  const [parteHeader, partePayload, parteFirma] = partes;
  const bufHeader = decodificarBase64Url(parteHeader);
  const bufPayload = decodificarBase64Url(partePayload);
  const bufFirma = decodificarBase64Url(parteFirma);
  if (!bufHeader || !bufPayload || !bufFirma) return null;

  let header: unknown;
  let payload: unknown;
  try {
    header = JSON.parse(bufHeader.toString("utf8"));
    payload = JSON.parse(bufPayload.toString("utf8"));
  } catch {
    return null;
  }

  // Solo HS256; rechaza "none" o cualquier otro algoritmo.
  if (!esObjetoPlano(header) || header.alg !== "HS256") return null;

  const firmaEsperada = createHmac("sha256", secreto)
    .update(`${parteHeader}.${partePayload}`)
    .digest();

  if (bufFirma.length !== firmaEsperada.length || !timingSafeEqual(bufFirma, firmaEsperada)) {
    return null;
  }

  if (!esObjetoPlano(payload)) return null;
  if (typeof payload.sub !== "string" || payload.sub.trim().length === 0) return null;
  if (typeof payload.rol !== "string" || !ROLES_VALIDOS.has(payload.rol)) return null;
  if (typeof payload.exp !== "number" || !Number.isFinite(payload.exp)) return null;

  if (ahoraS > payload.exp + TOLERANCIA_RELOJ_S) return null;
  if (payload.exp - ahoraS > DURACION_MAX_TOKEN_S + TOLERANCIA_RELOJ_S) return null;
  if (
    payload.nbf !== undefined &&
    (typeof payload.nbf !== "number" || !Number.isFinite(payload.nbf) || ahoraS + TOLERANCIA_RELOJ_S < payload.nbf)
  ) {
    return null;
  }

  if (payload.cliente_id !== undefined && (!Number.isInteger(payload.cliente_id) || (payload.cliente_id as number) <= 0)) {
    return null;
  }
  if (payload.sucursal_id !== undefined && (!Number.isInteger(payload.sucursal_id) || (payload.sucursal_id as number) <= 0)) {
    return null;
  }

  return {
    sub: payload.sub,
    rol: payload.rol as Rol,
    cliente_id: payload.cliente_id as number | undefined,
    sucursal_id: payload.sucursal_id as number | undefined,
    exp: payload.exp,
  };
}

// Emite un token HS256 de servicio (sin iat para tolerar desfase de reloj, igual que Base de datos).
export function firmarTokenServicio(secreto: string, opciones: OpcionesTokenServicio = {}): string {
  if (secreto.length < SECRETO_MIN_LARGO) {
    throw new Error(`JWT_SECRETO debe tener al menos ${SECRETO_MIN_LARGO} caracteres.`);
  }
  const sub = (opciones.sub ?? "servicio:marketing").trim();
  if (!sub.startsWith("servicio:") || sub.length <= "servicio:".length) {
    throw new Error("El claim sub de un token de servicio debe iniciar con 'servicio:'.");
  }
  const rol = opciones.rol ?? "gerente";
  if (!ROLES_VALIDOS.has(rol)) {
    throw new Error(`Rol inválido para token de servicio: ${rol}`);
  }
  const minutos = opciones.minutos ?? 5;
  if (!Number.isInteger(minutos) || minutos < 1 || minutos > 5) {
    throw new Error("minutos debe estar entre 1 y 5.");
  }
  const ahoraS = opciones.ahoraS ?? Math.floor(Date.now() / 1000);
  const header = codificarBase64Url({ alg: "HS256", typ: "JWT" });
  const payload = codificarBase64Url({
    sub,
    rol,
    exp: ahoraS + minutos * 60,
  });
  const firma = createHmac("sha256", secreto).update(`${header}.${payload}`).digest("base64url");
  return `${header}.${payload}.${firma}`;
}

export function origenPermitido(originHeader: string | undefined, permitidos: string[]): boolean {
  if (!originHeader) return true;
  return permitidos.includes(originHeader);
}
