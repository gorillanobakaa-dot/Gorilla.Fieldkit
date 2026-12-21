"""Gorilla mascot emblem drawn from the owner's description, as plain SVG (no image model)."""
import math, random, sys
random.seed(7)
CX, CY = 512, 540
out = []
A = out.append

def pol(r, deg):
    a = math.radians(deg)
    return CX + r * math.cos(a), CY + r * math.sin(a)

def P(x, y):
    return f"{x:.1f},{y:.1f}"

A('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 1024 1024" width="1024" height="1024">')
A('''<defs>
<radialGradient id="flame" gradientUnits="userSpaceOnUse" cx="512" cy="540" r="500">
 <stop offset="0.60" stop-color="#FFFDF0"/><stop offset="0.66" stop-color="#FFF099"/>
 <stop offset="0.72" stop-color="#FAAC28"/><stop offset="0.79" stop-color="#F06E18"/>
 <stop offset="0.85" stop-color="#C94312"/><stop offset="0.90" stop-color="#8C2711"/>
 <stop offset="0.95" stop-color="#591714"/><stop offset="1" stop-color="#2E0B0E"/></radialGradient>
<radialGradient id="flame2" gradientUnits="userSpaceOnUse" cx="512" cy="540" r="470">
 <stop offset="0.62" stop-color="#FFF099"/><stop offset="0.72" stop-color="#FAAC28"/>
 <stop offset="0.82" stop-color="#F06E18"/><stop offset="0.92" stop-color="#C94312"/>
 <stop offset="1" stop-color="#591714"/></radialGradient>
<radialGradient id="fur" cx="0.5" cy="0.55" r="0.55">
 <stop offset="0" stop-color="#2C2F33"/><stop offset="0.7" stop-color="#1A1B1E"/><stop offset="1" stop-color="#141416"/></radialGradient>
<radialGradient id="skin" cx="0.5" cy="0.4" r="0.6">
 <stop offset="0" stop-color="#3A3D42"/><stop offset="1" stop-color="#1F2024"/></radialGradient>
<linearGradient id="cap" x1="0" y1="0" x2="0" y2="1">
 <stop offset="0" stop-color="#1E2026"/><stop offset="1" stop-color="#121317"/></linearGradient>
<linearGradient id="visor" x1="0" y1="0" x2="0" y2="1">
 <stop offset="0" stop-color="#22242A"/><stop offset="1" stop-color="#0E0F12"/></linearGradient>
<radialGradient id="iris" cx="0.5" cy="0.5" r="0.5">
 <stop offset="0.35" stop-color="#C86D14"/><stop offset="1" stop-color="#E69B2E"/></radialGradient>
<linearGradient id="tooth" x1="0" y1="0" x2="0" y2="1">
 <stop offset="0" stop-color="#C4A35A"/><stop offset="0.45" stop-color="#E8D5A3"/><stop offset="1" stop-color="#E8D5A3"/></linearGradient>
<linearGradient id="toothlow" x1="0" y1="1" x2="0" y2="0">
 <stop offset="0" stop-color="#C4A35A"/><stop offset="0.5" stop-color="#E8D5A3"/><stop offset="1" stop-color="#E8D5A3"/></linearGradient>
<linearGradient id="steel" x1="0" y1="0" x2="1" y2="1">
 <stop offset="0" stop-color="#3A4559"/><stop offset="0.4" stop-color="#1E2433"/><stop offset="1" stop-color="#11131A"/></linearGradient>
<radialGradient id="bounce" cx="0.5" cy="0.6" r="0.5">
 <stop offset="0.75" stop-color="#C94312" stop-opacity="0"/><stop offset="1" stop-color="#C94312" stop-opacity="0.55"/></radialGradient>
<filter id="glow" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="3"/></filter>
<path id="arc1" d="M 372,372 Q 512,318 652,372"/>
</defs>''')
A('<rect width="1024" height="1024" fill="#000000"/>')

# ---- flame wreath: blades sweep up and inward, open at the top ----
def blade(phi, r0, r1, width, sweep, fill, stroke=None):
    side = -1 if (phi % 360) < 90 or (phi % 360) > 270 else 1   # right side sweeps to smaller angles (up)
    b1 = pol(r0, phi - width)
    b2 = pol(r0, phi + width)
    tip = pol(r1, phi + side * sweep)
    c1 = pol((r0 + r1) / 2 + 40, phi + side * sweep * 0.35 - width)
    c2 = pol((r0 + r1) / 2 - 10, phi + side * sweep * 0.55 + width)
    s = f' stroke="{stroke}" stroke-width="2"' if stroke else ""
    A(f'<path d="M {P(*b1)} Q {P(*c1)} {P(*tip)} Q {P(*c2)} {P(*b2)} Z" fill="{fill}"{s}/>')

angles = [a for a in range(90, 226, 11)]
A('<g id="wreathL">')
for phi in angles:                       # outer dark layer
    blade(phi, 360, 492, 9, 30, "url(#flame)", "#2E0B0E")
for phi in angles:                       # inner bright layer, offset
    blade(phi + 6, 330, 452, 7, 26, "url(#flame2)", "#591714")
# last long blades that curve in near the top corners
for phi, sgn in ((232, 1),):
    b1, b2 = pol(380, phi - 8), pol(380, phi + 8)
    tip = pol(330, phi + sgn * 40)
    c = pol(500, phi + sgn * 20)
    A(f'<path d="M {P(*b1)} Q {P(*c)} {P(*tip)} Q {P(*pol(430, phi + sgn*15))} {P(*b2)} Z" fill="url(#flame)" stroke="#2E0B0E" stroke-width="2"/>')
# specular gleams on blade ridges
for phi in angles[::2]:
    x1, y1 = pol(372, phi); x2, y2 = pol(430, phi + (-18 if (phi % 360) < 90 or (phi % 360) > 270 else 18))
    A(f'<path d="M {P(x1,y1)} L {P(x2,y2)}" stroke="#FFFDF0" stroke-width="2" stroke-linecap="round" opacity="0.7"/>')

A('</g>')
A('<use xlink:href="#wreathL" transform="translate(1024,0) scale(-1,1)"/>')
# ---- head: fur mass with jagged tufts ----
pts = []
for i in range(120):
    t = 2 * math.pi * i / 120
    rx, ry = 262, 285
    spike = 22 if i % 2 else 0
    if math.sin(t) < -0.35:
        spike = 0                         # top is under the cap
    r = 1 + spike / 270 * random.uniform(0.6, 1.2)
    pts.append((CX + rx * r * math.cos(t), CY + 20 + ry * r * math.sin(t)))
A('<path d="M ' + " L ".join(P(*p) for p in pts) + ' Z" fill="url(#fur)"/>')
for i in range(70):                      # fur strands with silver rim highlights
    t = random.uniform(-0.2, math.pi + 0.2)
    r = random.uniform(220, 280)
    x, y = CX + r * math.cos(t), CY + 20 + r * 1.08 * math.sin(t)
    dx, dy = math.cos(t) * 26, math.sin(t) * 26
    col = random.choice(["#7A7F85", "#A3A8AE", "#2C2F33", "#2C2F33"])
    A(f'<path d="M {P(x,y)} l {dx:.1f},{dy:.1f}" stroke="{col}" stroke-width="2" stroke-linecap="round" opacity="0.8"/>')
A(f'<ellipse cx="{CX}" cy="{CY+30}" rx="270" ry="290" fill="url(#bounce)"/>')

# ears under the brim
for sx in (-1, 1):
    A(f'<ellipse cx="{CX + sx*238}" cy="465" rx="30" ry="42" fill="#25272B" stroke="#6E737B" stroke-width="2"/>')
    A(f'<ellipse cx="{CX + sx*240}" cy="468" rx="14" ry="22" fill="#141416"/>')

# face mask (skin)
A('<path d="M 352,455 C 352,410 672,410 672,455 C 690,540 650,600 690,660 C 690,760 600,800 512,800 C 424,800 334,760 334,660 C 374,600 334,540 352,455 Z" fill="url(#skin)"/>')
# brow ridge, heavy
A('<path d="M 340,470 C 400,425 470,440 512,458 C 554,440 624,425 684,470 C 660,495 600,488 512,492 C 424,488 364,495 340,470 Z" fill="#1F2024" stroke="#7A7F85" stroke-width="2" stroke-opacity="0.6"/>')
for k in range(4):                       # wrinkles
    y = 505 + k * 9
    A(f'<path d="M 485,{y} Q 512,{y-6} 539,{y}" stroke="#141416" stroke-width="3" fill="none"/>')
# eyes, deep under the brow
for sx in (-1, 1):
    ex = CX + sx * 72
    A(f'<ellipse cx="{ex}" cy="505" rx="34" ry="18" fill="#0B0B0D"/>')
    A(f'<circle cx="{ex}" cy="506" r="13" fill="url(#iris)" filter="url(#glow)"/>')
    A(f'<circle cx="{ex}" cy="506" r="12" fill="url(#iris)"/>')
    A(f'<circle cx="{ex}" cy="506" r="5.5" fill="#0D0A08"/>')
    A(f'<circle cx="{ex+4}" cy="502" r="2.2" fill="#FFF2CC"/>')
# nose: broad, flared nostrils
A('<path d="M 470,520 C 480,560 440,585 450,610 C 470,630 495,615 512,622 C 529,615 554,630 574,610 C 584,585 544,560 554,520 Z" fill="#2A2C31"/>')
for k in range(3):
    A(f'<path d="M {478+k*4},{540+k*16} Q 512,{532+k*16} {546-k*4},{540+k*16}" stroke="#141416" stroke-width="3" fill="none"/>')
for sx in (-1, 1):
    A(f'<ellipse cx="{CX + sx*30}" cy="605" rx="20" ry="11" transform="rotate({sx*20} {CX + sx*30} 605)" fill="#0B0B0D"/>')
    A(f'<ellipse cx="{CX + sx*34}" cy="600" rx="6" ry="3" fill="#6E737B" opacity="0.6"/>')
# cheek creases
for sx in (-1, 1):
    A(f'<path d="M {CX + sx*70},560 Q {CX + sx*110},620 {CX + sx*150},650" stroke="#141416" stroke-width="4" fill="none"/>')

# ---- mouth: wide toothy grin ----
A('<path d="M 372,655 C 430,640 594,640 652,655 C 640,740 580,775 512,775 C 444,775 384,740 372,655 Z" fill="#2A1F1F" stroke="#3B2A2A" stroke-width="8"/>')
A('<path d="M 388,662 C 440,650 584,650 636,662 C 624,730 572,762 512,762 C 452,762 400,730 388,662 Z" fill="#381214"/>')
A('<path d="M 390,662 C 440,652 584,652 634,662 L 630,676 C 580,668 444,668 394,676 Z" fill="#5E2326"/>')  # upper gum
A('<path d="M 404,722 C 450,745 574,745 620,722 L 612,740 C 570,758 454,758 412,740 Z" fill="#5E2326"/>')  # lower gum
# upper teeth
xs = [404, 432, 462, 490, 512, 534, 562, 592, 620]
for i in range(len(xs) - 1):
    x0, x1 = xs[i] + 1, xs[i + 1] - 1
    h = 34 if i in (1, 6) else 28
    tip = (x0 + x1) / 2
    if i in (1, 6):                       # canines, pointed
        A(f'<path d="M {x0},672 L {x1},672 L {x1-3},{672+h-10} L {tip:.0f},{672+h+8} L {x0+3},{672+h-10} Z" fill="url(#tooth)" stroke="#594321" stroke-width="2"/>')
    else:
        A(f'<path d="M {x0},672 L {x1},672 L {x1-1},{672+h} Q {tip:.0f},{672+h+4} {x0+1},{672+h} Z" fill="url(#tooth)" stroke="#594321" stroke-width="2"/>')
# lower teeth
xs = [418, 444, 470, 496, 528, 554, 580, 606]
for i in range(len(xs) - 1):
    x0, x1 = xs[i] + 1, xs[i + 1] - 1
    tip = (x0 + x1) / 2
    if i in (0, 6):
        A(f'<path d="M {x0},736 L {x1},736 L {x1-3},712 L {tip:.0f},694 L {x0+3},712 Z" fill="url(#toothlow)" stroke="#594321" stroke-width="2"/>')
    else:
        A(f'<path d="M {x0},736 L {x1},736 L {x1-1},712 Q {tip:.0f},706 {x0+1},712 Z" fill="url(#toothlow)" stroke="#594321" stroke-width="2"/>')
# chin beard tufts
for i in range(26):
    x = 400 + i * 9
    A(f'<path d="M {x},{790 + (i%3)*4} l {random.uniform(-6,6):.1f},{random.uniform(26,44):.1f}" stroke="{random.choice(["#2C2F33","#7A7F85","#141416"])}" stroke-width="3" stroke-linecap="round"/>')

# ---- cap ----
A('<path d="M 288,440 C 280,250 380,170 512,168 C 644,170 744,250 736,440 C 640,410 384,410 288,440 Z" fill="url(#cap)" stroke="#4B4E54" stroke-width="2" stroke-dasharray="5 4"/>')
A('<path d="M 512,170 L 512,300" stroke="#4B4E54" stroke-width="2" stroke-dasharray="5 4"/>')        # center seam
for sx in (-1, 1):
    A(f'<path d="M {CX + sx*20},172 C {CX + sx*120},200 {CX + sx*170},300 {CX + sx*186},424" stroke="#0E0F12" stroke-width="2" fill="none"/>')
    A(f'<circle cx="{CX + sx*58}" cy="214" r="6" fill="#0E0F12" stroke="#4B4E54" stroke-width="2"/>')  # eyelets
# Debian-style swirl, embroidered
sw = []
for i in range(160):
    t = i / 159 * 3.3 * math.pi
    r = 4 + 5.6 * t
    sw.append((CX + r * math.cos(t + 2.4), 268 + r * 0.92 * math.sin(t + 2.4)))
d = "M " + " L ".join(P(*p) for p in sw)
A(f'<path d="{d}" stroke="#000" stroke-opacity="0.5" stroke-width="16" fill="none" transform="translate(3,4)"/>')
A(f'<path d="{d}" stroke="#6E0819" stroke-width="15" fill="none" stroke-linecap="round"/>')
A(f'<path d="{d}" stroke="#D70A53" stroke-width="11" fill="none" stroke-linecap="round"/>')
A(f'<path d="{d}" stroke="#F02644" stroke-width="3" fill="none" stroke-linecap="round" transform="translate(-1,-2)"/>')
# lettering
word = "POWERED BY DEBIAN"
for i, ch in enumerate(word):
    u = (i - (len(word) - 1) / 2) * 0.040
    x = CX + 560 * math.sin(u); y = 922 - 560 * math.cos(u)
    A(f'<text x="{x:.1f}" y="{y:.1f}" transform="rotate({math.degrees(u):.1f} {x:.1f} {y:.1f})" font-family="Impact, Arial Narrow, sans-serif" font-size="30" font-weight="bold" fill="#E8ECEF" stroke="#9DA3A8" stroke-width="0.7" text-anchor="middle">{ch}</text>')
A('<text x="512" y="398" font-family="Impact, \'Arial Narrow\', sans-serif" font-size="22" fill="#E8ECEF" stroke="#9DA3A8" stroke-width="0.5" text-anchor="middle" letter-spacing="2">SINCE 1996</text>')
# visor, angled down, with shadow on the forehead
A('<path d="M 300,452 C 380,500 644,500 724,452" stroke="#000" stroke-opacity="0.75" stroke-width="30" fill="none"/>')
A('<path d="M 280,430 C 360,400 664,400 744,430 C 730,470 640,488 512,488 C 384,488 294,470 280,430 Z" fill="url(#visor)" stroke="#4B4E54" stroke-width="2" stroke-dasharray="5 4"/>')
A('<path d="M 300,436 C 380,414 644,414 724,436" stroke="#2C2F33" stroke-width="3" fill="none"/>')

# ---- medallion at about 4:30 ----
mx, my = pol(408, 45)
A(f'<g transform="translate({mx:.0f},{my:.0f}) rotate(-45)">'
  '<path d="M 0,-70 C 40,-30 52,10 52,30 C 52,60 28,80 0,80 C -28,80 -52,60 -52,30 C -52,10 -40,-30 0,-70 Z" fill="url(#steel)" stroke="#3A4559" stroke-width="3"/>'
  '<path d="M -30,-10 C -20,-30 -8,-45 0,-55" stroke="#3A4559" stroke-width="4" fill="none" opacity="0.8"/>')
sw2 = []
for i in range(120):
    t = i / 119 * 3.0 * math.pi
    r = 3 + 3.4 * t
    sw2.append((r * math.cos(t + 2.4), 25 + r * 0.95 * math.sin(t + 2.4)))
d2 = "M " + " L ".join(P(*p) for p in sw2)
A(f'<path d="{d2}" stroke="#D70A53" stroke-width="6" fill="none" stroke-linecap="round"/>')
A(f'<path d="{d2}" stroke="#FF1E42" stroke-width="1.5" fill="none" transform="translate(-1,-1)"/>')
A('</g>')
A('</svg>')
if __name__ == "__main__":      # offline fallback: python gorilla_svg.py OUT.svg [DARK,MID,LIGHT]  (a product's flames)
    svg = "\n".join(out)
    if len(sys.argv) > 2:       # same swap as fieldkit.icons.crisp.recolour_svg; this script stays standalone
        for old, new in zip(["#C94312", "#F06E18", "#FAAC28"], sys.argv[2].split(",")):
            svg = svg.replace(old, new)
    open(sys.argv[1], "w", encoding="utf-8").write(svg)
    print("ok", len(out))
