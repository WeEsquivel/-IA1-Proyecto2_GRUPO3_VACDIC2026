import { cargarConfig } from "./config.js";
import { crearServidorHttp } from "./servidor.js";

const config = cargarConfig();
const httpServer = crearServidorHttp(config);

httpServer.listen(config.puerto, config.host, () => {
  console.info(`Marketing MCP (Streamable HTTP) en http://${config.host}:${config.puerto}/mcp`);
});
