"""Offline editor for reusable DXF block definitions."""
import json
from pathlib import Path
from copy import deepcopy

from .extract import validate_rules

TYPES = ("OperatedValve", "ButterflyValve", "CentrifugalPump", "Tank", "HeatExchanger")


def show_models(parent, rules, accept):
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog, simpledialog
    validate_rules(rules)
    blocks = rules["blocks"]
    win = tk.Toplevel(parent)
    win.title("Model Editor")
    win.transient(parent)
    win.grab_set()
    win.geometry("920x600")
    win.minsize(800,520)
    left = ttk.Frame(win,padding=12)
    left.pack(side="left",fill="y")
    ttk.Label(left,text="CAD block models").pack(anchor="w")
    names = tk.Listbox(left,width=26,exportselection=False)
    names.pack(fill="both",expand=True,pady=8)
    panel = ttk.Frame(win,padding=12)
    panel.pack(fill="both",expand=True)
    toolbar = ttk.Frame(panel)
    toolbar.pack(fill="x")
    title = ttk.Label(toolbar)
    title.pack(side="left")
    preview = tk.Canvas(panel,bg="#f6f9fc",height=175,highlightthickness=0)
    preview.pack(fill="both",expand=True,pady=8)
    ttk.Label(panel,text="Port name      X      Y      Medium (blank to infer from pipe)").pack(anchor="w")
    ports = tk.Text(panel,height=5,wrap="none",font=("Consolas",10))
    ports.pack(fill="x",pady=4)
    ttk.Label(panel,text="Valve states · one per line, e.g. Open = A,B | C,D   or   Closed =").pack(anchor="w")
    states = tk.Text(panel,height=4,font=("Consolas",10))
    states.pack(fill="x",pady=4)
    buttons = ttk.Frame(panel)
    buttons.pack(fill="x",pady=6)
    selected = None
    original = None

    def draw(*_):
        preview.delete("all")
        if not selected:
            return
        model = blocks[selected]
        points = model.get("ports",{})
        w,h = preview.winfo_width(),preview.winfo_height()
        scale = min((w-120)/2,(h-70)/2)/max([1]+[abs(v) for xy in points.values() for v in xy])
        x,y = w/2,h/2
        preview.create_line(0,y,w,y,fill="#c8d6e5")
        preview.create_line(x,0,x,h,fill="#c8d6e5")
        preview.create_text(10,10,text="Local port coordinates",anchor="nw",fill="#52687d")
        for key,(a,b) in points.items():
            u,v = x+a*scale,y-b*scale
            preview.create_oval(u-5,v-5,u+5,v+5,fill="#047868",outline="white")
            preview.create_text(u,v-14,text=key,fill="#16334c")

    def refresh():
        names.delete(0,"end")
        for key in blocks:
            if blocks[key]["class"] in TYPES:
                names.insert("end",key)

    def select(*_):
        nonlocal selected, original
        if not names.curselection():
            return
        selected = names.get(names.curselection()[0])
        model = blocks[selected]
        title.configure(text=selected+"   ·   "+model["class"])
        ports.delete("1.0","end")
        for key,(x,y) in model.get("ports",{}).items():
            medium = model.get("port_media",{}).get(key,"")
            ports.insert("end",f"{key}    {x}    {y}    {medium}\n")
        states.configure(state="normal")
        states.delete("1.0","end")
        for key,groups in model.get("states",{}).items():
            states.insert("end",key+" = "+" | ".join(",".join(g) for g in groups)+"\n")
        if model["class"] not in TYPES[:2]:
            states.configure(state="disabled")
        original = (ports.get("1.0","end"),states.get("1.0","end"))
        draw()

    def update():
        nonlocal original
        current = (ports.get("1.0","end"),states.get("1.0","end"))
        if not selected or current == original:
            return True
        try:
            revised = edit_definition(rules,selected,ports.get("1.0","end"),states.get("1.0","end"))
        except (ValueError,KeyError) as exc:
            messagebox.showerror("Model Editor",str(exc),parent=win)
            return False
        blocks[selected] = revised
        original = current
        draw()
        return True

    def change(*_):
        if not update():
            names.selection_clear(0,"end")
            names.selection_set(names.get(0,"end").index(selected))
            return
        select()

    def duplicate():
        if not selected or not update():
            return
        key = simpledialog.askstring("Copy model","New CAD block name",parent=win)
        if not key or not key.strip():
            return
        key = key.strip()
        if key.casefold() in {k.casefold() for k in blocks}:
            messagebox.showerror("Model Editor","That block already exists.",parent=win)
            return
        blocks[key] = deepcopy(blocks[selected])
        refresh()
        names.selection_set("end")
        names.see("end")
        select()

    def save():
        if update():
            path = filedialog.asksaveasfilename(parent=win,defaultextension=".json",
                                                filetypes=[("Recognition rules","*.json")])
            if path:
                try:
                    Path(path).write_text(json.dumps(rules,indent=2,ensure_ascii=False),encoding="utf-8")
                except OSError as exc:
                    messagebox.showerror("Model Editor",str(exc),parent=win)

    def close(apply=False):
        if apply:
            if not update():
                return
            accept(rules)
        win.destroy()
        parent.grab_set()

    ttk.Button(left,text="Copy as new block…",command=duplicate).pack(fill="x")
    for label,command in [("Update diagram",update),("Save library as…",save),
                          ("Apply to wizard",lambda:close(True)),("Cancel",close)]:
        ttk.Button(buttons,text=label,command=command).pack(side="left",padx=3)
    win.protocol("WM_DELETE_WINDOW",close)
    names.bind("<<ListboxSelect>>",change)
    preview.bind("<Configure>",draw)
    refresh()
    names.selection_set(0)
    select()
    return win


def edit_definition(rules, name, port_text, state_text):
    model = deepcopy(rules["blocks"][name])
    ports,media,states = {},{},{}
    for line in port_text.splitlines():
        if not line.strip():
            continue
        fields = line.split(maxsplit=3)
        if len(fields)<3 or fields[0] in ports:
            raise ValueError("Use a unique port name followed by X and Y coordinates.")
        key,x,y = fields[:3]
        ports[key] = [float(x),float(y)]
        if len(fields)==4:
            media[key] = fields[3].strip()
    if not ports:
        raise ValueError("Define at least one port.")
    for line in state_text.splitlines():
        if not line.strip():
            continue
        key,sep,text = line.partition("=")
        key = key.strip()
        if not sep or key in states:
            raise ValueError("Use a unique state name followed by = and its port groups.")
        states[key] = [[v.strip() for v in g.split(",")] for g in text.split("|")] if text.strip() else []
    model.update(ports=ports,port_media=media,states=states)
    validate_rules({**rules,"blocks":{**rules["blocks"],name:model}})
    return model
