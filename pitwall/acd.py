"""data.acd: the file with the data of a car, which the game and the server compare. Made here from an open data folder.

Each file goes in as: length of the name, name, size, and every byte as a number of 4 bytes with a letter of the key added.
The key comes from the name of the folder of the car, so the file only works in a folder with that name.
"""
import struct


def _i32(x):
    return (x + 2 ** 31) % 2 ** 32 - 2 ** 31


def _div(a, b):
    """Division as in C, towards zero."""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def key(folder):
    c = [ord(x) for x in folder.lower()]
    n = len(c)
    out = [sum(c)]
    v = 0
    for i in range(0, n - 1, 2):
        v = _i32(v * c[i]) - c[i + 1]
    out.append(v)
    v = 0
    for i in range(1, n - 3, 3):
        v = _div(_i32(v * c[i]), c[i + 1] + 27) - 27 - c[i - 1]
    out += [v, 5763 - sum(c[1:])]
    v = 66
    for i in range(1, n - 4, 4):
        v = _i32((c[i] + 15) * v * (c[i - 1] + 15) + 22)
    out += [v, 101 - sum(c[0:max(n - 2, 0):2])]
    v = 171
    for i in range(0, n - 2, 2):
        v %= c[i]
    out.append(v)
    v = 171
    for i in range(0, n - 1):
        v = _div(v, c[i]) + c[i + 1]
    out.append(v)
    return "-".join(str(x & 255) for x in out).encode()


def pack(folder, files):
    """The data.acd of the car in this folder. files: {name: bytes}. The same files always give the same data.acd."""
    k, out = key(folder), bytearray()
    for name in sorted(files, key=lambda x: (x.lower(), x)):
        data, title = files[name], name.encode()
        body = bytearray(4 * len(data))
        for i, add in enumerate(k):
            piece = data[i::len(k)]
            body[4 * i::4 * len(k)] = piece.translate(bytes((b + add) & 255 for b in range(256)))
            body[4 * i + 1::4 * len(k)] = piece.translate(bytes((b + add) >> 8 for b in range(256)))
        out += struct.pack("<i", len(title)) + title + struct.pack("<i", len(data)) + body
    return bytes(out)


def unpack(folder, blob):
    k, out, at = key(folder), {}, 0
    if blob[:4] == struct.pack("<i", -1111):
        at = 8
    while at < len(blob):
        n = struct.unpack_from("<i", blob, at)[0]
        name = blob[at + 4:at + 4 + n].decode()
        size = struct.unpack_from("<i", blob, at + 4 + n)[0]
        at += 8 + n
        out[name] = bytes((b - k[i % len(k)]) & 255 for i, b in enumerate(blob[at:at + 4 * size:4]))
        at += 4 * size
    return out
