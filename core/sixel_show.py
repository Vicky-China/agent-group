#!/usr/bin/env python3
import sys, os, glob, shutil
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
for d in glob.glob(os.path.expanduser('~/.local/lib/python3.*/site-packages')):
    if d not in sys.path:
        sys.path.insert(0, d)
from PIL import Image


def sixel_encode(im, colors=64):
    q = im.convert('RGB').quantize(colors=colors)
    pal = q.getpalette()[:colors * 3]
    px = q.load(); w, h = q.size
    out = ['\x1bP0;1;0q"1;1;%d;%d' % (w, h)]
    n = len(pal) // 3
    for i in range(n):
        r, g, b = pal[3 * i:3 * i + 3]
        out.append('#%d;2;%d;%d;%d' % (i, r * 100 // 255, g * 100 // 255, b * 100 // 255))
    for y0 in range(0, h, 6):
        pages = {}
        for dy in range(6):
            yy = y0 + dy
            if yy >= h: break
            bit = 1 << dy
            for x in range(w):
                c = px[x, yy]
                arr = pages.get(c)
                if arr is None: arr = pages[c] = [0] * w
                arr[x] |= bit
        for c, arr in pages.items():
            s = ''.join(chr(63 + v) for v in arr)
            out.append('#%d' % c + _rle(s)); out.append('$')
        out.append('-')
    out.append('\x1b\\')
    return ''.join(out)


def _rle(s):
    out = []; i = 0; n = len(s)
    while i < n:
        j = i + 1
        while j < n and s[j] == s[i]: j += 1
        k = j - i
        out.append('!%d%s' % (k, s[i]) if k > 3 else s[i] * k)
        i = j
    return ''.join(out)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else ''
    if not path or not os.path.exists(path):
        print('文件不存在:', path); input('按 Enter 关闭…'); return
    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        im = Image.open(path)
    except Image.DecompressionBombError:
        print('图片分辨率过大，已拒绝'); input('按 Enter 关闭…'); return
    im = im.convert('RGB')
    ts = shutil.get_terminal_size((120, 40))
    maxw = max(160, (ts.columns - 2) * 8); maxh = max(160, (ts.lines - 3) * 16)
    im.thumbnail((maxw, maxh))
    sys.stdout.write('\x1b[2J\x1b[H' + sixel_encode(im) + '\x1b[0m\n' + '按 Enter 关闭…')
    sys.stdout.flush()
    try: sys.stdin.readline()
    except Exception: pass

if __name__ == '__main__':
    main()
