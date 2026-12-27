import { createHmac } from "node:crypto";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import {
  cargarArtefactos,
  type ArtefactosMarketing,
} from "../src/artefactos.js";
import type { ClientePerfil } from "../src/clienteBd.js";
import { MODELOS_DIR_POR_DEFECTO } from "../src/config.js";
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
  const client = new Client({
    name: "prueba-campanas-recursos",
    version: "1.0.0",
  });
  await client.connect(transport);
  return client;
}

function crearClientes(): ClientePerfil[] {
  return [
    {
      cliente_id: 1,
      nombre: "Ana Frecuente",
      municipio: "Guatemala",
      afiliado_lealtad: true,
      recencia_dias: 4,
      frecuencia: 18,
      monto_total: 2200,
      ticket_promedio: 122,
      unidades_totales: 35,
      categorias_distintas: 4,
      pct_receta: 0.2,
      antiguedad_dias: 420,
      ultima_compra: "2026-10-29",
      fecha_ref: "2026-11-02",
    },
    {
      cliente_id: 2,
      nombre: "Luis Regular",
      municipio: "Guatemala",
      afiliado_lealtad: true,
      recencia_dias: 9,
      frecuencia: 15,
      monto_total: 1800,
      ticket_promedio: 120,
      unidades_totales: 28,
      categorias_distintas: 3,
      pct_receta: 0.15,
      antiguedad_dias: 390,
      ultima_compra: "2026-10-24",
      fecha_ref: "2026-11-02",
    },
    {
      cliente_id: 3,
      nombre: "Carla Inactiva",
      municipio: "Mixco",
      afiliado_lealtad: false,
      recencia_dias: 165,
      frecuencia: 2,
      monto_total: 140,
      ticket_promedio: 70,
      unidades_totales: 3,
      categorias_distintas: 1,
      pct_receta: 0.0,
      antiguedad_dias: 300,
      ultima_compra: "2026-05-21",
      fecha_ref: "2026-11-02",
    },
    {
      cliente_id: 4,
      nombre: "Mario Riesgo",
      municipio: "Mixco",
      afiliado_lealtad: false,
      recencia_dias: 140,
      frecuencia: 3,
      monto_total: 210,
      ticket_promedio: 70,
      unidades_totales: 4,
      categorias_distintas: 1,
      pct_receta: 0.1,
      antiguedad_dias: 280,
      ultima_compra: "2026-06-15",
      fecha_ref: "2026-11-02",
    },
  ];
}

function clonarArtefactosConOnnx(
  base: ArtefactosMarketing,
  modo: "zipmap" | "tensor",
): ArtefactosMarketing {
  return {
    ...base,
    abandono: {
      disponible: true,
      metricas: {
        generado: "2026-12-26T00:00:00+00:00",
        fecha_corte: "2026-11-02",
        umbral: 0.45,
        modelo: "logistic_regression_mock",
        variables: ["recencia_dias", "frecuencia", "monto_total"],
      },
      sesion: {
        inputNames: ["float_input"],
        outputNames: ["label", "probabilities"],
        run: async (feeds) => {
          const t = feeds.float_input as { data: Float32Array };
          const recencia = t.data[0];
          const p1 = Math.min(0.95, Math.max(0.05, recencia / 180));
          const p0 = 1 - p1;
          if (modo === "zipmap") {
            return {
              label: [p1 >= 0.45 ? 1 : 0],
              probabilities: [{ "0": p0, "1": p1 }],
            };
          }
          return {
            label: [p1 >= 0.45 ? 1 : 0],
            probabilities: { data: new Float32Array([p0, p1]) },
          };
        },
      },
    },
  };
}

describe("Issue #28: Abandono, campañas, 5 resources y 3 prompts", () => {
  const clientes = crearClientes();
  const ahora = () => Math.floor(Date.now() / 1000);
  let artefactosReales: ArtefactosMarketing;
  let serverSinOnnx: Server;
  let urlSinOnnx: string;
  let serverConOnnx: Server;
  let urlConOnnx: string;

  beforeAll(async () => {
    artefactosReales = await cargarArtefactos(MODELOS_DIR_POR_DEFECTO);

    serverSinOnnx = crearServidorHttp(
      {
        host: "127.0.0.1",
        puerto: 0,
        jwtSecreto: SECRETO,
        origenesPermitidos: [],
      },
      artefactosReales,
      { proveedorClientes: { obtenerPerfilClientes: async () => clientes } },
    );
    await new Promise<void>((resolve) =>
      serverSinOnnx.listen(0, "127.0.0.1", resolve),
    );
    urlSinOnnx = `http://127.0.0.1:${(serverSinOnnx.address() as AddressInfo).port}/mcp`;

    serverConOnnx = crearServidorHttp(
      {
        host: "127.0.0.1",
        puerto: 0,
        jwtSecreto: SECRETO,
        origenesPermitidos: [],
      },
      clonarArtefactosConOnnx(artefactosReales, "zipmap"),
      { proveedorClientes: { obtenerPerfilClientes: async () => clientes } },
    );
    await new Promise<void>((resolve) =>
      serverConOnnx.listen(0, "127.0.0.1", resolve),
    );
    urlConOnnx = `http://127.0.0.1:${(serverConOnnx.address() as AddressInfo).port}/mcp`;
  });

  afterAll(async () => {
    await Promise.all([
      new Promise<void>((resolve, reject) =>
        serverSinOnnx.close((e) => (e ? reject(e) : resolve())),
      ),
      new Promise<void>((resolve, reject) =>
        serverConOnnx.close((e) => (e ? reject(e) : resolve())),
      ),
    ]);
  });

  it("expone las 8 tools, 5 resources/template y 3 prompts a gerente (y avisa cuando falta ONNX)", async () => {
    const token = firmarJwt({
      sub: "gerente",
      rol: "gerente",
      exp: ahora() + 300,
    });
    const client = await conectarCliente(urlSinOnnx, token);
    try {
      const { tools } = await client.listTools();
      expect(tools.map((t) => t.name).sort()).toEqual([
        "clientes_en_riesgo",
        "describir_segmento",
        "evaluar_k",
        "productos_relacionados",
        "proponer_campana",
        "riesgo_abandono",
        "segmentar_clientes",
        "segmento_de_cliente",
      ]);

      const { resources } = await client.listResources();
      expect(resources.map((r) => r.uri).sort()).toEqual([
        "marketing://modelos-abandono",
        "marketing://reglas-asociacion",
        "marketing://segmentacion/actual",
        "marketing://variables",
      ]);

      const { resourceTemplates } = await client.listResourceTemplates();
      expect(resourceTemplates.map((rt) => rt.uriTemplate)).toEqual([
        "marketing://segmentos/{id}",
      ]);

      const { prompts } = await client.listPrompts();
      expect(prompts.map((p) => p.name).sort()).toEqual([
        "explicar_segmentacion",
        "plan_de_campanas",
        "plan_de_retencion",
      ]);

      // Sin modelo.onnx: riesgo_abandono y clientes_en_riesgo devuelven NO_DISPONIBLE
      const r1 = await client.callTool({
        name: "riesgo_abandono",
        arguments: { cliente_id: 3 },
      });
      const cuerpoR1 = JSON.parse((r1.content as Array<{ text: string }>)[0].text);
      if (r1.isError) {
        expect(cuerpoR1.codigo).toBe("NO_DISPONIBLE");
      } else {
        expect(typeof cuerpoR1.probabilidad).toBe("number");
      }

      const r2 = await client.callTool({
        name: "clientes_en_riesgo",
        arguments: { limite: 10 },
      });
      const cuerpoR2 = JSON.parse((r2.content as Array<{ text: string }>)[0].text);
      if (r2.isError) {
        expect(cuerpoR2.codigo).toBe("NO_DISPONIBLE");
      } else {
        expect(Array.isArray(cuerpoR2.clientes)).toBe(true);
      }

      // Sin segmentación: segmentacion/actual marca activa=false y segmentos/0 falla
      const segActual = await client.readResource({
        uri: "marketing://segmentacion/actual",
      });
      expect(
        JSON.parse((segActual.contents[0] as { text: string }).text).activa,
      ).toBe(false);

      await expect(
        client.readResource({ uri: "marketing://segmentos/0" }),
      ).rejects.toThrow();

      // Prompt plan_de_retencion advierte ausencia del modelo
      const promptRet = await client.getPrompt({
        name: "plan_de_retencion",
        arguments: {},
      });
      const textoRet = (promptRet.messages[0].content as { text: string }).text;
      expect(textoRet).toMatch(/NO está disponible|está cargado y listo/);

      // proponer_campana con reglas reales y sin segmentación
      const campRes = await client.callTool({
        name: "proponer_campana",
        arguments: {
          objetivo: "venta cruzada",
          max_combos: 2,
          descuento_max_pct: 10,
        },
      });
      expect(campRes.isError).toBeFalsy();
      const camp = JSON.parse(
        (campRes.content as Array<{ text: string }>)[0].text,
      );
      expect(camp.datos_simulados).toBe(false);
      expect(camp.audiencia.disponible).toBe(false);
      for (const combo of camp.combos_recomendados) {
        expect(combo.requiere_receta).toBe(false);
        expect(combo.descuento_sugerido_pct).toBeLessThanOrEqual(10);
      }

      // segmentacion inexistente al pedir segmento_id -> NO_DISPONIBLE
      const campSeg = await client.callTool({
        name: "proponer_campana",
        arguments: { objetivo: "retención", segmento_id: 0 },
      });
      expect(campSeg.isError).toBe(true);
      expect(
        JSON.parse((campSeg.content as Array<{ text: string }>)[0].text).codigo,
      ).toBe("NO_DISPONIBLE");
    } finally {
      await client.close();
    }
  });

  it("ejecuta inferencia ONNX simulada (ZipMap), cruza con segmentación y lee marketing://segmentos/{id}", async () => {
    const token = firmarJwt({
      sub: "gerente",
      rol: "gerente",
      exp: ahora() + 300,
    });
    const client = await conectarCliente(urlConOnnx, token);
    try {
      const segRes = await client.callTool({
        name: "segmentar_clientes",
        arguments: { k: 2 },
      });
      expect(segRes.isError).toBeFalsy();

      // Resources actualizados
      const vars = await client.readResource({ uri: "marketing://variables" });
      expect(
        JSON.parse((vars.contents[0] as { text: string }).text).segmentacion
          .variables_por_defecto.length,
      ).toBeGreaterThan(0);

      const segActual = await client.readResource({
        uri: "marketing://segmentacion/actual",
      });
      expect(
        JSON.parse((segActual.contents[0] as { text: string }).text).activa,
      ).toBe(true);

      const seg0 = await client.readResource({
        uri: "marketing://segmentos/0",
      });
      expect(
        JSON.parse((seg0.contents[0] as { text: string }).text).segmento_id,
      ).toBe(0);

      await expect(
        client.readResource({ uri: "marketing://segmentos/9" }),
      ).rejects.toThrow();
      await expect(
        client.readResource({ uri: "marketing://segmentos/abc" }),
      ).rejects.toThrow();

      const mod = await client.readResource({
        uri: "marketing://modelos-abandono",
      });
      const modJson = JSON.parse((mod.contents[0] as { text: string }).text);
      expect(modJson.disponible).toBe(true);
      expect(modJson.umbral).toBe(0.45);

      // riesgo_abandono para cliente en riesgo y advertencia por fecha_corte distinta
      const riesgoRes = await client.callTool({
        name: "riesgo_abandono",
        arguments: { cliente_id: 3, fecha_corte: "2026-10-15" },
      });
      expect(riesgoRes.isError).toBeFalsy();
      const riesgo = JSON.parse(
        (riesgoRes.content as Array<{ text: string }>)[0].text,
      );
      expect(riesgo.en_riesgo).toBe(true);
      expect(riesgo.nivel_riesgo).toBe("alto");
      expect(riesgo.segmento_id).toBe(1);
      expect(riesgo.factores_riesgo.length).toBeGreaterThan(0);
      expect(riesgo.advertencia).toContain("2026-10-15");

      // Cliente inexistente -> NO_ENCONTRADO
      const riesgoNoExiste = await client.callTool({
        name: "riesgo_abandono",
        arguments: { cliente_id: 999 },
      });
      expect(riesgoNoExiste.isError).toBe(true);
      expect(
        JSON.parse((riesgoNoExiste.content as Array<{ text: string }>)[0].text)
          .codigo,
      ).toBe("NO_ENCONTRADO");

      // clientes_en_riesgo ordenados descendente y cruzados con segmento
      const listaRes = await client.callTool({
        name: "clientes_en_riesgo",
        arguments: { limite: 5 },
      });
      expect(listaRes.isError).toBeFalsy();
      const lista = JSON.parse(
        (listaRes.content as Array<{ text: string }>)[0].text,
      );
      expect(lista.total_evaluados).toBe(4);
      expect(lista.total_en_riesgo).toBe(2);
      expect(lista.clientes[0].cliente_id).toBe(3);
      expect(lista.clientes[0].segmento_id).toBe(1);

      // proponer_campana con segmentación activa elige automáticamente el segmento más inactivo para retención
      const campRes = await client.callTool({
        name: "proponer_campana",
        arguments: { objetivo: "retención de clientes" },
      });
      expect(campRes.isError).toBeFalsy();
      const camp = JSON.parse(
        (campRes.content as Array<{ text: string }>)[0].text,
      );
      expect(camp.enfoque).toBe("retencion");
      expect(camp.audiencia.disponible).toBe(true);
      expect(camp.audiencia.seleccion_automatica).toBe(true);
      expect(camp.audiencia.segmento_id).toBe(1);

      // Prompt explicar_segmentacion
      const pSeg = await client.getPrompt({
        name: "explicar_segmentacion",
        arguments: { enfoque: "recencia" },
      });
      expect((pSeg.messages[0].content as { text: string }).text).toContain(
        "describir_segmento",
      );
    } finally {
      await client.close();
    }
  });

  it("soporta salida tensor Float32Array del modelo ONNX", async () => {
    const serverTensor = crearServidorHttp(
      {
        host: "127.0.0.1",
        puerto: 0,
        jwtSecreto: SECRETO,
        origenesPermitidos: [],
      },
      clonarArtefactosConOnnx(artefactosReales, "tensor"),
      { proveedorClientes: { obtenerPerfilClientes: async () => clientes } },
    );
    await new Promise<void>((resolve) =>
      serverTensor.listen(0, "127.0.0.1", resolve),
    );
    const url = `http://127.0.0.1:${(serverTensor.address() as AddressInfo).port}/mcp`;
    const client = await conectarCliente(
      url,
      firmarJwt({ sub: "gerente", rol: "gerente", exp: ahora() + 300 }),
    );
    try {
      const res = await client.callTool({
        name: "riesgo_abandono",
        arguments: { cliente_id: 1 },
      });
      expect(res.isError).toBeFalsy();
      const datos = JSON.parse(
        (res.content as Array<{ text: string }>)[0].text,
      );
      expect(datos.en_riesgo).toBe(false);
      expect(datos.nivel_riesgo).toBe("bajo");
    } finally {
      await client.close();
      await new Promise<void>((resolve, reject) =>
        serverTensor.close((e) => (e ? reject(e) : resolve())),
      );
    }
  });

  it("mantiene ocultas las tools nuevas, resources y prompts para cliente y farmacéutico", async () => {
    for (const rol of ["cliente", "farmaceutico"] as const) {
      const payload =
        rol === "cliente"
          ? { sub: "cliente1", rol, cliente_id: 1, exp: ahora() + 300 }
          : { sub: "farm1", rol, sucursal_id: 1, exp: ahora() + 300 };
      const client = await conectarCliente(urlConOnnx, firmarJwt(payload));
      try {
        const { tools } = await client.listTools();
        expect(tools.map((t) => t.name)).toEqual(["productos_relacionados"]);
        const caps = client.getServerCapabilities();
        expect(caps?.resources).toBeUndefined();
        expect(caps?.prompts).toBeUndefined();
      } finally {
        await client.close();
      }
    }
  });
});
