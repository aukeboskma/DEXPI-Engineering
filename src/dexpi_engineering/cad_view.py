"""Local modelspace rendering with selectable source entities."""
import ezdxf
from .tank_outlines import outlines
from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
from ezdxf.addons.drawing.config import Configuration, BackgroundPolicy


class Paths(svg.SVGRenderBackend):
    def add_strokes(self, d, properties):
        super().add_strokes(d, properties)
        if d:
            self.entities[-1].set("data-handle", properties.handle)

    def add_filling(self, d, properties):
        super().add_filling(d, properties)
        if d:
            self.entities[-1].set("data-handle", properties.handle)


class Drawing(svg.SVGBackend):
    make_backend = staticmethod(Paths)

    def __init__(self):
        super().__init__()
        self.stack = []
        self.labels = {}
        self.attribute_owners = {}

    def enter_entity(self, entity, properties):
        self.stack.append(entity)
        kind = entity.dxftype()
        handle = entity.dxf.handle
        if handle and kind in ("INSERT", "TEXT", "MTEXT", "ATTRIB", "ATTDEF"):
            value = entity.dxf.name if kind == "INSERT" else entity.plain_text()
            self.labels[handle] = [kind, value]
            if kind == "ATTRIB" and handle in self.attribute_owners:
                owner = self.attribute_owners[handle]
                self.labels[handle] = [kind, entity.dxf.tag, value, f"Block #{owner}"]

    def exit_entity(self, entity):
        self.stack.pop()

    def store(self, record, properties):
        super().store(record, properties)
        # Only instance attributes have unique handles across repeated inserts.
        for entity in reversed(self.stack):
            if entity.dxf.handle in self.attribute_owners:
                record.handle = entity.dxf.handle
                return
        for entity in self.stack:
            if entity.dxf.handle in self.labels:
                record.handle = entity.dxf.handle
                break


def cad_view(path, ignore_layers=()):
    ignored = {name.casefold() for name in ignore_layers}
    doc = ezdxf.readfile(path)
    hidden = {layer.dxf.name.casefold() for layer in doc.layers if not layer.is_on()}
    for layer in doc.layers:
        if layer.dxf.name.casefold() in ignored:
            layer.off()
            continue
        layer.on()
        layer.thaw()
    backend = Drawing()
    inserts = [e for e in doc.modelspace().query("INSERT") if e.dxf.layer.casefold() not in ignored]
    backend.attribute_owners = {a.dxf.handle: ref.dxf.handle for ref in inserts
                                for a in ref.attribs if a.dxf.handle}
    config = Configuration(background_policy=BackgroundPolicy.WHITE)
    Frontend(RenderContext(doc), backend, config=config).draw_layout(
        doc.modelspace(), filter_func=lambda e: e.dxf.layer.casefold() not in ignored)
    box = backend.player().bbox()
    if not box.has_data:
        return None
    root = backend.get_xml_root_element(layout.Page(0, 0))
    if not root.get("viewBox"):
        return None
    handles = {path.get("data-handle") for path in root.iter("path")}
    labels = {key: value for key, value in backend.labels.items() if key in handles}
    hidden_handles = [e.dxf.handle for e in doc.modelspace() if e.dxf.layer.casefold() in hidden]
    frames = {}
    for insert in inserts:
        hidden_handles.extend(a.dxf.handle for a in insert.attribs
                              if insert.dxf.layer.casefold() in hidden or a.dxf.layer.casefold() in hidden)
        matrix = insert.matrix44()
        origin = matrix.transform((0, 0, 0))
        x = matrix.transform_direction((1, 0, 0))
        y = matrix.transform_direction((0, 1, 0))
        frames[insert.dxf.handle] = [origin.x, origin.y, x.x, x.y, y.x, y.y]
    owners = {}
    for name, members, bounds in outlines(doc.modelspace(), ignored):
        if not handles.issuperset(members):
            continue
        anchor = members[0]
        labels[anchor] = ["TANK CANDIDATE", name]
        frames[anchor] = [*bounds[:2], 1, 0, 0, 1]
        owners.update(dict.fromkeys(members, anchor))
    for node in root.iter("path"):
        handle = node.get("data-handle")
        if handle in owners:
            node.set("data-handle", owners[handle])
    return dict(frames=frames, hidden=hidden_handles, svg=svg.ET.tostring(root, encoding="unicode"), labels=labels,
                bounds=[box.extmin.x, -box.extmax.y, box.size.x, box.size.y])
