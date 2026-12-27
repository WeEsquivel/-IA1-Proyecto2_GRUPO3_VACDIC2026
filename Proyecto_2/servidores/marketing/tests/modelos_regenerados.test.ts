import { mkdtempSync, mkdirSync, cpSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { cargarArtefactos } from "../src/artefactos.js";
import { calcularClientesEnRiesgo } from "../src/abandono.js";

const RAIZ_MODELOS = path.resolve(
  import.meta.dirname,
  "..",
  "..",
  "..",
  "models",
);

describe("Issue 64 - Modelos regenerados desde el pipeline en Marketing", () => {
  it("carga reglas.json y metrics.json de abandono regenerados desde un directorio temporal", async () => {
    const tmpDir = mkdtempSync(path.join(tmpdir(), "mkt-m4-64-"));
    try {
      cpSync(path.join(RAIZ_MODELOS, "reglas"), path.join(tmpDir, "reglas"), {
        recursive: true,
      });
      cpSync(path.join(RAIZ_MODELOS, "abandono"), path.join(tmpDir, "abandono"), {
        recursive: true,
      });

      let rutaRecibida = "";
      const artefactos = await cargarArtefactos(tmpDir, {
        crearSesionOnnx: async (rutaModelo) => {
          rutaRecibida = rutaModelo;
          return {
            inputNames: ["float_input"],
            outputNames: ["label", "probabilities"],
            async run() {
              return {
                label: { data: new BigInt64Array([1n]), dims: [1] },
                probabilities: { data: new Float32Array([0.3, 0.7]), dims: [1, 2] },
              };
            },
          };
        },
      });

      expect(rutaRecibida).toBe(path.join(tmpDir, "abandono", "modelo.onnx"));
      expect(artefactos.reglas.disponible).toBe(true);
      expect(artefactos.reglas.datos?.reglas.length).toBeGreaterThan(0);
      expect(artefactos.abandono.disponible).toBe(true);
      expect(artefactos.abandono.metricas?.modelo).toBe("gradient_boosting");
      expect(artefactos.abandono.metricas?.umbral).toBe(0.28);
      expect(artefactos.abandono.metricas?.variables?.length).toBe(13);
      expect(artefactos.errores).toEqual([]);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it("ejecuta evaluacion de clientes en riesgo con el umbral y variables del metrics.json regenerado", async () => {
    const tmpDir = mkdtempSync(path.join(tmpdir(), "mkt-m4-64-eval-"));
    try {
      cpSync(path.join(RAIZ_MODELOS, "reglas"), path.join(tmpDir, "reglas"), {
        recursive: true,
      });
      cpSync(path.join(RAIZ_MODELOS, "abandono"), path.join(tmpDir, "abandono"), {
        recursive: true,
      });

      const artefactos = await cargarArtefactos(tmpDir, {
        crearSesionOnnx: async () => ({
          inputNames: ["float_input"],
          outputNames: ["label", "probabilities"],
          async run() {
            return {
              label: { data: new BigInt64Array([1n]), dims: [1] },
              probabilities: { data: new Float32Array([0.55, 0.45]), dims: [1, 2] },
            };
          },
        }),
      });

      const resultado = await calcularClientesEnRiesgo(
        artefactos,
        [
          {
            cliente_id: 101,
            nombre: "Cliente Prueba",
            municipio: "Guatemala",
            recencia_dias: 65,
            frecuencia: 4,
            monto_total: 420,
            ticket_promedio: 105,
            unidades_totales: 9,
            categorias_distintas: 2,
            pct_receta: 0.5,
            antiguedad_dias: 240,
            afiliado_lealtad: true,
          },
        ],
        {},
        {
          crearTensor: (...args: unknown[]) => ({ data: args[0], dims: args[1] }),
        },
      );

      expect(resultado.modelo).toBe("gradient_boosting");
      expect(resultado.fecha_corte_modelo).toBe("2026-10-01");
      expect(resultado.umbral).toBe(0.28);
      expect(resultado.variables_usadas.length).toBe(13);
      expect(resultado.total_evaluados).toBe(1);
      expect(resultado.total_en_riesgo).toBe(1);
      expect(resultado.clientes[0]?.nivel_riesgo).toBe("medio");
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it("tolera metrics.json corrupto en directorio regenerado sin tumbar reglas", async () => {
    const tmpDir = mkdtempSync(path.join(tmpdir(), "mkt-m4-64-bad-"));
    try {
      cpSync(path.join(RAIZ_MODELOS, "reglas"), path.join(tmpDir, "reglas"), {
        recursive: true,
      });
      mkdirSync(path.join(tmpDir, "abandono"), { recursive: true });
      writeFileSync(
        path.join(tmpDir, "abandono", "metrics.json"),
        "{json invalido",
        "utf8",
      );

      const artefactos = await cargarArtefactos(tmpDir);
      expect(artefactos.reglas.disponible).toBe(true);
      expect(artefactos.abandono.disponible).toBe(false);
      expect(artefactos.errores.some((e) => e.includes("metrics.json"))).toBe(true);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
