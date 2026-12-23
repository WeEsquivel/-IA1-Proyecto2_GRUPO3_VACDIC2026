import { createHmac } from "node:crypto";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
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

describe("Servidor Marketing MCP (hola mundo)", () => {
  let httpServer: Server;
  let baseUrl: string;
  let mcpUrl: string;

  beforeAll(async () => {
    httpServer = crearServidorHttp({
      host: "127.0.0.1",
      puerto: 0,
      jwtSecreto: SECRETO,
      origenesPermitidos: ["http://127.0.0.1:6274"],
    });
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

  it("permite a cliente solo productos_relacionados y maneja error NO_ENCONTRADO", async () => {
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
        arguments: { producto: "Aspirina", limite: 2 },
      });
      expect(ok.isError).toBeFalsy();
      const datosOk = JSON.parse((ok.content as Array<{ text: string }>)[0].text);
      expect(datosOk.relacionados.length).toBe(2);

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

  it("expone resource y prompt para gerente", async () => {
    const token = firmarJwt({ sub: "gerente", rol: "gerente", exp: ahora() + 300 });
    const client = await conectarCliente(mcpUrl, token);
    try {
      const { resources } = await client.listResources();
      expect(resources.map((r) => r.uri)).toContain("marketing://reglas-asociacion");

      const recurso = await client.readResource({ uri: "marketing://reglas-asociacion" });
      expect(recurso.contents[0]).toBeTruthy();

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
