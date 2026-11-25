# Instalar CerenGEST en otro equipo (P16)

Para instalar no hace falta Python, ni consola, ni permisos de administrador. Todo se instala para **tu usuario de
Windows**: otro usuario del mismo ordenador tiene que instalarlo él (sirve para las pruebas de dos equipos en un
solo PC).

## 1. Hacer el instalador (solo en el equipo donde está el código)

```powershell
C:\CerenGEST1\.venv\Scripts\python.exe C:\CerenGEST1\empaquetado\construir.py
```

Tarda unos 3 minutos y deja **un solo archivo**: `C:\CerenGEST1\dist\CerenGEST-instalar-<versión>.exe` (unos 60 MB).
Antes de hacer uno nuevo para repartir: cambia el número de versión en `cerengest/__init__.py` (`AAAA.MM.N`) y pasa
la suite completa.

Para comprobar el instalador recién hecho sin tocar nada de este equipo (lo instala en una carpeta de prueba, lo
arranca, crea una entidad de usar y tirar, hace un PDF con Word, lee un QR y lo cierra):

```powershell
C:\CerenGEST1\dist\CerenGEST-instalar-<versión>.exe --silencioso --sin-accesos --destino C:\CerenGEST1\build\prueba\CerenGEST
C:\CerenGEST1\.venv\Scripts\python.exe C:\CerenGEST1\empaquetado\probar_instalado.py --programa C:\CerenGEST1\build\prueba\CerenGEST --trabajo C:\CerenGEST1\build\prueba\trabajo
```

## 2. Llevarlo al otro equipo

Copia el `.exe` en un lápiz USB o en una carpeta compartida (también vale Dropbox: es solo el programa, no lleva
datos ni claves). CerenGEST **no se descarga ni se actualiza solo**.

## 3. Instalar

1. Doble clic en `CerenGEST-instalar-<versión>.exe`.
2. Si Windows enseña «Windows protegió su PC» (el programa no está firmado): **Más información → Ejecutar de todas
   formas**. Si el antivirus lo retiene, espera a que termine de analizarlo.
3. «Se va a instalar CerenGEST … en este equipo» → **Aceptar**.
4. «CerenGEST … está instalado. ¿Abrirlo ahora?» → **Sí**.

Qué queda en el equipo:

| Qué | Dónde |
|---|---|
| El programa | `%LOCALAPPDATA%\Programs\CerenGEST` |
| Accesos directos | Escritorio y menú Inicio |
| Entrada para quitarlo | Configuración de Windows → Aplicaciones instaladas → CerenGEST |
| Bases de datos y copias (si no eliges otras carpetas) | `%LOCALAPPDATA%\CerenGEST\datos` y `…\copias` |
| Plantillas, expedientes, recibidos, sincronización (si no eliges otras) | `Documentos\CerenGEST\…` |
| Configuración del equipo y registro de errores | `%APPDATA%\CerenGEST` |
| Claves | Almacén de credenciales de Windows (nunca en archivos) |

## 4. Primera vez en ese equipo

1. Se abre el navegador con solo «Crear una entidad» y «Unirme a una entidad» (desde P24; en un equipo que ya tenía
   entidades, entra en la última y pide usuario y contraseña).
2. Para las pruebas de dos equipos: **«Unirme a una entidad»** con la invitación que da el administrador (carpeta de
   sincronización de Dropbox, código de la entidad, tu usuario y el código de invitación); un colaborador, con su
   carpeta de intercambio. Unirse con la clave de recuperación queda en «Otras opciones», solo para recuperar.
3. Ya dentro: **Configuración → Este equipo**. Arriba debe decir `CerenGEST <versión> · esquema M… · instalado en …`.
   Revisa las carpetas (sobre todo las de Dropbox: sincronización, recibidos y expedientes) y pulsa «Guardar».
   Si «Documentos» está dentro de OneDrive lo avisa, y las exportaciones y los documentos de personal quedan fuera.
4. Para cerrar el programa: **«Cerrar CerenGEST»** (bajo el nombre de la entidad, o en la pantalla de entidades).
   Cerrar el navegador no lo cierra: sigue en marcha y el acceso directo vuelve a entrar.

## 5. Comprobar que todo funciona en ese equipo

Ventana de PowerShell (o Inicio → Ejecutar):

```powershell
& "$env:LOCALAPPDATA\Programs\CerenGEST\CerenGEST.exe" --comprobar "$env:USERPROFILE\Desktop\cerengest-comprobacion.txt" --con-word
```

Deja en el Escritorio un informe con cada pieza (`[bien]` o `[FALLA]`): base cifrada, almacén de claves, lector de
QR y de PDF, plantillas Word, PDF con Word, Excel, XML, pantallas. Sin `--con-word` no abre Word. Sin nombre de
archivo, enseña el informe en una ventana. Guarda en el almacén de Windows una clave de prueba y la borra.

Lo que debe probarse a mano en el segundo equipo (es lo que pide la fase):

- [ ] Instalar con doble clic, sin que pida administrador ni salga ninguna consola.
- [ ] Abrir desde el acceso directo: sale la pantalla de entidades en el navegador.
- [ ] Crear una entidad de pruebas (identificador nuevo, no «demo», «ceren» ni «ceren_prueba») y ver su clave.
- [ ] En un expediente, «Generar documento» con «PDF»: sale el Word y el PDF en la carpeta del expediente.
- [ ] En Recibidos, subir una factura con QR de VERI\*FACTU: «Leído del QR de VERI\*FACTU».
- [ ] «Cerrar CerenGEST» y volver a abrir desde el acceso directo.

## 6. Actualizar

Actualizar es **instalar encima**: ejecuta el instalador de la versión nueva. Si CerenGEST está abierto, lo cierra
antes (con su última sincronización). Los datos, las copias y las carpetas no se tocan; si el esquema de datos
cambia, al abrir cada entidad se hace antes una copia (`<datos>\antes-de-migrar`).

Con varios equipos, **actualiza todos el mismo día**: un equipo con la versión antigua deja de recibir los cambios
de uno con la nueva («actualiza CerenGEST») hasta que se actualiza. En Configuración → Este equipo, copias y sincronización → «Sincronización» se ve la
versión de cada equipo y el aviso «Hay equipos sin actualizar».

## 7. Quitarlo

Configuración de Windows → Aplicaciones instaladas → CerenGEST → Desinstalar. Borra el programa y los accesos
directos. **No borra** los datos, las copias, la configuración ni las claves del almacén de Windows.

## Si algo falla

- «CerenGEST no ha podido arrancar»: el detalle está en `%APPDATA%\CerenGEST\registro\cerengest.log` (sin datos).
- «El puerto 8765 lo está usando otro programa»: cierra ese programa o reinicia.
- «CerenGEST sigue abierto…» al actualizar: ciérralo con «Cerrar CerenGEST» y repite. No se ha cambiado nada.
