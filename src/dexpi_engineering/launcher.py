"""Portable desktop launcher; the same executable also exposes the existing CLI."""
from datetime import datetime
from pathlib import Path
import sys
import threading
import uuid
import webbrowser

from . import eventlog
from .project import read, create, write
from .project_editor import make_server
from .corrections import digest


def demo_paths():
    root = (Path(sys.executable).parent / "demo" if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parents[2] / "examples" / "parallel-routes")
    project, matrix = root / "project.json", root / "matrix.json"
    if not project.is_file() or not matrix.is_file():
        raise ValueError("The fictional demo files are missing. Extract the entire portable folder.")
    return project, matrix


def review_target(parent):
    parent = Path(parent).expanduser().resolve()
    if not parent.is_dir():
        raise ValueError("Choose an existing folder for review outputs.")
    return parent / f"review-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}"


class LocalSession:
    """Own a loopback-only server; never overwrite any original input."""
    def __init__(self, project_path, matrix_path, output_parent):
        self.target = review_target(output_parent)
        project = read(project_path)
        matrix = read(matrix_path) if matrix_path else None
        self.server = make_server(project, matrix, self.target, port=0)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.1}, daemon=True)
        try:
            self.thread.start()
        except BaseException:
            self.server.server_close()
            raise
        eventlog.emit("desktop_session_started", action="desktop")

    def close(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        eventlog.emit("desktop_session_stopped", action="desktop")


def desktop(smoke=False):
    # Keep Tk out of CLI/MCP startup and allow ordinary headless CLI use.
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog

    root = tk.Tk()
    if smoke:
        root.withdraw()
    root.title("DEXPI Engineering")
    root.minsize(850, 350)
    root.columnconfigure(0, weight=1)
    eventlog.configure()
    frame = ttk.Frame(root, padding=20)
    frame.grid(sticky="nsew")
    frame.columnconfigure(1, weight=1)
    project = tk.StringVar()
    matrix = tk.StringVar()
    parent = tk.StringVar(value=str(Path.home()))
    state = tk.StringVar(value="Choose a project or load the fictional demo.")
    location = tk.StringVar()
    output = tk.StringVar()
    session = None
    stopping = False
    close_pending = False

    ttk.Label(frame, text="DEXPI Engineering", font=("Segoe UI", 18, "bold")).grid(
        row=0, column=0, columnspan=3, sticky="w")
    ttk.Label(frame, text="Local engineering workspace · Draft review only").grid(
        row=1, column=0, columnspan=3, sticky="w", pady=(2, 15))

    def choose_json(var):
        path = filedialog.askopenfilename(parent=root, filetypes=[("JSON file", "*.json"), ("All files", "*.*")])
        if path:
            var.set(path)

    def choose_parent():
        path = filedialog.askdirectory(parent=root, mustexist=True)
        if path:
            parent.set(path)

    fields = []
    for row, name, var, choose in (
        (2, "Project JSON", project, lambda: choose_json(project)),
        (3, "Matrix JSON (optional)", matrix, lambda: choose_json(matrix)),
        (4, "Review output folder", parent, choose_parent),
    ):
        ttk.Label(frame, text=name).grid(row=row, column=0, sticky="w", pady=6)
        field = ttk.Entry(frame, textvariable=var, width=48)
        field.grid(row=row, column=1, sticky="ew", padx=8)
        browse = ttk.Button(frame, text="Browse…", command=choose)
        browse.grid(row=row, column=2)
        fields.extend((field, browse))

    def fail(exc):
        if smoke:
            raise exc
        eventlog.emit("desktop_operation_failed", "ERROR", action="desktop", error_type=type(exc).__name__)
        state.set("Operation refused. See details.")
        messagebox.showerror("DEXPI Engineering", str(exc), parent=root)

    def create_project():
        paths = filedialog.askopenfilenames(parent=root, title="Select reviewed process-context JSON files",
                                            filetypes=[("JSON file", "*.json")])
        if not paths:
            return
        name = simpledialog.askstring("New project", "Project ID:", parent=root)
        if not name or not name.strip():
            return
        dest = filedialog.asksaveasfilename(parent=root, defaultextension=".json",
                                          filetypes=[("JSON file", "*.json")], initialfile="project.json")
        if not dest:
            return
        try:
            model = create(name, [read(path) for path in paths])
            write(dest, model)
            eventlog.audit("project_created", action="desktop", result_sha256=digest(model),
                           revision=model["revision"], output_written=True)
            project.set(dest)
            matrix.set("")
            state.set("Draft created from the selected contexts. Start the workspace.")
        except Exception as exc:
            fail(exc)

    def import_dxf():
        from .import_wizard import show_wizard
        def ready(path, folder):
            project.set(str(path))
            matrix.set("")
            parent.set(str(folder))
            state.set("Imported draft selected. Start workspace to review connections.")
        show_wizard(root, parent.get(), ready)

    def load_demo():
        try:
            p, m = demo_paths()
            project.set(str(p))
            matrix.set(str(m))
            state.set("Fictional ring demo selected. Start the workspace.")
        except Exception as exc:
            fail(exc)

    def open_browser():
        if session is None:
            return
        try:
            if not webbrowser.open(session.url, new=2):
                state.set("Open the local address below in your browser.")
        except Exception:
            state.set("Open the local address below in your browser.")

    def controls(running):
        for widget in fields + [new_button, import_button, demo_button]:
            widget.configure(state="disabled" if running else "normal")
        start_button.configure(state="disabled" if running else "normal")
        open_button.configure(state="normal" if running else "disabled")
        stop_button.configure(state="normal" if running else "disabled")

    def start():
        nonlocal session
        if session is not None or stopping:
            return
        try:
            if not project.get().strip():
                raise ValueError("Select a project JSON file first.")
            if not parent.get().strip():
                raise ValueError("Select a review output folder.")
            state.set("Validating project and preparing the local workspace…")
            root.update_idletasks()
            session = LocalSession(project.get(), matrix.get().strip() or None, parent.get())
            controls(True)
            location.set(session.url)
            output.set(f"New reviews: {session.target}")
            state.set("Workspace running. Keep this launcher open while reviewing.")
            if not smoke:
                open_browser()
        except Exception as exc:
            fail(exc)

    def stop():
        nonlocal stopping
        if session is None or stopping:
            return
        stopping = True
        open_button.configure(state="disabled")
        stop_button.configure(state="disabled")
        state.set("Stopping after the current local request finishes…")
        current = session
        worker = threading.Thread(target=current.close, daemon=True)
        worker.start()

        def finished():
            nonlocal session, stopping
            if worker.is_alive():
                root.after(100, finished)
                return
            session = None
            stopping = False
            controls(False)
            location.set("")
            state.set("Workspace stopped. Saved drafts remain in the review folder.")
            if close_pending:
                root.destroy()
        root.after(100, finished)

    def close():
        nonlocal close_pending
        if session is None:
            root.destroy()
            return
        if messagebox.askyesno("Close workspace", "Stop the local workspace? Export or save any unsaved browser edits first.", parent=root):
            close_pending = True
            stop()

    buttons = ttk.Frame(frame)
    buttons.grid(row=5, column=0, columnspan=3, sticky="w", pady=12)
    new_button = ttk.Button(buttons, text="Create from JSON…", command=create_project)
    import_button = ttk.Button(buttons, text="Import DXF folder…", command=import_dxf)
    demo_button = ttk.Button(buttons, text="Load fictional demo", command=load_demo)
    start_button = ttk.Button(buttons, text="Start workspace", command=start)
    open_button = ttk.Button(buttons, text="Open browser", command=open_browser)
    stop_button = ttk.Button(buttons, text="Stop", command=stop)
    for button in (import_button, new_button, demo_button, start_button, open_button, stop_button):
        button.pack(side="left", padx=(0, 5))
    controls(False)
    ttk.Separator(frame).grid(row=6, column=0, columnspan=3, sticky="ew", pady=(5, 10))
    ttk.Label(frame, textvariable=state, wraplength=590).grid(row=7, column=0, columnspan=3, sticky="w")
    ttk.Entry(frame, textvariable=location, state="readonly").grid(row=8, column=0, columnspan=3, sticky="ew", pady=6)
    ttk.Label(frame, textvariable=output, wraplength=590).grid(row=9, column=0, columnspan=3, sticky="w")
    ttk.Label(frame, text="Localhost only. Original project and matrix files are never overwritten.",
              wraplength=590).grid(row=10, column=0, columnspan=3, sticky="w", pady=(10, 0))
    root.protocol("WM_DELETE_WINDOW", close)
    try:
        if smoke:
            from tempfile import TemporaryDirectory
            from urllib.request import build_opener, ProxyHandler
            with TemporaryDirectory(prefix="dexpi-desktop-smoke-") as tmp:
                parent.set(tmp)
                load_demo()
                start()
                try:
                    if session is None:
                        raise RuntimeError("The desktop workspace did not start")
                    with build_opener(ProxyHandler({})).open(session.url, timeout=10) as response:
                        if response.status != 200 or b"DEXPI Engineering" not in response.read():
                            raise RuntimeError("The desktop workspace did not return editor HTML")
                finally:
                    if session is not None:
                        session.close()
                    root.destroy()
            print("PASS: frozen desktop launcher and local workspace")
        else:
            root.mainloop()
    finally:
        eventlog.close()
    return 0


def main(argv=None):
    # Command arguments retain CLI semantics, including stdio MCP. No desktop
    # output can pollute the protocol when arguments are present.
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--desktop-self-test"]:
        return desktop(smoke=True)
    if args:
        from .cli import main as cli
        return cli(args)
    try:
        return desktop()
    except Exception as exc:
        print(f"Unable to start the desktop launcher: {exc}", file=sys.stderr)
        print("Run DEXPI-Engineering --help for the command-line interface.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
