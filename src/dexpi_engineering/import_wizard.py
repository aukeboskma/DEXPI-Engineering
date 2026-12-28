"""Desktop batch import dialog. All drawing files remain on the workstation."""
from pathlib import Path
from queue import Queue, Empty
import json
import threading
import tempfile
import webbrowser
from datetime import datetime
import uuid

from .dxf_import import drawings, inspect_drawing, import_folder

TEMPLATE = {
    "snap_tolerance": 0.1, "pipe_layers": {"PROCESS": "product"},
    "ignore_layers": ["ANNOTATION"], "tag_attributes": ["TAG", "TAGNAME"],
    "blocks": {
        "TANK": {"class": "Tank", "ports": {"out": [10, 0]}},
        "PUMP": {"class": "CentrifugalPump", "ports": {"in": [-5, 0], "out": [5, 0]}},
        "VALVE": {"class": "OperatedValve", "ports": {"left": [-4, 0], "right": [4, 0]}},
        "OPC_IN": {"class": "FlowInPipeOffPageConnector", "ports": {"P": [0, 0]},
                   "code_attribute": "CODE", "drawing_attribute": "DRAWING"},
        "OPC_OUT": {"class": "FlowOutPipeOffPageConnector", "ports": {"P": [0, 0]},
                    "code_attribute": "CODE", "drawing_attribute": "DRAWING"},
    },
}


def preview_drawing(path, rules, target):
    from hashlib import sha256
    from .cad_view import cad_view
    from .dxf_import import to_context
    from .project import create
    from .project_editor import write_editor

    if not isinstance(rules, dict) or not isinstance(rules.get("blocks"), dict):
        raise ValueError("Provide a rules object with a blocks dictionary.")
    draft = {"source": {"sha256": sha256(path.read_bytes()).hexdigest()},
             "objects": [], "pipes": [], "links": [], "summary": {}, "findings": []}
    context = to_context(draft, path.stem)
    context["supplied_context"]["dxf_import"].update(cad=cad_view(path, rules.get("ignore_layers", [])), rules=rules)
    write_editor(target, create("CAD preview", [context]))


def show_wizard(root, output_parent, on_project):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    win=tk.Toplevel(root)
    win.title("Import DXF folder")
    win.geometry("920x720")
    win.minsize(720,550)
    win.transient(root)
    win.grab_set()
    win.columnconfigure(0,weight=1)
    win.rowconfigure(3,weight=1)
    folder=tk.StringVar()
    dest=tk.StringVar(value=output_parent)
    name=tk.StringVar(value="New project")
    status=tk.StringVar(value="Choose a folder of DXF files.")
    paths=[]
    records={}
    running=False
    output=None
    result=None
    events=Queue()

    form=ttk.Frame(win,padding=12)
    form.grid(row=0,column=0,sticky="ew")
    form.columnconfigure(1,weight=1)
    controls=[]
    def select_folder():
        chosen=filedialog.askdirectory(parent=win,title="Select DXF folder")
        if chosen:
            folder.set(chosen); scan()
    def choose_output():
        chosen=filedialog.askdirectory(parent=win,title="Select output parent")
        if chosen: dest.set(chosen)
    for i,(label,var,command) in enumerate((("DXF folder",folder,select_folder),("Output parent",dest,choose_output),("Project ID",name,None))):
        ttk.Label(form,text=label).grid(row=i,column=0,sticky="w",pady=3)
        field=ttk.Entry(form,textvariable=var)
        field.grid(row=i,column=1,sticky="ew",padx=8)
        controls.append(field)
        if command:
            b=ttk.Button(form,text="Browse…",command=command)
            b.grid(row=i,column=2)
            controls.append(b)
    ttk.Label(win,text="Recognition rules · load a library or edit its models.",
              padding=(12,0)).grid(row=1,column=0,sticky="w")
    rules=tk.Text(win,height=10,wrap="none",font=("Consolas",10))
    rules.grid(row=2,column=0,sticky="ew",padx=12,pady=5)
    rules.insert("1.0",json.dumps(TEMPLATE,indent=2))
    def model_editor():
        from .model_editor import show_models
        def accept_models(config):
            rules.delete("1.0","end")
            rules.insert("1.0",json.dumps(config,indent=2,ensure_ascii=False))
            status.set("Models updated. Preview or import to apply the new rules.")
        try:
            show_models(win,json.loads(rules.get("1.0","end-1c")),accept_models)
        except Exception as exc:
            messagebox.showerror("Model Editor",str(exc),parent=win)
    models=ttk.Button(win,text="Model Editor…",command=model_editor)
    models.grid(row=1,column=0,sticky="e",padx=12)
    controls.append(models)
    table_frame=ttk.Frame(win,padding=(12,4))
    table_frame.grid(row=3,column=0,sticky="nsew")
    table_frame.columnconfigure(0,weight=1);table_frame.rowconfigure(0,weight=1)
    tree=ttk.Treeview(table_frame,columns=("name","status","objects","pipes","findings"),show="headings",selectmode="browse")
    for key,label,width in (("name","Drawing",300),("status","Status",110),("objects","Objects",80),("pipes","Pipes",80),("findings","Findings",80)):
        tree.heading(key,text=label);tree.column(key,width=width,stretch=key=="name")
    scroll=ttk.Scrollbar(table_frame,orient="vertical",command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.grid(row=0,column=0,sticky="nsew");scroll.grid(row=0,column=1,sticky="ns")
    tree.tag_configure("failed",foreground="#b42336")
    tree.tag_configure("review",foreground="#996515")
    tree.tag_configure("imported",foreground="#187650")
    progress=ttk.Progressbar(win,mode="determinate")
    progress.grid(row=4,column=0,sticky="ew",padx=12,pady=4)
    ttk.Label(win,textvariable=status,wraplength=860,padding=(12,4)).grid(row=5,column=0,sticky="w")
    bar=ttk.Frame(win,padding=12);bar.grid(row=6,column=0,sticky="ew")

    def scan():
        nonlocal paths,output,result
        try:
            if not folder.get().strip(): raise ValueError("Select a DXF folder first")
            paths=drawings(folder.get())
            records.clear();output=None;result=None
            tree.delete(*tree.get_children())
            for ix,p in enumerate(paths):tree.insert("","end",iid=str(ix),values=(p.name,"Pending","","",""))
            progress.configure(maximum=max(1,len(paths)),value=0)
            status.set(f"{len(paths)} DXF file(s) found. Inspect a drawing and confirm recognition rules before importing.")
            use.configure(state="disabled");review.configure(state="disabled")
        except Exception as exc:
            messagebox.showerror("DXF folder",str(exc),parent=win)
    def load_rules_file():
        path=filedialog.askopenfilename(parent=win,filetypes=[("JSON file","*.json")])
        if path:
            try:
                content=Path(path).read_text(encoding="utf-8")
                json.loads(content)
                rules.delete("1.0","end");rules.insert("1.0",content)
            except Exception as exc: messagebox.showerror("Recognition rules",str(exc),parent=win)
    def selected():
        selection=tree.selection()
        if not selection: raise ValueError("Select a drawing row first")
        return int(selection[0])
    def choose_layers():
        import ezdxf
        try:
            doc = ezdxf.readfile(paths[selected()])
            config = json.loads(rules.get("1.0","end-1c"))
            excluded = {s.casefold():s for s in config.get("ignore_layers", [])}
            layers = {layer.dxf.name.casefold():layer.dxf.name for layer in doc.layers}
            layers.update({e.dxf.layer.casefold():e.dxf.layer for e in doc.modelspace()})
        except Exception as exc:
            messagebox.showerror("Layers",str(exc),parent=win)
            return
        dialog=tk.Toplevel(win)
        dialog.title("Drawing layers")
        dialog.transient(win)
        dialog.grab_set()
        ttk.Label(dialog,text="Select layers to exclude from preview and recognition across the folder.",padding=10).pack()
        names=sorted(layers)
        frame=ttk.Frame(dialog)
        frame.pack(fill="both",expand=True)
        choices=tk.Listbox(frame,selectmode="multiple",exportselection=False,height=20)
        scroll=ttk.Scrollbar(frame,command=choices.yview)
        choices.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y")
        choices.pack(fill="both",expand=True)
        for i,key in enumerate(names):
            choices.insert("end",layers[key])
            if key in excluded: choices.selection_set(i)
        def close_layers():
            dialog.destroy()
            win.grab_set()
        def apply_layers():
            for key in names: excluded.pop(key,None)
            for i in choices.curselection(): excluded[names[i]]=layers[names[i]]
            config["ignore_layers"]=sorted(excluded.values(),key=str.casefold)
            rules.delete("1.0","end")
            rules.insert("1.0",json.dumps(config,indent=2,ensure_ascii=False))
            status.set("Layer exclusions updated. Preview again or import the folder to apply.")
            close_layers()
        ttk.Button(dialog,text="Apply exclusions",command=apply_layers).pack(pady=8)
        dialog.protocol("WM_DELETE_WINDOW",close_layers)
    layers_button=ttk.Button(form,text="Exclude layers…",command=choose_layers)
    layers_button.grid(row=2,column=2)
    controls.append(layers_button)
    def details():
        try:
            ix=selected()
            if ix in records:
                data=records[ix]
                if output and data.get("directory"):
                    detail=output/data["directory"]/"extraction.json"
                    data=json.loads(detail.read_text(encoding="utf-8"))
            else: data=inspect_drawing(paths[ix])
            dialog=tk.Toplevel(win);dialog.title(paths[ix].name+" · details");dialog.geometry("760x560")
            txt=tk.Text(dialog,wrap="word");txt.pack(fill="both",expand=True)
            txt.insert("1.0",json.dumps(data,indent=2,ensure_ascii=False));txt.configure(state="disabled")
        except Exception as exc: messagebox.showerror("Drawing details",str(exc),parent=win)
    def open_review():
        try:
            row=records[selected()]
            if row.get("directory") and output:
                webbrowser.open((output/row["directory"]/"connection-review.html").resolve().as_uri())
            else: raise ValueError("This drawing has no imported review.")
        except Exception as exc: messagebox.showerror("Connection review",str(exc),parent=win)
    def locked(value):
        nonlocal running
        running=value
        for widget in controls+[scan_button,load_button,inspect_button,preview_button,run_button]:
            widget.configure(state="disabled" if value else "normal")
        rules.configure(state="disabled" if value else "normal")
        use.configure(state="disabled");review.configure(state="disabled")
    def start():
        nonlocal output,result
        try:
            if not folder.get().strip() or not paths or drawings(folder.get())!=paths:
                raise ValueError("Scan the current folder first")
            if not dest.get().strip() or not Path(dest.get()).is_dir() or not name.get().strip():
                raise ValueError("Select an output parent and enter a project ID")
            content=rules.get("1.0","end-1c")
            json.loads(content)
            if not messagebox.askyesno("Confirm draft import","Use these recognition rules for all selected drawings? Inspect unmatched geometry before accepting the resulting draft.",parent=win):return
            output=Path(dest.get())/f"dxf-import-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}"
            result=None;records.clear()
            for ix,p in enumerate(paths):tree.item(str(ix),values=(p.name,"Pending","","",""),tags=())
            locked(True)
            progress.configure(value=0)
            source,project_id,target=folder.get(),name.get().strip(),output
            def worker():
                try:
                    with tempfile.TemporaryDirectory() as tmp:
                        path=Path(tmp)/"rules.json";path.write_text(content,encoding="utf-8")
                        data=import_folder(source,path,target,project_id,lambda i,n,row:events.put(("row",(i,n,row))))
                    events.put(("done",data))
                except Exception as exc: events.put(("error",str(exc)))
            threading.Thread(target=worker,daemon=True).start()
            win.after(100,poll)
        except Exception as exc: messagebox.showerror("Import refused",str(exc),parent=win)
    def poll():
        nonlocal result
        try:
            while True:
                kind,data=events.get_nowait()
                if kind=="row":
                    i,n,row=data;info=row.get("summary",{})
                    tree.item(str(i-1),values=(row["file"],row["status"].title(),info.get("objects",""),info.get("pipes",""),info.get("findings","")),tags=(row["status"],))
                    if row["status"]!="processing":records[i-1]=row;progress.configure(value=i)
                    status.set(f"{i}/{n} · {row['file']} · {row['status']}")
                elif kind=="done":
                    result=data;locked(False)
                    status.set(f"{data['imported']}/{data['total']} imported · {data['failed']} failed. Output: {output}")
                    use.configure(state="normal" if data.get("project") else "disabled")
                    review.configure(state="normal")
                    return
                else:
                    locked(False);status.set("Import failed. See details.");messagebox.showerror("Import failed",data,parent=win);return
        except Empty: win.after(100,poll)
    def accept():
        if not result or not result.get("project"):return
        if result["failed"] and not messagebox.askyesno("Partial project",f"{result['failed']} drawing(s) failed. Open this incomplete draft for review?",parent=win):return
        on_project(output/result["project"],output)
        win.destroy()
    def close():
        if running:
            messagebox.showinfo("Import running","Wait for the current batch to finish before closing.",parent=win)
        else:win.destroy()
    scan_button=ttk.Button(bar,text="Scan folder",command=scan);scan_button.pack(side="left",padx=3)
    load_button=ttk.Button(bar,text="Load rules…",command=load_rules_file);load_button.pack(side="left",padx=3)
    def preview():
        try:
            path = paths[selected()]
            if not dest.get().strip() or not Path(dest.get()).is_dir():
                raise ValueError("Choose an existing output parent.")
            target = Path(dest.get()).resolve()/f"cad-preview-{uuid.uuid4().hex}.html"
            preview_drawing(path, json.loads(rules.get("1.0","end-1c")), target)
            status.set(f"Preview saved to {target.name}. Export rules there, then use Load rules here.")
            webbrowser.open(target.as_uri()+"#cad")
        except Exception as exc:
            messagebox.showerror("CAD preview", str(exc), parent=win)
    preview_button=ttk.Button(bar,text="Preview CAD",command=preview)
    preview_button.pack(side="left",padx=3)
    inspect_button=ttk.Button(bar,text="Drawing details",command=details);inspect_button.pack(side="left",padx=3)
    run_button=ttk.Button(bar,text="Import folder",command=start);run_button.pack(side="left",padx=3)
    review=ttk.Button(bar,text="Review drawing",command=open_review,state="disabled");review.pack(side="left",padx=3)
    use=ttk.Button(bar,text="Open project",command=accept,state="disabled");use.pack(side="right",padx=3)
    win.protocol("WM_DELETE_WINDOW",close)
    return win
