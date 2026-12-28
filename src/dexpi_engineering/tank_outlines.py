"""Review candidates only. A matching saved tank rule is required for import."""
from collections import defaultdict, Counter


def outlines(entities, ignored):
    """Match a level rim, two equal walls and a base or two inward feet."""
    walls, bases = defaultdict(list), defaultdict(list)
    rims = []
    for e in entities:
        layer = e.dxf.layer.casefold()
        if e.dxftype() != "LINE" or layer in ignored:
            continue
        a, b = e.dxf.start, e.dxf.end
        if abs(a.z) > 1e-8 or abs(b.z) > 1e-8:
            continue
        x, right = sorted((round(a.x, 3), round(b.x, 3)))
        y, top = sorted((round(a.y, 3), round(b.y, 3)))
        if x == right and top > y:
            walls[layer,x,top].append((y,e.dxf.handle))
        elif y == top and right > x:
            bases[layer,x,y,1].append((right,e.dxf.handle))
            bases[layer,right,y,-1].append((x,e.dxf.handle))
            rims.append((layer,x,right,y,e.dxf.handle))
    candidates = []
    for layer,x,right,top,rim in rims:
        left_wall, right_wall = walls[layer,x,top], walls[layer,right,top]
        if len(left_wall) != 1 or len(right_wall) != 1:
            continue
        y,left = left_wall[0]
        bottom,rhs = right_wall[0]
        w,h = right-x,top-y
        if bottom != y or not w < h <= 5*w:
            continue
        a,b = bases[layer,x,y,1], bases[layer,right,y,-1]
        if len(a) != 1 or len(b) != 1:
            continue
        if a[0][1] != b[0][1] and not x < a[0][0] < b[0][0] < right:
            continue
        handles = list(dict.fromkeys([rim,left,rhs,a[0][1],b[0][1]]))
        base = "closed" if len(handles) == 4 else f"{a[0][0]-x:.3f}+{right-b[0][0]:.3f}"
        name = f"Tank outline|{layer}|{w:.3f}x{h:.3f}|{base}"
        candidates.append((name,handles,[x,y,right,top]))
    counts = Counter(k for _,handles,_ in candidates for k in handles)
    return [c for c in candidates if all(counts[k] == 1 for k in c[1])]
