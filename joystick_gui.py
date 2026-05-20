import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
import winsound
import zipfile
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import keyboard
import pydirectinput
import serial
import serial.tools.list_ports
import tkinter as tk
from tkinter import messagebox


APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"

pydirectinput.FAILSAFE = False
pydirectinput.PAUSE = 0


DEFAULT_CONFIG = {
    "auto_update_on_start": False,
    "update_source": "github",
    "github_repo": "TU_USUARIO/TU_REPOSITORIO",
    "github_branch": "main",
    "zip_url": "",
    "serial_baudrate": 115200,
    "panic_hotkey": "ctrl+alt+q",
    "loop_sleep_seconds": 0.001,
    "space_mode": "tap_on_press",
    "manual_com_port": "",
}


class JoystickWorker:
    def __init__(self, log, port_callback=None):
        self.log = log
        self.port_callback = port_callback
        self.stop_event = threading.Event()
        self.thread = None
        self.serial_connection = None
        self.teclas_activas = {"w": False, "a": False, "s": False, "d": False}
        self.space_activa = False
        self.space_mode = "tap_on_press"

    def start(self):
        if self.thread and self.thread.is_alive():
            self.log("El joystick ya esta activo.")
            return

        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.soltar_todo()
        if self.serial_connection and self.serial_connection.is_open:
            try:
                self.serial_connection.close()
            except serial.SerialException:
                pass
        if self.port_callback:
            self.port_callback("Sin conexion")
        self.log("Accion detenida. Teclas liberadas.")

    def soltar_todo(self):
        for tecla in self.teclas_activas:
            if self.teclas_activas[tecla]:
                pydirectinput.keyUp(tecla)
                self.teclas_activas[tecla] = False
        if self.space_activa:
            pydirectinput.keyUp("space")
            self.space_activa = False

    def encontrar_arduino(self):
        config = load_config()
        manual_port = config.get("manual_com_port", "").strip()
        if manual_port:
            return manual_port

        fallback_port = None
        for puerto in serial.tools.list_ports.comports():
            texto = " ".join(
                str(x or "")
                for x in [
                    puerto.device,
                    puerto.description,
                    puerto.manufacturer,
                    puerto.hwid,
                ]
            ).lower()

            if any(
                x in texto
                for x in [
                    "arduino",
                    "ch340",
                    "ch341",
                    "usb serial",
                    "usb-serial",
                    "wch",
                    "silicon labs",
                    "cp210",
                    "ftdi",
                    "usb\\vid",
                ]
            ):
                return puerto.device

            if puerto.device.upper().startswith("COM") and fallback_port is None:
                fallback_port = puerto.device

        return fallback_port

    def _run(self):
        config = load_config()
        hotkey = config.get("panic_hotkey", "ctrl+alt+q")
        baudrate = int(config.get("serial_baudrate", 115200))
        loop_sleep = float(config.get("loop_sleep_seconds", 0.001))
        self.space_mode = config.get("space_mode", "tap_on_press")
        serial_buffer = ""

        try:
            winsound.Beep(1000, 250)
        except RuntimeError:
            pass

        self.log("Buscando Arduino...")

        while not self.stop_event.is_set():
            if keyboard.is_pressed(hotkey):
                self.log("Tecla de emergencia detectada.")
                self.stop()
                return

            puerto = self.encontrar_arduino()
            if puerto:
                if self.port_callback:
                    self.port_callback(puerto)
                self.log(f"Arduino encontrado en {puerto}.")
                break
            time.sleep(1)
        else:
            return

        while not self.stop_event.is_set():
            try:
                with serial.Serial(puerto, baudrate, timeout=0.001) as ser:
                    self.serial_connection = ser
                    ser.reset_input_buffer()
                    serial_buffer = ""
                    self.log("Joystick activo.")

                    while not self.stop_event.is_set():
                        if keyboard.is_pressed(hotkey):
                            self.log("Tecla de emergencia detectada.")
                            self.stop_event.set()
                            break

                        if ser.in_waiting > 0:
                            serial_buffer += ser.read(ser.in_waiting).decode(
                                "utf-8", errors="ignore"
                            )
                            lineas = serial_buffer.split("\n")
                            serial_buffer = lineas[-1]

                            for linea in lineas[:-1]:
                                self._procesar_linea(linea.strip())

                        time.sleep(loop_sleep)

            except serial.SerialException as exc:
                self.soltar_todo()
                self.log(f"Conexion serial perdida: {exc}. Reintentando...")
                time.sleep(1)
            except Exception as exc:
                self.soltar_todo()
                self.log(f"Error: {exc}. Reintentando...")
                time.sleep(1)

        self.soltar_todo()
        try:
            winsound.Beep(400, 400)
        except RuntimeError:
            pass
        self.log("Joystick detenido.")

    def _procesar_linea(self, linea):
        if not linea:
            return

        partes = linea.split(",")
        if len(partes) != 4 or partes[0] != "S":
            return

        _, dx, dy, btn = partes

        self._actualizar_tecla(dx, "0", "a")
        self._actualizar_tecla(dx, "2", "d")
        if dx not in ("0", "2"):
            self._soltar("a")
            self._soltar("d")

        self._actualizar_tecla(dy, "0", "w")
        self._actualizar_tecla(dy, "2", "s")
        if dy not in ("0", "2"):
            self._soltar("w")
            self._soltar("s")

        if self.space_mode == "hold":
            if btn == "1" and not self.space_activa:
                pydirectinput.keyDown("space")
                self.space_activa = True
            elif btn != "1" and self.space_activa:
                pydirectinput.keyUp("space")
                self.space_activa = False
        else:
            if btn == "1" and not self.space_activa:
                pydirectinput.press("space")
                self.space_activa = True
            elif btn != "1":
                self.space_activa = False

    def _actualizar_tecla(self, valor, esperado, tecla):
        if valor == esperado and not self.teclas_activas[tecla]:
            pydirectinput.keyDown(tecla)
            self.teclas_activas[tecla] = True
        elif valor != esperado:
            self._soltar(tecla)

    def _soltar(self, tecla):
        if self.teclas_activas[tecla]:
            pydirectinput.keyUp(tecla)
            self.teclas_activas[tecla] = False


def load_config():
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()

    with CONFIG_PATH.open("r", encoding="utf-8") as archivo:
        config = json.load(archivo)

    merged = DEFAULT_CONFIG.copy()
    merged.update(config)
    return merged


def save_config(config):
    with CONFIG_PATH.open("w", encoding="utf-8") as archivo:
        json.dump(config, archivo, indent=2)


def drive_to_direct_download(url):
    if not url:
        return ""

    parsed = urlparse(url)
    if "drive.google.com" not in parsed.netloc:
        return url

    if "/file/d/" in parsed.path:
        file_id = parsed.path.split("/file/d/", 1)[1].split("/", 1)[0]
    else:
        file_id = parse_qs(parsed.query).get("id", [""])[0]

    if not file_id:
        return url

    return f"https://drive.google.com/uc?export=download&id={file_id}"


def build_update_url(config):
    source = config.get("update_source", "github").lower()
    if source == "github":
        repo = config.get("github_repo", "").strip()
        branch = config.get("github_branch", "main").strip()
        if "/" not in repo or repo.startswith("TU_"):
            raise ValueError("Configura github_repo con el formato usuario/repositorio.")
        return f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}"

    if source == "drive":
        url = drive_to_direct_download(config.get("zip_url", "").strip())
        if not url:
            raise ValueError("Configura zip_url con el enlace publico del ZIP.")
        return url

    if source == "zip":
        url = config.get("zip_url", "").strip()
        if not url:
            raise ValueError("Configura zip_url con un enlace directo al ZIP.")
        return url

    raise ValueError("update_source debe ser github, drive o zip.")


def update_from_remote(log):
    config = load_config()
    update_url = build_update_url(config)
    log("Descargando actualizacion...")

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        zip_path = temp_path / "update.zip"

        urllib.request.urlretrieve(update_url, zip_path)
        log("Descomprimiendo paquete...")

        extract_dir = temp_path / "extract"
        with zipfile.ZipFile(zip_path, "r") as archivo_zip:
            archivo_zip.extractall(extract_dir)

        roots = [p for p in extract_dir.iterdir() if p.is_dir()]
        source_dir = roots[0] if len(roots) == 1 else extract_dir

        log("Instalando archivos...")
        for item in source_dir.iterdir():
            if item.name in {"config.json", ".git", "__pycache__"}:
                continue

            destino = APP_DIR / item.name
            if item.is_dir():
                shutil.copytree(item, destino, dirs_exist_ok=True)
            else:
                shutil.copy2(item, destino)

    log("Actualizacion instalada. Reiniciando...")
    os.execv(sys.executable, [sys.executable] + sys.argv)


class JoystickApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Joystick KeyPlus")
        self.geometry("780x650")
        self.minsize(700, 600)
        self.configure(bg="#070A12")

        icon_path = APP_DIR / "micono.ico"
        if icon_path.exists():
            try:
                self.iconbitmap(icon_path)
            except tk.TclError:
                pass

        self.log_queue = queue.Queue()
        self.worker = JoystickWorker(self.queue_log, self.set_port)
        self.update_thread = None
        self.port_var = tk.StringVar(value="Sin conexion")
        self.status_var = tk.StringVar(value="Listo")

        self._build_ui()
        self.after(100, self._flush_logs)
        self.after(300, self._scan_port_loop)

        if load_config().get("auto_update_on_start"):
            self.after(500, self.actualizar)

    def _build_ui(self):
        self.canvas = tk.Canvas(
            self,
            bg="#070A12",
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._draw_background)

        self.panel = tk.Frame(self.canvas, bg="#0B111D", highlightthickness=2)
        self.panel.configure(highlightbackground="#00E5FF", highlightcolor="#00E5FF")
        self.panel_window = self.canvas.create_window(
            0, 0, anchor="center", window=self.panel
        )

        self.panel.columnconfigure(0, weight=1)

        tk.Label(
            self.panel,
            text="JOYSTICK KEYPLUS",
            bg="#0B111D",
            fg="#EAF7FF",
            font=("Segoe UI", 28, "bold"),
        ).grid(row=0, column=0, padx=56, pady=(34, 6), sticky="ew")

        tk.Label(
            self.panel,
            textvariable=self.status_var,
            bg="#0B111D",
            fg="#7F94AA",
            font=("Segoe UI", 12, "bold"),
        ).grid(row=1, column=0, padx=56, pady=(0, 22), sticky="ew")

        self._neon_button(
            "INICIAR", "#00E5FF", "#22FF88", self.iniciar
        ).grid(row=2, column=0, padx=120, pady=8, sticky="ew")
        self._neon_button(
            "DETENER", "#FF375F", "#FF8A00", self.detener
        ).grid(row=3, column=0, padx=120, pady=8, sticky="ew")
        self._neon_button(
            "ACTUALIZAR", "#7C5CFF", "#00E5FF", self.actualizar
        ).grid(row=4, column=0, padx=120, pady=8, sticky="ew")

        port_frame = tk.Frame(
            self.panel,
            bg="#09101A",
            highlightthickness=2,
            highlightbackground="#263A53",
        )
        port_frame.grid(row=5, column=0, padx=78, pady=(24, 12), sticky="ew")
        port_frame.columnconfigure(1, weight=1)

        tk.Canvas(
            port_frame,
            width=18,
            height=18,
            bg="#09101A",
            highlightthickness=0,
        ).grid(row=0, column=0, padx=(20, 10), pady=18)
        led = port_frame.grid_slaves(row=0, column=0)[0]
        led.create_oval(2, 2, 16, 16, fill="#22FF88", outline="#22FF88")

        tk.Label(
            port_frame,
            text="Puerto COM detectado",
            bg="#09101A",
            fg="#AFC2D8",
            font=("Segoe UI", 13, "bold"),
        ).grid(row=0, column=1, sticky="w", pady=16)

        tk.Label(
            port_frame,
            textvariable=self.port_var,
            bg="#09101A",
            fg="#22FF88",
            font=("Consolas", 15, "bold"),
        ).grid(row=0, column=2, padx=(12, 22), sticky="e")

        self._plain_button("SALIR", self.cerrar).grid(
            row=6, column=0, padx=238, pady=(12, 30), sticky="ew"
        )

        self.protocol("WM_DELETE_WINDOW", self.cerrar)

    def _neon_button(self, text, color_a, color_b, command):
        frame = tk.Frame(self.panel, bg=color_a, padx=2, pady=2)
        button = tk.Button(
            frame,
            text=text,
            command=command,
            bg="#071018",
            fg="#EFFFFF",
            activebackground="#102030",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=2,
            highlightbackground=color_a,
            highlightcolor=color_b,
            font=("Segoe UI", 15, "bold"),
            cursor="hand2",
            pady=14,
        )
        button.pack(fill="both", expand=True)
        button.bind("<Enter>", lambda _: button.configure(bg="#102030"))
        button.bind("<Leave>", lambda _: button.configure(bg="#071018"))
        return frame

    def _plain_button(self, text, command):
        frame = tk.Frame(self.panel, bg="#3A4657", padx=2, pady=2)
        button = tk.Button(
            frame,
            text=text,
            command=command,
            bg="#0B1018",
            fg="#D7E2EE",
            activebackground="#151D2B",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=2,
            highlightbackground="#3A4657",
            font=("Segoe UI", 12, "bold"),
            cursor="hand2",
            pady=10,
        )
        button.pack(fill="both", expand=True)
        return frame

    def _draw_background(self, event):
        self.canvas.delete("bg")
        width = event.width
        height = event.height

        self.canvas.create_rectangle(0, 0, width, height, fill="#070A12", outline="", tags="bg")
        for x in range(0, width, 48):
            self.canvas.create_line(x, 0, x, height, fill="#1D2A40", tags="bg")
        for y in range(0, height, 48):
            self.canvas.create_line(0, y, width, y, fill="#1D2A40", tags="bg")

        self.canvas.create_polygon(
            0,
            height * 0.86,
            width * 0.38,
            height * 0.78,
            width * 0.68,
            height * 0.86,
            width,
            height * 0.76,
            width,
            height,
            0,
            height,
            fill="#0D1724",
            outline="",
            tags="bg",
        )

        panel_width = min(620, width - 48)
        panel_height = min(560, height - 40)
        self.canvas.coords(self.panel_window, width / 2, height / 2)
        self.canvas.itemconfigure(
            self.panel_window, width=panel_width, height=panel_height
        )
        self.canvas.tag_lower("bg")

    def iniciar(self):
        self.status_var.set("Activo")
        self.worker.start()

    def detener(self):
        self.status_var.set("Detenido")
        self.worker.stop()

    def actualizar(self):
        if self.update_thread and self.update_thread.is_alive():
            self.queue_log("La actualizacion ya esta en curso.")
            return

        self.status_var.set("Actualizando")
        self.worker.stop()
        self.update_thread = threading.Thread(
            target=self._actualizar_en_segundo_plano, daemon=True
        )
        self.update_thread.start()

    def _actualizar_en_segundo_plano(self):
        try:
            update_from_remote(self.queue_log)
        except Exception as exc:
            self.queue_log(f"No se pudo actualizar: {exc}")
            self.after(0, lambda: self.status_var.set("Listo"))

    def set_port(self, puerto):
        self.after(0, lambda: self.port_var.set(puerto))

    def _scan_port_loop(self):
        if not (self.worker.thread and self.worker.thread.is_alive()):
            puerto = self.worker.encontrar_arduino()
            self.port_var.set(puerto or "Sin conexion")
        self.after(1000, self._scan_port_loop)

    def queue_log(self, mensaje):
        self.log_queue.put(mensaje)

    def _flush_logs(self):
        while not self.log_queue.empty():
            mensaje = self.log_queue.get_nowait()
            if "activo" in mensaje.lower():
                self.status_var.set("Activo")
            elif "deten" in mensaje.lower():
                self.status_var.set("Detenido")
            elif "buscando" in mensaje.lower():
                self.status_var.set("Buscando Arduino")
            elif "actualizacion" in mensaje.lower() or "actualizando" in mensaje.lower():
                self.status_var.set("Actualizando")
        self.after(100, self._flush_logs)

    def cerrar(self):
        self.worker.stop()
        self.destroy()


if __name__ == "__main__":
    try:
        JoystickApp().mainloop()
    except KeyboardInterrupt:
        messagebox.showinfo("Joystick", "Programa detenido.")
