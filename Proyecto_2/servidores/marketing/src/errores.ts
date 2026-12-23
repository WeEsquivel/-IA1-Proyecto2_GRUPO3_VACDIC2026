export type CodigoError =
  | "ARGUMENTO_INVALIDO"
  | "NO_ENCONTRADO"
  | "PERMISO_DENEGADO"
  | "NO_DISPONIBLE"
  | "CONFLICTO"
  | "DEPENDENCIA_CAIDA"
  | "ERROR_INTERNO";

export function respuestaErrorTool(codigo: CodigoError, mensaje: string) {
  return {
    isError: true as const,
    content: [
      {
        type: "text" as const,
        text: JSON.stringify({ codigo, mensaje }),
      },
    ],
  };
}
