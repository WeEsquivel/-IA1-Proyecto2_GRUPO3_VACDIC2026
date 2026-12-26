import { createHmac } from "node:crypto";
import { mkdtemp, mkdir, rm, writeFile } from "node:fs/promises";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { z } from "zod";
import {
  calcularClientesEnRiesgo,
  calcularRiesgoAbandono,
} from "../src/abandono.js";
import {
  artefactosVacios,
  buscarReglasProducto,
  cargarArtefactos,
  resumenArtefactos,
  type ArtefactosMarketing,
  type ReglasArtefacto,
} from "../src/artefactos.js";
import {
  firmarTokenServicio,
  origenPermitido,
  verificarToken,
} from "../src/autenticacion.js";
import { clasificarEnfoque, proponerCampana } from "../src/campanas.js";
import {
  construirConsultaClientes,
  crearClienteBdMcp,
  ErrorClienteBd,
  obtenerClientesPaginados,
  type ClientePerfil,
} from "../src/clienteBd.js";
import { cargarConfig, cargarEnv, MODELOS_DIR_POR_DEFECTO } from "../src/config.js";
import { crearServidorHttp } from "../src/servidor.js";

const SECRETO = "secreto-de-pruebas-solo-ci-con-mas-de-32-caracteres";

function b64url(obj: object): string {
  return Buffer.from(JSON.stringify(obj), "utf8").toString("base64url");
}

function firmarJwt(payload: object, secreto = SECRETO, alg = "HS256"): string {
  const header = b64url({ alg, typ: "JWT" });
  const body = b64url(payload);
  if (alg === "none") return `${header}.${body}.`;
  const firma = createHmac("sha256", secreto).update(`${header}.${body}`).digest("base64url");
  return `${header}.${body}.${firma}`;
}

async function conectarCliente(url: string, token: string): Promise<Client> {
  const transport = new StreamableHTTPClientTransport(new URL(url), {
    requestInit: { headers: { Authorization: `Bearer ${token}` } },
  });
  const client = new Client({ name: "prueba-cobertura", version: "1.0.0" });
  await client.connect(transport);
  return client;
}

const REGLAS_FIXTURE: ReglasArtefacto = {
  generado: "2026-12-23T00:00:00+00:00",
  parametros: { algoritmo: "fpgrowth" },
  items: {
    "1": { nombre: "Aspirina", productos: [1], requiere_receta: false, precio: 30, costo: 15 },
    "2": { nombre: "Vitamina C", productos: [2], requiere_receta: false, precio: 70, costo: 75 },
    "3": { nombre: "Amoxicilina", productos: [3], requiere_receta: true, precio: 55, costo: 20 },
    "4": { nombre: "Suero Oral", productos: [4], requiere_receta: false, precio: 25, costo: 10 },
  },
  mas_vendidos: ["3", "1", "4"],
  reglas: [
    { antecedentes: ["1"], consecuentes: ["4"], soporte: 0.1, confianza: 0.6, lift: 1.8 },
  ],
  combos: [
    {
      items: ["1", "2"],
      nombres: ["Aspirina", "Vitamina C"],
      soporte: 0.08,
      confianza: 0.5,
      lift: 1.5,
      margen_unitario: 10,
      puntaje: 0.7,
      requiere_receta: false,
    },
    {
      items: ["3", "4"],
      nombres: ["Amoxicilina", "Suero Oral"],
      soporte: 0.05,
      confianza: 0.7,
      lift: 2.2,
      margen_unitario: 50,
      puntaje: 0.95,
      requiere_receta: true,
    },
  ],
};

function crearClienteBase(id = 1): ClientePerfil {
  return {
    cliente_id: id,
    nombre: `Cliente ${id}`,
    municipio: "Guatemala",
    afiliado_lealtad: true,
    recencia_dias: 12,
    frecuencia: 5,
    monto_total: 500,
    ticket_promedio: 100,
    unidades_totales: 8,
    categorias_distintas: 2,
    pct_receta: 0.25,
    antiguedad_dias: 200,
    ultima_compra: "2026-10-21",
    fecha_ref: "2026-11-02",
  };
}

describe("JWT y origen: casos borde", () => {
  const ahoraS = 1_766_000_000;

  it.each([
    ["esquema Basic", `Basic ${firmarJwt({ sub: "u", rol: "gerente", exp: ahoraS + 60 })}`],
    ["dos segmentos", "Bearer abc.def"],
    ["caracteres inválidos", "Bearer a+b.c/d.e=f"],
    ["algoritmo HS384", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", exp: ahoraS + 60 }, SECRETO, "HS384")}`],
    ["sub vacío", `Bearer ${firmarJwt({ sub: "   ", rol: "gerente", exp: ahoraS + 60 })}`],
    ["sin exp", `Bearer ${firmarJwt({ sub: "u", rol: "gerente" })}`],
    ["exp no numérico", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", exp: "mañana" })}`],
    ["nbf futuro fuera de tolerancia", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", nbf: ahoraS + 60, exp: ahoraS + 180 })}`],
    ["vencido por 31 segundos", `Bearer ${firmarJwt({ sub: "u", rol: "gerente", exp: ahoraS - 31 })}`],
    ["cliente_id inválido", `Bearer ${firmarJwt({ sub: "c", rol: "cliente", cliente_id: 0, exp: ahoraS + 60 })}`],
    ["sucursal_id no entero", `Bearer ${firmarJwt({ sub: "f", rol: "farmaceutico", sucursal_id: 1.5, exp: ahoraS + 60 })}`],
  ])("rechaza token con %s", (_caso, header) => {
    expect(verificarToken(header, SECRETO, ahoraS)).toBeNull();
  });

  it("acepta tolerancia de reloj de 30s en exp y nbf", () => {
    const tExp = firmarJwt({ sub: "u", rol: "gerente", exp: ahoraS - 25 });
    expect(verificarToken(`Bearer ${tExp}`, SECRETO, ahoraS)?.sub).toBe("u");

    const tNbf = firmarJwt({ sub: "u", rol: "gerente", nbf: ahoraS + 25, exp: ahoraS + 120 });
    expect(verificarToken(`Bearer ${tNbf}`, SECRETO, ahoraS)?.sub).toBe("u");
  });

  it("valida parámetros de firmarTokenServicio y origenPermitido", () => {
    expect(() => firmarTokenServicio(SECRETO, { sub: "gerente" })).toThrow();
    expect(() => firmarTokenServicio(SECRETO, { sub: "servicio:" })).toThrow();
    expect(() => firmarTokenServicio(SECRETO, { minutos: 6 })).toThrow();
    expect(() => firmarTokenServicio(SECRETO, { minutos: 0 })).toThrow();

    expect(origenPermitido(undefined, ["http://127.0.0.1:6274"])).toBe(true);
    expect(origenPermitido("http://127.0.0.1:6274", ["http://127.0.0.1:6274"])).toBe(true);
    expect(origenPermitido("https://otro.example", ["http://127.0.0.1:6274"])).toBe(false);
  });
});

describe("Configuración y carga de .env", () => {
  it("cargarEnv lee valores, quita comillas y BOM, y respeta variables existentes", async () => {
    const dir = await mkdtemp(path.join(tmpdir(), "marketing-env-"));
    try {
      const envFile = path.join(dir, ".env");
      await writeFile(
        envFile,
        "\uFEFF# comentario\nPUERTO=\"8010\"\nHOST='127.0.0.1'\nEXISTENTE=nuevo\n",
        "utf8",
      );
      const env: NodeJS.ProcessEnv = { EXISTENTE: "actual" };
      cargarEnv(envFile, env);
      expect(env.PUERTO).toBe("8010");
      expect(env.HOST).toBe("127.0.0.1");
      expect(env.EXISTENTE).toBe("actual");
      expect(() => cargarEnv(path.join(dir, "no-existe.env"), env)).not.toThrow();
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });

  it("cargarConfig valida PUERTO, ORIGENES_PERMITIDOS y MODELOS_DIR", () => {
    expect(() => cargarConfig({ JWT_SECRETO: "corto" })).toThrow();
    expect(() => cargarConfig({ JWT_SECRETO: SECRETO, PUERTO: "0" })).toThrow();
    expect(() => cargarConfig({ JWT_SECRETO: SECRETO, PUERTO: "65536" })).toThrow();
    expect(() => cargarConfig({ JWT_SECRETO: SECRETO, PUERTO: "abc" })).toThrow();

    const cfg = cargarConfig({
      JWT_SECRETO: SECRETO,
      PUERTO: "9003",
      ORIGENES_PERMITIDOS: "http://a.local, http://b.local ",
      MODELS_DIR: "./modelos-alt",
    });
    expect(cfg.puerto).toBe(9003);
    expect(cfg.origenesPermitidos).toEqual(["http://a.local", "http://b.local"]);
    expect(cfg.modelsDir).toBe(path.resolve("./modelos-alt"));
  });
});

describe("Artefactos y búsqueda de reglas", () => {
  it("busca productos por ID o nombre sin distinción de tildes/mayúsculas", () => {
    const porId = buscarReglasProducto(REGLAS_FIXTURE, "1", 3);
    expect(porId.encontrado).toBe(true);
    if (porId.encontrado) {
      expect(porId.producto).toBe("Aspirina");
      expect(porId.relacionados[0].id).toBe("4");
      expect("costo" in porId.relacionados[0]).toBe(false);
    }

    const porNombre = buscarReglasProducto(REGLAS_FIXTURE, "  ÁSPÍRINA ", 3);
    expect(porNombre.encontrado).toBe(true);

    const sinReglas = buscarReglasProducto(REGLAS_FIXTURE, "Suero Oral", 3);
    expect(sinReglas).toEqual({ encontrado: false, motivo: "sin_reglas", producto: "Suero Oral" });

    const inexistente = buscarReglasProducto(REGLAS_FIXTURE, "Desconocido", 3);
    expect(inexistente).toEqual({ encontrado: false, motivo: "producto_no_encontrado" });
  });

  it("maneja artefactos ausentes, esquemas inválidos y errores al inicializar ONNX", async () => {
    const dir = await mkdtemp(path.join(tmpdir(), "marketing-artefactos-"));
    try {
      await mkdir(path.join(dir, "reglas"), { recursive: true });
      await mkdir(path.join(dir, "abandono"), { recursive: true });
      await writeFile(path.join(dir, "reglas", "metrics.json"), JSON.stringify({ invalido: true }), "utf8");
      await writeFile(path.join(dir, "abandono", "metrics.json"), JSON.stringify({ umbral: "alto" }), "utf8");
      await writeFile(path.join(dir, "abandono", "modelo.onnx"), "binario", "utf8");

      const art = await cargarArtefactos(dir, {
        crearSesionOnnx: async () => {
          const err = new Error("missing") as Error & { code?: string };
          err.code = "ERR_MODULE_NOT_FOUND";
          throw err;
        },
      });
      const res = resumenArtefactos(art);
      expect(res.reglas.disponible).toBe(false);
      expect(res.abandono.disponible).toBe(false);
      expect(res.abandono.motivo).toContain("onnxruntime-node");
      expect(res.errores.length).toBeGreaterThanOrEqual(4);
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });
});

describe("Cliente BD MCP: errores y paginación", () => {
  it("rechaza limit y offset inválidos", () => {
    expect(() => construirConsultaClientes(0, 0)).toThrow(ErrorClienteBd);
    expect(() => construirConsultaClientes(201, 0)).toThrow(ErrorClienteBd);
    expect(() => construirConsultaClientes(10, -1)).toThrow(ErrorClienteBd);
  });

  it("maneja respuesta vacía, truncado: true y tope de paginación", async () => {
    const vacio = await obtenerClientesPaginados(async () => ({
      columnas: ["cliente_id"],
      filas: [],
      truncado: false,
    }));
    expect(vacio).toEqual([]);

    const llamadas: string[] = [];
    const conTruncado = await obtenerClientesPaginados(async (sql) => {
      llamadas.push(sql);
      if (llamadas.length === 1) {
        return {
          columnas: ["cliente_id"],
          filas: [crearClienteBase(1), crearClienteBase(2)],
          truncado: true,
        };
      }
      return { columnas: ["cliente_id"], filas: [], truncado: false };
    });
    expect(llamadas.length).toBe(2);
    expect(llamadas[1]).toContain("OFFSET 2");
    expect(conTruncado.length).toBe(2);

    await expect(
      obtenerClientesPaginados(
        async () => ({
          columnas: ["cliente_id"],
          filas: Array.from({ length: 200 }, (_, i) => crearClienteBase(i + 1)),
          truncado: false,
        }),
        undefined,
        2,
      ),
    ).rejects.toThrow("paginación");
  });

  it("propaga errores isError JSON, texto no JSON, URL inválida y servidor caído", async () => {
    const urlInvalida = crearClienteBdMcp({ bdMcpUrl: "no-es-url", jwtSecreto: SECRETO });
    await expect(urlInvalida.obtenerPerfilClientes()).rejects.toMatchObject({ codigo: "NO_DISPONIBLE" });

    let responderPlano = false;
    const mockBd = createServer(async (req, res) => {
      const mcp = new McpServer({ name: "mock-bd-err", version: "1.0.0" });
      mcp.registerTool("consultar", { inputSchema: { sql: z.string() } }, async () => ({
        isError: true,
        content: [
          {
            type: "text",
            text: responderPlano
              ? "error sin formato json"
              : JSON.stringify({ codigo: "PERMISO_DENEGADO", mensaje: "Acceso denegado." }),
          },
        ],
      }));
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

    await new Promise<void>((resolve) => mockBd.listen(0, "127.0.0.1", resolve));
    const { port } = mockBd.address() as AddressInfo;
    const url = `http://127.0.0.1:${port}/mcp`;
    const cliente = crearClienteBdMcp({ bdMcpUrl: url, jwtSecreto: SECRETO });

    try {
      await expect(cliente.obtenerPerfilClientes()).rejects.toMatchObject({
        codigo: "PERMISO_DENEGADO",
        message: "Acceso denegado.",
      });
      responderPlano = true;
      await expect(cliente.obtenerPerfilClientes()).rejects.toMatchObject({
        codigo: "ERROR_INTERNO",
      });
    } finally {
      await new Promise<void>((resolve, reject) => mockBd.close((e) => (e ? reject(e) : resolve())));
    }

    // Puerto ya cerrado -> DEPENDENCIA_CAIDA
    await expect(cliente.obtenerPerfilClientes()).rejects.toMatchObject({ codigo: "DEPENDENCIA_CAIDA" });
  });
});

describe("Abandono y campañas: casos borde", () => {
  it("soporta salida ZipMap como Map y valida errores de configuración de modelo", async () => {
    const base = artefactosVacios();
    const conMap: ArtefactosMarketing = {
      ...base,
      abandono: {
        disponible: true,
        metricas: { umbral: 0.5, variables: ["recencia_dias"] },
        sesion: {
          inputNames: ["float_input"],
          outputNames: ["label", "probabilities"],
          run: async () => ({
            label: [1],
            probabilities: [new Map<number, number>([[0, 0.2], [1, 0.8]])],
          }),
        },
      },
    };
    const r = await calcularRiesgoAbandono(conMap, [crearClienteBase(1)], 1);
    expect(r.probabilidad).toBe(0.8);
    expect(r.nivel_riesgo).toBe("alto");

    await expect(
      calcularClientesEnRiesgo(conMap, [crearClienteBase(1)], { umbral: 1 }),
    ).rejects.toMatchObject({ codigo: "ARGUMENTO_INVALIDO" });
    await expect(
      calcularClientesEnRiesgo(conMap, [crearClienteBase(1)], { limite: 201 }),
    ).rejects.toMatchObject({ codigo: "ARGUMENTO_INVALIDO" });

    const varInvalida: ArtefactosMarketing = {
      ...base,
      abandono: {
        disponible: true,
        metricas: { variables: ["no_existe"] },
        sesion: { run: async () => ({ probabilities: [0.5] }) },
      },
    };
    await expect(calcularRiesgoAbandono(varInvalida, [crearClienteBase(1)], 1)).rejects.toMatchObject({
      codigo: "ERROR_INTERNO",
    });

    const salidaInvalida: ArtefactosMarketing = {
      ...base,
      abandono: {
        disponible: true,
        metricas: { variables: ["recencia_dias"] },
        sesion: { run: async () => ({ probabilities: [2.5] }) },
      },
    };
    await expect(calcularRiesgoAbandono(salidaInvalida, [crearClienteBase(1)], 1)).rejects.toMatchObject({
      codigo: "ERROR_INTERNO",
    });
  });

  it("clasifica enfoques, protege margen y respeta incluir_receta", () => {
    expect(clasificarEnfoque("recuperar inactivos")).toBe("reactivacion");
    expect(clasificarEnfoque("evitar fuga")).toBe("retencion");
    expect(clasificarEnfoque("subir margen")).toBe("ticket_promedio");
    expect(clasificarEnfoque("programa VIP")).toBe("fidelizacion");
    expect(clasificarEnfoque("promoción de temporada")).toBe("venta_cruzada");

    expect(() => proponerCampana(artefactosVacios(), null, { objetivo: "retención" })).toThrow();

    const art: ArtefactosMarketing = {
      ...artefactosVacios(),
      reglas: { disponible: true, datos: REGLAS_FIXTURE, metricas: { generado: "2026-12-23", parametros: {}, reglas: 1, fecha_corte: "2026-11-02" } },
    };

    // Combo 1+2: precio=100, margen=10 -> descuento máximo seguro para conservar 30% margen es 7%.
    const sinReceta = proponerCampana(art, null, {
      objetivo: "reactivación",
      descuentoMaxPct: 50,
    });
    expect(sinReceta.combos_recomendados.length).toBe(1);
    expect(sinReceta.combos_recomendados[0].descuento_sugerido_pct).toBe(7);
    expect(sinReceta.combos_recomendados[0].margen_estimado_con_descuento).toBe(3);

    const conReceta = proponerCampana(art, null, {
      objetivo: "ticket promedio",
      incluirReceta: true,
    });
    expect(conReceta.combos_recomendados.some((c) => c.requiere_receta)).toBe(true);
    expect(conReceta.notas_cumplimiento.join(" ")).toContain("receta médica");
  });
});

describe("Servidor HTTP: CORS, métodos, bitácoras y roles", () => {
  let httpServer: Server;
  let mcpUrl: string;
  let artefactos: ArtefactosMarketing;
  const ahora = () => Math.floor(Date.now() / 1000);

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
      {
        proveedorClientes: {
          obtenerPerfilClientes: async () => {
            throw new ErrorClienteBd("DEPENDENCIA_CAIDA", "Base de datos inaccesible.");
          },
        },
      },
    );
    await new Promise<void>((resolve) => httpServer.listen(0, "127.0.0.1", resolve));
    mcpUrl = `http://127.0.0.1:${(httpServer.address() as AddressInfo).port}/mcp`;
  });

  afterAll(async () => {
    await new Promise<void>((resolve, reject) => httpServer.close((e) => (e ? reject(e) : resolve())));
  });

  it("atiende OPTIONS permitido con 204 y rechaza origen no permitido con 403", async () => {
    const ok = await fetch(mcpUrl, {
      method: "OPTIONS",
      headers: { Origin: "http://127.0.0.1:6274" },
    });
    expect(ok.status).toBe(204);
    expect(ok.headers.get("access-control-allow-origin")).toBe("http://127.0.0.1:6274");
    expect(ok.headers.get("access-control-allow-methods")).toContain("POST");

    const denegado = await fetch(mcpUrl, {
      method: "OPTIONS",
      headers: { Origin: "https://no-permitido.example" },
    });
    expect(denegado.status).toBe(403);
  });

  it("devuelve 405 para GET/DELETE y no expone el token en respuestas 401 ni bitácoras", async () => {
    const tokenInvalido = "mi-token-falso-secreto-xyz";
    const r401 = await fetch(mcpUrl, {
      method: "POST",
      headers: { Authorization: `Bearer ${tokenInvalido}`, "Content-Type": "application/json" },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
    });
    expect(r401.status).toBe(401);
    const cuerpo401 = await r401.text();
    expect(cuerpo401).not.toContain(tokenInvalido);
    expect(cuerpo401).not.toContain(SECRETO);

    const tokenValido = firmarJwt({ sub: "gerente", rol: "gerente", exp: ahora() + 300 });
    const spyInfo = vi.spyOn(console, "info").mockImplementation(() => {});
    try {
      const rGet = await fetch(mcpUrl, {
        method: "GET",
        headers: { Authorization: `Bearer ${tokenValido}` },
      });
      expect(rGet.status).toBe(405);
      expect(rGet.headers.get("allow")).toContain("POST");

      const rDel = await fetch(mcpUrl, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${tokenValido}` },
      });
      expect(rDel.status).toBe(405);

      const clientLog = await conectarCliente(mcpUrl, tokenValido);
      try {
        await clientLog.listTools();
      } finally {
        await clientLog.close();
      }

      const logs = spyInfo.mock.calls.flat().join(" ");
      expect(logs).toContain("sub=gerente");
      expect(logs).toContain("rol=gerente");
      expect(logs).not.toContain(tokenValido);
      expect(logs).not.toContain(SECRETO);
    } finally {
      spyInfo.mockRestore();
    }
  });

  it("permite productos_relacionados a farmacéutico sin costo y propaga DEPENDENCIA_CAIDA a gerente", async () => {
    const farmClient = await conectarCliente(
      mcpUrl,
      firmarJwt({ sub: "farm.zona1", rol: "farmaceutico", sucursal_id: 1, exp: ahora() + 300 }),
    );
    try {
      const res = await farmClient.callTool({
        name: "productos_relacionados",
        arguments: { producto: "Antigripal", limite: 2 },
      });
      expect(res.isError).toBeFalsy();
      const datos = JSON.parse((res.content as Array<{ text: string }>)[0].text);
      expect(datos.relacionados.length).toBeGreaterThan(0);
      expect(datos.relacionados[0].costo).toBeUndefined();
    } finally {
      await farmClient.close();
    }

    const gerClient = await conectarCliente(
      mcpUrl,
      firmarJwt({ sub: "gerente", rol: "gerente", exp: ahora() + 300 }),
    );
    try {
      const err = await gerClient.callTool({ name: "evaluar_k", arguments: { k_min: 2, k_max: 3 } });
      expect(err.isError).toBe(true);
      expect(JSON.parse((err.content as Array<{ text: string }>)[0].text).codigo).toBe("DEPENDENCIA_CAIDA");

      const reglasRes = await gerClient.readResource({ uri: "marketing://reglas-asociacion" });
      const reglasJson = JSON.parse((reglasRes.contents[0] as { text: string }).text);
      expect(reglasJson.fecha_corte).toBeTruthy();
      expect(Array.isArray(reglasJson.mas_vendidos)).toBe(true);
    } finally {
      await gerClient.close();
    }
  });
});
