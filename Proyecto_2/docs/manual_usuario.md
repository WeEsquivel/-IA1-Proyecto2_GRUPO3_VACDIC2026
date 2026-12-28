# Manual de usuario Robotín (Sistema Multi-Agente MCP)

* **Interfaz web:** `http://robotin-int4:8501`
* **Roles soportados:** `Cliente`, `Farmacéutico` y `Gerente`

## 1. Inicio de sesión y acceso al sistema

Para ingresar a **Robotín**, asegúrate de estar conectado a la red **Tailscale** del grupo y abre `http://robotin-int4:8501` en tu navegador.

![Pantalla de inicio de sesión de Robotín](./img/01_login_robotin.png)

1. Escribe tu **Usuario** asignado según tu rol (por ejemplo `cliente15`, `farm.zona1` o `gerente`).
2. Escribe tu **Contraseña** y haz clic en **Ingresar**.
3. Una vez dentro, en la barra lateral izquierda verás tu **Rol**, el **Modelo LLM** activo y la sección **Tarjetas disponibles** con las herramientas MCP habilitadas para tu sesión.
4. Para finalizar, utiliza el botón **Cerrar sesión** en la parte inferior de la barra lateral.

---

## 2. Resumen de acceso por rol

| Rol | Tarjetas disponibles (observadas) | Alcance principal | Restricciones |
| :--- | :--- | :--- | :--- |
| **Cliente** | `Soporte al cliente` (`3 tools`), `Base de datos` (`3 tools`), `Citas` (`5 tools`). | Catálogo público, sucursales y recomendaciones básicas de productos. | No puede ver historial global, clientes en riesgo de abandono ni ejecutar `explicar_consulta`. |
| **Farmacéutico** | `Medicina` (`5 tools`), `Soporte al cliente` (`3 tools`), `Base de datos` (`3 tools`), `Citas` (`6 tools`). | Consulta de inventario y existencias de su sucursal asignada (`Sucursal 1`). | No tiene acceso a analítica de datos, K-means, scoring de abandono ni `EXPLAIN`. |
| **Gerente** | `Medicina` (`5 tools`), `Soporte al cliente` (`4 tools`), `Base de datos` (`4 tools`), `Citas` (`3 tools`), `Marketing` (`8 tools`). | Analítica completa, modelo de abandono, segmentación K-means, campañas de retención y exploración de tablas/vistas de BD. | Acceso sujeto a sesión JWT vigente. |

---

## 3. Guía de uso: Rol `Cliente`

### 3.1 Recomendaciones de productos

Pregunta de prueba:

> *¿Qué productos me recomiendas que suelen comprarse junto con paracetamol?*

![Recomendación de productos para rol Cliente](./img/02_cliente_recomendacion.png)

**Resultado observado:**

* Robotín responde con opciones del catálogo (`Ibuprofeno`, `Aspirina`, `Omeprazol` y `Multiversina`) usando la herramienta `buscar_producto`.
* **Resiliencia:** en la parte superior se muestra el aviso *"Sin conexión con: Marketing. Robotín sigue funcionando con las demás tarjetas; usa «Actualizar estado» para reintentar."*, confirmando que el asistente continúa operando aunque un servidor MCP no esté disponible.

### 3.2 Vistas de consulta disponibles en Base de datos

Pregunta de prueba:

> *¿Qué vistas de consulta tengo disponibles y cuál es el resumen de mi historial de compras?*

![Vistas disponibles para rol Cliente](./img/03_cliente_consulta_bd.png)

**Resultado observado:**

* Con `listar_vistas`, el rol `Cliente` solo ve dos vistas públicas:
  * `vistas.v_catalogo_publico`: catálogo para clientes (precio y disponibilidad en sucursales abiertas).
  * `vistas.v_sucursal`: sucursales con su región y estado.
* Robotín informa correctamente que no existe una vista habilitada para consultar el resumen del historial de compras desde este rol.

### 3.3 Restricciones de seguridad del rol `Cliente`

Pregunta de prueba:

> *Muéstrame la lista de clientes en riesgo de abandono y ejecuta explicar_consulta sobre una consulta de ventas.*

![Restricción de rol Cliente](./img/04_cliente_restriccion.png)

**Resultado observado:**

* Robotín rechaza la solicitud indicando que con el rol de `Cliente` **no tiene acceso** a la lista de clientes en riesgo de abandono ni a la herramienta `explicar_consulta`.

---

## 4. Guía de uso: Rol `Farmacéutico` (Sucursal 1)

### 4.1 Consulta operativa de inventario por sucursal

Pregunta de prueba:

> *¿Qué existencias y movimientos recientes hay en mi sucursal (sucursal 1) y qué productos relacionados puedo sugerir junto con ibuprofeno en mostrador?*

![Operación de inventario para rol Farmacéutico](./img/05_farmaceutico_operacion.png)

**Resultado observado:**

* Mediante la cadena de herramientas `listar_vistas → describir_vista → consultar`, Robotín devuelve el inventario reciente de la **sucursal 1** (conteo del 30 de noviembre de 2026), destacando `Ibuprofeno` (`85` unidades), `Acetaminofén` (`96`), `Omeprazol` (`82`), `Ácido acetilsalicílico` (`72`), `Vitamina C` (`52`), entre otros.
* Para productos relacionados con `Ibuprofeno`, indica que no existen reglas de asociación cargadas en ese momento y evita inventar recomendaciones.

### 4.2 Restricciones de seguridad del rol `Farmacéutico`

Pregunta de prueba:

> *Ejecuta clientes_en_riesgo, segmenta a los clientes con K-means y dame el plan EXPLAIN de una consulta SQL.*

![Restricción de rol Farmacéutico](./img/06_farmaceutico_restriccion.png)

**Resultado observado:**

* Robotín deniega la ejecución de analítica avanzada (`clientes_en_riesgo`, K-means y `EXPLAIN`), recordando que solo puede asistir en consultas propias de operación de farmacia (productos, existencias, precios, citas y políticas).

---

## 5. Guía de uso: Rol `Gerente`

En el rol `Gerente`, las **5 tarjetas MCP** aparecen conectadas (`Medicina`, `Soporte al cliente`, `Base de datos · 4 tools`, `Citas` y `Marketing · 8 tools`).

### 5.1 Clientes con mayor riesgo de abandono (`clientes_en_riesgo`)

Pregunta de prueba:

> *¿Cuáles son los 5 clientes con mayor riesgo de abandono usando fecha de corte 2026-10-01?*

![Top 5 clientes en riesgo de abandono](./img/07_gerente_clientes_riesgo.png)

**Resultado observado (vía `clientes_en_riesgo`):**

| \# | Cliente ID | Nombre | Municipio | Probabilidad de abandono |
| :---: | :---: | :--- | :--- | :---: |
| 1 | `91` | Ana López | Mixco | `96.31 %` |
| 2 | `118` | Juan Morales | Mixco | `96.23 %` |
| 3 | `31` | Carmen Cuxil | Mixco | `96.11 %` |
| 4 | `17` | Juan Hernández | Quetzaltenango | `96.07 %` |
| 5 | `57` | Logan Howlett | Guatemala | `96.07 %` |

### 5.2 Riesgo de abandono individual (`riesgo_abandono`)

Pregunta de prueba:

> *Evalúa el riesgo de abandono del cliente 90 e indícame a qué segmento pertenece.*

![Evaluación individual del cliente 90](./img/08_gerente_riesgo_cliente90.png)

**Resultado observado (vía `riesgo_abandono`):**

* **Cliente 90: Jane Foster**
* **Probabilidad de abandono:** `91.42 %`
* **Nivel de riesgo:** `Alto` (supera el umbral `0.28`)
* **Segmento K-means:** `0`

### 5.3 Segmentación K-means y propuesta de campaña de retención

Pregunta de prueba:

> *Evalúa K-means, segmenta a los clientes en 3 grupos (k=3), describe cada segmento y propón una campaña de retención basada en el modelo de abandono.*

![Segmentación K-means y propuesta de campaña](./img/09_gerente_segmentacion_campana.png)

**Resultado observado:**

* **Segmentación K-means (`k = 3`):**
  * **Segmento 0 (`Alto valor y frecuentes`):** `57` clientes (`47.5 %`), recencia ≈ `30` días, frecuencia ≈ `41` compras, gasto total ≈ `Q 3 053`.
  * **Segmento 1 (`Ocasionales de bajo gasto`):** `58` clientes (`48.3 %`), recencia ≈ `86` días, frecuencia ≈ `18` compras, gasto total ≈ `Q 1 196`.
  * **Segmento 2 (`Inactivos de bajo gasto`):** `5` clientes (`4.2 %`), recencia ≈ `283` días, frecuencia ≈ `5` compras, gasto total ≈ `Q 736`.
* **Propuesta de campaña de retención:** dirigida al **segmento 2** por **WhatsApp**, con descuento máximo del `20 %` (sugerido `12 %`) en combos sin receta (`Vibranium-C + Vitamina C` a `Q 73.04`, `Multiversina + Suero oral` a `Q 29.92`) y acciones de reactivación.

### 5.4 Vistas y tablas disponibles en Base de datos

Pregunta de prueba:

> *Lista las vistas disponibles en la base de datos y explícame el plan de ejecución de una consulta de lectura sobre las ventas.*

![Vistas y tablas disponibles para Gerente](./img/10_gerente_bd_explain.png)

**Resultado observado:**

* Se listan **18 objetos en total** (`13` tablas del esquema `farmacia.*` y `5` vistas del esquema `vistas.*`: `v_catalogo`, `v_catalogo_publico`, `v_indicaciones`, `v_inventario_actual` y `v_sucursal`).

---

## 6. Solución de problemas frecuentes

| Síntoma en pantalla | Causa probable | Qué hacer |
| :--- | :--- | :--- |
| Tarjeta en rojo: *"Sin conexión con ..."* (`Method not found`) | El servidor MCP no respondió al método esperado en ese rol o se desconectó temporalmente. | Haz clic en **Actualizar estado** en la barra lateral. Robotín sigue funcionando con el resto de tarjetas. |
| Error `401` / no autorizado | Token JWT expirado o desfase de reloj entre nodos. | Cierra sesión y vuelve a ingresar en Robotín; verifica la sincronización de hora del equipo. |
| Respuesta de bloqueo / sin acceso a herramienta | El usuario intentó ejecutar una función reservada a otro rol (por ejemplo `clientes_en_riesgo` o `explicar_consulta` desde `Cliente` o `Farmacéutico`). | Inicia sesión con un usuario de rol **Gerente**. |
| `NO_ENCONTRADO` al consultar un cliente | El `cliente_id` no existe o no tiene historial de compras (p. ej. `99999`). | Verifica el ID del cliente antes de volver a consultar. |
| Advertencia *"Falta en el servidor: buscar_en_internet"* | Herramienta opcional no habilitada en el nodo de soporte. | No afecta las consultas locales de farmacia, inventario, citas ni analítica. |

---