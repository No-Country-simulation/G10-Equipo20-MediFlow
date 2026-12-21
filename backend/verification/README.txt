Verificación de regresiones MediFlow

Ejecutar:
  docker compose --profile test run --build --rm tests

La suite usa exclusivamente db-test. Cubre extracción por rol y país,
identificaciones multilínea, datos ambiguos, recomendaciones preventivas,
urgencia actual, enrutamiento, contactos y permisos de destinos, y la cola
Slack con transporte simulado (no envía mensajes reales).

Reproducción de un documento almacenado, sin llamadas al modelo:
  docker compose run --rm --no-deps -T \
    -v "$PWD/backend/verification/replay_uploaded_document.py:/tmp/replay_document.py:ro" \
    -e PYTHONPATH=/app api python /tmp/replay_document.py UUID

El comando verifica el SHA-256 y compara el texto con el original en R2.
Con --apply completa una identificación faltante de un documento ya entregado
solo si la repetición del flujo y la evidencia del paciente son válidas.
Conserva el original, el destino, la entrega y todos los resultados previos;
añade una corrección al historial y un nuevo respaldo en R2.

Los diagnósticos operativos se conservan en reportes privados fuera del
repositorio. No publicar identificaciones, IDs de documentos, claves de
almacenamiento, nombres de pacientes ni resultados obtenidos del entorno real.

Destinos y notificaciones:
- Migraciones 0013 y 0014: webhook por destino y destino de cada aviso en
  la cola Slack. Los emails fueron eliminados de la base, API y formulario.
- /destinations/:code/edit abre el formulario completo.
- GET /destinations/:code requiere DESTINATIONS_MANAGE y no permite caché.
  Las listas y los resultados de documentos no exponen el webhook.
- Al confirmar ENTREGADO / DELIVERED_LOCAL se inserta un aviso DELIVERED en
  la misma transacción. Se cubren procesamiento, recuperación y revisión.
- La restricción documento/nivel evita duplicar registros de entrega al
  repetir la programación. El worker usa el webhook vigente del destino.
- Las alertas urgentes y críticas usan el webhook urgente. Los avisos de
  entrega y revisión usan el webhook específico guardado en cada destino.
  El webhook principal completa únicamente las bandejas sin uno específico.
- La migración 0015 restablece emails por destino y añade una cola SMTP opcional.
  Configuración SMTP, dentro de Variables de Configuración, guarda servidor,
  puerto, seguridad STARTTLS/SSL, usuario, contraseña y remitente. El envío
  permanece desactivado por defecto y requiere activación explícita.
  La contraseña nunca se devuelve en las respuestas de configuración.
  test_email_notifications.py cubre destinatarios, permisos, configuración,
  activación, deduplicación, transporte simulado, errores y reintentos.

Pruebas reales para Colombia (tres archivos):
- fixtures/01_imagenes_escaneado.pdf: PDF sin capa de texto; requiere OCR.
  Informe de resonancia de rodilla -> DIAGNOSTICO_IMAGENES / ENTREGADO.
- fixtures/02_urgencias_ocr.png: imagen; requiere OCR. Orden de laboratorio
  con prioridad explícita urgente -> COLA_URGENCIAS_MEDICAS / ENTREGADO.
- fixtures/03_revision_humana.pdf: texto digital. Fórmula sin frecuencia
  de administración -> REVISION_HUMANA / EN_REVISION_HUMANA.
Los datos personales de estos archivos son sintéticos. No tienen datos reales.

Asociar los webhooks del .env (comando administrativo explícito):
  docker compose run --rm --no-deps -T \
    -v "$PWD/backend/verification:/verification:ro" -e PYTHONPATH=/app \
    api python /verification/configure_slack_inboxes.py
Este comando configura Urgencias con SLACK_WEBHOOK_URL_URGENTE y completa
las bandejas sin webhook con SLACK_WEBHOOK_URL. Conserva los webhooks
específicos guardados por destino y asigna IMAGING_REPORT/ANY a Imágenes.
No se ejecuta al iniciar: las ediciones posteriores desde la interfaz persisten.

Ejecutar las tres pruebas reales (envía mensajes reales a Slack):
  docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" \
    -v "$PWD/backend/verification:/verification" -e PYTHONPATH=/app \
    api python /verification/run_colombia_acceptance.py \
    /verification/fixtures /verification/results/colombia-live.json
Comprueba país CO, OCR, identificación del paciente, campos, prioridad, destino,
estado, visibilidad en la bandeja, avisos SENT y originales/respaldo en R2.
Los ID se guardan en el reporte y se reutilizan al repetir el comando.
Para nuevas cargas intencionales se debe indicar un archivo de reporte nuevo.

Escenarios de prioridad (rutina, urgencia y ambigüedad):
- generate_priority_scenarios.py genera en fixtures/escenarios/ dos órdenes
  completas, con datos sintéticos. Una declara Prioridad: Urgente y otra
  Prioridad: Pendiente de confirmación. La segunda debe llegar a revisión
  por PRIORITY_AMBIGUOUS, sin depender de campos clínicos faltantes.
- run_colombia_acceptance.py admite --base-url https://IP_PUBLICA para probar
  el acceso público y --manifest /ruta/manifest.json para otros documentos.
- El manifiesto es una lista de objetos con filename, destination, status,
  kind, identity, ocr (opcional), ambiguous (opcional) y required_issues
  (opcional). Conservar identidades y documentos del entorno en rutas privadas.
- La lectura digital acepta una o varias páginas; comprueba que todas tengan
  embedded_text y que no se hayan consumido llamadas OCR.
- Se mantienen las comprobaciones de evidencia, identidad, prioridad,
  enrutamiento, bandejas, originales y respaldos de R2 y avisos Slack.

Resolución humana de prioridad:
- La interfaz, las listas, los filtros y los indicadores presentan AMBIGUOUS
  como "Pendiente de confirmar"; no lo suman a rutina aunque el valor interno
  inicial de la extracción sea ROUTINE.
- La revisión admite priority_resolution con level (ROUTINE/URGENT/CRITICAL)
  y justification (al menos 10 caracteres, sin espacios de relleno).
- APPROVE puede confirmar prioridad sin cambiar lectura ni campos. CORRECT
  puede cambiar solo la prioridad o acompañarla de correcciones de datos.
- Un caso con prioridad ambigua exige selección explícita; las demás
  incidencias de campos/evidencia deben resolverse igualmente antes de entregar.
- Se conserva el original y la transcripción. La prioridad pasa a tener origen
  HUMAN_REVIEW, con usuario autenticado, fecha y justificación. La auditoría
  conserva el resultado anterior y la decisión de prioridad por separado.
- Rutina sigue las reglas por tipo/especialidad; urgente o crítica van a
  Urgencias. Las notificaciones distinguen una decisión humana del texto fuente.
- test_human_priority.py cubre las tres decisiones, aprobación/corrección,
  permisos, motivos inválidos, intento de falsear revisor, incidencias pendientes,
  auditoría, filtros y notificaciones. verify_human_priority_ui.py verifica la
  selección obligatoria y una resolución real sobre una copia sintética.

Errores de extracción y asistencia de corrección:
- La validación sigue exigiendo un valor literal y contiguo; no acepta resúmenes
  ni concatena fragmentos para aprobar instrucciones de medicamentos.
- ValidationIssue incorpora dato, grupo, valor, evidencia, explicación y acción
  sugerida. Los resultados antiguos reciben esta ayuda al consultarlos, sin
  alterar el resultado almacenado ni su historial.
- Para campos narrativos y frecuencia se ofrece una copia literal de la cita
  solo cuando esa cita se verifica en el contenido. Requiere acción del revisor.
- La cantidad a entregar tiene campo medication_quantity y proyección propia;
  una cantidad explícitamente etiquetada no se acepta como tiempo de tratamiento.
- Los fallos de revisión conservan detail para compatibilidad y devuelven
  validation con los errores actualizados. El formulario conserva las ediciones.
- test_validation_guidance.py cubre resúmenes, condiciones completas, unidades,
  cantidades/duraciones, citas no verificadas, compatibilidad de resultados
  antiguos, errores estructurados y corrección auditada sin cambiar el original.
- verify_medication_correction_ui.py prueba una copia controlada en Chromium:
  localiza el dato, copia su cita, muestra los errores que quedan, reclasifica
  cantidad y entrega el documento. No usar sobre un caso pendiente del usuario.

Diseño de los avisos Slack:
- Block Kit con título, archivo original, bandeja, estado, prioridad, país,
  tipo documental, ID, hora UTC y botón para abrir el documento.
- La revisión muestra motivos legibles; la alerta inicial de urgencia indica
  que el procesamiento sigue en curso, sin anticipar la entrega.
- <!channel> es la mención explícita de Slack para todos los miembros del
  canal. Los nombres de archivo se muestran como texto literal para evitar
  menciones o formato involuntarios procedentes del documento.
- Los reportes generados en results/ son privados y están excluidos de Git
  y del contexto de construcción de Docker. Se descargan y comparan originales
  y respaldos JSON sin publicar las rutas internas ni los resultados reales.
