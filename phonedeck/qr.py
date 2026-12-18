"""Self-contained QR Code Model 2 encoder for PhoneDeck pairing codes.

Byte mode, error-correction level M, versions 1-6 (up to 106 UTF-8 bytes).
No third-party dependencies; used by ``phonedeck pair`` to print a terminal QR.
"""

from __future__ import annotations

MAX_BYTES = 106

# version: (total data codewords, EC codewords per block, blocks, data per block, alignment centres)
_VERSIONS = {
    1: (16, 10, 1, 16, ()),
    2: (28, 16, 1, 28, (6, 18)),
    3: (44, 26, 1, 44, (6, 22)),
    4: (64, 18, 2, 32, (6, 26)),
    5: (86, 24, 2, 43, (6, 30)),
    6: (108, 16, 4, 27, (6, 34)),
}


# --- GF(256) arithmetic (primitive polynomial 0x11D) -------------------------

_EXP = [0] * 512
_LOG = [0] * 256


def _init_tables() -> None:
    x = 1
    for i in range(255):
        _EXP[i] = x
        _LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _EXP[i] = _EXP[i - 255]


_init_tables()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _generator(ec_len: int) -> list[int]:
    """Reed-Solomon generator polynomial, monic, highest degree first."""
    gen = [1]
    for i in range(ec_len):
        root = _EXP[i]
        new = [0] * (len(gen) + 1)
        for j, coeff in enumerate(gen):
            new[j] ^= coeff
            new[j + 1] ^= _gf_mul(coeff, root)
        gen = new
    return gen


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _generator(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        factor = rem[i]
        if factor:
            for j in range(ec_len + 1):
                rem[i + j] ^= _gf_mul(gen[j], factor)
    return rem[len(data):]


# --- Data codewords -----------------------------------------------------------


def _choose_version(byte_len: int) -> int:
    if byte_len > MAX_BYTES:
        raise ValueError(f"QR payload exceeds {MAX_BYTES} UTF-8 bytes")
    needed = 4 + 8 + 8 * byte_len
    for version in range(1, 7):
        if needed <= _VERSIONS[version][0] * 8:
            return version
    raise ValueError(f"QR payload exceeds {MAX_BYTES} UTF-8 bytes")


def _make_codewords(data: bytes, version: int) -> list[int]:
    total_data, ec_len, blocks, data_per_block, _ = _VERSIONS[version]
    capacity = total_data * 8
    bits: list[int] = []

    def add(value: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((value >> shift) & 1)

    add(0b0100, 4)          # byte mode
    add(len(data), 8)       # character count for versions 1-9
    for byte in data:
        add(byte, 8)

    if len(bits) > capacity:
        raise ValueError("data does not fit selected QR version")

    bits.extend([0] * min(4, capacity - len(bits)))
    while len(bits) % 8:
        bits.append(0)

    codewords = []
    for i in range(0, len(bits), 8):
        value = 0
        for bit in bits[i:i + 8]:
            value = (value << 1) | bit
        codewords.append(value)

    pad = 0xEC
    while len(codewords) < total_data:
        codewords.append(pad)
        pad = 0x11 if pad == 0xEC else 0xEC

    data_blocks = [codewords[i * data_per_block:(i + 1) * data_per_block]
                   for i in range(blocks)]
    ec_blocks = [_rs_encode(block, ec_len) for block in data_blocks]

    result: list[int] = []
    for i in range(data_per_block):
        for block in data_blocks:
            result.append(block[i])
    for i in range(ec_len):
        for block in ec_blocks:
            result.append(block[i])
    return result


# --- Matrix construction ------------------------------------------------------


def _format_positions_first(size: int) -> list[tuple[int, int]]:
    coords = [(i, 8) for i in range(6)]
    coords.extend([(7, 8), (8, 8), (8, 7)])
    coords.extend((8, 14 - i) for i in range(9, 15))
    return coords


def _format_positions_second(size: int) -> list[tuple[int, int]]:
    coords = [(8, size - 1 - i) for i in range(8)]
    coords.extend((size - 15 + i, 8) for i in range(8, 15))
    return coords


def _format_bits(mask: int) -> int:
    # Error-correction level M has format bits 00.
    data = mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _mask_bit(mask: int, row: int, col: int) -> bool:
    if mask == 0:
        return (row + col) % 2 == 0
    if mask == 1:
        return row % 2 == 0
    if mask == 2:
        return col % 3 == 0
    if mask == 3:
        return (row + col) % 3 == 0
    if mask == 4:
        return (row // 2 + col // 3) % 2 == 0
    if mask == 5:
        return (row * col) % 2 + (row * col) % 3 == 0
    if mask == 6:
        return ((row * col) % 2 + (row * col) % 3) % 2 == 0
    return ((row + col) % 2 + (row * col) % 3) % 2 == 0


def _penalty(matrix: list[list[bool]]) -> int:
    size = len(matrix)
    score = 0

    # Rule 1: runs of five or more same-colour modules in rows and columns.
    for line in list(matrix) + [list(col) for col in zip(*matrix)]:
        run_color = line[0]
        run_len = 1
        for value in line[1:]:
            if value == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    score += 3 + (run_len - 5)
                run_color = value
                run_len = 1
        if run_len >= 5:
            score += 3 + (run_len - 5)

    # Rule 2: 2x2 blocks of the same colour.
    for r in range(size - 1):
        row_a = matrix[r]
        row_b = matrix[r + 1]
        for c in range(size - 1):
            if row_a[c] == row_a[c + 1] == row_b[c] == row_b[c + 1]:
                score += 3

    # Rule 3: finder-like 1:1:3:1:1 pattern with four light modules on a side.
    pattern_a = [True, False, True, True, True, False, True,
                 False, False, False, False]
    pattern_b = [False, False, False, False, True, False, True,
                 True, True, False, True]
    for line in list(matrix) + [list(col) for col in zip(*matrix)]:
        for i in range(size - 10):
            window = line[i:i + 11]
            if window == pattern_a or window == pattern_b:
                score += 40

    # Rule 4: balance of dark modules.
    dark = sum(1 for row in matrix for value in row if value)
    total = size * size
    score += (abs(dark * 100 - 50 * total) // (5 * total)) * 10
    return score


def encode(text: str) -> list[list[bool]]:
    """Encode ``text`` as a QR matrix (``True`` = dark module)."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    raw = text.encode("utf-8")
    version = _choose_version(len(raw))
    size = 4 * version + 17
    _, _, _, _, centres = _VERSIONS[version]

    matrix = [[False] * size for _ in range(size)]
    function = [[False] * size for _ in range(size)]

    def set_func(row: int, col: int, dark: bool) -> None:
        matrix[row][col] = dark
        function[row][col] = True

    # Finder patterns and their separators.
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < size and 0 <= c < size:
                    if 0 <= dr <= 6 and 0 <= dc <= 6:
                        dark = (dr in (0, 6) or dc in (0, 6)
                                or (2 <= dr <= 4 and 2 <= dc <= 4))
                    else:
                        dark = False
                    set_func(r, c, dark)

    # Timing patterns.
    for i in range(8, size - 8):
        set_func(6, i, i % 2 == 0)
        set_func(i, 6, i % 2 == 0)

    # Alignment patterns.
    for r in centres:
        for c in centres:
            if ((r <= 8 and c <= 8)
                    or (r <= 8 and c >= size - 9)
                    or (r >= size - 9 and c <= 8)):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_func(r + dr, c + dc, dark)

    # Reserve format information regions and the fixed dark module.
    for r, c in _format_positions_first(size):
        function[r][c] = True
    for r, c in _format_positions_second(size):
        function[r][c] = True
    set_func(size - 8, 8, True)

    # Place data codewords in the zigzag pattern.
    codewords = _make_codewords(raw, version)
    bits: list[int] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bits.append((cw >> shift) & 1)
    idx = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        upward = ((right + 1) & 2) == 0
        for vert in range(size):
            row = size - 1 - vert if upward else vert
            for j in range(2):
                col = right - j
                if not function[row][col] and idx < len(bits):
                    matrix[row][col] = bits[idx] == 1
                    idx += 1
        right -= 2

    # Evaluate all eight masks and keep the lowest penalty.
    base = [row[:] for row in matrix]
    best: list[list[bool]] | None = None
    best_score: int | None = None
    first_coords = _format_positions_first(size)
    second_coords = _format_positions_second(size)
    for mask in range(8):
        candidate = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not function[r][c] and _mask_bit(mask, r, c):
                    candidate[r][c] = not candidate[r][c]
        fmt = _format_bits(mask)
        for i, (r, c) in enumerate(first_coords):
            candidate[r][c] = bool((fmt >> i) & 1)
        for i, (r, c) in enumerate(second_coords):
            candidate[r][c] = bool((fmt >> i) & 1)
        score = _penalty(candidate)
        if best_score is None or score < best_score:
            best_score = score
            best = candidate
    assert best is not None
    return best


def render_terminal(text: str) -> str:
    """Render ``text`` as a QR code using ANSI colours and half-block cells."""
    matrix = encode(text)
    light = [[False] * (len(matrix) + 8) for _ in range(4)]
    padded = []
    for row in light:
        padded.append(row[:])
    for row in matrix:
        padded.append([False] * 4 + row + [False] * 4)
    for row in light:
        padded.append(row[:])

    height = len(padded)
    if height % 2:
        padded.append([False] * len(padded[0]))
        height += 1

    lines = []
    for i in range(0, height, 2):
        top = padded[i]
        bottom = padded[i + 1]
        cells = []
        for top_dark, bottom_dark in zip(top, bottom):
            fg = "0" if top_dark else "15"
            bg = "0" if bottom_dark else "15"
            cells.append(f"\x1b[38;5;{fg}m\x1b[48;5;{bg}m\u2580")
        lines.append("".join(cells) + "\x1b[0m")
    return "\n".join(lines) + "\n"
