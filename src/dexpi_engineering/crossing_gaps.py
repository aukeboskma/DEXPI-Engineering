"""Opt-in draft continuations across a single perpendicular pipe."""
from collections import defaultdict
from math import dist


def bridge(result, pts, candidates, blocked, gap, tol, inserts, issue):
    rows = defaultdict(list)
    segments = []
    for pipe in result["pipes"]:
        vertices = pipe["vertices"]
        segments.extend((a,b,pipe["handle"]) for a,b in zip(vertices,vertices[1:]))
        if pipe["network_group"] in ("unknown","signal"):
            continue
        for key,inner in zip(pipe["endpoints"],(vertices[1],vertices[-2])):
            p = pts[key][0]
            if key in blocked or candidates[key]:
                continue
            for i in (0,1):
                if abs(p[1-i]-inner[1-i]) < 1e-6:
                    rows[i,pipe["layer"].casefold(),round(p[1-i],6)].append(
                        (p[i],key,p[i]>inner[i]))

    obstacles = list(inserts)+[p for p, *_ in pts.values()]
    for (i,layer,level),ends in rows.items():
        j = 1-i
        ends.sort()
        for (x,a,outward),(y,b,inward) in zip(ends,ends[1:]):
            if not outward or inward or abs(y-x-gap)>tol or pts[a][1]==pts[b][1]:
                continue
            if any(x+tol<p[i]<y-tol and abs(p[j]-level)<=tol for p in obstacles):
                continue
            mid = (x+y)/2
            # Reject diagonal crossings, overlaps and multiple intersections.
            crosses = []
            for u,v,h in segments:
                if max(u[i],v[i]) <= x or min(u[i],v[i]) >= y:
                    continue
                if min(u[j],v[j]) > level+tol or max(u[j],v[j]) < level-tol:
                    continue
                if abs(u[j]-v[j]) <= tol:
                    crosses.append(None)
                    break
                intersection = u[i]+(level-u[j])*(v[i]-u[i])/(v[j]-u[j])
                if x < intersection < y:
                    centered = abs(u[i]-v[i])<1e-6 and abs(intersection-mid)<=tol
                    spans = min(u[j],v[j])+tol < level < max(u[j],v[j])-tol
                    crosses.append(h if centered and spans else None)
            if len(crosses)!=1 or crosses[0] in (None,pts[a][1],pts[b][1]):
                continue
            result["links"].append({"a":a,"b":b,"distance":dist(pts[a][0],pts[b][0]),
                "status":"candidate","kind":"crossing_gap","crossed":crosses[0],"direction":None})
            blocked.update((a,b))
            issue("review_crossing_gap",[pts[a][1],pts[b][1],crosses[0]],
                  "Review proposed continuation. The crossing pipe remains separate.")
