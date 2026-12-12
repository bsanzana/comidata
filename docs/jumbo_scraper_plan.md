# Plan Definitivo (v10): Scraper de Jumbo.cl y Comparador Cruzado

## Descripción del Objetivo

Implementar el soporte completo para **Jumbo.cl** dentro del ecosistema existente (`lider-scraper` + `worker/` + `web/`), ejecutado en cuatro fases ordenadas por dependencia:

1. **Fase 1 — Identidad, Vigencia, Migración y Consistencia de Persistencia:** separar `ean` (EAN-13 exacto) de `canonical_key` (clave textual de respaldo), implementar normalización por fuente sin ambigüedades, política atómica de conflictos EAN, control de vigencia de precios/stock, combinación segura HTML+OCR, selección de imágenes OCR priorizando proteína utilizable y recálculo transaccional compartido de métricas derivadas con validación estricta de unidades en todas las capas.
2. **Fase 2 — Contrato `SupermarketAdapter` y Extracción Jumbo:** definir un contrato explícito por supermercado que encapsule URLs, paginación, perfiles de Scrapling, semántica estricta de detección de bloqueos y clasificación HTTP (`404`/`410`/`429`/`5xx`) y parsers sobre HTML/JSON-LD reales de Jumbo (incluyendo desambiguación del encabezado dual `"Por cada 100g/ml"`), manteniendo 100% de retrocompatibilidad con `scraper.py` y los tests actuales.
3. **Fase 3 — Carriles Aislados en Worker y Docker:** ejecutar `scraper_lider` y `scraper_jumbo` en hilos independientes con perfiles, cookies y cachés SQLite aisladas. Intercalar descubrimiento, detalle y refresco de ofertas. Controlar los reintentos por categoría o ficha e incluir los módulos nuevos en Docker.
4. **Fase 4 — Comparador Determinista en Web:** resolver la existencia de cruce por EAN de forma independiente a la elegibilidad de ofertas, aplicar elegibilidad por stock/vigencia y orden por menor precio para el badge comparativo, resolver nutrición de referencia por EAN con verificación estricta de compatibilidad de unidades (`g` vs `ml`) dentro del CTE SQL y reflejar todos los nuevos estados en el ranking, ficha y monitor en vivo.

---

## Hallazgos Empíricos del Paso 0 (Evidencia Real de `jumbo.cl`)

| Aspecto | Supuesto inicial | Evidencia real observada en `jumbo.cl` |
| :--- | :--- | :--- |
| **URL de búsqueda** | `/search?q=...` | **`/search?q=...` devuelve HTTP 404**. La ruta real es **`/busqueda?ft={query}`** (HTTP 200, 40 ítems/página, `&page=N`, total en `data-cnstrc-num-results`). |
| **Búsqueda por EAN** | `?ft={ean}` | **Devuelve HTTP 404**. Constructor.io indexa por nombre/marca, no por EAN. El cruce ocurre en BD al extraer `gtin` desde la ficha `/p`. |
| **Framework y Datos** | VTEX `__STATE__` | **Next.js App Router + VTEX + Constructor.io**. Sin `__STATE__` ni `__NEXT_DATA__`; todo viene en **SSR HTML + JSON-LD**. |
| **Anti-Bot / Modo** | Dudoso si requería browser | **`Fetcher.get(..., impersonate="chrome")` devuelve HTTP 200** en búsqueda (1.74 MB) y ficha `/p` (1.55 MB), con fallback a `StealthySession`. |
| **EAN / Código de barra** | `gtin13` | En `/p`, `<script type="application/ld+json">` trae **`"gtin": "7802920777542"`** y `"sku": "6697"`. |
| **Tabla Nutricional** | Acordeón dinámico JS | Viene renderizada en el HTML inicial dentro de `<details>` (`Información nutricional`) con `Porción:`, `Porciones por envase:` y `<table>` cuyo encabezado dice **`"Por cada 100g/ml"`** (dual). |
| **Galería en PDP** | Cualquier `img` VTEX | Hay 52+ IDs VTEX en la página por carruseles de recomendados; debe acotarse al contenedor principal de galería de la PDP. |

---

## Arquitectura de Identidad y Cruce (`ean` vs. `canonical_key`)

> [!IMPORTANT]
> **Separación estricta entre `ean` y `canonical_key`**
> * **`products.ean` (`TEXT`, indexado):** almacena únicamente el **EAN-13 canónico de 13 dígitos** (incluyendo UPC-A válidos convertidos a 13 dígitos con `"0"` inicial) o `NULL`.
> * **`products.canonical_key` (`TEXT`, indexado):** almacena siempre la **clave textual normalizada** (`marca + nombre limpio + contenido neto`).
>
> Nunca se sobreescribe `canonical_key` con `'ean-...'`. Así se conserva siempre el respaldo textual sin perder el cruce exacto ni unir productos con EAN válidos distintos.

### Reglas de Normalización por Fuente (Sin Ambigüedad)
* **`normalize_gtin(raw_value)` (para Jumbo / GTIN estándar):**
  * Valida dígito verificador GS1 módulo-10.
  * 13 dígitos válidos → retorna tal cual.
  * 12 dígitos UPC-A válidos → antepone `"0"` para llevarlo a su EAN-13 oficial de 13 dígitos.
  * 14 dígitos GTIN-14 con `"0"` inicial → recorta a 13 dígitos si pasa dígito verificador.
  * Cualquier valor inválido o ambiguo → `None`.
* **`normalize_walmart_sku_to_ean(raw_sku)` (exclusiva para Líder / Walmart):**
  * Usar una lista explícita y versionada de pares SKU–EAN verificados para el producto y la presentación exactos. Incluir en la lista inicial `00780292077754` → `7802920777542` y documentar el origen de cada par al incorporarlo.
  * El patrón `00` + 12 dígitos puede representar un EAN truncado o un UPC-A completo con relleno. Longitud, prefijo y dígito verificador por sí solos no acreditan la identidad. Para cualquier SKU fuera de la lista, devolver `None` y conservar el cruce candidato por `canonical_key`. Esto incluye `00123456789012`, otros SKU `00…` sin evidencia y los códigos internos de multipack.

### Niveles de Cruce en SQL / Web
1. **Cruce Exacto (EAN):** `p1.ean IS NOT NULL AND p1.ean = p2.ean AND p1.supermarket_id <> p2.supermarket_id`.
   * La **existencia del cruce** (`has_exact_ean_match`) se resuelve independientemente del stock o vigencia y alimenta el filtro `comparable=1`.
   * La **elegibilidad de la oferta** (stock `TRUE` y fechas vigentes de precio y stock) habilita el badge comparativo de menor precio.
   * Habilita nutrición de referencia cruzada solo si las unidades base son conocidas e iguales (`g` con `g`, `ml` con `ml`).
2. **Coincidencia Candidata (Texto):** `(p1.ean IS NULL OR p2.ean IS NULL) AND p1.canonical_key IS NOT NULL AND p1.canonical_key = p2.canonical_key AND p1.supermarket_id <> p2.supermarket_id`.
   * Se muestra por separado como *"Coincidencia sugerida por nombre"*; **nunca** otorga badge de más barato ni hereda nutrición.

---

## Cambios Propuestos (Ordenados por Dependencia)

### Fase 1: Migración, Identidad, Vigencia y Consistencia de Persistencia

#### [MODIFY] `db/schema.sql`
* Agregar columnas en bases nuevas **y existentes** antes de indexar o ejecutar actualizaciones:
  ```sql
  ALTER TABLE products ADD COLUMN IF NOT EXISTS ean TEXT;
  ALTER TABLE products ADD COLUMN IF NOT EXISTS stock_checked_at TIMESTAMPTZ;
  ALTER TABLE products ADD COLUMN IF NOT EXISTS detail_attempts INTEGER NOT NULL DEFAULT 0;
  ALTER TABLE products ADD COLUMN IF NOT EXISTS detail_retry_at TIMESTAMPTZ;
  ALTER TABLE products ADD COLUMN IF NOT EXISTS offer_refresh_at TIMESTAMPTZ;
  ALTER TABLE categories ADD COLUMN IF NOT EXISTS discovery_retry_at TIMESTAMPTZ;
  ALTER TABLE products ALTER COLUMN in_stock DROP DEFAULT;
  ALTER TABLE products ALTER COLUMN in_stock DROP NOT NULL;
  ALTER TABLE nutrition_facts ADD COLUMN IF NOT EXISTS base_unit TEXT
    CHECK (base_unit IN ('g', 'ml'));
  CREATE INDEX IF NOT EXISTS idx_products_ean ON products (ean);
  ```
* `in_stock` pasa a admitir `NULL` (stock desconocido) en lugar de asumir `TRUE` por defecto.
* `nutrition_facts.base_unit` indica la unidad de referencia de los nutrientes por 100 (`g` o `ml`), separada de `serving_size_unit`. Si no puede determinarse, queda en `NULL`; nunca se presume `'g'`. La definición `CREATE TABLE` para bases nuevas debe coincidir con estas migraciones.
* **Validación de unidades en las sentencias `UPDATE nutrition_facts` de `db/schema.sql`:**
  * Las conversiones entre «por porción» y «por 100» dentro de `db/schema.sql` solo deben ejecutarse cuando `base_unit IS NOT NULL AND serving_size_unit IS NOT NULL AND base_unit = serving_size_unit AND serving_size_value > 0`.
  * El cálculo de `total_protein_g_package` en `db/schema.sql` debe admitir únicamente:
    1. **Ruta por 100:** `nf.protein_g_per_100 > 0` con contenido efectivo en la **misma unidad conocida** que `nf.base_unit` (`(p.net_content_value > 0 AND p.net_content_unit = nf.base_unit)` o, si falta `p.net_content_value`, `(nf.serving_size_value > 0 AND nf.servings_per_container > 0 AND nf.serving_size_unit = nf.base_unit)`).
    2. **Ruta por porciones propias del envase:** `nf.protein_g_per_serving > 0 AND nf.servings_per_container > 0` de la misma fuente nutricional consolidada.
  * Si ninguna de las dos rutas es válida, `total_protein_g_package` y `clp_per_gram_protein` deben actualizarse explícitamente a `NULL` (no conservar valores previos potencialmente inválidos).

#### [MODIFY] `db/bootstrap.py`
* Registrar `jumbo` en `supermarkets` (`slug='jumbo'`, `name='Jumbo'`, `base_url='https://www.jumbo.cl'`).
* Sembrar categoría inicial de Jumbo (`lacteos`, `start_url='https://www.jumbo.cl/busqueda?ft=lacteos'`).
* Eliminar fila heredada `'scraper_lane'` de `worker_status` al migrar a `'scraper_lider'` y `'scraper_jumbo'`.
* **Backfill auditable e idempotente para Líder:**
  * Recorrer productos de Líder con `ean IS NULL` y usar el mismo normalizador y la misma lista que el scraper. Clasificar cada SKU como `verified_mapping`, `skipped_unverified`, `skipped_pack_03` o `skipped_invalid`. Actualizar solo los pares verificados y conservar intacto `canonical_key`.
  * Registrar en logs el conteo exacto de convertidos, omitidos y ambiguos; una segunda ejecución debe producir 0 cambios.
* **Reconciliación histórica con validación estricta de unidades (`_reconcile_historical_nutrition_and_net_content`):**
  * Poblar `nutrition_facts.base_unit` histórica solo cuando la tabla original conservada identifica sin ambigüedad la base (`100g` o `100ml` exclusivo, o encabezado dual `100g/ml` respaldado por `serving_size_unit` verificada en la misma tabla); dejarla en `NULL` si es ambigua.
  * Aplicar las mismas reglas de compatibilidad de unidades al convertir entre `per_100` y `per_serving` y al calcular `total_protein_g_package` y `clp_per_gram_protein`. Si un registro histórico no cumple compatibilidad de unidades, sus métricas derivadas incompatibles quedan en `NULL` y re-ejecutar el bootstrap nunca restaura una métrica inválida.
  * No inventar fechas de observación para stock histórico: `stock_checked_at` queda en `NULL` hasta una extracción verificable.

#### [MODIFY] `parsers.py`
* Agregar `ean: str | None = None`, `price_observed_at: str | None = None` y `stock_observed_at: str | None = None` (UTC ISO 8601) a `ProductRecord`.
* Los parsers de ambas tiendas asignan `price_observed_at` y `stock_observed_at` desde `page.fetched_at` **solo si extrajeron el campo correspondiente de esa respuesta**. Un valor heredado de un `record` previo conserva su fecha anterior; copiarlo no constituye una nueva observación. Mantener compatibles los llamadores que no proporcionan metadatos, sin inventar fechas para ellos.
* Implementar `normalize_gtin()` y `normalize_walmart_sku_to_ean()`.
* Implementar `parse_schema_availability(raw_availability: Any) -> bool | None` (compartido con Jumbo) y **usarlo en la ruta alternativa JSON-LD de Líder** (`extract_search_products` y `extract_product_details`) para extraer disponibilidad desde `offers.availability` (`InStock`/`InStoreOnly`/`OnlineOnly`/`LimitedAvailability` → `True`; `OutOfStock`/`SoldOut`/`Discontinued`/`PreOrder`/`BackOrder` → `False`; ausente o no reconocido → `None`) y fecharla con `stock_observed_at = page.fetched_at` cuando se determine.
* Mantener `build_canonical_key(brand, name, net_val, net_unit)` estrictamente para la clave textual normalizada.
* En `extract_search_products` y `extract_product_details` de Líder, poblar `record.ean = normalize_walmart_sku_to_ean(record.sku)`.

#### [MODIFY] `worker/db_repo.py`, `worker/ocr_lane.py` y `worker/image_lane.py`
* **Política atómica única de conflictos EAN (común a listado y detalle):**
  * Si `EXCLUDED.ean IS NULL` → conservar `products.ean`.
  * Si `products.ean IS NULL` → aceptar `EXCLUDED.ean`.
  * Si ambos son válidos y distintos (`products.ean <> EXCLUDED.ean`) → **conservar `products.ean`**, registrar advertencia en logs y evento en `pipeline_events`.
  * En detalle, un conflicto confirmado también invalida el enriquecimiento. Bajo el bloqueo de la fila, verificar la identidad antes de cualquier escritura de datos del producto, nutrición, historial o imágenes. Registrar el fallo de detalle (`scrape_status = 'detail_invalid'`) y conservar los datos previos.
* **Vigencia de precio y stock (común a listado y detalle):**
  * Usar las fechas de observación originales del registro, **no `NOW()` al persistir**. Actualizar precio y `price_updated_at` cuando se observa un `price_current > 0` válido con fecha verificable igual o posterior a la almacenada, aunque el precio no cambie. Si falta precio o llega una observación más antigua, conservar valor y fecha anteriores.
  * Insertar en `price_history` cuando una observación aceptada cambia el precio válido respecto al valor previo; usar su fecha de observación en `recorded_at`. Reprocesar la misma observación no debe duplicar historial.
  * Si `record.in_stock is not None` y su fecha verificable es igual o posterior a la almacenada, actualizar `in_stock` y `stock_checked_at` con esa fecha. Si falta observación o es más antigua, conservar ambos (**nunca convertir stock desconocido en `TRUE`**).
  * Para llamadores heredados sin fechas verificables, permitir completar un valor ausente sin asignarle vigencia; no reemplazar una observación fechada. Un producto nuevo sin stock observado se inserta con `in_stock = NULL` y `stock_checked_at = NULL`.
  * En `upsert_listing_product`: conservar los estados terminales (`details_ok`, `detail_invalid`, `detail_retry_exhausted`), `detail_attempts` y `detail_retry_at`. Si un listado descubre una **nueva URL distinta y no nula** para un producto que estaba en `detail_invalid` o `detail_retry_exhausted`, reactivarlo a `pending_details` limpiando `detail_attempts = 0` y `detail_retry_at = NULL`.
* **Recálculo nutricional transaccional compartido (`_recompute_product_nutrition_economics`):**
  * Extraer un helper único invocado **dentro de la misma transacción** tanto desde `upsert_listing_product`, `save_product_details` como desde **`save_ocr_result`**, bloqueando la fila de `products` (`SELECT price_current, net_content_value, net_content_unit FROM products WHERE id = %s FOR UPDATE`) para serializar escrituras concurrentes entre el scraper y el carril OCR.
  * De esta forma, `save_ocr_result` nunca usa el `price_current` o `net_content_value` leído al reclamar el trabajo OCR, sino los valores vigentes en PostgreSQL al momento de persistir el OCR.
  * Recalcula primero `total_protein_g_package` y luego `clp_per_gram_protein` comprobando explícitamente la compatibilidad de unidades (`nutrition_facts.base_unit == products.net_content_unit` para cálculo por 100, o `serving_size_unit == base_unit` para contenido derivado de porciones, o `protein_g_per_serving * servings_per_container` de la misma fuente consolidada); si las unidades requeridas faltan o son incompatibles, ambos indicadores se actualizan a `NULL`.
* **Priorización de imágenes en OCR y preservación HTML + OCR:**
  * En `ocr_lane.py` (`_process_product_ocr`): evaluar las imágenes de la galería priorizando aquellas cuyo resultado OCR **aporte proteína utilizable y compatible con la `base_unit` HTML existente** (cuando exista) sobre aquellas que solo tengan más `keyword_hits` sin proteína. Usar `keyword_hits` únicamente como desempate dentro del mismo nivel de prioridad (`(has_usable_compatible_protein, is_unit_compatible, keyword_hits)`), y cortar anticipadamente solo cuando se obtenga proteína utilizable con `keyword_hits >= 6`.
  * En `save_product_details`: derivar `net_content_value` y `net_content_unit` vía `parse_net_content(record.name, record.unit_price)` si no existen; actualizar `canonical_key` y `net_content_*` sin borrar valores conocidos; aplicar las políticas atómicas de `ean`, precio y stock; insertar siempre las imágenes en `product_images` (`ON CONFLICT DO NOTHING`).
  * Marcar `ocr_status = 'done'` tras parsear tabla HTML **solo si tiene proteína utilizable** (`protein_g_per_100 is not None or protein_g_per_serving is not None`). Si falta proteína y hay galería, dejar `ocr_status = 'pending'`.
  * En `_upsert_nutrition_facts` / `save_ocr_result` (dentro de la transacción bloqueada por producto): normalizar cada fuente por separado a nutrientes por 100 usando su propia cantidad y unidad de porción. Combinar solo bases conocidas e iguales (`g` con `g`, `ml` con `ml`), preservando valores HTML válidos y completando ausencias desde OCR (`source = 'html+ocr'`), y regenerar los valores por porción sobre una única porción consolidada conocida. Si no puede normalizarse una fuente o las bases son incompatibles, conservar sus datos originales en `raw_table` sin mezclarlos ni calcular costos.
  * Si el resultado consolidado tras OCR tampoco tiene proteína, guardar datos parciales compatibles si los hay y marcar `ocr_status = 'no_protein_found'` (evitando reencolados infinitos).
  * Cuando la galería de un producto con OCR pendiente tiene al menos una imagen, todas las descargas terminaron y ninguna se descargó, marcar `ocr_status = 'images_unavailable'` y registrar el fallo. Evaluar esa transición al finalizar cada descarga, serializando la comprobación por producto (`SELECT id, ocr_status FROM products WHERE id = %s FOR UPDATE`) para cubrir descargas concurrentes. Si hay al menos una imagen descargada y ninguna descarga activa o pendiente, el OCR sigue con las imágenes disponibles. Si HTML ya resolvió el OCR, conservar `done`.
  * Al arrancar, reconciliar también las galerías históricas que ya tengan todas las imágenes en `failed`. El reproceso explícito de descargas devuelve las imágenes fallidas y el OCR a `pending` en una transacción, conservando la nutrición ya guardada.

---

### Fase 2: Contrato `SupermarketAdapter` y Extracción Jumbo

#### [NEW] `supermarkets.py`
Definir el protocolo `SupermarketAdapter` y el registro `ADAPTERS`:
* **Propiedades:** `slug`, `name`, `base_url`, `cookie_domain`, `warmup_url`, `user_data_dir`, `cache_db_name`.
* **Métodos del contrato:**
  * `build_search_url(query: str) -> str`
  * `build_page_url(base_url: str, page_num: int) -> str`
  * `is_pdp_url(url: str) -> bool` (`/ip/` en Líder vs `/p` en Jumbo)
  * `detect_block(page: Selector) -> str | None`
  * `is_hydrated(page: Selector) -> bool`
  * `extract_search_products(page: Selector, limit: int | None = None, adaptive: bool = True) -> list[ProductRecord]`
  * `extract_search_pagination(page: Selector) -> dict[str, int]`
  * `extract_product_details(page: Selector, record: ProductRecord | None = None) -> ProductRecord`
* Implementaciones concretas: `LiderAdapter` y `JumboAdapter`.

#### [MODIFY] `scraping_strategy.py`, `scraper.py` y `jumbo_scraper.py`
* Parametrizar `SQLiteResponseCache.__init__(..., block_detector=detect_block)` para que `get()` y `set()` descarten respuestas bloqueadas usando el detector del supermercado activo.
* Parametrizar `SmartScraplingClient` con `cookie_domain`, `warmup_url`, `pdp_path_marker`, `block_detector` e `is_hydrated_fn`, **manteniendo los valores de `LiderAdapter` por defecto** para 100% de retrocompatibilidad con `scraper.py` y `tests/test_scraping_strategy.py`.
* Implementar `self._ensure_not_blocked(page)` que evalúa `reason = self._block_detector(page)` y, si `reason` no es `None`, marca `self._last_fetch_blocked = True` y **lanza explícitamente `BlockDetectedError(reason)`** (preservando la política de no guardar cookies de sesiones bloqueadas).
* Usar `self.cookie_domain` en `CookieStore.apply_to_session()`.
* Propagar `page.fetched_at` (UTC ISO 8601) con la fecha de obtención de la respuesta HTTP o browser sin cambiar el retorno público de `fetch()`. `SQLiteResponseCache.get()` debe restaurar la fecha original desde su `fetched_at` almacenado; leer o volver a guardar una respuesta cacheada no renueva esa fecha. Los parsers trasladan esta procedencia a las observaciones de precio y stock, diferenciándolas de campos heredados.
* Agregar `SQLiteResponseCache.invalidate(url)` para borrar la respuesta del URL solicitado. El worker obtiene todas las PDP con `fetch(url, use_cache=False)`, incluidos los reprocesos manuales, y descarta cualquier entrada previa de esa URL si rechaza la ficha como inválida. Los listados y los demás llamadores conservan su política actual de caché.
* Compartir la clasificación de respuestas entre HTTP y navegador antes de decidir si se inicia el parser o el fallback. `429` activa la pausa de la tienda, los desafíos confirmados mantienen `BlockDetectedError`, los errores de red, `408`, `425` y `5xx` son transitorios, y `404`/`410` se entregan como respuestas definitivas sin activar el fallback por falta de hidratación. En los CLIs (`scraper.py` y `jumbo_scraper.py`), si una PDP en modo `--details` devuelve `404`/`410`, registrar `product.details_status = f"http_{status}"` y un `warning` sin invocar `extract_product_details`.

#### [MODIFY] `worker/nutrition_parser.py`
* En `parse_nutrition_from_structured()`, parsear `serving_size_value` y `serving_size_unit` desde `serving_size_text` **solo cuando vengan en `None`** (ej. `"1 vaso (200 ml)"` → `200.0`, `"ml"`).
* **Desambiguación de `base_unit` en encabezados duales (`"Por cada 100g/ml"`):**
  * Si el encabezado de la columna por 100 menciona **una sola unidad** (`100 g` / `100 gr` → `'g'`; `100 ml` / `100 cc` → `'ml'`), asignarla directamente a `base_unit`.
  * Si el encabezado menciona **ambas unidades** (como `"Por cada 100g/ml"` en Jumbo) o no especifica unidad, **no elegir `'g'` por orden de regex**; tratar el encabezado como dual y resolver `base_unit` desde `serving_size_unit` de la **misma tabla nutricional** únicamente cuando `serving_size_value > 0` y `serving_size_unit in ('g', 'ml')`. Si la tabla tampoco tiene `serving_size_unit` verificada, dejar `base_unit = None`.
  * No inferir `base_unit` desde la unidad del título/envase del producto ni asignar `'g'` por defecto.
* **Validación de unidades en `_standardize_nutrition_columns(result)`:**
  * Solo convertir `per_100 -> per_serving` o reconciliar pares cuando `base_unit in ('g', 'ml')`, `serving_size_unit in ('g', 'ml')` y `base_unit == serving_size_unit`.
  * Solo derivar `per_100` desde `per_serving` cuando `serving_size_value > 0`, `serving_size_unit in ('g', 'ml')` y `(base_unit is None or base_unit == serving_size_unit)`, fijando en ese caso `result["base_unit"] = serving_size_unit`. Si las unidades faltan o difieren, no convertir entre columnas.
* Extender `compute_protein_economics` con parámetros opcionales de unidad (`base_unit`, `net_content_unit`, `serving_size_unit`) para validar compatibilidad de unidades en cálculos por 100 (`base_unit == net_content_unit` o `base_unit == serving_size_unit` cuando el contenido se deriva de porciones) y permitir el respaldo local `protein_g_per_serving * servings_per_container` de la misma fuente, devolviendo `(None, None)` cuando las unidades requeridas por la ruta de cálculo falten o sean incompatibles.

#### [NEW] `jumbo_parsers.py`
* `detect_jumbo_block(page)` y `is_jumbo_hydrated(page)`.
* `extract_jumbo_search_products(page, ...)`: combina tarjetas `[data-cnstrc-item-id]` (`sku`, `name`, `price_current`, precio normal tachado, `unit_price`, href `/p`) con JSON-LD `ItemList` (`brand`, `image`, `availability` vía `parse_schema_availability`).
* `extract_jumbo_search_pagination(page)`: lee `data-cnstrc-num-results` (40 ítems/página) y enlaces `page=N`.
* `extract_jumbo_product_details(page, record)`:
  * **Campos de identificación necesarios:** obtener el `sku` propio de la PDP desde su JSON-LD o DOM principal y compararlo con el SKU del listado cuando exista. El nombre puede proceder de la PDP o del registro previo. El SKU heredado sirve como valor esperado; la confirmación debe venir de la respuesta actual. Si el listado usa un identificador distinto, usar el SKU de venta común a listado y PDP como identidad persistida y probar esa equivalencia con fixtures.
  * **Campos extraídos cuando están presentes (opcionales sin bloquear la ficha):**
    * `gtin` → `record.ean = normalize_gtin(gtin)`. Si la ficha no incluye un `gtin` válido, `record.ean` queda en `None` (o conserva el del `record` previo) y el producto mantiene su respaldo por `canonical_key` textual.
    * `brand`, `price_current` (con `price_observed_at` solo si se extrajo de esta respuesta), `price_normal`, `unit_price`, `in_stock` vía `parse_schema_availability` (con `stock_observed_at` solo si se determinó; `None` si falta o no se reconoce), y contenido neto (`parse_net_content`).
    * Galería de imágenes (`jumbocl.vtexassets.com`) **acotada estrictamente al contenedor principal de la PDP** (ignorando carruseles recomendados).
    * Acordeones `<details>` de **Ingredientes** e **Información nutricional** (`Porción:`, `Porciones por envase:`, `<table>`).
  * Si se recibe un `record` previo, enriquecerlo sin borrar datos conocidos por ausencias de extracción en la PDP.

#### [NEW] `jumbo_scraper.py`
* CLI gemelo a `scraper.py` usando `JumboAdapter` y `SmartScraplingClient` con `.browser_profile_jumbo`.

---

### Fase 3: Carriles Aislados en Worker y Docker

#### [MODIFY] `worker/scraper_lane.py` y `worker/main.py`
* `run_scraper_lane(repo, cfg, stop_event, adapter: SupermarketAdapter)`:
  * Usa `worker_name = f"scraper_{adapter.slug}"` (`scraper_lider`, `scraper_jumbo`).
  * Usa perfil de navegador y caché SQLite propios (`http_cache_{adapter.slug}.sqlite`) para eliminar contención SQLite y aislar bloqueos/cookies.
  * Reemplaza el fallback de URL hardcodeado `/search?q=` por `adapter.build_search_url(cat["search_query"])`.
  * Delega descubrimiento, paginación y extracción de detalle al `adapter`.
  * Clasifica primero la respuesta recibida. Una respuesta definitiva `404`/`410` pasa a `detail_invalid` sin parsear. Solo una respuesta exitosa llega al parser de detalle, que verifica que corresponde a una ficha y comprueba su identidad antes de guardar. Una ficha exitosa sin SKU verificable o con discrepancia confirmada de SKU o EAN también pasa a `detail_invalid`. Registrar el motivo, emitir el evento del carril y descartar la respuesta de la caché.
  * Para fallos transitorios de la ficha, devuelve el producto a `pending_details` e incrementa `detail_attempts`. Programa el primer reintento a los 5 minutos y el segundo a los 30 minutos. Si falla el tercer intento, guarda `scrape_status = 'detail_retry_exhausted'`. El selector de cola solo reclama productos sin `detail_retry_at` o con fecha vencida. Los bloqueos y `429` mantienen la pausa del carril y liberan el producto sin consumir estos intentos.
  * El guardado exitoso y el reproceso explícito de detalle limpian `detail_attempts` y `detail_retry_at`. Los refrescos del listado conservan los estados terminales y las fechas de reintento (salvo que el listado descubra una URL nueva y distinta para un producto en `detail_invalid` o `detail_retry_exhausted`). La liberación genérica de un trabajo solo actúa mientras siga en `fetching_details`, de modo que respeta el estado y la fecha ya guardados por el tratamiento del fallo.
  * **Refresco de oferta desde la PDP.** En cada ciclo, atender hasta un producto de la tienda con `details_ok` y URL cuando falte la fecha del precio o del stock, o cuando alguna observación tenga al menos dos tercios de la antigüedad máxima de `PRICE_FRESHNESS_HOURS` (48 horas con el valor por defecto). Aplicar también `offer_refresh_at IS NULL OR offer_refresh_at <= NOW()` y dar prioridad a la fecha de refresco más antigua, con `NULLS FIRST` e ID como desempate.
  * Reservar el refresco actualizando `offer_refresh_at` al reclamar el producto, con un intervalo igual al menor de `PRICE_REFRESH_HOURS` y un tercio de `PRICE_FRESHNESS_HOURS`. Así, una ficha que sigue omitiendo precio o stock cede el turno a otras. Los `429` y bloqueos conservan la pausa de tienda y dejan el refresco sujeto a ese plazo de espera.
  * Consultar la PDP en origen, clasificar la respuesta y validar identidad. En caso de éxito, actualizar solo los datos observados de la oferta, sus fechas, el historial de precio y las métricas que dependen del precio. Conservar `details_ok`, la galería, la nutrición y el estado OCR. Ante fallos, emitir el evento del carril y respetar `offer_refresh_at`. Una respuesta fallida o sin observación válida deja que la oferta anterior venza según sus fechas originales.
  * **Aislamiento por categoría.** Por ciclo, intentar hasta una categoría activa que corresponda refrescar y cuyo `discovery_retry_at` haya vencido o sea `NULL`. Atender después una ficha pendiente y un refresco de oferta si existen. Un error de red, HTTP distinto de un bloqueo de tienda o de parseo durante el descubrimiento registra el motivo y aplaza solo esa categoría 30 minutos. Mantener `last_discovered_at` anterior ante un fallo o una interrupción y actualizarlo junto con la limpieza de `discovery_retry_at` al completar el recorrido. Los `429` y desafíos confirmados conservan la pausa del carril.
* `worker/main.py` lanza ambos carriles (`scraper_lider` y `scraper_jumbo`) junto a `image_lane` y `ocr_lane`.

#### [MODIFY] `worker/Dockerfile` y `docker-compose.yml`
* En `worker/Dockerfile`: agregar `COPY supermarkets.py /app/supermarkets.py`, `COPY jumbo_parsers.py /app/jumbo_parsers.py`, `COPY jumbo_scraper.py /app/jumbo_scraper.py`, y crear `/app/.browser_profile_jumbo`.
* En `docker-compose.yml`: montar `./.browser_profile_jumbo:/app/.browser_profile_jumbo` en el servicio `worker`.
* Pasar `PRICE_FRESHNESS_HOURS` al `worker` y a `web` desde la misma variable de Compose, con valor por defecto `72`. Validar que `PRICE_FRESHNESS_HOURS` y `PRICE_REFRESH_HOURS` sean positivos.

---

### Fase 4: Comparador Web Determinista (`web/src/app/` y `web/src/components/`)

#### [MODIFY] `web/src/app/actions.ts`
* **Umbral de vigencia configurable:** `PRICE_FRESHNESS_HOURS` (`72` horas por defecto), usado para precio y stock. Una oferta es **elegible** solo si:
  `in_stock IS TRUE AND price_current > 0 AND price_updated_at >= NOW() - make_interval(hours => $freshnessHours) AND stock_checked_at >= NOW() - make_interval(hours => $freshnessHours)`.
  Las fechas ausentes o vencidas de cualquiera de las dos observaciones excluyen la oferta. Aplicar el mismo predicado al producto actual y al competidor en ranking y ficha.
* **Validación de unidades en todas las conversiones SQL de `getNutritionRanking` y `getProductDetail`:**
  * No usar `COALESCE(p.net_content_unit, nf.serving_size_unit, 'g')` como base por defecto.
  * Resolver el contenido efectivo como un par `(effective_net_content, effective_net_unit)`: priorizar `p.net_content_value > 0` con `p.net_content_unit IN ('g', 'ml')`; si ese par falta, usar `nf.serving_size_value * nf.servings_per_container` de la **nutrición propia** cuando ambos valores sean positivos y `nf.serving_size_unit IN ('g', 'ml')`. Para derivar `effective_servings` por división, exigir cantidad positiva y la misma unidad en el contenido y en la porción propia (`effective_net_unit = nf.serving_size_unit`).
  * Convertir nutrientes entre `per_100` y `per_serving` en SQL **solo cuando `nf_eff.base_unit IS NOT NULL AND nf_eff.serving_size_unit IS NOT NULL AND nf_eff.base_unit = nf_eff.serving_size_unit AND nf_eff.serving_size_value > 0`**.
  * Calcular `price_per_100` como `price_current * 100 / effective_net_content` con precio positivo y un par de contenido efectivo válido, mostrando `effective_net_unit` aunque no haya tabla nutricional. Para calcular `total_protein_g_package` y `clp_per_gram_protein` desde proteína por 100, exigir además que `nf_eff.base_unit IS NOT NULL AND nf_eff.base_unit = effective_net_unit` (o usar `nf.protein_g_per_serving * nf.servings_per_container` únicamente cuando provenga de la nutrición propia). Dejar en `NULL` cada métrica que carezca de los datos que requiere.
* **`addCategoryJob`:** aceptar `supermarket` (`lider`, `jumbo` o `all`) y construir `start_url` según la tienda (`/search?q=...` vs `/busqueda?ft=...`).
* **`requeueProductDetail(productId)`** devuelve a `pending_details` una ficha con URL en `detail_invalid` o `detail_retry_exhausted` y limpia los intentos y la fecha de reintento en la misma escritura.
* **`retryProductImages(productId)`** reencola las descargas fallidas y deja el OCR en `pending` únicamente cuando el producto está en `images_unavailable`. Mostrar ese estado en la ficha y en el monitor de proceso, y ofrecer «Reintentar descargas» en la ficha.
* **`requeueOcr(productId)`** permite devolver a `pending` únicamente una ficha `details_ok` con OCR en `done`, `no_table_found` o `no_protein_found`, al menos una imagen `downloaded` con `local_path` y ninguna descarga pendiente o activa. Compartir este predicado con la ficha y comprobarlo en la escritura bajo el bloqueo del producto. Para `images_unavailable`, la acción de recuperación es «Reintentar descargas».
* **`getProductDetail`:**
  * Devolver `exactComparisons` (por `ean`) y `candidateComparisons` (por `canonical_key` cuando alguno carece de `ean`), marcando explícitamente `is_eligible_offer`.
* **Nutrición de referencia por EAN en ranking y ficha:**
  * Priorizar la proteína propia. Si falta, buscar donantes con el mismo EAN y de otra tienda, con proteína por 100 utilizable (observada o derivada de una porción del donante con `nf_ref.base_unit = nf_ref.serving_size_unit`). Exigir que `nf_ref.base_unit` sea conocida e igual a la unidad del contenido efectivo del receptor (`nf_ref.base_unit = effective_net_unit`).
  * Elegir un solo donante con `LEFT JOIN LATERAL` y `LIMIT 1`, ordenando por `nf_ref.extracted_at DESC NULLS LAST, p_ref.id ASC`. Aplicar los criterios de validez antes de ordenar. Usar la misma selección en ficha y ranking. En el ranking, resolverla antes de aplicar `onlyWithNutrition` y los ordenamientos.
  * Recalcular `total_protein_g_package` y `clp_per_gram_protein` exclusivamente desde `nf_ref.protein_g_per_100` con el precio y el contenido efectivo del receptor, identificando la tienda de origen. Tomar el tamaño y el número de porciones para el receptor únicamente de sus propios datos (nunca del envase donante).
* **`getNutritionRanking`:**
  * **Existencia de cruce por EAN separada de la oferta elegible:**
    * Calcular `has_exact_ean_match` (`p.ean IS NOT NULL AND EXISTS (SELECT 1 FROM products p2 WHERE p2.ean = p.ean AND p2.supermarket_id <> p.supermarket_id)`) independientemente del stock y la vigencia.
    * El filtro `comparable=1` (*"Solo con cruce exacto por EAN"*) filtra por **`has_exact_ean_match IS TRUE`**, de modo que un producto con el mismo EAN en ambas tiendas sigue apareciendo como comparable aunque una tienda esté temporalmente sin stock.
  * **Selección determinista de competidor elegible (`LEFT JOIN LATERAL`):**
    * Filtrar ofertas elegibles con el predicado común (`in_stock IS TRUE`, `price_current > 0`, `price_updated_at` y `stock_checked_at` vigentes).
    * Ordenar por **`price_current ASC, price_updated_at DESC NULLS LAST, id ASC`** (siempre el menor precio vigente gana), garantizando exactamente 1 fila por producto.
* **`getWorkerDashboard` y `getLivePipelineSnapshot`:**
  * Incluir `supermarket_name` en colas y `scrapingNow` para distinguir `scraper_lider` vs `scraper_jumbo` en `/proceso`.
  * Incluir los nuevos estados (`detail_invalid`, `detail_retry_exhausted`, `no_protein_found`, `images_unavailable`) en los contadores del embudo y en `recentCompleted`, y exponer `detail_attempts` y `detail_retry_at` en `pendingDetails`.

#### [MODIFY] `web/src/app/page.tsx`, `web/src/app/products/[id]/page.tsx`, `web/src/components/LiveStatusStrip.tsx` y `web/src/components/LivePipelineMonitor.tsx`
* `page.tsx`: deduplicar selector de categorías por `slug`; conectar el parámetro `comparable=1` (checkbox *"Solo con cruce exacto por EAN"* en el formulario de filtros hacia `getNutritionRanking`); agregar selector de tienda en "+ Agregar categoría"; mostrar badge de cruce EAN cuando `has_exact_ean_match` sea verdadero y otorgar badge de *"Más barato"* **solo cuando tanto el producto como su competidor sean ofertas elegibles**; mostrar en la columna `Estado` el estado efectivo real (`OCR OK`, `En cola OCR`, `Sin tabla`, `Sin proteína`, `Imágenes fallidas`, `Ficha inválida`, `Reintentos agotados`).
* `products/[id]/page.tsx`: renderizar tarjetas comparativas lado a lado para `exactComparisons` (diferencia CLP, `%`, *"Más barato aquí"* solo en ofertas elegibles, `$ / g proteína`, stock y enlace) y sección secundaria discreta para `candidateComparisons`. Indicar origen cuando se use nutrición de referencia por EAN. Mostrar «Reintentar ficha» (`requeueProductDetail`) cuando esté en `detail_invalid` o `detail_retry_exhausted`, y «Reintentar descargas» (`retryProductImages`) cuando esté en `images_unavailable`.
* Mostrar «Re-encolar OCR» únicamente cuando la ficha cumpla el predicado de `requeueOcr`.
* `LiveStatusStrip.tsx` y `LivePipelineMonitor.tsx`: cambiar la grilla de tarjetas de estado de workers de 3 columnas (`sm:grid-cols-3` / `md:grid-cols-3`) a `sm:grid-cols-2 lg:grid-cols-4` / `md:grid-cols-2 lg:grid-cols-4` para acomodar los 4 carriles, y reflejar los nuevos estados en las pestañas y etiquetas del monitor.

---

## Plan de Verificación

### Automated Tests (`.venv/bin/pytest tests/`)
1. **Normalización EAN y Disponibilidad JSON-LD (`tests/test_ean_matching.py`):**
   * Casos válidos, inválidos y ambiguos para `normalize_gtin` (EAN-13, UPC-A, GTIN-14). Para Líder, verificar el par documentado `00780292077754` → `7802920777542` y comprobar que `00123456789012`, `00007874201709`, los multipacks y otros SKU fuera de la lista queden sin EAN en el parser y en el backfill. En la ruta GTIN estándar, `00123456789012` se normaliza a `0123456789012`.
   * Ruta alternativa JSON-LD de Líder: disponibilidad positiva (`InStock`), negativa (`OutOfStock`) y desconocida/ausente (`None`) con asignación de `stock_observed_at` desde `page.fetched_at`.
2. **Fixtures HTML de Jumbo (`tests/test_jumbo_parsers.py`):**
   * Búsqueda Jumbo (tarjetas `[data-cnstrc-item-id]`, JSON-LD `ItemList`, paginación `data-cnstrc-num-results`).
   * PDP Jumbo sin `record` previo, enriqueciendo `record` existente sin borrar campos conocidos, y **ficha identificable (`sku` + `name`) sin `gtin`, sin `price_normal` y sin `availability`** (verifica que conserva `canonical_key` textual, deja `in_stock = None` y persiste imágenes y nutrición).
   * **Desambiguación de encabezado dual `"Por cada 100g/ml"`:** una tabla líquida de Jumbo con `"Por cada 100g/ml"` y `"Porción: 1 vaso (200 ml)"` produce `base_unit = 'ml'` (y no `'g'`), permitiendo calcular correctamente `total_protein_g_package` para un envase de `1000 ml`; si el encabezado es `"Por cada 100g/ml"` y la tabla no tiene unidad de porción verificable, `base_unit` queda en `None`.
   * Una PDP que devuelve otro SKU, un EAN en conflicto o un SKU ausente no modifica precio, historial, imágenes ni nutrición del producto reclamado, aunque el registro previo aporte un SKU.
3. **Persistencia, Migración, Vigencia, Concurrencia OCR y Unidades (`tests/test_db_migration_and_identity.py`):**
   * Migración en BD nueva y BD existente sin las nuevas columnas de identidad, vigencia, reintentos y unidad nutricional. Comprobar idempotencia, conteos del backfill, inserción con stock desconocido y que volver a ejecutar el bootstrap no restaura métricas derivadas con unidades incompatibles o desconocidas.
   * Política de conflictos EAN (`NULL -> new`, `existing -> NULL`, `existing != new`) en `upsert_listing_product` y `save_product_details`.
   * Vigencia: precio válido sin cambios actualiza `price_updated_at` a su fecha de observación; precio faltante preserva la fecha; `in_stock=None` no se convierte en `True`. Reprocesar caché o enriquecer un registro sin extraer precio/stock no renueva sus fechas; una observación antigua no reemplaza otra más reciente ni duplica historial.
   * Recálculo de `total_protein_g_package` y `clp_per_gram_protein` al cambiar `net_content_value` desde listado con el mismo precio, desde detalle sin nueva tabla nutricional, y **cuando el precio cambia entre el `claim_pending_ocr_product` y `save_ocr_result`** (verifica que el guardado OCR usa el precio vigente en PostgreSQL dentro de la misma transacción).
   * Selección de galería en OCR: una imagen con proteína utilizable y menos `keyword_hits` (ej. 5 hits) gana frente a otra imagen con más `keyword_hits` (ej. 7 hits) pero sin proteína.
   * Combinación HTML + OCR: HTML parcial sin proteína → OCR parcial preserva nutrientes HTML existentes; porciones distintas (HTML 30 g + OCR 8 g proteína por 40 g → 20 g/100 g y 6 g por porción consolidada de 30 g); bases desconocidas o incompatibles no se mezclan ni generan costos; OCR sin proteína marca `'no_protein_found'` sin bucle infinito.
   * Descarga de galería: si todas las imágenes fallan, incluso al finalizar en paralelo, el OCR pasa a `images_unavailable`. Con alguna imagen descargada, se procesa la galería disponible. El reproceso reencola las imágenes y permite completar el OCR. Incluir una galería histórica ya fallida y una ficha con OCR resuelto por HTML.
   * Reproceso OCR. Una petición directa a `requeueOcr` conserva `images_unavailable` si faltan imágenes utilizables. La acción se acepta cuando existe una imagen descargada con ruta local y se cumplen los demás requisitos. La recuperación desde `images_unavailable` funciona con «Reintentar descargas».
4. **Bloqueos, Aislamiento, Retrocompatibilidad y Ranking (`tests/test_adapters_and_lanes.py`):**
   * El cliente lanza `BlockDetectedError` y no guarda cookies ante un bloqueo en HTTP o navegador. La caché descarta las respuestas bloqueadas y permite invalidar una PDP rechazada.
   * Contratos de `LiderAdapter` y `JumboAdapter`, caché/cookies aisladas y retrocompatibilidad de `SmartScraplingClient`.
   * Cola de detalle: tras una ficha inválida, se procesa el siguiente producto. Los fallos transitorios respetan las fechas de reintento, el tercer fallo agota el trabajo (`detail_retry_exhausted`), el reproceso explícito (`requeueProductDetail`) o el descubrimiento de una nueva URL en listado limpian los intentos. Los `429` mantienen la pausa del carril sin consumir intentos por ficha.
   * En modo HTTP y navegador, simular un `503` sin SKU que llega a la cola tras agotarse los reintentos del cliente. La cola cuenta un fallo transitorio y el siguiente intento con una ficha válida acaba en `details_ok`. Los `404`/`410` no llegan al parser (ni en worker ni en CLI `--details`). Con una ficha inválida precargada en caché y una ficha válida en origen, el reproceso manual consulta el origen y guarda la ficha válida.
   * Refresco de oferta. Un producto `details_ok` cuyo listado omite el stock se refresca desde la PDP antes del vencimiento y conserva su nutrición, galería y estado OCR. Si la PDP también omite el stock, se respeta el intervalo entre consultas y el stock anterior pierde vigencia.
   * Aislamiento de categorías. Si la primera categoría falla repetidamente, se procesa una ficha pendiente y la siguiente categoría sana. La categoría fallida conserva `last_discovered_at`, espera 30 minutos y limpia el plazo tras completar un recorrido exitoso.
   * Ranking y ficha:
     * `comparable=1` incluye productos con cruce exacto por EAN aunque el competidor no tenga stock o su oferta no sea elegible, pero **no** les otorga badge de menor precio.
     * Selección determinista de oferta elegible (`price_current ASC, price_updated_at DESC NULLS LAST, id ASC`); precio reciente con stock antiguo o sin fecha queda fuera de elegibilidad.
     * Conversiones `per_100 <-> per_serving` y nutrición de referencia por EAN con bases compatibles, incompatibles (`g` vs `ml` → `NULL`) y desconocidas (`NULL` → `NULL`), sin filas duplicadas.
     * Un producto de 500 g a $2.000 sin nutrición muestra $400 por 100 g. Un producto sin contenido declarado, con cinco porciones propias de 100 ml, obtiene 500 ml como contenido efectivo. Si la unidad de la porción se desconoce, ese respaldo queda en `NULL`.
     * Con varios donantes, excluir los de la propia tienda, los incompatibles y los que no aportan proteína utilizable. Entre dos donantes compatibles con la misma fecha, elegir el menor ID y devolver una sola fila por producto.
   * Caché: conservar `fetched_at` original al leer y reprocesar respuestas; propagar fechas solo para los campos realmente extraídos de cada respuesta.

### Build Web, Docker & Manual Verification
1. Build de Next.js:
   ```bash
   cd web && npm run build
   ```
2. Build y arranque de imagen `worker` en Docker:
   ```bash
   docker compose build worker
   docker compose up -d postgres worker
   docker compose ps -a worker
   docker compose logs --tail=100 worker
   ```
   Confirmar que el worker permanece en ejecución sin reinicios, que el bootstrap termina y que se registran los cuatro carriles (`scraper_lider`, `scraper_jumbo`, `image_lane`, `ocr_lane`).
3. CLI real sobre Jumbo:
   ```bash
   .venv/bin/python jumbo_scraper.py --query "leche colun" --limit 3 --details
   ```
