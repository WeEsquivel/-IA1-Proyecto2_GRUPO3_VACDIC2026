import { createHmac, timingSafeEqual } from "node:crypto";

export type Rol = "cliente" | "farmaceutico" | "gerente";

export interface UsuarioToken {
  sub: string;
  rol: Rol;
  cliente_id?: number;
  sucursal_id?: number;
  exp: number;
}

const ROLES_VALIDOS = new Set<string>(["cliente", "farmaceutico", "gerente"]);
const TOLERANCIA_RELOJ_S = 30;
const BASE64URL_RE = /^[A-Za-z0-9_-]+$/;

function decodificarBase64Url(segmento: string): Buffer | null {
  if (!segmento || !BASE64URL_RE.test(segmento)) return null;
  return Buffer.from(segmento, "base64url");
}

function esObjetoPlano(valor: unknown): valor is Record<string, unknown> {
  return typeof valor === "object" && valor !== null && !Array.isArray(valor);
}

export function verificarToken(
  encabezadoAuth: string | undefined,
  secreto: string,
  ahoraS: number = Math.floor(Date.now() / 1000),
): UsuarioToken | null {
  if (!encabezadoAuth) return null;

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
  if (
    payload.nbf !== undefined &&
    (typeof payload.nbf !== "number" || !Number.isFinite(payload.nbf) || ahoraS + TOLERANCIA_RELOJ_S < payload.nbf)
  ) {
    return null;
  }

  if (payload.cliente_id !== undefined && !Number.isInteger(payload.cliente_id)) return null;
  if (payload.sucursal_id !== undefined && !Number.isInteger(payload.sucursal_id)) return null;

  return {
    sub: payload.sub,
    rol: payload.rol as Rol,
    cliente_id: payload.cliente_id as number | undefined,
    sucursal_id: payload.sucursal_id as number | undefined,
    exp: payload.exp,
  };
}

export function origenPermitido(originHeader: string | undefined, permitidos: string[]): boolean {
  if (!originHeader) return true;
  return permitidos.includes(originHeader);
}
