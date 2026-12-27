import { createHmac } from "node:crypto";
import { mkdtemp, mkdir, rm, writeFile } from "node:fs/promises";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { artefactosVacios, cargarArtefactos, type ArtefactosMarketing } from "../src/artefactos.js";
import { firmarTokenServicio, verificarToken } from "../src/autenticacion.js";
import { cargarConfig, MODELOS_DIR_POR_DEFECTO } from "../src/config.js";
import { crearServidorHttp } from "../src/servidor.js";

const SECRETO = "secreto-de-pruebas-solo-ci-con-mas-de-32-caracteres";

function b64url(obj: object): string {
  return Buffer.from(JSON.stringify(obj), "utf8").toString("base64url");
}

function firmarJwt(payload: object, secreto = SECRETO, alg = "HS256"): string {
  const header = b64url({ alg, typ: "JWT" });
  const cuerpo = b64url(payload);
  if (alg === "none") return `${header}.${cuerpo}.`;
  const firma = createHmac("sha256", secreto).update(`${header}.${cuerpo}`).digest("base64url");
  return `${header}.${cuerpo}.${firma}`;
}

async function conectarCliente(url: string, token: string): Promise<Client> {
  const transport = new StreamableHTTPClientTransport(new URL(url), {
    requestInit: { headers: { Authorization: `Bearer ${token}` } },
  });
  const client = new Client({ name: "prueba-vitest", version: "1.0.0" });
  await client.connect(transport);
  return client;
}

describe("JWT y configuración de Marketing", () => {
  it("firma y verifica token de servicio:marketing válido", () => {
    const ahoraS = 1_766_000_000;
    const token = firmarTokenServicio(SECRETO, { ahoraS, minutos: 5 });
    const usuario = verificarToken(`Bearer ${token}`, SECRETO, ahoraS);
    expect(usuario).toEqual({
      sub: "servicio:marketing",
      rol: "gerente",
      exp: ahoraS + 300,
    });
  });

  it("rechaza secreto corto y vigencia mayor a 5 minutos", () => {
    const ahoraS = 1_766_000_000;
    expect(() => firmarTokenServicio("corto")).toThrow();
    const largo = firmarJwt({ sub: "u", rol: "gerente", exp: ahoraS + 360 });
    expect(verificarToken(`Bearer ${largo}`, SECRETO, ahoraS)).toBeNull();
  });

  it("valida BD_MCP_URL y usa MODELOS_DIR por defecto", () => {
    const cfg = cargarConfig({ JWT_SECRETO: SECRETO, BD_MCP_URL: "http://127.0.0.1:8004/mcp" });
    expect(cfg.bdMcpUrl).toBe("http://127.0.0.1:8004/mcp");
    expect(cfg.modelsDir).toBe(MODELOS_DIR_POR_DEFECTO);
    expect(() => cargarConfig({ JWT_SECRETO: SECRETO, BD_MCP_URL: "ftp://host/mcp" })).toThrow();
  });
});

describe("Carga de artefactos", () => {
  it("carga las reglas reales de Proyecto_2/models y tolera abandono pendiente", async () => {
    const artefactos = await cargarArtefactos(MODELOS_DIR_POR_DEFECTO);
    expect(artefactos.reglas.disponible).toBe(true);
    expect(artefactos.reglas.datos?.reglas.length).toBeGreaterThan(0);
    expect(artefactos.reglas.metricas?.fecha_corte).toBeTruthy();
    if (!artefactos.abandono.disponible) {
      expect(artefactos.abandono.motivo).toMatch(/modelo\.onnx|onnxruntime-node/);
    }
  });

  it("carga modelo.onnx cuando existe y maneja JSON corrupto sin caer", async () => {
    const dir = await mkdtemp(path.join(tmpdir(), "marketing-models-"));
    try {
      await mkdir(path.join(dir, "reglas"), { recursive: true });
      await mkdir(path.join(dir, "abandono"), { recursive: true });
      await writeFile(path.join(dir, "reglas", "reglas.json"), "{no-json", "utf8");
      await writeFile(path.join(dir, "abandono", "modelo.onnx"), "fake-onnx", "utf8");
      await writeFile(
        path.join(dir, "abandono", "metrics.json"),
        JSON.stringify({ fecha_corte: "2026-11-02", umbral: 0.42 }),
        "utf8",
      );

      let rutaRecibida = "";
      const artefactos = await cargarArtefactos(dir, {
        crearSesionOnnx: async (ruta) => {
          rutaRecibida = ruta;
          return {
            inputNames: ["features"],
            outputNames: ["label", "probabilities"],
            run: async () => ({}),
          };
        },
      });

      expect(artefactos.reglas.disponible).toBe(false);
      expect(artefactos.abandono.disponible).toBe(true);
      expect(artefactos.abandono.metricas?.umbral).toBe(0.42);
      expect(rutaRecibida).toBe(path.join(dir, "abandono", "modelo.onnx"));
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });
});

describe("Servidor Marketing MCP", () => {
  let httpServer: Server;
  let baseUrl: string;
  let mcpUrl: string;
  let artefactos: ArtefactosMarketing;

  beforeAll(async () => {
    artefactos = await cargarArtefactos(MODELOS_DIR_POR_DEFECTO);
    httpServer = crearServidorHttp(
      {
        host: "127.0.0.1",
        puerto: 0,
        jwtSecreto: SECRETO,
        origenesPermitidos: ["http://127.0.0.1:6274"],
      },
      artefactos,
    );
    await new Promise<void>((resolve) => httpServer.listen(0, "127.0.0.1", resolve));
    const { port } = httpServer.address() as AddressInfo;
    baseUrl = `http://127.0.0.1:${port}`;
    mcpUrl = `${baseUrl}/mcp`;
  });

  afterAll(async () => {
    await new Promise<void>((resolve, reject) => httpServer.close((err) => (err ? reject(err) : resolve())));
  });

  const ahora = () => Math.floor(Date.now() / 1000);

  it.each([
    ["sin token", undefined],
    ["token alterado", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", exp: ahora() + 300 }, "otro-secreto-distinto-de-prueba-123456")}`],
    ["token vencido", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", exp: ahora() - 120 })}`],
    ["algoritmo none", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", exp: ahora() + 300 }, SECRETO, "none")}`],
    ["rol desconocido", `Bearer ${firmarJwt({ sub: "u", rol: "admin", exp: ahora() + 300 })}`],
    ["vigencia mayor a 5 minutos", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", exp: ahora() + 360 })}`],
  ])("rechaza con 401 y WWW-Authenticate: %s", async (_caso, auth) => {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (auth) headers.Authorization = auth;

    const res = await fetch(mcpUrl, {
      method: "POST",
      headers,
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
    });

    expect(res.status).toBe(401);
    expect(res.headers.get("www-authenticate")).toBe("Bearer");
  });

  it("rechaza Origin no permitido con 403", async () => {
    const token = firmarJwt({ sub: "gerente", rol: "gerente", exp: ahora() + 300 });
    const res = await fetch(mcpUrl, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Origin: "https://sitio-no-autorizado.example",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
    });
    expect(res.status).toBe(403);
  });

  it("responde 404 fuera de /mcp", async () => {
    const res = await fetch(`${baseUrl}/otra-ruta`);
    expect(res.status).toBe(404);
  });

  it("permite a cliente solo productos_relacionados con reglas reales sin exponer costo", async () => {
    const token = firmarJwt({ sub: "cliente15", rol: "cliente", cliente_id: 15, exp: ahora() + 300 });
    const client = await conectarCliente(mcpUrl, token);
    try {
      const caps = client.getServerCapabilities();
      expect(caps?.resources).toBeUndefined();
      expect(caps?.prompts).toBeUndefined();

      const { tools } = await client.listTools();
      expect(tools.map((t) => t.name)).toEqual(["productos_relacionados"]);

      const ok = await client.callTool({
        name: "productos_relacionados",
        arguments: { producto: "Antigripal", limite: 2 },
      });
      expect(ok.isError).toBeFalsy();
      const datosOk = JSON.parse((ok.content as Array<{ text: string }>)[0].text);
      expect(datosOk.datos_simulados).toBe(false);
      expect(datosOk.relacionados.length).toBe(2);
      expect(datosOk.relacionados[0].costo).toBeUndefined();

      const err = await client.callTool({
        name: "productos_relacionados",
        arguments: { producto: "Inexistente" },
      });
      expect(err.isError).toBe(true);
      const datosErr = JSON.parse((err.content as Array<{ text: string }>)[0].text);
      expect(datosErr.codigo).toBe("NO_ENCONTRADO");
    } finally {
      await client.close();
    }
  });

  it("devuelve NO_DISPONIBLE si las reglas no están cargadas", async () => {
    const sinReglas = crearServidorHttp(
      {
        host: "127.0.0.1",
        puerto: 0,
        jwtSecreto: SECRETO,
        origenesPermitidos: [],
      },
      artefactosVacios("sin reglas"),
    );
    await new Promise<void>((resolve) => sinReglas.listen(0, "127.0.0.1", resolve));
    const { port } = sinReglas.address() as AddressInfo;
    const token = firmarJwt({ sub: "cliente15", rol: "cliente", cliente_id: 15, exp: ahora() + 300 });
    const client = await conectarCliente(`http://127.0.0.1:${port}/mcp`, token);
    try {
      const res = await client.callTool({
        name: "productos_relacionados",
        arguments: { producto: "Antigripal" },
      });
      expect(res.isError).toBe(true);
      const datos = JSON.parse((res.content as Array<{ text: string }>)[0].text);
      expect(datos.codigo).toBe("NO_DISPONIBLE");
    } finally {
      await client.close();
      await new Promise<void>((resolve, reject) => sinReglas.close((err) => (err ? reject(err) : resolve())));
    }
  });

  it("expone resource con reglas reales y prompt para gerente", async () => {
    const token = firmarJwt({ sub: "gerente", rol: "gerente", exp: ahora() + 300 });
    const client = await conectarCliente(mcpUrl, token);
    try {
      const { resources } = await client.listResources();
      expect(resources.map((r) => r.uri)).toContain("marketing://reglas-asociacion");

      const recurso = await client.readResource({ uri: "marketing://reglas-asociacion" });
      const contenido = JSON.parse((recurso.contents[0] as { text: string }).text);
      expect(contenido.disponible).toBe(true);
      expect(contenido.reglas.length).toBeGreaterThan(0);

      const { prompts } = await client.listPrompts();
      expect(prompts.map((p) => p.name)).toContain("plan_de_campanas");

      const prompt = await client.getPrompt({
        name: "plan_de_campanas",
        arguments: { objetivo: "retención de clientes" },
      });
      expect(prompt.messages.length).toBeGreaterThan(0);
    } finally {
      await client.close();
    }
  });
});
