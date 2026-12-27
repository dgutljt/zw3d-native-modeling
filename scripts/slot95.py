"""Recognize a through slot only if its four edges round-trip at STEP profile precision."""
import math


def _via(p, q, via, direction):
    # A non-midpoint on the exact semicircle: the diameter subtends a right
    # angle (Thales); the dot product selects the outward, not the inward, half.
    def grid(z):
        return round(z.real*1e6), round(z.imag*1e6)
    x,y = grid(via)
    a,b = grid(p)
    c,d = grid(q)
    return (via not in (p,q) and (x-a)*(x-c)+(y-b)*(y-d)==0 and
            ((via-(p+q)/2)*direction.conjugate()).real>0)


def _angles(estimate,length):
    # Prefer a simple orientation if it reproduces the entire input exactly.
    yield from dict.fromkeys(round(estimate,k) for k in range(7))
    # A half-unit of rounding in each coordinate can shift the fitted angle
    # by up to about 115 / length microdegrees. Bound work on tiny outlines:
    # an unresolved shape stays a window.
    nearest = round(estimate*1e6)
    for offset in range(1,min(256,math.ceil(120/length))+1):
        yield (nearest-offset)/1e6
        yield (nearest+offset)/1e6


def recognize(rows):
    """Input is already validated as local (U,V[,viaU,viaV]) rows, 6 decimals."""
    if len(rows)!=4:
        return None
    rows = list(rows)
    if len(rows[0])==4:
        rows = rows[1:]+rows[:1]
    if [len(p) for p in rows]!=[2,4,2,4]:
        return None
    a,b,c,d = [complex(*p[:2]) for p in rows]
    m,n = [complex(*p[2:]) for p in rows[1::2]]
    # Choose CCW order, with the cylinder-to-cylinder vector in the right half-plane.
    if ((b-a).conjugate()*(c-b)).imag<0:
        a,b,c,d = d,c,b,a
    if b.real<a.real or b.real==a.real and b.imag<a.imag:
        a,b,c,d,m,n = c,d,a,b,n,m
    side,cap = ((b-a)+(c-d))/2, ((c-b)+(d-a))/2
    width = round(abs(cap),3)
    length = round(abs(side)+abs(cap),3)
    if not 0<width<length<100000 or max(abs(abs(cap)-width),abs(abs(side)-(length-width)))>2e-6:
        return None

    def xy(z):
        return round(z.real,6),round(z.imag,6)

    center = xy((a+b+c+d)/4)
    h,r = (length-width)/2,width/2
    # Fit the rotation using both chord directions. A fit alone never qualifies:
    # round-trip all endpoints and the outward semicircles below.
    axis = side*h-1j*cap*r
    estimate = math.degrees(math.atan2(axis.imag,axis.real))
    for angle in _angles(estimate,length):
        rad = math.radians(angle)
        u = complex(round(math.cos(rad),12),round(math.sin(rad),12))

        def at(x,y):
            # Preserve the arithmetic order of profile_edit88.slot_transform.
            return complex(round(center[0]+x*u.real-y*u.imag,6),
                           round(center[1]+x*u.imag+y*u.real,6))

        # This exact template has two equal parallel segments, perpendicular
        # diameters and equal-radius tangent semicircles. No proximity threshold.
        if (a,b,c,d)!=(at(-h,-r),at(h,-r),at(h,r),at(-h,r)):
            continue
        if (m==at(length/2,0) or _via(b,c,m,side)) and (n==at(-length/2,0) or _via(d,a,n,-side)):
            return center,length,width,angle
    return None
