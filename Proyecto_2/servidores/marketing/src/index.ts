import { cargarArtefactos, resumenArtefactos } from "./artefactos.js";
import { cargarConfig, cargarEnv, MODELOS_DIR_POR_DEFECTO } from "./config.js";
import { crearServidorHttp } from "./servidor.js";

async function iniciar() {
  cargarEnv(".env");
  const config = cargarConfig();
  const artefactos = await cargarArtefactos(config.modelsDir ?? MODELOS_DIR_POR_DEFECTO);
  const resumen = resumenArtefactos(artefactos);

  console.info(
    `[marketing] artefactos reglas=${resumen.reglas.disponible} (${resumen.reglas.cantidad_reglas} reglas, ${resumen.reglas.cantidad_combos} combos) abandono=${resumen.abandono.disponible}`,
  );
  if (resumen.abandono.motivo) {
    console.info(`[marketing] abandono: ${resumen.abandono.motivo}`);
  }
  for (const error of resumen.errores) {
    console.warn(`[marketing] aviso artefactos: ${error}`);
  }

  const httpServer = crearServidorHttp(config, artefactos);
  httpServer.listen(config.puerto, config.host, () => {
    console.info(`Marketing MCP (Streamable HTTP) en http://${config.host}:${config.puerto}/mcp`);
  });
}

void iniciar().catch((err) => {
  console.error(`[marketing] no se pudo iniciar el servidor: ${err instanceof Error ? err.message : String(err)}`);
  process.exit(1);
});
