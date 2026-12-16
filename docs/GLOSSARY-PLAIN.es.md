<!-- lang: es, translated from GLOSSARY-PLAIN.md -->

# Glosario en palabras sencillas: términos de campo, explicaciones y términos informáticos

Fieldkit usa muchas palabras que vienen de las operaciones de campo. Por ejemplo, quién toma las decisiones, qué pasa cuando un puesto no responde o cuándo se considera que una computadora está «quemada». La persona que creó Fieldkit conoce bien esas palabras. Aquí tienes una explicación sencilla de cada una y el término informático que buscaría un programador.

Para saber cómo funciona cada herramienta, usa `fieldkit explain TOOL`, por ejemplo `fieldkit explain ship`.
La explicación está en el archivo `fieldkit/desk/rationale/<tool>.yaml`.

| Término de campo | Palabras sencillas | IT term |
|---|---|---|
| Cadena de mando | Quién decide cada cosa y quién se encarga si falta alguien | Leader election, role hierarchy |
| Zero (quien coordina) | La sesión que lleva la cuenta de todas las tareas y reparte el trabajo | Coordinator, control plane |
| Un puesto que no responde | Una computadora o una sesión ha dejado de responder. Puede que ya no funcione | Failed node, missed heartbeat |
| Lista y prueba de comunicación | Pedir a todos los puestos que respondan para saber cuáles siguen funcionando | Health check, liveness probe |
| Cambio de mando | Otro puesto se encarga de coordinar si quien lo hacía ya no está disponible | Failover |
| Cubrir el puesto por un tiempo fijo | Conservas la tarea mientras sigas avisando de que estás disponible | Lease |
| Relevo de un jefe que ha perdido el contacto | Cuando alguien nuevo se encarga de coordinar, quien lo hacía antes ya no puede dar órdenes | Fencing (fencing token, epoch) |
| Hay suficientes puestos de acuerdo | Una decisión solo vale si la confirma más de la mitad de los puestos | Quorum |
| Una computadora quemada | Alguien podría haber tomado el control de la computadora. Por eso ya no es seguro usarla | Compromised host, revoked trust |
| Anular un pase | Hacer que una clave robada o divulgada ya no sirva | Key revocation, credential rotation |
| Órdenes selladas | Las instrucciones se escriben antes y solo se abren cuando pasa algo concreto | Pre-signed runbook, break-glass procedure |
| Un país caído | Se pierde de golpe el acceso a todo un proveedor o a toda una región | Regional outage, provider loss |
| Plan PACE | Hay cuatro formas de comunicarse: la habitual, una de reserva, otra por si fallan las dos primeras y una para emergencias | Redundant channels, fallback paths |
| Cuánto se puede perder | Cuánto trabajo reciente puedes permitirte perder si algo falla | RPO (recovery point objective) |
| Cuánto se puede tardar en volver | Cuánto tiempo puedes permitirte estar sin servicio después de un fallo | RTO (recovery time objective) |
| El censor | Revisar lo que se va a enviar para que no se divulgue información privada | Data loss prevention, secret scanning |
| Un solo control para todos los convoyes | Todos los cambios pasan por el mismo sitio y se revisan de la misma manera cada vez | Gated CI pipeline, protected branch |
| El almacén temporal | Lo que borras se guarda un tiempo y se puede recuperar | Soft delete, recycle bin |
| La bandeja del jefe | Las decisiones que solo puede tomar el dueño esperan en un solo sitio. El resto del trabajo sigue | Approval queue, human in the loop |
| Una persona que pasa desapercibida | No dejar datos que permitan saber quién hizo el trabajo | Anonymization, PII minimization |
| Cada vía de comunicación es una puerta | Cualquier vía para enviar o recibir datos puede servir para atacar. Si falla una comprobación, esa vía se bloquea | Attack surface, fail-closed design |
| Teléfono de campo entre dos puestos | Una conexión privada entre dos computadoras. Cada mensaje va firmado para poder comprobar de dónde viene | Authenticated point-to-point link (HMAC) |
| Informe de situación | Un resumen corto de cómo empezamos, qué se hizo, qué pasa ahora y qué falta | Status report |
| Dos intentos fallidos | Si el segundo intento también falla, paras y dejas la tarea para más adelante | Retry limit, circuit breaker |

## Cómo añadir un término

Añade una fila cuando la explicación de una herramienta u otro documento use un término de campo que aún no aparezca aquí. Explícalo con palabras sencillas. En la última columna, escribe el término exacto que buscaría un programador.
