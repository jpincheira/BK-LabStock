# 19. API REST

LabStock expone una API REST en `/api/` (JSON). La interfaz web usa la misma API, por lo que todo lo que
se hace en pantalla puede hacerse por API con los mismos permisos y validaciones.

## 19.1 Documentación interactiva

- Esquema OpenAPI 3: `GET /api/schema/` (requiere sesión iniciada con permisos).
- Interfaz Swagger: `/api/docs/`. Carga sus recursos desde Internet; en una red sin salida no se mostrará:
  descargue entonces `/api/schema/` y ábralo con cualquier visor OpenAPI.

## 19.2 Autenticación para integraciones (tokens)

1. Configuración → Tokens de API → **Nuevo token** (permiso `api_tokens.manage`).
2. Nombre (p. ej. «LIS Hematología»), **permisos** (solo los que la integración necesita), vencimiento opcional.
3. Copie la clave (`lsk_…`): **se muestra una sola vez**; solo se guarda su huella. Pulse **Ya la copié**.

Uso:

```bash
curl -H "Authorization: Bearer lsk_XXXXXXXX" https://inventario.bklab.test/api/stock/
```

Un token actúa con las secciones de su usuario y **únicamente** con los permisos marcados. Nunca puede
administrar usuarios, roles, configuración, secciones, respaldos ni otros tokens. Revóquelo desde la misma
pantalla. Cada uso actualiza «último uso».

## 19.3 Endpoints principales

| Método y ruta | Permiso | Uso |
|---|---|---|
| `GET /api/public-info/` | ninguno | Nombre, versión, estado del asistente |
| `GET /api/products/` | `products.view` | Catálogo. Filtros (varios valores separados por coma): `search`, `brand`, `suppliers`, `preferred_supplier`, `category` (incluye subcategorías), `subcategory`, `sections`, `storage_temperature`, `equipment`, `methodologies`, `is_active`. Escritura: `brand`, `suppliers` (lista), `preferred_supplier`, `storage_temperature`, `equipment` y `methodologies` (listas de ids), `default_location` |
| `GET/POST /api/brands/` | lectura: autenticado; escritura: `suppliers.manage` | Marcas (`search`, `suppliers`); `suppliers` en escritura; `GET /api/brands/{id}/usage/` lista sus registros asociados; eliminar solo sin asociaciones |
| `GET/POST /api/suppliers/` | `suppliers.view` / `suppliers.manage` | Proveedores (`search`, `brands`); `brands` en escritura; `POST /api/suppliers/{id}/add-brand/` con `{"brand": id}` |
| `GET/POST /api/option-items/` | `catalogs.manage` para escribir | Opciones de listas (`option_list__code=temperaturas_almacenamiento`, `equipos`, `metodologias`, `motivos_ingreso`…); acciones `usage`, `reorder` (`{"ids": [...]}`) y `move` (`{"to": "metodologias"}`) |
| `GET /api/catalog-migration/` | `products.manage` | Informe de migración 1.2.0 (`pending=true`); `PATCH` marca revisado; `summary`, `export` |
| `GET /api/stock/` | `inventory.view` | Existencias por lote y ubicación |
| `GET /api/lots/` | `inventory.view` | Lotes, estados de calidad y vencimientos |
| `GET /api/movements/` | `movements.view` | Libro de movimientos |
| `POST /api/scan/` | `consumption.create` | Interpreta un código (`{"code": "..."}`) y devuelve los lotes candidatos |
| `POST /api/consume/` | `consumption.create` | Consumo (ver abajo) |
| `GET/POST /api/receipts/` | `receipts.view` / `receipts.create` | Ingresos |
| `GET/POST /api/reception-drafts/` | `receipts.create` | Borradores de recepción por escaneo (`?status=open`, `?mine=1`) |
| `POST /api/reception-drafts/{id}/scan/` | `receipts.create` | Una lectura: `{"code": "...", "client_id": "uuid"}`; repetir el mismo `client_id` no cuenta dos veces |
| `POST /api/reception-drafts/{id}/confirm/` | `receipts.create` | Confirma: `{"confirm_key": "uuid"}`; idempotente |
| `POST /api/barcode/interpret/` | `receipts.create` | Interpreta un código sin registrar nada (GS1, GTIN, reglas propietarias, ambigüedades) |
| `GET/POST /api/product-codes/` | `products.view` / `products.manage` | Códigos de cada producto |
| `GET/POST /api/barcode-rules/` | `barcodes.manage` | Formatos propietarios; acciones `simulate`, `check`, `versions` |
| `GET /api/reception-trace/?movement=` | `movements.view` | Código original escaneado de un ingreso |
| `GET/POST /api/transfers/` | `transfers.*` | Transferencias y sus acciones |
| `GET /api/notifications/` | autenticado | Notificaciones del usuario |
| `GET/POST /api/purchase-requests/` | ver: según alcance; crear: `purchasing.request` | Solicitudes de compra. Filtros: `scope=mine\|approvals\|purchasing` (`history=1`), `status` (varios separados por coma), `section`, `requested_by`, `priority`, `supplier`, `date_from`, `date_to`, `min_amount`, `max_amount`, `search`. Al crear, `"submit": true` la envía a aprobación |
| `POST /api/purchase-requests/{id}/{acción}/` | según la acción | `submit`, `review`, `approve` (`{"items": [{"id", "approved_quantity", "reason"}], "notes"}`; sin `items` aprueba todo), `reject` (`{"reason": id, "notes"}`), `request-changes`, `cancel`, `reassign` (`from_user`, `to_user`), `duplicate`, `start-management`, `link-product`, `complete`. Siempre POST: ningún GET cambia una solicitud |
| `GET /api/purchase-requests/counters/` | autenticado | Contadores del menú: `to_approve`, `purchasing`, `corrections` |
| `GET /api/purchase-purchasable-items/` | `purchasing.manage` | Cantidades autorizadas pendientes de ordenar; las órdenes las toman con `request_lines` en `POST /api/purchase-orders/` |
| `GET/POST /api/approval-rules/` | `purchasing.configure_flows` | Reglas de aprobación; `GET/PUT /api/purchasing-settings/` opciones generales |
| `GET/PUT /api/notification-templates/` | `notifications.configure` | Plantillas; acciones `preview`, `test`, `restore`, `catalog`, `branding`; `GET /api/email-queue/` y `POST /api/email-queue/{id}/retry/` |
| `GET /api/purchase-stats/` | `purchasing.history` | Estadísticas de compras; exportación en `GET /api/reports/purchase_requests/` y `purchase_stats/` con `output=csv\|xlsx\|pdf` |
| `GET /api/labels/?lots=1,2` | `inventory.view` | PDF de etiquetas |
| `GET /api/dashboard/` | `dashboard.view` | Indicadores |
| `GET /api/organization/tree/` y demás rutas `/api/organization/…`, `/api/relocations/`, `/api/consumer-sections/`, `/api/about/` | ver 29.17 | Organización del laboratorio, traslados físicos, sección consumidora y «Acerca de» (1.7.0). `section` puede ser `null` en `/api/stock/` y `/api/movements/` (stock compartido) |
| `POST /api/samples/sessions/{id}/csv-preview/` y `csv-commit/` | `samples.store` | Importación desde el CSV del extractor (1.8.0). Campos multipart: `file`, `mapping`, `excluded`, `limit`; en 1.9.0 `selected` (lista JSON de filas del CSV; conjunto, el orden no importa) y en la respuesta `catalog`, `source_layout`, `summary.selected` y `summary.unselected`. `csv-commit` exige además `preview_id` e `idempotency_key` |
| `GET /api/samples/items/lookup/?code=` | `samples.search` | Ubicación física exacta de una muestra (módulo de muestras, 1.6.0; resto de endpoints en 28.11) |

### Consumo por API

```http
POST /api/consume/
Authorization: Bearer lsk_…
Content-Type: application/json

{"lot": 12, "location": 3, "quantity": 1, "reason": 5,
 "idempotency_key": "lis-2026-11-28-000123"}
```

- `idempotency_key`: use un valor único por operación. Si la integración reintenta la misma solicitud
  (p. ej. por un corte de red), no se descuenta dos veces.
- Respuesta `409` con `confirm: "fefo"` o `"duplicate"`: el sistema pide confirmación; reenvíe con
  `confirm_fefo: true` + `justification`, o `confirm_duplicate: true`, solo si corresponde y el token tiene el permiso.
- `400`: regla de negocio (stock insuficiente, lote vencido o bloqueado); el mensaje explica el motivo.

## 19.4 Errores

| Código | Significado |
|---|---|
| 400 | Datos inválidos o regla de negocio; `detail` explica el motivo |
| 401 | Sin autenticación o token inválido/vencido/revocado |
| 403 | Sin permiso, fuera de las secciones del usuario, o recurso no delegable a tokens |
| 404 | No existe o no es visible para el usuario |
| 409 | Requiere confirmación (FEFO, duplicado) |
| 429 | Demasiados intentos (inicio de sesión) |

Las listas son paginadas: `count`, `next`, `previous`, `results`; parámetro `page` y `page_size`.
