# KeyLume

**Convierte el teclado RGB por tecla en una pantalla de estado.**

KeyLume es una app para Windows que usa las luces del teclado para enseñar información de un vistazo: cuánto le falta a un render, la batería que queda, en qué punto va un Pomodoro o si Bloq Mayús está activo. Cada función es un módulo que se activa y se configura por separado, desde una ventana con el teclado dibujado en vivo.

Pinta a través de SteelSeries GG (API GameSense): no instala drivers, no escribe en el hardware y no necesita permisos de administrador.

> Hardware probado: **MSI Stealth 16 Studio A13VF** (teclado SteelSeries Per-Key RGB). En otros equipos no se ha probado.

## Módulos

| Módulo | Qué muestra | Dónde |
| --- | --- | --- |
| `progress` | Barra de progreso enviada desde el CLI o la API (renders, descargas, scripts…) | F1–F12 |
| `battery` | Nivel de batería: cifras encendidas de 0 a la decena actual; verde, amarillo o rojo, y azul si está enchufado. Avisa al bajar al 20 % y al 10 % | 0–9 del teclado numérico |
| `pomodoro` | Las teclas se apagan durante cada fase; trabajo y descanso se alternan solos. Cuenta las sesiones de hoy | F1–F12 y 1–0 |
| `timer` | Cuenta atrás libre, hasta 24 h | F1–F12 |
| `locks` | Bloq Mayús y Bloq Num activos | Sus teclas |
| `idle` | Apaga las luces sin actividad o en horario nocturno | Todo el teclado |

## Requisitos

- Windows 10 u 11 (64 bits).
- [SteelSeries GG](https://steelseries.com/gg) instalado. Si está cerrado, KeyLume lo abre en segundo plano.
- Microsoft Edge WebView2 Runtime, para la ventana. Windows 11 ya lo trae.

## Instalación

1. Descarga `KeyLume-Setup-x.y.z.exe` de la página de [Releases](../../releases).
2. Ejecútalo. Se instala solo para tu usuario, en `%LOCALAPPDATA%\Programs\KeyLume`, sin permisos de administrador.
   - El instalador no está firmado, así que Windows SmartScreen puede avisar: *Más información → Ejecutar de todas formas*.
   - Puedes marcar *Iniciar KeyLume con Windows*; también se cambia luego desde la ventana.
3. Abre KeyLume desde el menú Inicio.

El instalador también añade el comando `keylume` al `PATH` (hay que abrir una consola nueva para usarlo).

### Primer uso: calibrar el teclado

El mapa de teclas incluido es una estimación. Para que cada luz caiga en su tecla, calíbralo una vez en *Teclado → Calibrar teclado* (o con el acceso *KeyLume - Calibrar teclado* del menú Inicio): se enciende una celda cada vez y respondes pulsando la tecla que se ilumina, con un clic en el dibujo o con *No se enciende ninguna*. La calibración se guarda en `%APPDATA%\KeyLume\keymap.json`.

Si no ves nada, comprueba que el brillo del teclado no esté a cero (`Fn+F8` en el Stealth 16).

### Desinstalar

Desde *Configuración → Aplicaciones* de Windows. Se quitan el arranque automático y la entrada del `PATH`, y el desinstalador pregunta si quieres conservar la configuración y la calibración.

## Uso

### La ventana

Al abrir KeyLume aparece una ventana con el teclado en vivo. La barra lateral, que se puede contraer, lleva a:

- **Inicio**: el teclado en vivo y acciones rápidas de los módulos activos.
- **Módulos**: una tarjeta por módulo; se activa con su interruptor y se configura al abrirla.
- **Teclado**: color de las teclas sin usar y calibración.
- **Ajustes**: arranque con Windows y configuración.

Los cambios se aplican y se guardan al momento.

- La **X** cierra la ventana, pero KeyLume sigue funcionando en la bandeja.
- **Clic en el icono** de la bandeja: vuelve a abrirla.
- **Clic derecho en el icono → Salir**: cierra KeyLume del todo.

Mientras algún módulo pinta, KeyLume controla el teclado entero y las teclas que nadie usa toman el color de *Teclado → teclas sin usar*. Cuando nadie pinta, o en pausa, vuelve tu perfil de SteelSeries GG.

### Atajos

| Atajo | Acción |
| --- | --- |
| `Ctrl+Alt+P` | Inicia, pausa o reanuda el Pomodoro |
| `Ctrl+Alt+Shift+P` | Reinicia el Pomodoro |

### CLI

```powershell
keylume progress 40 --source blender   # 5 de 12 teclas F
keylume progress --clear
keylume pomodoro toggle                # o reset
keylume timer 10                       # minutos; --toggle pausa o reanuda, --cancel la quita
keylume enable battery                 # o disable
keylume pause                          # o resume
keylume status
keylume reload                         # tras editar config.toml
```

El CLI habla con KeyLume, así que la app tiene que estar abierta.

Por ejemplo, para ver el progreso de un script:

```powershell
foreach ($i in 1..10) { Start-Sleep 1; keylume progress ($i * 10) --source script }
```

### API local

El CLI usa una API HTTP que solo escucha en `127.0.0.1`. El puerto y un token que cambia en cada arranque están en `%LOCALAPPDATA%\KeyLume\api.json`, que solo puede leer tu usuario. Cada petición lleva la cabecera `Authorization: Bearer <token>`.

| Petición | Efecto |
| --- | --- |
| `GET /v1/status` | Estado: versión, pausa, conexión con GG, calibración y módulos |
| `POST /v1/progress` `{"value": 0–100, "source": "..."}` | Actualiza la barra |
| `DELETE /v1/progress?source=...` | La quita (sin `source`, todas) |
| `POST /v1/pomodoro/toggle` · `/reset` | Inicia o pausa · reinicia |
| `POST /v1/timer` `{"minutes": 0–1440}` | Empieza una cuenta atrás |
| `POST /v1/timer/toggle` · `/cancel` | Pausa o reanuda · la quita |
| `POST /v1/modules/{id}/enable` · `/disable` | Activa o desactiva un módulo |
| `POST /v1/pause` · `/resume` · `/reload` | Pausa, reanuda o recarga la configuración |

## Configuración y archivos

| Archivo | Contenido |
| --- | --- |
| `%APPDATA%\KeyLume\config.toml` | Todas las opciones. Se crea en el primer arranque |
| `%APPDATA%\KeyLume\keymap.json` | Calibración del teclado |
| `%LOCALAPPDATA%\KeyLume\logs\` | Logs rotativos (5 × 1 MB) |

Lo normal es cambiar la configuración desde la ventana. Si editas `config.toml` a mano, usa después *Recargar configuración* en la bandeja o `keylume reload`. Cualquier cambio desde la ventana o la bandeja reescribe el archivo y **borra los comentarios** que tenga. Un archivo no válido nunca se sobrescribe.

## Privacidad y seguridad

- No hace peticiones fuera de tu equipo y no tiene telemetría.
- No usa hooks globales de teclado: los atajos van con `RegisterHotKey` y la inactividad se lee con `GetLastInputInfo`, que no dice qué se ha pulsado.
- Los logs no guardan teclas pulsadas ni tokens.
- No escribe directamente en el hardware: todo pasa por SteelSeries GG.

## Desarrollo

Requiere [uv](https://docs.astral.sh/uv/) (instala Python 3.12 por su cuenta).

```powershell
uv sync
uv run python -m keylume                      # abre la ventana
uv run python -m keylume --background         # solo el icono de la bandeja
uv run python -m keylume --backend simulator  # sin teclado: una ventana dibuja lo que se pintaría
uv run python -m keylume --calibrate          # abre directamente la calibración
uv run keylume status                         # el CLI, desde el código
```

Comprobaciones (las mismas que la CI):

```powershell
uv run pytest
uv run ruff check . ; uv run ruff format --check . ; uv run mypy
uv run pre-commit install                     # las pasa antes de cada commit
```

Los tests no necesitan el teclado: usan un servidor GameSense falso.

### Compilar el instalador

Necesita [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`).

```powershell
powershell -File tools/build.ps1                  # tests, ejecutables e instalador
powershell -File tools/build.ps1 -SkipInstaller   # solo los ejecutables, en dist\
```

El resultado queda en `dist\KeyLume-Setup-<versión>.exe`.

### Publicar una versión

La versión sale de `pyproject.toml`. Al subir una etiqueta `v<versión>`, la CI pasa las comprobaciones, compila el instalador y crea la release de GitHub con él adjunto:

```powershell
uv version 0.2.0          # sube la versión
git commit -am "chore: versión 0.2.0"
git tag v0.2.0
git push origin master --tags
```

### Estructura

| Ruta | Qué hay |
| --- | --- |
| `src/keylume/sdk/` | API pública para módulos (`Module`, `Layer`, `KeyId`, `Event`) |
| `src/keylume/core/` | Composición de capas, render, registro de módulos, mapa de teclas |
| `src/keylume/backends/` | `gamesense` (habla con SteelSeries GG) y `simulator` |
| `src/keylume/modules/` | Los seis módulos |
| `src/keylume/api/`, `cli/`, `tray/`, `ui/` | API local, comando `keylume`, bandeja y ventana |
| `src/keylume/platform/` | Integración con Windows (Win32) |
| `packaging/`, `tools/` | PyInstaller, Inno Setup y scripts de compilación y calibración |

Para añadir un módulo: un paquete en `src/keylume/modules/` que solo importe de `keylume.sdk`, y una línea en `BUILTIN_MODULES`.

## Aviso

KeyLume es un proyecto independiente. No está afiliado a SteelSeries ni a MSI, ni cuenta con su respaldo. Los nombres de productos son de sus respectivos dueños.
