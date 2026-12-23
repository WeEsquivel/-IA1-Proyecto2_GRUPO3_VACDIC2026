export interface ConfigServidor {
  host: string;
  puerto: number;
  jwtSecreto: string;
  origenesPermitidos: string[];
}

const ORIGENES_INSPECTOR = [
  "http://127.0.0.1:6274",
  "http://localhost:6274",
];

export function cargarConfig(env: NodeJS.ProcessEnv = process.env): ConfigServidor {
  const jwtSecreto = env.JWT_SECRETO?.trim() ?? "";
  if (jwtSecreto.length < 32) {
    throw new Error("JWT_SECRETO es obligatorio y debe tener al menos 32 caracteres.");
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

  return {
    host: env.HOST?.trim() || "0.0.0.0",
    puerto,
    jwtSecreto,
    origenesPermitidos,
  };
}
