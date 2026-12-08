import json, struct, sys, zlib, math

def lire(chemin):
    b = open(chemin, 'rb').read()
    l0, _ = struct.unpack_from('<II', b, 12)
    j = json.loads(b[20:20 + l0])
    off = 20 + l0
    l1, _ = struct.unpack_from('<II', b, off)
    binaire = b[off + 8: off + 8 + l1]
    def acc(i):
        a = j['accessors'][i]; v = j['bufferViews'][a['bufferView']]
        debut = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        n = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3}[a['type']]
        fmt = {5123: 'H', 5125: 'I', 5126: 'f'}[a['componentType']]
        taille = struct.calcsize(fmt)
        pas = v.get('byteStride', n * taille)
        return [struct.unpack_from('<' + fmt * n, binaire, debut + k * pas) for k in range(a['count'])]
    p = j['meshes'][0]['primitives'][0]
    return acc(p['attributes']['POSITION']), acc(p['attributes']['NORMAL']), [i[0] for i in acc(p['indices'])]

def png(chemin, l, h, pixels):
    brut = b''.join(b'\x00' + bytes(pixels[y * l:(y + 1) * l]) for y in range(h))
    def bloc(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    open(chemin, 'wb').write(b'\x89PNG\r\n\x1a\n' + bloc(b'IHDR', struct.pack('>IIBBBBB', l, h, 8, 0, 0, 0, 0))
                             + bloc(b'IDAT', zlib.compress(brut)) + bloc(b'IEND', b''))

if __name__ == '__main__':
    pos, nor, ind = lire(sys.argv[1])
    print(len(pos), 'sommets', len(ind) // 3, 'triangles')
    # 3 vues orthographiques (profondeur = luminosité) : regardées le long de +x, +y, +z
    for nom, (a, b, c) in {'vue_x': (2, 1, 0), 'vue_y': (0, 2, 1), 'vue_z': (0, 1, 2)}.items():
        T = 240; img = [0] * (T * T)
        for p in pos:
            u = int((p[a] + 4.5) / 9 * (T - 1)); v = int((4.5 - p[b]) / 9 * (T - 1))
            prof = int(40 + 215 * (p[c] + 4.5) / 9)
            if 0 <= u < T and 0 <= v < T: img[v * T + u] = max(img[v * T + u], prof)
        png(nom + '.png', T, T, img)
