"""Windows controller for the local TRELLIS.2 Studio process."""
import json
import os
from pathlib import Path
from queue import Queue, Empty
import socket
import subprocess
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
import webbrowser

BASE = Path(__file__).resolve().parent
CONFIG = Path(os.getenv("LOCALAPPDATA", Path.home())) / "TrellisStudio/settings.json"
PYTHON = ".venv/Scripts/python.exe"
REQUIRED = [PYTHON, "assets/hdri/forest.exr", "trellis2/modules/sparse/attention/sdpa_varlen.py"]


def prepare(root, output, port):
    missing = [name for name in REQUIRED if not (root / name).is_file()]
    if missing:
        raise ValueError("Choose a patched Microsoft TRELLIS.2 folder. Missing files:\n"
                         + "\n".join(missing))
    output.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TRELLIS_ROOT=str(root), TRELLIS_OUTPUT_DIR=str(output),
               TRELLIS_PORT=str(port), PYTHONPATH=str(root), PYTHONUTF8="1",
               ATTN_BACKEND="sdpa", SPARSE_ATTN_BACKEND="sdpa",
               SPARSE_CONV_BACKEND="flex_gemm", OPENCV_IO_ENABLE_OPENEXR="1",
               GRADIO_SHARE="False")
    env.setdefault("HF_HUB_CACHE", str(root.parent / "hf_cache/hub"))
    return [str(root / PYTHON), "-u", str(BASE / "studio/trellis_studio.py")], env


def open_studio(url):
    for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if key in os.environ:
            edge = Path(os.environ[key]) / "Microsoft/Edge/Application/msedge.exe"
            if edge.is_file():
                try:
                    subprocess.Popen([str(edge), "--app=" + url])
                    return
                except OSError:
                    continue
    webbrowser.open(url)


def monitor(process, events):
    with process.stdout as stream:
        for line in stream:
            events.put(line)
    events.put(process.wait())


class Desktop:
    def __init__(self, window):
        self.window = window
        self.process = None
        self.events = Queue()
        window.title("TRELLIS.2 Studio")
        window.minsize(660, 470)
        window.geometry("790x560")
        window.protocol("WM_DELETE_WINDOW", self.close)
        panel = ttk.Frame(window, padding=24)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(7, weight=1)
        ttk.Label(panel, text="TRELLIS.2   /   Studio", font=("Segoe UI", 20, "bold")).grid(sticky="w")
        try:
            settings = json.loads(CONFIG.read_text(encoding="utf8"))
            if not isinstance(settings, dict):
                settings = {}
        except (OSError, ValueError):
            settings = {}
        root = BASE.parent / "TRELLIS.2"
        if (BASE / "TRELLIS.2").is_dir():
            root = BASE / "TRELLIS.2"
        self.paths = []
        self.controls = []
        for i, (name, default) in enumerate([
            ("TRELLIS.2 installation", root),
            ("Output folder", os.getenv("TRELLIS_OUTPUT_DIR", "")),
        ]):
            row = 1 + 2*i
            label = name if not i else name + "   ·   Leave blank to use outputs beside the installation"
            ttk.Label(panel, text=label).grid(row=row, columnspan=2, sticky="w", pady=(14, 4))
            value = tk.StringVar(value=settings.get(name, str(default)))
            entry = ttk.Entry(panel, textvariable=value)
            entry.grid(row=row+1, column=0, sticky="ew", ipady=4)
            button = ttk.Button(panel, text="Browse…", command=lambda v=value: self.pick(v))
            button.grid(row=row+1, column=1, padx=(8, 0))
            self.paths.append((name, value))
            self.controls.extend([entry, button])
        bar = ttk.Frame(panel)
        bar.grid(row=5, columnspan=2, sticky="ew", pady=16)
        self.start_btn = ttk.Button(bar, text="Start Studio", command=self.start)
        self.stop_btn = ttk.Button(bar, text="Stop", command=self.stop, state="disabled")
        for button in (self.start_btn, self.stop_btn,
                       ttk.Button(bar, text="Open outputs", command=self.outputs),
                       ttk.Button(bar, text="Setup guide", command=lambda: subprocess.Popen(["notepad.exe", str(BASE / "README.md")]))):
            button.pack(side="left", padx=(0, 8))
        self.status = tk.StringVar(value="Select your installation to begin.")
        ttk.Label(panel, textvariable=self.status).grid(row=6, columnspan=2, sticky="w")
        self.log = ScrolledText(panel, height=8, width=50, bg="#101c2c", fg="#c3eadb",
                                font=("Consolas", 10), padx=12, pady=10, state="disabled")
        self.log.grid(row=7, columnspan=2, sticky="nsew", pady=(8, 0))
        window.after(100, self.poll)

    def pick(self, value):
        path = filedialog.askdirectory(mustexist=True)
        if path:
            value.set(path)

    def folders(self):
        source, dest = [v.get().strip() for _, v in self.paths]
        if not Path(source).is_absolute() or (dest and not Path(dest).is_absolute()):
            raise ValueError("Use Browse to select full folder paths.")
        root = Path(source)
        return root, Path(dest) if dest else root.parent / "outputs"

    def outputs(self):
        try:
            _, output = self.folders()
            output.mkdir(parents=True, exist_ok=True)
            os.startfile(str(output))
        except (ValueError, OSError) as error:
            messagebox.showerror("Output folder", str(error))

    def start(self):
        try:
            root, output = self.folders()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            command, env = prepare(root, output, port)
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps({k: v.get() for k, v in self.paths}), encoding="utf8")
            self.process = subprocess.Popen(command, cwd=root, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, encoding="utf8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, ValueError) as error:
            messagebox.showerror("Cannot start Studio", str(error))
            return
        self.url = f"http://127.0.0.1:{port}"
        self.stopping = False
        self.status.set("Loading models… First launch may download several GB.")
        for widget in self.controls + [self.start_btn]:
            widget.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        Thread(target=monitor, args=(self.process, self.events), daemon=True).start()

    def poll(self):
        for _ in range(100):
            try:
                event = self.events.get_nowait()
            except Empty:
                break
            if isinstance(event, int):
                self.process = None
                self.status.set("Stopped." if self.stopping else f"Studio exited ({event}). See log below.")
                self.stop_btn.configure(state="disabled")
                self.start_btn.configure(text="Start Studio", command=self.start)
                for widget in self.controls + [self.start_btn]:
                    widget.configure(state="normal")
            elif event.strip() == "TRELLIS_STUDIO_READY":
                if not self.stopping and self.process.poll() is None:
                    self.status.set("Running locally at " + self.url)
                    self.start_btn.configure(text="Open Studio", state="normal",
                                             command=lambda: open_studio(self.url))
                    open_studio(self.url)
            else:
                self.log.configure(state="normal")
                self.log.insert("end", event)
                self.log.delete("1.0", "end-1001lines")
                self.log.see("end")
                self.log.configure(state="disabled")
        self.window.after(100, self.poll)

    def stop(self):
        if self.process and self.process.poll() is None:
            if not messagebox.askyesno("Stop Studio?", "Any running generation will be interrupted. Stop now?"):
                return False
            self.stopping = True
            self.process.terminate()
            self.status.set("Stopping…")
            self.start_btn.configure(state="disabled")
            self.stop_btn.configure(state="disabled")
        return True

    def close(self):
        if self.stop():
            self.window.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Desktop(window)
    window.mainloop()
