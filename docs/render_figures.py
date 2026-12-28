"""Render original English-language documentation diagrams with fictional data.

Optional documentation dependency: Pillow. Run from repository root.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT=Path(__file__).parent/"images"
OUT.mkdir(exist_ok=True)
W,H=1440,820
C={"navy":"#132D44","ink":"#20384D","muted":"#587184","paper":"#F1F5F8","white":"#FFFFFF",
   "border":"#CAD8E2","blue":"#087DA5","green":"#17895C","green_bg":"#DFF3E6","orange":"#C78325","orange_bg":"#FFF1D8","grey":"#9AABB7"}
def font(n,b=False):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans"+("-Bold" if b else "")+".ttf",n)
def canvas(title,subtitle):
    im=Image.new("RGB",(W,H),C["paper"]);d=ImageDraw.Draw(im)
    d.rectangle((0,0,W,118),fill=C["navy"])
    d.text((48,23),title,font=font(33,True),fill=C["white"])
    d.text((48,70),subtitle,font=font(20),fill="#C2D4E1")
    return im,d
def text(d,x,y,s,n=23,b=False,color="ink"):
    d.text((x,y),s,font=font(n,b),fill=C.get(color,color))
def box(d,bounds,fill="white",outline="border",r=12,width=2):
    d.rounded_rectangle(bounds,radius=r,fill=C[fill],outline=C[outline],width=width)
def line(d,pts,color="green",width=7):
    d.line(pts,fill=C[color],width=width,joint="curve")
def arrow(d,a,b,color="green"):
    line(d,[a,b],color,5)
    x,y=b
    if a[0]<b[0]: p=[(x,y),(x-15,y-9),(x-15,y+9)]
    elif a[0]>b[0]: p=[(x,y),(x+15,y-9),(x+15,y+9)]
    elif a[1]<b[1]: p=[(x,y),(x-9,y-15),(x+9,y-15)]
    else:p=[(x,y),(x-9,y+15),(x+9,y+15)]
    d.polygon(p,fill=C[color])
def valve(d,x,y,on=True):
    col=C["green" if on else "grey"]
    d.polygon([(x-24,y-17),(x,y),(x-24,y+17)],fill=col)
    d.polygon([(x+24,y-17),(x,y),(x+24,y+17)],fill=col)
    d.line([(x,y-3),(x,y-30)],fill=col,width=5)
    d.rounded_rectangle((x-13,y-48,x+13,y-29),radius=4,outline=col,width=4)
def tank(d,x,y,label):
    d.rounded_rectangle((x-38,y-65,x+38,y+55),radius=14,fill="#E8F0F5",outline=C["ink"],width=3)
    d.rectangle((x-33,y+10,x+33,y+46),fill="#BDE3D1")
    text(d,x-62,y+70,label,17,True)
def connector(d,x,y,name):
    d.polygon([(x-23,y-20),(x+8,y-20),(x+23,y),(x+8,y+20),(x-23,y+20)],fill=C["green_bg"],outline=C["green"],width=3)
    text(d,x-40,y-52,name,16,True)
def project():
    im,d=canvas("Multi-drawing process model","Independent P&IDs with reviewed off-page connections · fictional example")
    box(d,(40,145,700,535));box(d,(740,145,1400,535))
    text(d,68,168,"P&ID A  /  Source",26,True);text(d,768,168,"P&ID B  /  Destination",26,True)
    text(d,68,207,"Drawing revision 1",18,color="muted");text(d,768,207,"Drawing revision 1",18,color="muted")
    tank(d,165,350,"SOURCE");line(d,[(203,350),(620,350)]);valve(d,375,350);text(d,318,400,"YV100100",18,True)
    connector(d,645,350,"OUT L1");connector(d,795,350,"IN L1");line(d,[(820,350),(1225,350)]);tank(d,1263,350,"DESTINATION")
    arrow(d,(673,350),(767,350));text(d,665,270,"Reviewed",16,True,"green")
    box(d,(40,570,1400,772));text(d,70,592,"Connector review",25,True)
    fields=[("Source","A / OUT L1"),("Destination","B / IN L1"),("Medium","product"),("Evidence","Matching labels"),("Status","Draft link")]
    for j,(k,v) in enumerate(fields):
        x=72+j*268;text(d,x,651,k,17,color="muted");text(d,x,686,v,20,True,"green" if j==4 else "ink")
    im.save(OUT/"multi-drawing-project.png")
def activation():
    im,d=canvas("Activation matrix and expected route","Step selection determines explicit component port states; unknown states remain blocked")
    box(d,(45,145,1395,392))
    text(d,72,168,"Sequence: TRANSFER",26,True);text(d,900,175,"External step tag: Demo.Step",19,color="muted")
    cols=[74,325,645,1010];headers=["Object","Step 10 · Idle","Step 20 · Transfer","State mapping"]
    for x,h in zip(cols,headers):text(d,x,225,h,19,True)
    d.line((72,260,1360,260),fill=C["border"],width=2)
    text(d,74,291,"YV100100",22,True);box(d,(324,274,590,340),fill="paper");text(d,345,293,"Inactive · closed",20)
    box(d,(645,274,955,340),fill="green_bg",outline="green");text(d,667,293,"Active · open",20,True,"green")
    text(d,1010,291,"L ↔ R (open)",20)
    for y,active,title in ((420,False,"Step 10 · No connected path"),(608,True,"Step 20 · Expected connected path")):
        box(d,(45,y,1395,y+163));text(d,72,y+14,title,23,True,"green" if active else "ink")
        x1,x2=235,1170;cy=y+100
        line(d,[(x1,cy),(x2,cy)],"green" if active else "grey",6)
        valve(d,540,cy,active);connector(d,735,cy,"OUT");connector(d,855,cy,"IN")
        text(d,84,cy-5,"SOURCE",19,True);text(d,1190,cy-5,"DESTINATION",18,True)
    im.save(OUT/"activation-matrix-route.png")
def architecture():
    im,d=canvas("Read-only MCP architecture","Local AI can query a fixed engineering revision without control-system access")
    box(d,(70,166,425,330));text(d,95,190,"Local AI client",28,True);text(d,95,240,"Model + MCP host",22,color="muted")
    box(d,(545,166,1370,330));text(d,572,190,"DEXPI Engineering MCP",28,True);text(d,572,240,"stdio · read-only tools · fixed snapshot",22,color="muted")
    arrow(d,(425,246),(545,246),"blue")
    for x,title,desc in [(70,"Project model","Drawings + reviewed links"),(525,"Activation matrices","Step and port-state definitions"),(980,"Route validation","Expected connectivity")]:
        box(d,(x,468,x+390,655));text(d,x+24,494,title,24,True);text(d,x+24,549,desc,17,color="muted")
        arrow(d,(x+195,468),(x+195,390),"blue");line(d,[(x+195,390),(960,390)],"blue",4)
    line(d,[(960,390),(960,330)],"blue",4)
    box(d,(545,704,1370,768),fill="green_bg",outline="green");text(d,570,724,"No PLC writes · No arbitrary file access · No listener",21,True,"green")
    im.save(OUT/"mcp-architecture.png")

def process_validation():
    im,d=canvas("Offline process validation","Illustration · fictional product ring · TRANSFER 30 + CLEANING 0 · sample 2")
    for x,title,second in [(40,"Expected connectivity",True),(740,"Feedback-indicated connectivity",False)]:
        box(d,(x,145,x+660,530))
        text(d,x+26,166,title,25,True)
        text(d,x+26,204,"Both legs requested" if second else "Leg 2 confirmed closed",19,color="muted")
        a=x+100;b=x+560;j1=x+185;j2=x+475
        line(d,[(a,350),(j1,350),(j1,285),(j2,285),(j2,350),(b,350)])
        line(d,[(j1,350),(j1,425),(j2,425),(j2,350)],"green" if second else "grey")
        valve(d,x+330,285,True);valve(d,x+330,425,second)
        box(d,(a-55,320,a,380),fill="paper");box(d,(b,320,b+55,380),fill="paper")
        text(d,a-65,390,"Source",16,True)
        text(d,b-10,390,"Destination",16,True)
        text(d,x+390,255,"Leg 1",17,True)
        text(d,x+390,448,"Leg 2",17,True,"green" if second else "muted")
        text(d,x+26,478,"2 available routes" if second else "1 available route · mismatch",20,True,"green" if second else "#B42336")
    box(d,(40,556,1400,776))
    text(d,68,580,"History samples",26,True)
    items=[("10:00:00","MATCH","green"),("10:00:01","MISMATCH","#B42336"),("10:00:02","INDETERMINATE","orange"),("10:00:03","MATCH","green")]
    for i,(stamp,status,col) in enumerate(items):
        x=68+i*328
        d.rounded_rectangle((x,638,x+305,746),radius=10,fill=C["paper"],outline=C["border"],width=2)
        text(d,x+18,650,stamp+" UTC",20,True)
        text(d,x+18,699,status,19,True,col)
    im.save(OUT/"process-validation-overview.png")

if __name__=="__main__":
    project();activation();architecture();process_validation()
