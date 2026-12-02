#!/usr/bin/env python3
"""Check direct GIC consumers and CPU-visible MMIO ranges in an offline DTB."""
import subprocess
import sys

dtb = sys.argv[1]


def get(node, *args, option='-t', kind='u'):
    return subprocess.check_output(['fdtget', option, kind, dtb, node, *args]
                                   if option == '-t' else ['fdtget', option, dtb, node],
                                   text=True).strip()


nodes = {}


def scan(path):
    props = set(get(path, option='-p').splitlines())
    if 'status' in props and get(path, 'status', kind='s') not in ('ok', 'okay'):
        return
    nodes[path] = props
    for child in get(path, option='-l').splitlines():
        scan(path.rstrip('/') + '/' + child)


def cells(n, key, default=()):
    return list(map(int, get(n, key).split())) if key in nodes[n] else list(default)


def parent(n):
    return n.rpartition('/')[0] or '/'


def number(words):
    result = 0
    for word in words:
        result = (result << 32) | word
    return result


def rows(words, width):
    if not width or len(words) % width:
        sys.exit('invalid DT cell count')
    return (words[i:i+width] for i in range(0, len(words), width))


def check_span(bus, address, size):
    if not size:
        return
    if bus == '/':
        if address < 0x43c50000 and address + size > 0x43c40000:
            sys.exit(f'W0 MMIO overlap at {node}, CPU address {address:#x}')
        return
    if 'ranges' not in nodes[bus]:
        return
    ranges = cells(bus, 'ranges')
    upstream = parent(bus)
    if not ranges:
        check_span(upstream, address, size)
        return
    a, b = addr_cells(bus), addr_cells(upstream)
    for r in rows(ranges, a + b + size_cells(bus)):
        child, mapped, length = number(r[:a]), number(r[a:a+b]), number(r[a+b:])
        lo, hi = max(child, address), min(child + length, address + size)
        if hi > lo:
            check_span(upstream, mapped + lo - child, hi - lo)


def addr_cells(bus):
    return cells(bus, '#address-cells', [2])[0]


def size_cells(bus):
    return cells(bus, '#size-cells', [1])[0]


scan('/')
gic = get('/__symbols__', 'intc', kind='s')
if gic not in nodes or not {'arm,cortex-a9-gic', 'arm,pl390'}.intersection(
        get(gic, 'compatible', kind='s').split()) or cells(gic, '#interrupt-cells') != [3]:
    sys.exit('expected enabled Navigator GIC')
handles = {cells(n, 'phandle')[0]: n for n in nodes if 'phandle' in nodes[n]}
for node, props in nodes.items():
    if 'reg' in props and node != '/':
        bus = parent(node)
        a = addr_cells(bus)
        for reg in rows(cells(node, 'reg'), a + size_cells(bus)):
            check_span(bus, number(reg[:a]), number(reg[a:]))
    specs = []
    if 'interrupts-extended' in props:
        words = cells(node, 'interrupts-extended')
        while words:
            controller = handles[words.pop(0)]
            width = cells(controller, '#interrupt-cells')[0]
            if width < 1 or len(words) < width:
                sys.exit(f'invalid interrupts-extended at {node}')
            specs.append((controller, words[:width]))
            del words[:width]
    elif 'interrupts' in props:
        p = node
        while 'interrupt-parent' not in nodes[p]:
            if p == '/' or (p != node and '#interrupt-cells' in nodes[p]):
                break
            p = parent(p)
        controller = handles[cells(p, 'interrupt-parent')[0]] if 'interrupt-parent' in nodes[p] else p
        specs.extend((controller, spec) for spec in rows(cells(node, 'interrupts'),
                     cells(controller, '#interrupt-cells')[0]))
    if any(c == gic and spec[:2] == [0, 31] for c, spec in specs):
        sys.exit(f'SPI31 already used by {node}')
print('Checked enabled direct GIC consumers and CPU-translated reg spans')
