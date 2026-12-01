# 17. Monitorización y mantenimiento preventivo

## 17.1 Cómo supervisar

| Qué | Cómo (terminal de Linux o PowerShell, carpeta del programa) | Valor normal |
|---|---|---|
| Estado general | `./scripts/healthcheck.sh` / `.\scripts\healthcheck.ps1` | «Diagnóstico: sin problemas.» |
| Contenedores | `docker compose ps` | 5 servicios *running*; db, redis y backend *healthy* |
| CPU y RAM | `docker stats --no-stream` | Backend < 1 GB; CPU baja en reposo |
| Disco | `df -h` (Linux) / diagnóstico | > 20 % libre |
| Tamaño de la base | diagnóstico («tamaño de la base de datos») | Crecimiento lento y estable |
| Errores | `docker compose logs --since 24h backend worker \| grep -i error` | Sin errores repetidos |
| Tareas programadas | `docker compose logs --since 2h worker` | La tarea de alertas se ejecuta cada hora; respaldo diario |
| Respaldos | Configuración → Respaldos; diagnóstico | Uno por día, estado OK |
| Certificados HTTPS | diagnóstico (modo `files` avisa 30 días antes); `internal` se renueva solo | Vigentes |
| Accesos fallidos | diagnóstico (últimas 24 h); Auditoría | Pocos; sin picos |
| Integridad de datos | Informe *Inventario actual* vs. conteos físicos | Sin diferencias inexplicadas |
| Dependencias | `docs/CAMBIOS.md` de cada versión | Actualizar al menos 2 veces al año |

## 17.2 Lista de mantenimiento

**Diario (5 minutos)**
- [ ] Notificaciones atendidas (vencidos, stock bajo, lotes bloqueados).
- [ ] Respaldo de la noche en estado OK.

**Semanal**
- [ ] `healthcheck` sin problemas.
- [ ] Copia de `backups/` fuera del servidor realizada y legible.
- [ ] Revisión de Auditoría: accesos fallidos, cambios de permisos y de configuración.
- [ ] Revisión de reactivos abiertos por vencer.

**Mensual**
- [ ] Inventario físico cíclico de al menos una sección.
- [ ] Espacio en disco y tamaño de respaldos.
- [ ] Usuarios: desactivar a quienes ya no trabajan en el laboratorio; revisar roles.
- [ ] `docker image prune` para liberar imágenes antiguas (no afecta datos).

**Semestral**
- [ ] Prueba de recuperación en otro equipo ([14 §14.7](14_RESPALDOS_Y_RESTAURACION.md#147-prueba-de-recuperación-cada-6-meses)).
- [ ] Revisar notas de versión y actualizar ([15](15_ACTUALIZACIONES.md)).

**Anual**
- [ ] Inventario físico completo.
- [ ] Revisión del protocolo de validación tras cambios relevantes ([18](18_VALIDACION_FUNCIONAL.md)).
- [ ] Renovación de certificados propios (modo `files`); revisión de la autoridad interna (vence a 10 años).
- [ ] Revisión de hardware, UPS y del plan de continuidad.
