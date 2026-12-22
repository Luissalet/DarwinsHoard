# Darwin's Hoard

## Almacenamiento opcional en Mopple

Darwin usa una base local por defecto. También puede guardar todas las tablas
en Mopple y ejecutar las consultas en memoria. El resumen muestra la revisión
guardada y si el índice está al día. El índice se actualiza por separado.

Detén Darwin y las actualizaciones, guarda una copia de ambas carpetas de datos
y abre una vez el almacén actualizado de Mopple. Desde Darwin ejecuta
`python -m darwin_hoard.workspace DATOS_DARWIN --activate DATOS_MOPPLE`.
El archivo original queda intacto. Conserva `darwin.mopple.json` en el perfil.
Si el almacén falta, Darwin rechaza la apertura. Usa un solo proceso de escritura.

Para recuperar una copia local con los cambios más recientes, detén Darwin,
crea una carpeta vacía y ejecuta
`python -m darwin_hoard.workspace DATOS_DARWIN --export CARPETA_NUEVA/darwin.db`.
Puedes abrir esa carpeta como perfil local independiente. La exportación
mantiene la fuente de actualización de Mopple en el almacén central.

Aplicación local que guarda cada hallazgo que pueda mejorar Faustus o uno de los Hoards (un repositorio de GitHub, un artículo, un paper, un reel, una idea suelta) junto con su fuente, las propuestas hechas para cada app, lo entregado y el árbol de capacidades de toda la familia.

Al pegar un enlace de Gittrend (`gittrend.io/repo/autor/proyecto`) o leerlo en una captura, Darwin lo reúne con la ficha de GitHub y conserva el mensaje original. Si el nombre aparece cortado, el OCR solo lo completa cuando existe una única coincidencia.

En **Historial → Recoger entrega**, indica el número de la tarea paralela si otro equipo completó una mejora. Darwin comprueba que esté cerrada, revisada y en la rama principal. Conserva la tarea original y permite registrar la prueba de cada entrega por separado.

[Read in English](README.md)

## Qué es

Antes de gastar tiempo en un enlace, Darwin responde a dos preguntas: *¿esto ya lo hemos visto y qué pasó con ello?* y *¿qué app ya hace esto?* Un hallazgo se sigue desde su captura hasta su evidencia:

captura → fuente → idea → propuesta (idea × app) → entrega (propuesta × repositorio/commit/tarea) → evidencia.

Los ejes de estado se mantienen separados y nunca se funden en una sola marca:

- propuesta: `pendiente`, `investigando`, `debatida`, `aceptada`, `aplazada`, `descartada`, `cubierta`;
- implementación por entrega: `sin_implementar`, `parcial`, `integrada`, `sustituida`;
- verificación por entrega: `documentada`, `probada`, `recomprobar`, `desconocida`;
- operación por nodo del árbol: `disponible`, `detenida`, `desconocida`.

Lo que declara un documento o una persona se guarda tal cual; las comprobaciones añaden evidencia al lado sin sobrescribirlo. Cada cambio de estado conserva el valor anterior en un historial.

Forma parte de la familia Hoard (copiloto de Faustus, ventana del Hoard Hub, puente MCP). El id de la app es `darwin`. La página sigue el idioma del navegador o el que se elija en la lista lateral (español o inglés); algunos avisos que llegan del servidor están solo en español.
- Abrir por URI: el manifiesto declara `x-family.open`, así que el hub abre un hallazgo (`/?open=<id>#history`) y, con `?item=<tipo>:<id>`, una aparición, idea, propuesta o entrega en la ficha de su hallazgo y una carencia en **Carencias**, marcadas (`GET /api/locate/<tipo>/<id>` encuentra el hallazgo).

## Qué hace

**Decidir.** La primera pantalla enseña lo que espera respuesta, de uno en uno y con lo que hace falta para darla: qué es, para qué app se propone y por qué, qué carencia cubriría, qué app hace ya algo parecido, qué se comentó y, con el Hub en marcha, lo que sabe el resto de la familia. Cinco respuestas, cada una con su tecla: adelante (`1`), que lo estudie esta noche (`2`), más tarde (`3`, vuelve en un mes), ya se hace (`4`) y no interesa (`5`), con un motivo si se quiere. `Ctrl+Z` deshace la última entera, salvo en las apps donde ya había trabajo hecho. «Que lo estudie esta noche» deja además el encargo al turno de noche del Hub, que devuelve lo que encuentre como propuesta en el descubrimiento. Si no está claro para qué app es, eso es lo que averigua la noche, y el descubrimiento vuelve al día siguiente. Deshacer la decisión quita también el encargo. Sin el Hub, la decisión se guarda y la página dice que no se ha podido encargar.

**Cambios que propone un agente.** Un agente puede dejar en espera sus cambios en un descubrimiento (título, resumen, nota, una app y su motivo) o en una carencia, en vez de escribirlos. Se ven en su sitio, en Decidir y en la ficha, y cada uno se conserva, se descarta o se deshace por separado. Lo que un agente añade por su cuenta (un descubrimiento, una carencia) también se puede deshacer, salvo que haya llegado además por otro sitio o ya tenga trabajo detrás.

**Compartido con las demás apps.** Los descubrimientos, las carencias, las ideas y los trajes son cosas de la familia: se ven con `Espacio`, se arrastran a la bandeja, se mandan a otra app y se reciben de otra. `Ctrl+K` abre la paleta de la familia, con las órdenes de Darwin dentro.

**Hallazgos**
- **Historial de Git reescrito**. En Recoger entrega, activa la recuperación para una tarea cerrada y revisada si ya no existen los commits originales del destino. Cada uno necesita una correspondencia única del mapa de Git. Si el commit resultante está fuera de la rama principal, deben coincidir las rutas, los modos y las huellas de los archivos antes y después. Se conservan todos los identificadores y la entrega queda por probar.
- **Resultado de la prueba**. En Propuestas, filtra las entregas integradas o parciales por su última comprobación. «Repetir» indica que la comprobación dejó de ser vigente o se pidió otra. Cambiar el alcance de una entrega probada exige volver a comprobarla. «Probada sin detalle» conserva una marca anterior sin ensayo registrado. Cada cifra cuenta propuestas distintas. Una misma propuesta puede tener entregas con resultados diferentes. Pulsa el número para ver la prueba.
- **Seguimiento**. En Historial, filtra por revisión, decisión previa o trabajo pendiente de decidir, implementar o verificar. Guarda la conclusión y su evidencia en la ficha. Las nuevas apariciones vuelven a revisión. **Vuelve a aparecer** reúne lo que se dio por cubierto, descartado o entregado y después ha vuelto a llegar: la ficha enseña la fecha de la decisión y lo recibido desde entonces, y permite reabrir la propuesta o mantener la decisión. Si una conclusión nombra una app que no tiene propuesta, la ficha ofrece crearla y `darwin_review_routes` las lista todas. Propuestas muestra por defecto las vigentes. Filtra por aplicación y próximo paso para separar decisiones, implementación, pruebas pendientes y aplazamientos. Los contadores se actualizan con la búsqueda y cada número de entrega abre su evidencia. El estado original se conserva. En la ficha, Recoger entrega registra el alcance y los cambios de una tarea vinculada ya cerrada. Si queda pendiente el cierre, activa la comprobación de la rama principal. Exige una revisión aprobada vigente y todos sus commits en la rama principal local de un único repositorio registrado que coincida con el espacio. Si falta `main`, se admite `master` cuando sigue a `origin/master` y las referencias locales de origen lo confirman. El recibo conserva la revisión, la rama, el commit y la situación al recoger. La tarea sigue abierta. La prueba funcional se acredita por separado. Desmarca Solo vigentes para recuperar también las entradas genéricas del radar sustituidas por propuestas por aplicación o por una revisión sin actuación.
- **Seguimiento importado**. Una cabecera como `Galton: …` en la columna de resultado identifica la aplicación. La importación nunca cambia el estado, el motivo, el destino ni los enlaces a tareas de una propuesta que ya tiene decisión; solo una tarea que nombra la propuesta (`Darwin <id>`) puede seguir enlazándose. Un hallazgo que ya tiene propuestas por app no recibe otra sin destino. Cuando hay varios destinos, una tarea sin destino o una entrega sin commits, consulta el informe de importación y la captura. Verifica qué tarea corresponde a cada propuesta antes de recoger su entrega. Un número de tarea por sí solo no acredita una integración.
- **Tareas compartidas**. Cada entrega muestra las otras propuestas para esa tarea y repositorio. Confirma cuál probaste. **Retirar atribución** conserva la evidencia y deja de contar el vínculo erróneo. Al retirar la última entrega activa de una tarea del seguimiento, puedes marcar otra casilla para quitar también su enlace de la propuesta. Restaurar la misma entrega recupera el enlace si sigue libre. Puedes restaurarlo y volver a probar. Si cambió la referencia, una entrega integrada se recupera como parcial. Una tarea sin implementar se restaura siempre sin implementar. La importación del Ágora reconoce listas explícitas del radar e ignora los rangos, las fechas y los nombres compuestos de agentes. Conserva las decisiones de cobertura, descarte o aplazamiento y respeta los enlaces retirados. Para quitar una tarea importada sin entregas, marca su casilla y elige cubierta, descartada o aplazada con un motivo.
- **Pruebas funcionales**. Abre una entrega parcial o integrada y pulsa **Registrar prueba**. Anota el escenario, dónde lo probaste, qué ocurrió y una referencia opcional. **Superada** marca la entrega como probada. **Fallida** y **Bloqueada** piden volver a comprobarla. El alcance parcial se conserva. Si otra persona cambia la entrega, revisa su nueva versión antes de guardar. La ficha conserva las pruebas y las notas previas. La referencia es solo texto.
- **Continuar entrega**. Abre la última entrega parcial y escribe el número de la tarea siguiente y qué añade. La tarea debe citar `hoard://darwin/proposal/ID` en su origen, descripción o resultado. Darwin comprueba que la revisión corresponde a commits posteriores del mismo repositorio en la rama principal. La entrega original conserva sus pruebas. Comprueba la nueva por separado.
- **Entregas de tareas**. En la ficha del hallazgo, abre **Recoger entrega** en la propuesta e indica el alcance. Las mismas reglas se aplican a `darwin_collect_delivery` por MCP y `POST /api/ui/call`, y a las tareas cerradas al importar el Ágora. Una tarea puede declarar varios repositorios en `repositories`, en `commits_by_repo` o en un solo campo como `Hoard Hub + Faustus`. Sin `commits_by_repo`, Darwin busca cada commit en su propio repositorio local (también mediante el mapa de una reescritura del historial) y guarda el reparto en la entrega. Darwin recoge solo el grupo del destino. Si hay varios commits, comprueba que cada uno existe en su repositorio local o en el repositorio que aloja una app integrada en otra. Los nombres con posesivo conservan su propia s final (`Borges's Hoard`). Los casos ambiguos quedan pendientes con el motivo en el formulario o el informe de importación (`skipped`). Si la tarea enlazada no sirve como recibo (sin repositorio, cierre no recuperable), la entrega puede venir de una tarea posterior cerrada que nombre la propuesta o de commits en la rama principal del repositorio; el historial guarda el recibo inválido y el motivo. La clave histórica usa el último hash de la tarea. Consulta `repo` y `commit_sha` para conocer la atribución.
- **Comprobar el recibo**. `darwin_verify_deliveries` verifica todo el grupo en su repositorio. Los commits de otra app y los comentarios de cierre no suplen los que faltan. Al comprobar o corregir un commit se conservan el alcance parcial y el nivel de prueba funcional. Volver a recoger la entrega respeta las correcciones anteriores.
- **Historial**: hallazgos filtrables por texto, `owner/repo`, URL o número de radar, estado, app, origen y marca 📌, en varios órdenes. Cada uno abre su genealogía con apariciones (incluidos fichero y línea cuando constan), propuestas por app con su historial, entregas con commits y las pruebas de integración registradas.
- Caja **Añadir**: acepta una URL, `owner/repo` o texto libre y devuelve el registro existente si lo hay. Las fuentes se deduplican por clave canónica (`repo:owner/name`, `url:` canónica sin parámetros de seguimiento, o `idea:<hash>`).
- Filtros guardados, reutilizables por nombre desde la lista y por los agentes.
- **Puntuación**: cada hallazgo abierto recibe una nota de 0 a 100 con sus motivos (coincide con una carencia abierta, reaparece, estrellas, licencia permisiva, reciente, repositorio concreto). Los hallazgos ya decididos puntúan 0.
- **¿Ya lo cubre alguna app?**: compara las palabras del hallazgo (con alias español-inglés) con el árbol de capacidades y indica *ya cubierto*, *cubierto en parte*, *nadie lo hace* o *sin datos para comparar*.
- Cada propuesta puede tener su propio hilo de debate en el Ágora con notas. **Proponer apps (IA)** revisa hallazgos sin propuesta, registra el resultado del triaje (que puede marcar un hallazgo como ruido) y crea una propuesta pendiente cuando el modelo de la familia encuentra una aportación útil para una app.
- **Propuestas**: todas las propuestas en una lista, filtrable por estado, app, origen y palabras, con cambio de estado desde la fila.
- **Novedades**: hallazgos nuevos, cambios de estado y entregas desde la última marca guardada, o del último día, semana o mes. **Marcar como visto** actualiza la marca.

**Preguntas e investigación**
- En **Investigaciones → Herramientas para agentes**, pulsa **Consultar catálogo** para comparar [Best of Agent Harnesses](https://github.com/RyanAlberts/best-of-Agent-Harnesses) con el historial. Filtra por repositorio o categoría. **Sin ficha** incluye cualquier proyecto ausente del historial y **Novedades** solo los incorporados desde la primera lectura que siguen sin ficha. Los proyectos archivados se excluyen. **Guardar** registra una fuente con su procedencia sin abrir propuestas ni alterar decisiones.
- **Actualizar cada semana** es opcional. Con Darwin en marcha, la siguiente lectura se realiza al cumplirse siete días desde la última consulta válida. Si una consulta falla se mantiene la lista anterior y se espera al menos una hora para reintentar en segundo plano. La lectura local está en `GET /api/radar/harnesses`. Por MCP usa `darwin_harness_catalog`, `darwin_harness_refresh`, `darwin_harness_weekly` y `darwin_harness_save`.
- **Pregunta a Darwin**: pide al modelo de la familia que responda en lenguaje natural a partir del árbol, los hallazgos y las carencias, citando los hallazgos por número y nombrando las apps pertinentes. Los registros encontrados también se muestran si el modelo no puede responder.
- **Investigaciones**: un radar por carencias ordena las carencias abiertas según cuánto ayudaría una búsqueda y genera consultas de GitHub y web para cada una. Puede ejecutar la búsqueda en GitHub, incluir una búsqueda web sin clave y guardar los resultados nuevos si se elige. La búsqueda web usa `ddgs` cuando está disponible y recurre a la búsqueda HTML si falla.
- **Preguntas guardadas**: mientras está en marcha, Darwin comprueba las preguntas activas contra sus registros cada cuatro horas por defecto. La primera comprobación fija el punto de partida. Las siguientes muestran hallazgos nuevos, cambios de estado y apps nuevas, y envían un aviso cuando está habilitado y el Hub está disponible.
- **Skills que mejoran los repos implantados**: en **Investigaciones**, consulta los vínculos entre entregas y skills y las sugerencias, lee la skill publicada y documenta o retira un vínculo con su aportación. Véase [Vínculos con skills](docs/SKILL-IMPACTS.md).

**Hipótesis de trabajo**
- Una hipótesis nace de un descubrimiento con su evidencia citada, de una cita existente (como alternativa) o de pasajes citados que llegan de otra app. El índice busca por texto y estado, filtra las que tienen pasos pendientes y abre la nota de trabajo de cada una.
- Cada hipótesis tiene pasos editables en el sitio, con resultado por paso. El progreso de las tareas enlazadas se sincroniza con los pasos, un paso se puede enviar al Ágora y un paso tiene dirección propia que se comparte.
- Las revisiones conservan la evidencia anterior. Se comparan con su predecesora o con revisiones anteriores, guardan sus propias notas y llevan el historial de evaluaciones de un caso a otro.
- Casos: una hipótesis se adjunta a un expediente de casos, recupera el recibo si la respuesta se pierde y muestra los veredictos con sus pasajes verificados. Las pruebas de un caso se reutilizan en una revisión y los veredictos se renuevan juntos por caso.
- Las hipótesis que comparten pasajes o evidencia se comparan entre sí. La evidencia y los resultados se copian como Markdown.
- Las hipótesis, sus revisiones y sus resultados se publican en la memoria central con su dirección propia.

**Descubrimientos en la familia**
- Notas de trabajo, título y resumen editables, fijados y ficha copiable en Markdown con sus referencias de la familia.
- Desde un descubrimiento se busca en la familia, se guardan referencias y se envían sus fuentes web a la biblioteca de lectura. Una propuesta crea tareas de ejecución y muestra su estado.
- La portada reanuda el último descubrimiento o varios a la vez y abre la búsqueda de la familia. La captura rápida se rellena desde direcciones de la familia.

**Árbol de capacidades y carencias**
- **Árbol**: Faustus > Hoard Hub > Hoards > módulos absorbidos > capacidades > las herramientas que Faustus ve de verdad, con evidencia (*declarada* desde un manifiesto, *viva* desde el catálogo de herramientas de Faustus) y estado. La búsqueda «¿Quién hace…?» responde qué apps ya cubren algo; las descripciones que niegan una función nunca cuentan como coincidencia.
- **Carencias**: registra qué falta y qué lo haría posible. Las importaciones de `OBJETIVOS.md` son idempotentes y pueden cerrar las carencias importadas cuyo elemento desaparece. Los registros largos usan una heurística de señales y, cuando está habilitado y disponible, el modelo de la familia para clasificar entradas candidatas.
- **Conciliación de carencias**: las carencias que coinciden con una capacidad respaldada por pruebas se muestran aparte como *posiblemente obsoletas*, fuera del recuento de abiertas. Una persona puede confirmar que la carencia está obsoleta o descartar la coincidencia.

**Trajes**
Un traje es una configuración de trabajo reutilizable para un tipo de encargo: objetivo, entradas, conceptos del dominio, operaciones, vistas, criterios de aceptación, receta y puntos que requieren el criterio de un modelo. Cada operación apunta a un nodo del árbol (`capability_key`); una operación sin clave es una capacidad que aún no existe y dice por qué. El estado se calcula en cada lectura:

| Estado | Significado |
|---|---|
| `proposed` | ninguna operación requerida está respaldada |
| `partial` | algunas operaciones requeridas están respaldadas |
| `backed` | todas las operaciones requeridas apuntan a un nodo existente marcado como implementado con evidencia |
| `evaluated` | se importó una evaluación exportada por Pygmalion's Hoard (`pygmalion-suit-eval/1`); el estado de respaldo de ese momento se guarda al lado |

Las importaciones de evaluaciones admiten JSON de hasta 4 MiB. Si se supera el límite por HTTP o mediante la herramienta de agente, Darwin devuelve `evaluation_too_large` (HTTP 413).

Un nodo cuenta como respaldado solo tras `darwin_capability_mark` con al menos un enlace de evidencia (un `commit`, un `test` como `fichero::nombre`, o una ruta `qa_file`). Marcar sin evidencia se rechaza, desmarcar quita la prueba, y ambas cosas quedan en el historial. Se siembra una vez un conjunto inicial de seis trajes.

**Entregas**
- **Comprobar entregas** consulta el historial local de Git sin hacer fetch y registra la prueba usada: el commit declarado está en la rama principal (`direct`), en la rama principal de otro repositorio local (`other_repository`), figura en un trailer de cherry-pick o tiene un equivalente en la rama principal (mismo `git patch-id` o mismo asunto y fecha de autor). Si las comprobaciones locales no acreditan la integración, Darwin puede usar la tarea de Ágora de la entrega para localizar y comprobar el commit integrado. El código incorporado a otro repositorio sin su historial puede figurar como `imported`. `not_in_main` indica que un commit está fuera de la rama principal o que la tarea se cerró sin integrar. Si el resultado es `unknown`, Darwin indica el motivo.
- **Mapa de repositorios**: asocia repositorios renombrados, la antigua carpeta paraguas, espacios de trabajo de Ágora y apps integradas en otra como subcarpeta. Tus propios alias (nombre antiguo → repositorio, subcarpeta o buscar en todos) prevalecen sobre los integrados.
- Una entrega se puede corregir (repositorio, commit, tarea de Ágora); la declaración anterior se conserva y la entrega se vuelve a comprobar al instante.

**Captura y lectura**
- **Bandeja** conserva las capturas que aún no tienen fuente y permite convertirlas en hallazgos. **Leer capturas (OCR)** se ejecuta a petición, y en segundo plano tras una sincronización del chat que haya guardado mensajes nuevos. Extrae URL y comprueba los nombres de repositorios de GitHub. Si hay una sola coincidencia, corrige nombres incompletos o mal leídos. Un nombre detectado por sí solo requiere confirmación. Si GitHub no responde, una URL explícita de repositorio puede conservarse como no verificada. Si Kafka no está disponible, Darwin pide al Hub que lo arranque y puede recurrir al modelo de visión de la familia. Marcar un hallazgo como corrección traslada sus capturas, propuestas y entregas al hallazgo correcto.
- **Cuentas para leer posts**: conecta X, Instagram, Threads, TikTok, Reddit, Facebook o YouTube desde la ventana de inicio de sesión de Links. Introduce la contraseña directamente en esa ventana. Darwin solo pasa a Links el sitio y la acción de inicio de sesión. **Leer posts** convierte las publicaciones compatibles en capturas con título y resumen. Para los reels y otros vídeos compatibles de Instagram y los vídeos de TikTok, Darwin también pide un análisis del vídeo a Links y usa la ficha resultante como resumen del hallazgo cuando está disponible.

**En Faustus**
- Una tarjeta de Darwin en el resumen de cada proyecto de Faustus muestra hallazgos abiertos, propuestas por estado, carencias y novedades del Hoard del que trata el proyecto. Los proyectos de toda la familia también muestran las próximas búsquedas del radar. Faustus sirve `GET /api/hoard/darwin/panel` a través del Hub. Darwin sirve `GET /api/panel` y ofrece una vista integrable en `/?embed=panel&space=…&project=…`.
- **Brain de Faustus**: Darwin escribe notas Markdown enlazadas en `Notes/Darwin/` (un índice, una nota por app con lo propuesto, entregado y pendiente, una nota por hallazgo vivo) cada pocas horas y con `darwin_brain_export`. Solo se reescriben o borran las notas marcadas `generated_by: darwins-hoard`.
- **Resumen**: recuentos, hallazgos por estado, apps con más propuestas, orígenes, entregas (declaradas y comprobadas en la rama principal), estado de la sincronización del chat e importaciones con el hash de cada fichero.

## De dónde vienen los datos

| Origen | Cómo |
|---|---|
| Ficheros del radar | `RADAR_GITTREND.md`, `IMPLEMENTACION_RADAR.md`, `GUIA_IMPLEMENTACION.md` (carpeta configurada en ajustes) y las entradas exportadas a `radar-ideas.md`. Idempotente; una línea editada pasa a ser una segunda aparición. |
| Ágora | Las tareas que citan un número de radar ya registrado en Darwin se convierten en propuestas para la app del espacio. Un título con `(Darwin N)` puede enlazar una propuesta existente por id. Las tareas completadas con commits añaden entregas declaradas. |
| WhatsApp | Importación de solo lectura mediante el puente de WhatsApp de Faustus, página a página con cursor. Darwin lee el historial que conserva el puente y puede pedir a Faustus que lo arranque si está parado. Si el Hub ha movido Faustus a una Spark, las llamadas lo siguen. Cada respuesta con cita se guarda con el mensaje citado y se enlaza a los mismos hallazgos. Las respuestas de la cuenta conectada aparecen con el remitente, se pueden filtrar, influyen en la puntuación y, cuando existen, son el contexto principal del triaje. En **Resumen** se configuran por separado el nombre para la autoría y la cuenta de WhatsApp y se indica cuánto tiempo lleva el chat seleccionado sin sincronizar. Darwin se pone al día al arrancar y envía las capturas a la bandeja para el OCR. |
| Links' Hoard | Cada pocas horas y con `darwin_import_links`: los enlaces con la etiqueta `darwin` y todos los repositorios de GitHub guardados allí. |
| Otras apps y agentes | `darwin_ingest` y `darwin_add`. |
| Árbol de capacidades | `/api/apps` del Hub y `/api/tools/catalog` y `/api/tools/footprint` de Faustus. Si el Hub no está disponible, los manifiestos locales `faustus-plugin.json` aportan el árbol declarado. |

## Cómo arrancarlo

Windows:

```powershell
git clone https://github.com/Luissalet/DarwinsHoard.git
cd DarwinsHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m darwin_hoard   # http://127.0.0.1:5233
```

Linux y macOS:

```sh
git clone https://github.com/Luissalet/DarwinsHoard.git
cd DarwinsHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m darwin_hoard   # http://127.0.0.1:5233
```

Arráncalo desde el Hoard Hub o ejecuta `python -m darwin_hoard` tras instalar las dependencias de `requirements.txt`. Requiere Python 3.11 o posterior. En Windows, **Iniciar Darwin's Hoard.cmd** crea el entorno y las instala la primera vez. Hoard Link va incluido en `darwin_hoard/hoard_link`.

El iniciador independiente usa `http://127.0.0.1:5233` como dirección preferida y deja el navegador cerrado por defecto. Puedes abrirlo con `--browser` o impedir que se abra con `--no-browser` o `HOARD_NO_BROWSER=1`. `--host` indica la dirección de escucha. `--port` y `--data-dir` prevalecen sobre `DARWIN_PORT` y `DARWIN_DATA_DIR`. Usa `PORT_STRICT=1` para exigir el puerto indicado. Por defecto, `data/` contiene `darwin.db` (SQLite) y `settings.json` con los orígenes del radar, la URL de Faustus, el chat, los intervalos de refresco y la exportación al Brain.

Usa `DARWIN_HUB_URL` para las consultas de Darwin al Hub y `HOARD_HUB_URL` para averiguar dónde se ejecuta Faustus. `DARWIN_HOARDS_ROOT` y `DARWIN_FAUSTUS_DIR` cambian las carpetas desde las que se leen los manifiestos o ficheros de los repositorios. `DARWIN_ALLOWED_HOSTS` añade hosts HTTP permitidos.

## Conexión con Faustus y el Hub

El manifiesto del plugin es `faustus-plugin.json`. El puente MCP por stdio (`mcp_server.py`) llama a la app en marcha con un token Bearer. Usa `DARWIN_URL` para señalar una instancia local de Darwin. Si no está definida, usa la dirección de bucle local con `DARWIN_PORT` o el puerto 5233. El puente obtiene el token de `DARWIN_TOKEN` o del fichero indicado por `DARWIN_TOKEN_FILE`, que por defecto es `mcp-token` en la carpeta de datos. Con Darwin parado, el puente lista el catálogo del paquete y las llamadas devuelven `not_running`. El arranque es explícito.

Herramientas MCP nativas de Darwin, por grupos:
- Hallazgos: `darwin_overview`, `darwin_find`, `darwin_source`, `darwin_add`, `darwin_ingest`, `darwin_propose`, `darwin_set_state`, `darwin_changes_since`, `darwin_inbox`, `darwin_triage`, `darwin_discuss`, `darwin_proposals`, `darwin_saved_filters`, `darwin_ask`, `darwin_decisions`, `darwin_decision`, `darwin_decide`, `darwin_decide_undo`, `darwin_coverage`, `darwin_review_source`, `darwin_review_routes`, `darwin_source_correct`.
- Árbol y carencias: `darwin_tree`, `darwin_capability_find`, `darwin_tree_refresh`, `darwin_capability_mark`, `darwin_gaps`, `darwin_gap_add`, `darwin_gaps_reconcile`, `darwin_gaps_import`.
- Entregas: `darwin_verify_deliveries`, `darwin_delivery_fix`, `darwin_repo_aliases`, `darwin_repo_alias_set`.
- Trajes: `darwin_suits`, `darwin_suit_get`, `darwin_suit_save`, `darwin_suit_delete`, `darwin_suits_seed`, `darwin_suit_import_eval`.
- Investigación: `darwin_radar_plan`, `darwin_radar_run`, `darwin_watch_add`, `darwin_watches`, `darwin_watches_check`, `darwin_watch_update`.
- Vínculos con skills: `darwin_skill_impacts`, `darwin_skill_impact_read`, `darwin_skill_impact_link`.
- Captura y lectura: `darwin_whatsapp_chats`, `darwin_sync_whatsapp`, `darwin_comments`, `darwin_read_screenshots`, `darwin_accounts`, `darwin_account_login`, `darwin_read_posts`, `darwin_import_links`, `darwin_import_legacy`.
- Faustus: `darwin_brain_export`, `darwin_panel`.

La API REST incluye `/api/health`, `/api/discoveries`, `/api/coverage`, `/api/radar/plan`, `/api/radar/run`, `/api/watches`, `/api/proposals`, `/api/filters`, `/api/panel`, `/api/suits`, `/api/evaluations`, `/api/capabilities/mark`, `/api/gaps`, `/api/deliveries/{delivery_id}/fix` y `/api/skill-impacts`. Los agentes pueden listar las herramientas con `GET /api/agent/tools` y llamarlas con `POST /api/agent/call` y un token Bearer. Desde PowerShell, los agentes programados pueden usar `.\darwin.ps1 <herramienta> -ArgsFile args.json` (JSON UTF-8) y `.\darwin.ps1 -List` con la carpeta de datos predeterminada. Las instrucciones del radar están en [docs/RADAR.md](docs/RADAR.md).

**Skills.** La app solicita procedimientos de la biblioteca de skills de la familia para los agentes que se conectan (`discovery-to-capability`, `learn-this-repo`, `codebase-onboarding`, `search-first`, `reuse-before-you-write`, `deep-research`). Los procedimientos disponibles se pueden listar con `skills_list` y leer con `skill_read`. Se gestionan en la página de skills (`/api/agent/skills/page`) o en la pestaña Skills del Hub.

**App Dock.** Junto a un chat de Faustus, la página registra `darwin_open`, `darwin_filter` y `darwin_view` mediante `window.HoardApp`. Permiten abrir un hallazgo por id o por una coincidencia única de título, aplicar filtros del historial y cambiar de sección. Si un título coincide con varios hallazgos, se devuelven los candidatos. El Dock informa de la sección, la selección y los filtros del historial, y `dock/changed` refresca la vista y conserva los borradores del hallazgo seleccionado.

**Relacionado en la familia.** Al final del detalle de un hallazgo se muestran las coincidencias de otras aplicaciones. La página identifica el hallazgo por su dirección. Darwin consulta la memoria central con el título guardado, en la esfera personal y excluyendo sus propios resultados. Los hallazgos privados o archivados quedan fuera de la consulta. Con coincidencias, el botón junto al título lleva al panel. Una consulta lenta, la memoria parada y un error de respuesta tienen mensajes distintos. Los resultados se abren a través del Hub.

**Direcciones y enlaces de la familia.** Los descubrimientos, capturas, ideas, propuestas, entregas, carencias, nodos del árbol, trajes, evaluaciones, preguntas guardadas, cambios de estado e importaciones tienen dirección de familia. Al abrirlos, Darwin lleva el foco al registro o fragmento y lo resalta durante cuatro segundos. Sus patrones están en `x-family.open` del manifiesto. Las direcciones `hoard://app/tipo/id` del texto de solo lectura y de las respuestas de Darwin se convierten en enlaces que se abren a través del Hub.

**Lectura desde Mopple's Hoard.** El ajuste `knowledge.backend` (`PUT /api/settings`, cuerpo `{"knowledge.backend": "shadow"}`) vale `local` por defecto: `darwin_find` responde desde la base local y no se ejecuta nada más. Con `shadow` la respuesta local se devuelve sin cambios y, en las búsquedas de texto de la primera página, la misma pregunta se hace en segundo plano a Mopple (tipos `source` y `capture`, app de origen `darwin`; una captura cuenta como las fuentes a las que pertenece, porque la búsqueda local también mira el texto de las capturas) y se compara por id de fuente. La comparación usa `match: "all"` y `order: "recent"` y lee los primeros `k` resultados. El registro (ids, recuentos y tiempos, nunca texto) se guarda en `data/mopple-shadow.jsonl` (últimas 2000 líneas) y `/api/health` añade un bloque `knowledge` con `mean_overlap` y `mean_local_recall` (parte de la página local que Mopple también encontró). Con `mopple` una búsqueda de texto con el orden por defecto se responde a través de Mopple; el cómo lo decide `knowledge.match`:

- `strict` (por defecto) da exactamente la respuesta local: las mismas fuentes, el mismo orden (`last_seen`, la más reciente primero), el mismo `total` y las mismas páginas. Mopple busca palabras completas y la búsqueda local subcadenas, así que cada palabra de la consulta se amplía a sí misma más todas las palabras del propio texto de Darwin que la contienen (`agent` pide también `agents`, `agentic`…). A Mopple se le piden las fuentes y capturas de Darwin que las contengan (`match: "all"` si queda una sola palabra, `"text"` si hay varias, para no perder una fuente cuyas palabras están en capturas distintas), `order: "recent"`, en páginas de 500 (`offset`, una sola llamada en la mayoría de las búsquedas) hasta leer su `total`; como mucho 1000 resultados, y si hay más la búsqueda se responde en local (`over_window`). Las capturas se traducen a sus fuentes, se añaden las fuentes que han cambiado en las últimas 48 h (Mopple vuelve a importar Darwin una vez al día) y ese conjunto de candidatas pasa por la propia búsqueda local (palabras, filtros, orden, `offset`/`limit`), que descarta lo que Mopple encontró con criterio más laxo (acentos, palabras vacías, URL). El `total` de Mopple cuenta resultados y varias capturas se juntan en una sola fuente, así que solo sirve para leer la lista entera y comprobar que ha llegado completa; el `total` que se muestra es el número exacto de fuentes. Una palabra con signos (`next.js`), más de 64 palabras tras la ampliación o una palabra que Mopple descarta por vacía dejan la búsqueda en local (`routed_local`, `last_local_reason`).
- `semantic` conserva la clasificación de Mopple: una sola llamada (100 resultados, O lógico más significado), el orden de Mopple, `total` cuenta esa ventana y las páginas se mueven dentro de ella.

El registro en sombra contiene una fila JSON por consulta con la fecha (`ts`), la huella abreviada (`query_sha`) y la longitud (`query_len`), el carril (`lane`), los identificadores comparados, la coincidencia (`overlap_at_k`, `local_recall`), ausencias, tiempos y errores. Los carriles distinguen texto, texto filtrado, búsquedas exactas y otros órdenes. Todas las consultas usan el método público `recall` del cliente común.

En los dos modos los ids que ya no existen en local se descartan y, si Mopple falla, tarda más de 2 s (todas las llamadas de una búsqueda) o no encuentra nada donde la búsqueda local sí, se sirve la respuesta local y se cuenta en `knowledge` (`served_by_mopple`, `fallbacks`, `last_fallback_reason`, `match`, `last_mopple_ms`, `last_mopple_calls`, `last_terms`); las búsquedas exactas (`#<radar>`, un repositorio, una URL), las que no llevan texto y las que piden un orden distinto de `recent` siguen siendo locales (`local_only`). La búsqueda local solo se ejecuta cuando hace falta. Las escrituras son siempre locales.

## Estructura del proyecto

| Ruta | Contenido |
|---|---|
| `darwin_hoard/` | la app (backend FastAPI, página, `hoard_link` incluido) |
| `darwin_ingest/` | ingesta de ficheros del radar y otras fuentes |
| `mcp_server.py` | puente MCP por stdio |
| `darwin.ps1` | llamador de herramientas desde PowerShell |
| `faustus-plugin.json` | manifiesto del plugin |
| `docs/` | `INGESTION.md`, `RADAR.md`, `ICONS.md`, `SKILL-IMPACTS.md` |
| `tests/` | batería de pruebas |
| `data/` | base de datos, ajustes, token (no versionado) |

## Pruebas

```
.venv\Scripts\python.exe -m pytest
```

La batería utiliza pytest, incluido en el extra `dev`. Las pruebas usan carpetas de datos temporales y fixtures.

## Licencia

MIT. Véase `LICENSE`.
