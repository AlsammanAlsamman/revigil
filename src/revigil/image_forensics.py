# Image forensics for Revigil; returns the result instead of printing it.
"""Image forensics for a manuscript, run before the AI assessment of an article check.

    python scripts/image_forensics.py <manuscript.pdf|.docx> <out_dir>

Writes into out_dir:
  images/    every embedded figure (PDF: one file per image object; DOCX: word/media)
  pages/     each page rendered at 110 dpi (DOCX is converted with LibreOffice first), max 40 pages
  evidence/  side-by-side pictures of every match found, with the matching region boxed
  forensics.json  per-image facts and the findings below

Findings (signals for an editor, not proof):
  exact_duplicates   byte-identical images used more than once
  near_duplicates    the same picture, possibly flipped or rotated by 90/180/270 degrees (hash distance)
  feature_matches    one image reappears inside another after cropping, scaling or rotation
                     (ORB features + RANSAC similarity transform; reports scale, angle and region)
  copy_move          a region repeated inside the same image (cloned bands, cells, colonies)
OpenCV is optional: without it only the hash checks run.
"""
import hashlib, io, json, os, shutil, subprocess, sys, zipfile

import numpy as np
from PIL import Image, ExifTags

try:
    import cv2
except ImportError:  # hash checks still work
    cv2 = None
try:
    import pymupdf as fitz
except ImportError:
    import fitz

MIN_SIDE = 80          # smaller images are logos, icons and rules
MAX_IMAGES = 60
MAX_PAGES = 40


def save_image(data, path):
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        return None
    if min(im.size) < MIN_SIDE:
        return None
    if float(np.asarray(im.convert('L').resize((64, 64))).std()) < 4:  # blank or single-colour (masks, placeholders)
        return None
    ext = (im.format or 'png').lower().replace('jpeg', 'jpg')
    if ext not in ('jpg', 'png', 'gif', 'bmp', 'tiff', 'webp'):
        ext = 'png'
        buf = io.BytesIO(); im.convert('RGB').save(buf, 'PNG'); data = buf.getvalue()
    path = f'{path}.{ext}'
    with open(path, 'wb') as f:
        f.write(data)
    return path


def extract_pdf(pdf, out):
    doc = fitz.open(pdf)
    seen, files = set(), []
    for pno, page in enumerate(doc):
        placed = {info['xref'] for info in page.get_image_info(xrefs=True)}  # images actually drawn on this page
        for i, img in enumerate(page.get_images(full=True)):
            xref = img[0]
            if xref not in placed:
                continue
            if xref in seen or len(files) >= MAX_IMAGES:
                continue
            seen.add(xref)
            try:
                d = doc.extract_image(xref)
            except Exception:
                continue
            p = save_image(d['image'], os.path.join(out, 'images', f'p{pno + 1:02d}_img{i + 1}'))
            if p:
                files.append({'file': os.path.relpath(p, out), 'page': pno + 1})
    for pno, page in enumerate(doc):
        if pno >= MAX_PAGES:
            break
        page.get_pixmap(dpi=110).save(os.path.join(out, 'pages', f'page-{pno + 1:02d}.png'))
    return files, len(doc)


def _soffice():
    """LibreOffice's command: 'soffice' on Windows (rarely on PATH), 'libreoffice' or 'soffice' elsewhere."""
    for name in ('libreoffice', 'soffice'):
        if shutil.which(name):
            return shutil.which(name)
    for p in (r'C:\Program Files\LibreOffice\program\soffice.exe', r'C:\Program Files (x86)\LibreOffice\program\soffice.exe',
              '/Applications/LibreOffice.app/Contents/MacOS/soffice'):
        if os.path.exists(p):
            return p
    return 'soffice'


def extract_docx(docx, out):
    files = []
    with zipfile.ZipFile(docx) as z:
        for n in sorted(z.namelist()):
            if n.startswith('word/media/') and len(files) < MAX_IMAGES:
                base = os.path.splitext(os.path.basename(n))[0]
                p = save_image(z.read(n), os.path.join(out, 'images', base))
                if p:
                    files.append({'file': os.path.relpath(p, out), 'page': None})
    pages = 0
    # Convert inside out_dir: LibreOffice installed as a snap has its own private /tmp and cannot write to the real one.
    tmp = os.path.join(out, '_pdf')
    os.makedirs(tmp, exist_ok=True)
    try:
        subprocess.run([_soffice(), '--headless', '--convert-to', 'pdf', '--outdir', tmp, docx],
                       check=True, timeout=180, capture_output=True)
        pdf = os.path.join(tmp, os.path.splitext(os.path.basename(docx))[0] + '.pdf')
        doc = fitz.open(pdf)
        pages = len(doc)
        for pno, page in enumerate(doc):
            if pno >= MAX_PAGES:
                break
            page.get_pixmap(dpi=110).save(os.path.join(out, 'pages', f'page-{pno + 1:02d}.png'))
    except Exception as e:
        print('page rendering skipped:', e, file=sys.stderr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return files, pages


def facts(path):
    im = Image.open(path)
    exif = {}
    try:
        for k, v in (im.getexif() or {}).items():
            name = ExifTags.TAGS.get(k, str(k))
            if name in ('Software', 'Make', 'Model', 'DateTime', 'Artist', 'ImageDescription'):
                exif[name] = str(v)[:120]
    except Exception:
        pass
    return {'width': im.size[0], 'height': im.size[1], 'format': im.format, 'mode': im.mode,
            'dpi': [round(float(x)) for x in im.info['dpi']] if 'dpi' in im.info else None,
            'bytes': os.path.getsize(path), 'exif': exif}


def dhash(im, size=12):
    g = np.asarray(im.convert('L').resize((size + 1, size), Image.LANCZOS), dtype=np.int16)
    return (g[:, 1:] > g[:, :-1]).flatten()


def orientations(im):
    for flip in (False, True):
        base = im.transpose(Image.FLIP_LEFT_RIGHT) if flip else im
        for rot in (0, 90, 180, 270):
            yield (('mirrored, ' if flip else '') + (f'rotated {rot}°' if rot else 'same orientation')), base.rotate(rot, expand=True)


def gray(path, max_side=1400, min_side=900):
    """Greyscale copy sized for feature detection: big images shrunk, small ones (e.g. 320x240 micrographs) enlarged."""
    im = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if im is None:
        return None, 1.0
    s = min(max_side / max(im.shape), max(1.0, min_side / min(im.shape)))
    if s != 1:
        im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    return im, s


def side_by_side(a_path, b_path, box_in_a, out_path, label):
    a, b = cv2.imread(a_path), cv2.imread(b_path)
    if a is None or b is None:
        return None
    if box_in_a is not None:
        cv2.polylines(a, [np.int32(box_in_a)], True, (0, 0, 255), max(2, a.shape[1] // 250))
    h = 600
    a = cv2.resize(a, (int(a.shape[1] * h / a.shape[0]), h)); b = cv2.resize(b, (int(b.shape[1] * h / b.shape[0]), h))
    canvas = np.full((h + 40, a.shape[1] + b.shape[1] + 20, 3), 255, np.uint8)
    canvas[40:, :a.shape[1]] = a; canvas[40:, a.shape[1] + 20:] = b
    cv2.putText(canvas, label[:110], (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 200), 2)
    cv2.imwrite(out_path, canvas)
    return out_path


def feature_match(pa, pb, out, idx):
    """Does image B (or a part of it) appear inside image A after scaling/rotation? Returns a finding or None."""
    ga, sa = gray(pa); gb, sb = gray(pb)
    if ga is None or gb is None:
        return None
    orb = cv2.ORB_create(6000)
    ka, da = orb.detectAndCompute(ga, None); kb, db = orb.detectAndCompute(gb, None)
    if da is None or db is None or len(ka) < 30 or len(kb) < 30:
        return None
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(db, da, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.8 * n.distance]
    if len(good) < 15:
        return None
    src = np.float32([kb[m.queryIdx].pt for m in good]); dst = np.float32([ka[m.trainIdx].pt for m in good])
    M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=4.0)
    if M is None:
        return None
    n_in = int(inl.sum())
    if n_in < 15 or n_in / len(good) < 0.25:
        return None
    scale = float(np.hypot(M[0, 0], M[1, 0])) * (sb / sa)   # size of B relative to A, in original pixels
    angle = float(np.degrees(np.arctan2(M[1, 0], M[0, 0])))
    h, w = gb.shape
    box = cv2.transform(np.float32([[[0, 0], [w, 0], [w, h], [0, h]]]), M)[0] / sa
    finding = {'image_a': os.path.relpath(pa, out), 'image_b': os.path.relpath(pb, out), 'inliers': n_in,
               'matches': len(good), 'b_scale_in_a': round(1 / scale, 2) if scale else None,
               'rotation_deg': round(angle, 1),
               'region_in_a_px': [[round(float(x)), round(float(y))] for x, y in box]}
    ev = side_by_side(pa, pb, box, os.path.join(out, 'evidence', f'match_{idx:02d}.png'),
                      f'{os.path.basename(pb)} found in {os.path.basename(pa)}: x{finding["b_scale_in_a"]}, {finding["rotation_deg"]} deg')
    finding['evidence'] = ev and os.path.relpath(ev, out)
    return finding


def copy_move(p, out, idx):
    """Repeated regions inside one image: many keypoint pairs sharing one displacement."""
    g, s = gray(p, 1200)
    if g is None:
        return None
    orb = cv2.ORB_create(4000)
    kp, d = orb.detectAndCompute(g, None)
    if d is None or len(kp) < 60:
        return None
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d, d, k=3)
    shifts = []
    for ms in pairs:
        for m in ms[1:]:  # ms[0] is the point itself
            a, b = np.array(kp[m.queryIdx].pt), np.array(kp[m.trainIdx].pt)
            if m.distance < 40 and np.linalg.norm(a - b) > 25:
                shifts.append((tuple(np.round((b - a) / 6).astype(int)), a, b))
                break
    if not shifts:
        return None
    from collections import defaultdict
    groups = defaultdict(list)
    for key, a, b in shifts:
        k = key if key >= tuple(-x for x in key) else tuple(-x for x in key)
        groups[k].append((a, b))
    k, pts = max(groups.items(), key=lambda kv: len(kv[1]))
    if len(pts) < 20:
        return None
    img = cv2.imread(p)
    for a, b in pts:
        cv2.line(img, tuple(int(v / s) for v in a), tuple(int(v / s) for v in b), (0, 0, 255), 1)
    ev = os.path.join(out, 'evidence', f'copymove_{idx:02d}.png')
    cv2.imwrite(ev, img)
    return {'image': os.path.relpath(p, out), 'repeated_points': len(pts),
            'shift_px': [int(k[0] * 6 / s), int(k[1] * 6 / s)], 'evidence': os.path.relpath(ev, out)}


def main(src, out):
    os.makedirs(out, exist_ok=True)
    for d in ('images', 'pages', 'evidence'):
        shutil.rmtree(os.path.join(out, d), ignore_errors=True)
        os.makedirs(os.path.join(out, d))
    ext = os.path.splitext(src)[1].lower()
    files, pages = extract_pdf(src, out) if ext == '.pdf' else extract_docx(src, out) if ext == '.docx' else ([], 0)
    for f in files:
        f.update(facts(os.path.join(out, f['file'])))
        with open(os.path.join(out, f['file']), 'rb') as fh:
            f['sha1'] = hashlib.sha1(fh.read()).hexdigest()

    exact = {}
    for f in files:
        exact.setdefault(f['sha1'], []).append(f['file'])
    result = {'opencv': cv2 is not None, 'pages': pages, 'images': files,
              'exact_duplicates': [v for v in exact.values() if len(v) > 1],
              'near_duplicates': [], 'feature_matches': [], 'copy_move': []}

    hashes = {f['file']: dhash(Image.open(os.path.join(out, f['file']))) for f in files}
    for i, a in enumerate(files):
        im_a = Image.open(os.path.join(out, a['file']))
        for b in files[i + 1:]:
            if a['sha1'] == b['sha1']:
                continue
            for how, im in orientations(im_a):
                dist = int((dhash(im) != hashes[b['file']]).sum())
                if dist <= 10:
                    result['near_duplicates'].append({'image_a': a['file'], 'image_b': b['file'], 'how': how, 'hash_distance': dist})
                    break

    if cv2 is not None:
        n = 0
        for i, a in enumerate(files):
            for b in files[i + 1:]:
                if a['sha1'] == b['sha1']:
                    continue
                pa, pb = os.path.join(out, a['file']), os.path.join(out, b['file'])
                # look for the smaller image inside the larger one
                big, small = (pa, pb) if a['width'] * a['height'] >= b['width'] * b['height'] else (pb, pa)
                f = feature_match(big, small, out, n + 1)
                if f:
                    n += 1
                    result['feature_matches'].append(f)
        for i, a in enumerate(files):
            f = copy_move(os.path.join(out, a['file']), out, i + 1)
            if f:
                result['copy_move'].append(f)

    with open(os.path.join(out, 'forensics.json'), 'w') as fh:
        json.dump(result, fh, indent=1)
    return result  # print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in result.items()}))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
