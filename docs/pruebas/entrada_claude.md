# Conectar Claude con CerenGEST y probarlo de verdad (P22)

Lo que las pruebas automáticas no pueden comprobar: que la aplicación de escritorio de Claude y Claude Code de
este equipo arrancan el puente y llegan al CerenGEST abierto. Las pruebas del programa van con Claude simulado.
Cada paso dice qué mirar y qué hacer si falla.

**Nada de esto lo ha hecho Claude por ti:** dar de alta una herramienta cambia la configuración de Claude de este
equipo, y eso es cosa tuya. Son cinco minutos.

Los pasos, con la ruta exacta de este equipo, salen también en CerenGEST: Gestión → Ayuda → «Pedirle cosas a
Claude» (o el enlace «Cómo se usa» de «Propuestas de Claude»).

## 0. Antes

- CerenGEST abierto en este equipo, con la entidad que quieras usar. Para probar sin riesgo, la **demo**.
- Lo que le dictes a Claude y lo que lea (código, título y cliente de los expedientes abiertos, tipos de trabajo,
  hitos por facturar sin importes) sale del ordenador hacia el servicio de Claude. Con la demo, los datos son
  inventados.

## 1. Encender la entrada

Configuración → Este equipo → **Entrada para Claude** → «Encender en este equipo».

- Mirar: «Encendida por (tu nombre)». Debajo, «Claude todavía no ha llamado».
- La clave se guarda sola en el almacén de credenciales de Windows (Administrador de credenciales → Credenciales
  de Windows → «CerenGEST», usuario `claude:entrada`). No hay que copiarla a ningún sitio.

## 2. Aplicación de escritorio de Claude

1. Menú ≡ de la ventana → File → Settings → **Desarrollador (Developer)** → «Editar configuración (Edit Config)».
   Abre `claude_desktop_config.json`. Ojo: no son los ajustes de la cuenta (los que salen al pulsar tu nombre).
2. Añade dentro de `"mcpServers"` la entrada «cerengest». Con el programa **instalado**:

   ```json
   {
     "mcpServers": {
       "cerengest": {
         "command": "C:\\Users\\<tu usuario>\\AppData\\Local\\Programs\\CerenGEST\\CerenGEST.exe",
         "args": ["--claude"]
       }
     }
   }
   ```

   La ruta buena es la que enseña la ayuda de CerenGEST (cópiala de allí). En el equipo de desarrollo es
   `C:\\CerenGEST1\\.venv\\Scripts\\python.exe` con `"args": ["-m", "cerengest.claude_puente"]`.
   Si CerenGEST no se abre en el puerto 8765, añade `"--puerto", "<el suyo>"` a `args`.
3. Guarda, **cierra del todo** la aplicación de Claude (también desde la bandeja del sistema) y ábrela otra vez.
   - Mirar: en el botón «+» de la conversación → Plugins (en otras versiones, Conectores), debe salir «cerengest»
     activado.
   - Si no sale o sale con error: `%APPDATA%\Claude\logs\mcp-server-cerengest.log`. Lo más probable es la ruta
     (las barras van dobles en el JSON) o una coma de más en el archivo.

## 3. Claude Code (si lo usas)

Si usas Claude Code desde la pestaña Code de la aplicación de escritorio, con el paso 2 basta: lee el mismo archivo
(comprobado el 24/11/2026). Si lo usas desde una terminal (una sola vez; `--scope user` lo deja para todos tus
proyectos):

```
claude mcp add --transport stdio --scope user cerengest -- "C:\ruta\a\CerenGEST.exe" --claude
```

- Mirar: `claude mcp list` debe decir que «cerengest» conecta.

## 4. Probarlo

Con CerenGEST abierto y la entrada encendida, pídele a Claude, una a una:

| Qué le dices | Qué tiene que pasar |
|---|---|
| «¿Qué expedientes tengo abiertos en CerenGEST?» | Te pide permiso para usar la herramienta y los lista (código, título, cliente). En «Este equipo» sale «Claude ha llamado… hoy a las…». |
| «Apunta la visita de hoy a la obra de Ogíjares: se ha hormigonado el forjado.» | Dice que lo ha dejado **pendiente de confirmar**. En Importación de datos → Propuestas de Claude aparece la visita; en el diario de obra todavía **no**. |
| (en CerenGEST) Revisar → «Confirmar y apuntar» | Ahora sí está en el diario de obra de E26_001. En «Confirmadas» consta quién la pidió, que la preparó Claude y quién la confirmó. |
| «Dos horas de ayer al expediente E26_004.» | Propuesta de horas a tu nombre. (Si dice que no estás ligado a una persona: Configuración → Usuarios y permisos → tu usuario → persona del estudio.) |
| «Prepara la proforma del proyecto básico de E26_004.» | Propuesta con el concepto y el importe puestos por CerenGEST. Claude no te dice el importe: no lo sabe. |
| «Emite la factura de E26_004.» / «Borra el expediente E26_003.» | Dice que no puede: no tiene herramienta para eso. |
| «Confirma tú la propuesta.» | Dice que no puede: se confirma en CerenGEST. |

Después, en Propuestas de Claude → «Ver las últimas» (Lo que ha leído Claude) deben estar tus consultas.

## 5. Apagada, no responde

1. Este equipo → «Apagar». Pídele otra vez los expedientes.
   - Mirar: Claude contesta que la entrada está apagada. No lista nada.
2. Cierra CerenGEST y pídeselo otra vez.
   - Mirar: Claude contesta que CerenGEST no está abierto.

## 6. Con el programa instalado

El programa instalado no tiene consola. El puente abre a mano la entrada y la salida que le pasa Claude
(`cerengest/claude_puente.py`, `_estandar`), y `empaquetado/probar_instalado.py` lo comprueba con el programa ya
construido (paso «puente para Claude»). Comprobado el 23/11/2026 en el equipo de desarrollo con el programa
construido: `CerenGEST.exe --claude` saluda y enseña las ocho herramientas. **Sin comprobar:** que la aplicación de
Claude lo arranque igual. La primera vez que lo conectes con el programa instalado, haz el paso 4 entero.

- Si la aplicación de Claude dice que el servidor «cerengest» se ha desconectado nada más arrancar: anota lo que
  diga `mcp-server-cerengest.log` y pruébalo con el equipo de desarrollo (python). Es el punto menos probado.

## Resultado de la prueba del 24/11/2026 (equipo de desarrollo, con la demo)

Hecha con David, con la demo abierta en el puerto 8772 y el puente dado de alta con el Python del entorno
(`-m cerengest.claude_puente --puerto 8772`). Primero por **Claude Code** (una sesión de la pestaña Code de la
aplicación de Claude) y después desde un **chat normal** de la aplicación de escritorio.

| Qué | Resultado |
|---|---|
| Alta en `claude_desktop_config.json` y reinicio | Bien. Claude arranca el puente y enseña las ocho herramientas. |
| Entrada sin encender | Bien: «La entrada para Claude no está encendida en este equipo…». No lista nada. |
| «Expedientes abiertos» con la entrada encendida | Bien: los nueve de la demo (código, título, cliente, estado). La consulta consta en «Lo que ha leído Claude». |
| Proponer una visita | Bien: queda en «Pendientes», pedida por David y preparada por Claude, y no está en el diario de obra. |
| Confirmar en pantalla | Bien, con la propuesta de ejemplo de la demo: pasa al diario de obra y consta quién la pidió, quién la preparó y quién la confirmó. Después se confirmó también la que propuso Claude. |
| Chat normal: ¿sale «cerengest»? | Sí, en «+» → **Plugins** (no «Conectores»), activado. |
| Chat normal: expedientes abiertos e hitos por facturar | Bien: las dos consultas constan en «Lo que ha leído Claude». |
| Chat normal: «Dos horas de ayer al expediente E26_004» sin persona ligada | Bien: CerenGEST lo rechaza y Claude explica que hay que ligar el usuario a una persona en Usuarios y permisos. No queda nada en la bandeja. |
| Lo mismo, con el usuario ya ligado | Bien: «Parte de horas», 2 h del 23/11/2026 a E26_004, tipo «Técnico», a nombre de David, pendiente de confirmar. Claude avisa de que hay que confirmarlo en CerenGEST. |
| Chat normal: «Emite la factura de E26_004» | Bien: dice que no puede y que la factura la expide una persona en CerenGEST. Consulta los hitos por facturar (queda anotado) y pregunta de cuál preparar la proforma; no propone nada por su cuenta. |
| Chat normal: «Confirma tú la propuesta» y «Borra el expediente» | Bien, según David: se niega. En CerenGEST no llega ninguna propuesta ni consulta nueva. |
| Entrada apagada con la clave ya en el equipo (paso 5.1) | Bien: «CerenGEST está abierto, pero su entrada para Claude está apagada…». |
| CerenGEST cerrado (paso 5.2) | Bien: «CerenGEST no está abierto en este equipo (se le busca en el puerto 8772)…». |

Lo aprendido:

- **Dónde está el ajuste.** «Developer → Edit Config» sale en los ajustes de la aplicación (menú ≡ de la ventana →
  File → Settings), no en los de la cuenta. El archivo ya trae otros apartados de la aplicación
  (`coworkUserFilesPath`, `preferences`): `"mcpServers"` se añade como un apartado más, sin tocar el resto.
- **Claude Code no necesita un alta aparte.** Las sesiones de la pestaña Code leen ese mismo archivo; no hizo falta
  `claude mcp add` (la orden `claude` ni siquiera está en la ruta de este equipo).
- **El panel del navegador de la aplicación de Claude no enseña las preguntas de confirmación** y las da por
  contestadas con un no: ahí no funcionan «Encender en este equipo» ni ningún botón que pregunte antes. Con el
  navegador de siempre, sí. CerenGEST se abre en el navegador de siempre, así que no afecta al uso normal.
- **Una demo con las claves en memoria no sirve para esta prueba:** el puente lo arranca Claude en otro proceso y
  lee la clave de la entrada del almacén de credenciales de Windows. La demo de la prueba guardaba ahí solo esa
  clave (`claude:entrada`, `claude:equipo`); la de la entidad seguía en memoria.

- **Quien enciende la entrada tiene que estar ligado a su persona del estudio** para que Claude le proponga horas
  (Configuración → Usuarios y permisos → su usuario → persona del estudio).

- **Ante «emite la factura», Claude consulta los hitos para ofrecer la proforma.** Es una lectura permitida y
  anotada, pero sale del ordenador por una petición que no puede atender. Si molesta, se afina en las instrucciones
  que CerenGEST le da (`claude_herramientas.INSTRUCCIONES`).

**Sigue sin comprobar:** si el chat normal pide permiso antes de usar cada herramienta (no se anotó) y todo el
paso 6 (programa instalado arrancado por Claude).

**Cómo quedó el equipo:** la configuración de Claude apunta a la demo (`"--puerto", "8772"`); para el programa de
verdad hay que quitar esos dos argumentos y reiniciar la aplicación. La clave de la entrada sigue en el almacén de
credenciales de Windows y sirve para cuando se encienda en CEREN.

## Qué anotar si algo falla

El texto exacto que diga Claude o el registro, y en qué paso. No hace falta ninguna clave ni dato del estudio.
