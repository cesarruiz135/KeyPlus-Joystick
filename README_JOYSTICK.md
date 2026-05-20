# Joystick Arduino con interfaz y actualizador

## Ejecutar

1. Instala dependencias:

```powershell
py -3 -m pip install -r requirements.txt
```

2. Abre el programa:

```powershell
py -3 joystick_gui.py
```

Tambien puedes hacer doble clic en `iniciar_joystick.bat`.

## Botones

- `Iniciar`: busca el Arduino y activa el control.
- `Detener`: suelta W, A, S, D y detiene la accion.
- `Actualizar`: descarga una version nueva, la instala y reinicia el programa.

La tecla de emergencia sigue siendo `ctrl+alt+q`.

## Ajustes para reducir retraso

El programa ya desactiva la pausa automatica de `pydirectinput` y envia `space` una sola vez cuando presionas el boton, en lugar de repetirlo cientos de veces mientras lo mantienes presionado.

Puedes ajustar la pausa interna del ciclo en `config.json`:

```json
"loop_sleep_seconds": 0.001
```

Si tu PC se calienta mucho, subelo a `0.002` o `0.003`. Si quieres la maxima respuesta, dejalo en `0.001`.

Para el boton del joystick:

```json
"space_mode": "tap_on_press"
```

Usa `"tap_on_press"` para salto o acciones de un toque. Usa `"hold"` si el juego necesita mantener espacio presionado mientras mantienes el boton fisico.

## Actualizar desde GitHub

Edita `config.json`:

```json
{
  "update_source": "github",
  "github_repo": "TU_USUARIO/TU_REPOSITORIO",
  "github_branch": "main"
}
```

Sube estos archivos al repositorio. Cuando pulses `Actualizar`, el programa descargara el ZIP de esa rama.

## Actualizar desde Drive

1. Comprime la nueva version del programa en un archivo `.zip`.
2. Subelo a Google Drive.
3. Activa acceso publico para quien tenga el enlace.
4. Edita `config.json`:

```json
{
  "update_source": "drive",
  "zip_url": "ENLACE_PUBLICO_DEL_ZIP"
}
```

El ZIP debe contener los archivos del programa en la raiz o dentro de una sola carpeta.

## Actualizacion automatica al iniciar

Cambia esto en `config.json`:

```json
"auto_update_on_start": true
```

Si esta en `false`, solo actualiza cuando pulses el boton `Actualizar`.
