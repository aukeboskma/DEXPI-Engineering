"""Generate fictional P&ID geometry for repeatable testing."""
from pathlib import Path
import sys
import ezdxf


def make(path):
    doc = ezdxf.new("R2013")
    doc.units = 4
    for name in ("PROCESS", "UTILITY", "EQUIPMENT", "ANNOTATION"):
        doc.layers.new(name)
    m = doc.modelspace()
    for name in ("TANK", "PUMP", "VALVE", "HEAT_EXCHANGER", "INSTRUMENT"):
        b = doc.blocks.new(name)
        if name == "TANK":
            b.add_lwpolyline([(-10,-12),(10,-12),(10,12),(-10,12)], close=True)
        elif name == "PUMP":
            b.add_circle((0,0), 5)
            b.add_line((-3,-3),(4,0)); b.add_line((4,0),(-3,3))
        elif name == "VALVE":
            b.add_lwpolyline([(-4,-3),(4,3),(4,-3),(-4,3)], close=True)
        elif name == "HEAT_EXCHANGER":
            b.add_lwpolyline([(-10,-6),(10,-6),(10,6),(-10,6)], close=True)
            b.add_line((-10,-6),(10,6))
        else:
            b.add_circle((0,0), 5)
        b.add_attdef("TAG", (0, 9), height=3)
    for name, pos, tag in [
        ("TANK",(0,0),"TA100100"), ("PUMP",(35,0),"PU100100"),
        ("VALVE",(65,0),"YV100100"), ("HEAT_EXCHANGER",(100,0),"WW100100"),
        ("INSTRUMENT",(100,25),"TT100100")]:
        m.add_blockref(name,pos,dxfattribs={"layer":"EQUIPMENT"}).add_auto_attribs({"TAG":tag})
    for a,b in [((10,0),(30,0)), ((40,0),(61,0)), ((69,0),(90,0)), ((110,0),(130,0))]:
        m.add_line(a,b,dxfattribs={"layer":"PROCESS"})
    # A crossing utility line is deliberately not joined to the product pipe.
    m.add_line((50,-20),(50,20),dxfattribs={"layer":"UTILITY"})
    m.add_text("FICTIONAL DEMO",dxfattribs={"layer":"ANNOTATION","height":3,"insert":(0,35)})
    doc.saveas(path)


if __name__ == "__main__":
    make(Path(sys.argv[1]) if len(sys.argv)>1 else Path("demo.dxf"))
