import { createHmac } from "node:crypto";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { z } from "zod";
import { artefactosVacios } from "../src/artefactos.js";
import { verificarToken } from "../src/autenticacion.js";
import {
  construirConsultaClientes,
  crearClienteBdMcp,
  obtenerClientesPaginados,
  validarFechaCorte,
  type ClientePerfil,
} from "../src/clienteBd.js";
import { evaluarK, segmentarClientes } from "../src/kmeans.js";
import { crearServidorHttp } from "../src/servidor.js";

const SECRETO = "secreto-de-pruebas-solo-ci-con-mas-de-32-caracteres";

function firmarJwt(payload: object): string {
  const h = Buffer.from(
    JSON.stringify({ alg: "HS256", typ: "JWT" }),
    "utf8",
  ).toString("base64url");
  const p = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  const f = createHmac("sha256", SECRETO)
    .update(`${h}.${p}`)
    .digest("base64url");
  return `${h}.${p}.${f}`;
}

async function conectarCliente(url: string, token: string): Promise<Client> {
  const transport = new StreamableHTTPClientTransport(new URL(url), {
    requestInit: { headers: { Authorization: `Bearer ${token}` } },
  });
  const client = new Client({ name: "prueba-kmeans", version: "1.0.0" });
  await client.connect(transport);
  return client;
}

function crearClientesSinteticos(): ClientePerfil[] {
  const clientes: ClientePerfil[] = [];
  let id = 1;

  // Grupo A: alto valor y frecuentes
  for (let i = 0; i < 6; i++) {
    clientes.push({
      cliente_id: id++,
      nombre: `VIP ${i + 1}`,
      municipio: "Guatemala",
      afiliado_lealtad: true,
      recencia_dias: 3 + (i % 3),
      frecuencia: 20 + i,
      monto_total: 2400 + i * 80,
      ticket_promedio: 120 + i * 2,
      unidades_totales: 40 + i,
      categorias_distintas: 5,
      pct_receta: 0.2,
      antiguedad_dias: 400 + i * 10,
      ultima_compra: "2026-10-30",
      fecha_ref: "2026-11-02",
    });
  }

  // Grupo B: en riesgo de abandono / inactivos
  for (let i = 0; i < 6; i++) {
    clientes.push({
      cliente_id: id++,
      nombre: `Inactivo ${i + 1}`,
      municipio: "Mixco",
      afiliado_lealtad: false,
      recencia_dias: 150 + i * 4,
      frecuencia: 2 + (i % 2),
      monto_total: 120 + i * 10,
      ticket_promedio: 55 + i,
      unidades_totales: 3 + (i % 2),
      categorias_distintas: 1,
      pct_receta: 0.1,
      antiguedad_dias: 360 + i * 5,
      ultima_compra: "2026-06-01",
      fecha_ref: "2026-11-02",
    });
  }

  // Grupo C: consumo orientado a receta médica
  for (let i = 0; i < 6; i++) {
    clientes.push({
      cliente_id: id++,
      nombre: `Receta ${i + 1}`,
      municipio: "Quetzaltenango",
      afiliado_lealtad: true,
      recencia_dias: 22 + (i % 3),
      frecuencia: 8 + (i % 2),
      monto_total: 850 + i * 20,
      ticket_promedio: 105 + i * 2,
      unidades_totales: 12 + (i % 3),
      categorias_distintas: 2,
      pct_receta: 0.92,
      antiguedad_dias: 280 + i * 8,
      ultima_compra: "2026-10-10",
      fecha_ref: "2026-11-02",
    });
  }

  return clientes;
}

describe("Algoritmo K-means", () => {
  const clientes = crearClientesSinteticos();

  it("identifica k_sugerido = 3 en grupos bien separados y es reproducible", () => {
    const ev1 = evaluarK(clientes, { kMin: 2, kMax: 5, semilla: 42 });
    const ev2 = evaluarK(clientes, { kMin: 2, kMax: 5, semilla: 42 });

    expect(ev1).toEqual(ev2);
    expect(ev1.k_sugerido).toBe(3);
    const k3 = ev1.resultados.find((r) => r.k === 3);
    expect(k3?.silueta).toBeGreaterThan(0.6);
  });

  it("segmenta correctamente, ordena por monto_total y perfila cada clúster", () => {
    const seg = segmentarClientes(clientes, { k: 3, semilla: 42 });
    expect(seg.segmentos.length).toBe(3);
    expect(seg.segmentos.every((s) => s.tamano === 6)).toBe(true);

    const sumaPct = seg.segmentos.reduce((acc, s) => acc + s.porcentaje, 0);
    expect(Math.abs(sumaPct - 100)).toBeLessThan(0.1);

    // El segmento 0 debe ser el de mayor gasto promedio (clientes VIP 1..6).
    expect(seg.asignaciones[1].segmento_id).toBe(0);
    expect(seg.segmentos[0].tasa_lealtad).toBe(1);
    expect(seg.segmentos[0].municipios_principales[0]).toEqual({
      municipio: "Guatemala",
      clientes: 6,
    });
  });

  it("maneja variables constantes sin producir NaN ni Infinity", () => {
    const constantes = clientes
      .slice(0, 6)
      .map((c) => ({ ...c, pct_receta: 0.5 }));
    const seg = segmentarClientes(constantes, {
      k: 2,
      variables: ["recencia_dias", "pct_receta"],
      semilla: 7,
    });
    expect(Number.isFinite(seg.inercia)).toBe(true);
    expect(Number.isFinite(seg.silueta)).toBe(true);
    expect(seg.segmentos[0].centroides.pct_receta).toBe(0.5);
  });

  it("rechaza parámetros inválidos", () => {
    expect(() => segmentarClientes(clientes.slice(0, 3), { k: 3 })).toThrow();
    expect(() => segmentarClientes(clientes, { k: 1 })).toThrow();
    expect(() =>
      segmentarClientes(clientes, {
        k: 2,
        variables: ["columna_falsa", "recencia_dias"],
      }),
    ).toThrow();
    expect(() =>
      segmentarClientes(clientes, { k: 2, variables: ["recencia_dias"] }),
    ).toThrow();
  });
});

describe("Cliente MCP de Base de datos", () => {
  it("valida fecha_corte y genera SQL compatible con validarSelect", () => {
    expect(validarFechaCorte("2026-11-02")).toBe("2026-11-02");
    expect(() => validarFechaCorte("2026-02-30")).toThrow();
    expect(() =>
      validarFechaCorte("2026-11-02'; DROP TABLE venta;--"),
    ).toThrow();

    const sql = construirConsultaClientes(200, 0, "2026-11-02");
    expect(sql.startsWith("WITH ")).toBe(true);
    expect(sql).not.toMatch(/;|--|\/\*|\$/);
    expect(sql).toContain("CAST('2026-11-02' AS date)");
  });

  it("pagina correctamente cuando hay más de 200 clientes", async () => {
    const llamadas: string[] = [];
    const filaBase = (id: number) => ({
      cliente_id: id,
      nombre: `C${id}`,
      municipio: "Guatemala",
      afiliado_lealtad: false,
      recencia_dias: 10,
      frecuencia: 2,
      monto_total: 100,
      ticket_promedio: 50,
      unidades_totales: 2,
      categorias_distintas: 1,
      pct_receta: 0,
      antiguedad_dias: 60,
      ultima_compra: "2026-10-20",
      fecha_ref: "2026-11-02",
    });

    const clientes = await obtenerClientesPaginados(async (sql) => {
      llamadas.push(sql);
      if (llamadas.length === 1) {
        return {
          columnas: ["cliente_id"],
          filas: Array.from({ length: 200 }, (_, i) => filaBase(i + 1)),
          truncado: false,
        };
      }
      return {
        columnas: ["cliente_id"],
        filas: Array.from({ length: 15 }, (_, i) => filaBase(201 + i)),
        truncado: false,
      };
    });

    expect(llamadas.length).toBe(2);
    expect(llamadas[1]).toContain("OFFSET 200");
    expect(clientes.length).toBe(215);
  });

  it("envía JWT servicio:marketing con rol gerente al consultar Base de datos MCP", async () => {
    let authRecibido: string | undefined;
    const mockBd = createServer(async (req, res) => {
      authRecibido =
        typeof req.headers.authorization === "string"
          ? req.headers.authorization
          : undefined;
      const mcp = new McpServer({ name: "mock-bd", version: "1.0.0" });
      mcp.registerTool(
        "consultar",
        { inputSchema: { sql: z.string() } },
        async () => ({
          content: [
            {
              type: "text",
              text: JSON.stringify({
                columnas: ["cliente_id"],
                filas: [
                  {
                    cliente_id: 1,
                    nombre: "Ana",
                    municipio: "Guatemala",
                    afiliado_lealtad: true,
                    recencia_dias: 5,
                    frecuencia: 4,
                    monto_total: 400,
                    ticket_promedio: 100,
                    unidades_totales: 6,
                    categorias_distintas: 2,
                    pct_receta: 0.25,
                    antiguedad_dias: 120,
                    ultima_compra: "2026-10-28",
                    fecha_ref: "2026-11-02",
                  },
                ],
                truncado: false,
              }),
            },
          ],
        }),
      );
      const transport = new StreamableHTTPServerTransport({
        sessionIdGenerator: undefined,
        enableJsonResponse: true,
      });
      res.on("close", () => {
        void transport.close();
        void mcp.close();
      });
      await mcp.connect(transport);
      await transport.handleRequest(req, res);
    });

    await new Promise<void>((resolve) =>
      mockBd.listen(0, "127.0.0.1", resolve),
    );
    try {
      const { port } = mockBd.address() as AddressInfo;
      const proveedor = crearClienteBdMcp({
        bdMcpUrl: `http://127.0.0.1:${port}/mcp`,
        jwtSecreto: SECRETO,
      });
      const filas = await proveedor.obtenerPerfilClientes("2026-11-02");
      expect(filas.length).toBe(1);
      expect(filas[0].nombre).toBe("Ana");

      const usuario = verificarToken(authRecibido, SECRETO);
      expect(usuario?.sub).toBe("servicio:marketing");
      expect(usuario?.rol).toBe("gerente");
    } finally {
      await new Promise<void>((resolve, reject) =>
        mockBd.close((err) => (err ? reject(err) : resolve())),
      );
    }
  });
});

describe("Tools MCP de K-means por rol", () => {
  const clientes = crearClientesSinteticos();
  let httpServer: Server;
  let mcpUrl: string;
  const ahora = () => Math.floor(Date.now() / 1000);

  beforeAll(async () => {
    httpServer = crearServidorHttp(
      {
        host: "127.0.0.1",
        puerto: 0,
        jwtSecreto: SECRETO,
        origenesPermitidos: [],
      },
      artefactosVacios(),
      {
        proveedorClientes: {
          obtenerPerfilClientes: async () => clientes,
        },
      },
    );
    await new Promise<void>((resolve) =>
      httpServer.listen(0, "127.0.0.1", resolve),
    );
    const { port } = httpServer.address() as AddressInfo;
    mcpUrl = `http://127.0.0.1:${port}/mcp`;
  });

  afterAll(async () => {
    await new Promise<void>((resolve, reject) =>
      httpServer.close((err) => (err ? reject(err) : resolve())),
    );
  });

  it("oculta las 4 tools de K-means a cliente y farmacéutico", async () => {
    for (const rol of ["cliente", "farmaceutico"] as const) {
      const payload =
        rol === "cliente"
          ? { sub: "cliente1", rol, cliente_id: 1, exp: ahora() + 300 }
          : { sub: "farm1", rol, sucursal_id: 1, exp: ahora() + 300 };
      const client = await conectarCliente(mcpUrl, firmarJwt(payload));
      try {
        const { tools } = await client.listTools();
        expect(tools.map((t) => t.name)).toEqual(["productos_relacionados"]);
      } finally {
        await client.close();
      }
    }
  });

  it("ejecuta evaluar_k -> segmentar_clientes -> describir_segmento -> segmento_de_cliente para gerente", async () => {
    const token = firmarJwt({
      sub: "gerente",
      rol: "gerente",
      exp: ahora() + 300,
    });
    const client = await conectarCliente(mcpUrl, token);
    try {
      const { tools } = await client.listTools();
      const nombres = tools.map((t) => t.name).sort();
      expect(nombres).toEqual([
        "clientes_en_riesgo",
        "describir_segmento",
        "evaluar_k",
        "productos_relacionados",
        "proponer_campana",
        "riesgo_abandono",
        "segmentar_clientes",
        "segmento_de_cliente",
      ]);

      // Antes de segmentar: NO_DISPONIBLE
      const sinSeg = await client.callTool({
        name: "describir_segmento",
        arguments: { segmento_id: 0 },
      });
      expect(sinSeg.isError).toBe(true);
      expect(
        JSON.parse((sinSeg.content as Array<{ text: string }>)[0].text).codigo,
      ).toBe("NO_DISPONIBLE");

      const evRes = await client.callTool({
        name: "evaluar_k",
        arguments: { k_min: 2, k_max: 4 },
      });
      expect(evRes.isError).toBeFalsy();
      const ev = JSON.parse((evRes.content as Array<{ text: string }>)[0].text);
      expect(ev.k_sugerido).toBe(3);

      const segRes = await client.callTool({
        name: "segmentar_clientes",
        arguments: { k: 3 },
      });
      expect(segRes.isError).toBeFalsy();
      const seg = JSON.parse(
        (segRes.content as Array<{ text: string }>)[0].text,
      );
      expect(seg.k).toBe(3);
      expect(seg.segmentos.length).toBe(3);

      // En una nueva conexión (simulando otra petición stateless), el estado sigue disponible.
      const client2 = await conectarCliente(mcpUrl, token);
      try {
        const descRes = await client2.callTool({
          name: "describir_segmento",
          arguments: { segmento_id: 0 },
        });
        expect(descRes.isError).toBeFalsy();
        const desc = JSON.parse(
          (descRes.content as Array<{ text: string }>)[0].text,
        );
        expect(desc.tamano).toBe(6);

        const cliRes = await client2.callTool({
          name: "segmento_de_cliente",
          arguments: { cliente_id: 1 },
        });
        expect(cliRes.isError).toBeFalsy();
        const cli = JSON.parse(
          (cliRes.content as Array<{ text: string }>)[0].text,
        );
        expect(cli.segmento_id).toBe(0);

        const segNoExiste = await client2.callTool({
          name: "describir_segmento",
          arguments: { segmento_id: 9 },
        });
        expect(
          JSON.parse((segNoExiste.content as Array<{ text: string }>)[0].text)
            .codigo,
        ).toBe("NO_ENCONTRADO");

        const cliNoExiste = await client2.callTool({
          name: "segmento_de_cliente",
          arguments: { cliente_id: 9999 },
        });
        expect(
          JSON.parse((cliNoExiste.content as Array<{ text: string }>)[0].text)
            .codigo,
        ).toBe("NO_ENCONTRADO");
      } finally {
        await client2.close();
      }
    } finally {
      await client.close();
    }
  });

  it("devuelve NO_DISPONIBLE si BD_MCP_URL no está configurada", async () => {
    const sinBd = crearServidorHttp(
      {
        host: "127.0.0.1",
        puerto: 0,
        jwtSecreto: SECRETO,
        origenesPermitidos: [],
      },
      artefactosVacios(),
    );
    await new Promise<void>((resolve) => sinBd.listen(0, "127.0.0.1", resolve));
    const { port } = sinBd.address() as AddressInfo;
    const client = await conectarCliente(
      `http://127.0.0.1:${port}/mcp`,
      firmarJwt({ sub: "gerente", rol: "gerente", exp: ahora() + 300 }),
    );
    try {
      const res = await client.callTool({
        name: "evaluar_k",
        arguments: { k_min: 2, k_max: 4 },
      });
      expect(res.isError).toBe(true);
      expect(
        JSON.parse((res.content as Array<{ text: string }>)[0].text).codigo,
      ).toBe("NO_DISPONIBLE");
    } finally {
      await client.close();
      await new Promise<void>((resolve, reject) =>
        sinBd.close((err) => (err ? reject(err) : resolve())),
      );
    }
  });
});
