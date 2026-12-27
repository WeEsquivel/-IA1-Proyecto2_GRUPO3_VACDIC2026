import { describe, expect, it } from "vitest";
import { construirConsultaClientes } from "../src/clienteBd.js";

describe("construirConsultaClientes", () => {
  it("mantiene el SQL dentro del límite de 4000 caracteres de base-datos", () => {
    const sinCorte = construirConsultaClientes(200, 0);
    const conCorte = construirConsultaClientes(200, 0, "2026-10-01");

    expect(sinCorte.length).toBeLessThanOrEqual(4000);
    expect(conCorte.length).toBeLessThanOrEqual(4000);
  });

  it("evita duplicar filas en ref con fecha_corte y no duplica el SELECT final", () => {
    const sinCorte = construirConsultaClientes(200, 0);
    const conCorte = construirConsultaClientes(200, 0, "2026-10-01");

    expect(sinCorte).toContain(
      "WITH ref AS (SELECT MAX(fecha)::date AS fecha_ref FROM farmacia.venta),",
    );
    expect(conCorte).toContain(
      "WITH ref AS (SELECT CAST('2026-10-01' AS date) AS fecha_ref),",
    );
    expect(sinCorte.match(/SELECT c\.cliente_id/g)).toHaveLength(1);
    expect(conCorte.match(/SELECT c\.cliente_id/g)).toHaveLength(1);
  });
});