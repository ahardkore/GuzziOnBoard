"""Small fail-closed interpreter for hash-bound A01 research ranges.

Not a general M32R emulator. Useful parallel pairs are unsupported. Sequential
pairs stop after a taken branch. No transport or host mutation services exist.
All external calls must have explicitly supplied research hooks.
"""
from functools import lru_cache
import re
from a01_target_replay import load_functions

BASE = 0x808000
MASK = 0xffffffff
RETURN = 0xfffffffc


def reg(name):
    if name in ('sp', 'lr', 'fp'):
        return {'sp': 15, 'lr': 14, 'fp': 13}[name]
    if re.fullmatch(r'r(?:[0-9]|1[0-5])', name):
        return int(name[1:])
    raise ValueError('unknown register: ' + name)


def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


@lru_cache(maxsize=4096)
def decode(text):
    op, _, rest = text.partition(' ')
    if op == 'nop' and not rest:
        return (op,)
    if op in ('ld', 'st'):
        m = re.fullmatch(r'(\w+),@(?:(\w+)\+|\+(\w+))', rest)
        if m:
            if (op == 'ld') != bool(m[2]):
                raise ValueError('unsupported update mode: ' + text)
            return op+'_update', reg(m[1]), reg(m[2] or m[3])
    if op in ('push', 'pop', 'jmp'):
        return op, reg(rest)
    if op in ('bra', 'bl', 'bc', 'bnc'):
        return op, int(rest, 16)
    if op in ('ldb', 'ldub', 'lduh', 'ld', 'stb', 'sth', 'st'):
        m = re.fullmatch(r'(\w+),@(?:\((-?\d+),(\w+)\)|(\w+))', rest)
        if not m:
            raise ValueError('unsupported memory expression: ' + text)
        return op, reg(m[1]), int(m[2] or 0), reg(m[3] or m[4])
    if op in ('beq', 'bne'):
        a, b, target = rest.split(',')
        return op, reg(a), reg(b), int(target, 16)
    if op in ('beqz', 'bnez', 'bgtz', 'blez', 'bgez', 'bltz'):
        a, target = rest.split(',')
        return op, reg(a), int(target, 16)
    if op in ('ldi', 'addi', 'slli', 'srli', 'srai', 'cmpi', 'cmpui'):
        a, immediate = rest.split(',#')
        return op, reg(a), int(immediate, 0)
    if op in ('add3', 'and3', 'or3', 'xor3', 'srl3', 'sll3'):
        a, b, immediate = rest.split(',')
        return op, reg(a), reg(b), int(immediate.removeprefix('#'), 0)
    if op == 'mvfc' and rest.split(',')[-1] in ('cbr', 'psw', 'spi', 'spu'):
        a, control = rest.split(',')
        return op, reg(a), control
    if op == 'mvtc' and rest.split(',')[-1] in ('psw', 'spi', 'spu'):
        a, control = rest.split(',')
        return op, reg(a), control
    if op == 'seth':
        a, immediate = rest.split(',#')
        return op, reg(a), int(immediate, 0)
    if op == 'ld24':
        a, immediate = rest.split(',')
        return op, reg(a), int(immediate, 16)
    if op in ('mv', 'add', 'sub', 'xor', 'or', 'cmp', 'cmpu', 'mul', 'remu', 'not'):
        a, b = rest.split(',')
        return op, reg(a), reg(b)
    raise ValueError('unsupported instruction: ' + text)


class Machine:
    def __init__(self, ram, *, ranges, hooks=None, functions=None, ram_window=(BASE, BASE+0x10000), write_hooks=None, control_state=None):
        functions = load_functions() if functions is None else functions
        self.code = {}
        self.code_bytes = {}
        for name in ranges:
            for row in functions[name]['instructions']:
                pc, asm = row['pc'], row['asm']
                if ' || ' in asm:
                    if not asm.endswith(' || nop'):
                        raise ValueError('useful parallel pair unsupported')
                    asm = asm.removesuffix(' || nop')
                self.code[pc] = tuple(decode(op) for op in asm.split(' -> '))
        if any(type(k) is not int or type(v) is not int or not 0 <= v <= 255
               for k, v in ram.items()):
            raise ValueError('explicit byte RAM required')
        self.ram_window = ram_window
        self.write_hooks = {} if write_hooks is None else dict(write_hooks)
        self.memory = {BASE+k: v for k, v in ram.items()}
        self.r = [0]*16
        self.r[12], self.r[15] = BASE, 0x900000
        self.hooks = {} if hooks is None else dict(hooks)
        if control_state is not None and (
                set(control_state) != {'psw', 'spi', 'spu'} or
                any(type(v) is not int or not 0 <= v <= MASK for v in control_state.values())):
            raise ValueError('explicit PSW/SPI/SPU values required')
        self.control_state = None if control_state is None else dict(control_state)
        if control_state is not None:
            self.r[15] = control_state['spu' if control_state['psw'] & 0x80 else 'spi']
        self.carry = bool(control_state['psw'] & 1) if control_state else False
        self.calls = []
        self.steps = 0

    def control_read(self, name):
        if name == 'cbr':
            return int(self.carry)
        if self.control_state is None:
            raise ValueError('control state not supplied')
        state = self.control_state
        if name == 'psw':
            return (state['psw'] & 0xc1c0) | int(self.carry)
        active = 'spu' if state['psw'] & 0x80 else 'spi'
        return self.r[15] if name == active else state[name]

    def control_write(self, name, value):
        if self.control_state is None:
            raise ValueError('control state not supplied')
        state = self.control_state
        active = 'spu' if state['psw'] & 0x80 else 'spi'
        if name == 'psw':
            new_active = 'spu' if value & 0x80 else 'spi'
            if active != new_active:
                state[active], self.r[15] = self.r[15], state[new_active]
            state['psw'] = value & 0xffff
            self.carry = bool(value & 1)
        else:
            if name == active:
                self.r[15] = value
            else:
                state[name] = value

    def install_relocated(self, functions, *, source_start, source_end, delta):
        """Bind reviewed decoded rows to bytes already copied into target RAM.

        Only PC-relative branches/calls are rebased. Register-indirect and
        absolute data addresses remain unchanged. Installation is atomic.
        """
        pending, bindings = {}, {}
        for function in functions.values():
            for row in function['instructions']:
                pc = row['pc']
                if not source_start <= pc < source_end:
                    raise ValueError('relocation row outside supplied source extent')
                alias = pc+delta
                if alias in self.code:
                    raise ValueError('relocation overlaps installed code')
                expected = bytes.fromhex(row['hex'])
                if len(expected) != 4 or self.read(alias, 4) != int.from_bytes(expected, 'big'):
                    raise ValueError('relocated bytes disagree with reviewed row')
                if pc not in self.code:
                    raise ValueError('relocation requires installed reviewed source')
                instructions = []
                for instruction in self.code[pc]:
                    op, *args = instruction
                    if op in ('bra', 'bl', 'bc', 'bnc', 'beq', 'bne',
                              'beqz', 'bnez', 'bgtz', 'blez', 'bgez', 'bltz'):
                        if not source_start <= args[-1] < source_end:
                            raise ValueError('relative target outside copied source extent')
                        args[-1] += delta
                    instructions.append((op, *args))
                value = tuple(instructions)
                if alias in pending and pending[alias] != value:
                    raise ValueError('conflicting relocation rows')
                pending[alias] = value
                bindings[alias] = int.from_bytes(expected, 'big')
        self.code.update(pending)
        self.code_bytes.update(bindings)

    def read(self, address, count=1):
        return int.from_bytes(bytes(self.memory[address+i] for i in range(count)), 'big')

    def write(self, address, value, count=1):
        if address in self.write_hooks:
            self.write_hooks[address](value, count)
            return
        if not ((self.ram_window[0] <= address and address+count <= self.ram_window[1]) or
                (0x8f0000 <= address and address+count <= 0x900000)):
            raise ValueError('write outside modeled RAM/stack')
        for i, byte in enumerate((value & ((1 << (8*count))-1)).to_bytes(count, 'big')):
            self.memory[address+i] = byte

    def ram(self):
        return {address-BASE: value for address, value in self.memory.items()
                if self.ram_window[0] <= address < self.ram_window[1]}

    def run(self, start, *, stops=(), limit=100000, trace=False, reset_link=True):
        pc = start
        self.last_trace = []
        if reset_link:
            self.r[14] = RETURN
        initial_sp = self.r[15]
        for _ in range(limit):
            if pc == RETURN:
                if self.r[15] != initial_sp:
                    raise ValueError('unbalanced target stack')
                return pc
            if pc in stops:
                return pc
            if pc not in self.code:
                raise ValueError('outside reviewed code: ' + hex(pc))
            if pc in self.code_bytes and self.read(pc, 4) != self.code_bytes[pc]:
                raise ValueError('relocated instruction bytes changed')
            next_pc = pc+4
            if trace:
                self.last_trace.append(pc)
            self.steps += 1
            for ins in self.code[pc]:
                op, *a = ins
                r = self.r
                taken = False
                if op == 'nop':
                    pass
                elif op == 'ld_update':
                    dest, source = a
                    if dest == source:
                        raise ValueError('aliased update load unsupported')
                    r[dest] = self.read(r[source], 4)
                    r[source] = (r[source]+4) & MASK
                elif op == 'st_update':
                    source, dest = a
                    if dest == source:
                        raise ValueError('aliased update store unsupported')
                    r[dest] = (r[dest]+4) & MASK
                    self.write(r[dest], r[source], 4)
                elif op == 'push':
                    r[15] -= 4
                    self.write(r[15], r[a[0]], 4)
                elif op == 'pop':
                    r[a[0]] = self.read(r[15], 4)
                    r[15] += 4
                elif op in ('ldub', 'ldb', 'lduh', 'ld', 'stb', 'sth', 'st'):
                    dest, offset, source = a
                    address = (r[source]+offset) & MASK
                    count = {'lduh': 2, 'sth': 2, 'ld': 4, 'st': 4}.get(op, 1)
                    if op.startswith('st'):
                        self.write(address, r[dest], count)
                    else:
                        value = self.read(address, count)
                        r[dest] = (value-256 if op == 'ldb' and value >= 128 else value) & MASK
                elif op == 'seth': r[a[0]] = (a[1] << 16) & MASK
                elif op in ('ldi', 'ld24'): r[a[0]] = a[1] & MASK
                elif op == 'mvfc': r[a[0]] = self.control_read(a[1])
                elif op == 'mvtc': self.control_write(a[1], r[a[0]])
                elif op == 'not': r[a[0]] = (~r[a[1]]) & MASK
                elif op == 'mul': r[a[0]] = (r[a[0]]*r[a[1]]) & MASK
                elif op == 'remu':
                    if not r[a[1]]: raise ValueError('zero divisor')
                    r[a[0]] %= r[a[1]]
                elif op == 'mv': r[a[0]] = r[a[1]]
                elif op == 'addi': r[a[0]] = (r[a[0]]+a[1]) & MASK
                elif op == 'add': r[a[0]] = (r[a[0]]+r[a[1]]) & MASK
                elif op == 'sub': r[a[0]] = (r[a[0]]-r[a[1]]) & MASK
                elif op == 'xor': r[a[0]] ^= r[a[1]]
                elif op == 'or': r[a[0]] |= r[a[1]]
                elif op == 'add3': r[a[0]] = (r[a[1]]+a[2]) & MASK
                elif op == 'and3': r[a[0]] = r[a[1]] & a[2]
                elif op == 'or3': r[a[0]] = r[a[1]] | a[2]
                elif op == 'xor3': r[a[0]] = r[a[1]] ^ a[2]
                elif op == 'slli': r[a[0]] = (r[a[0]] << a[1]) & MASK
                elif op == 'srli': r[a[0]] >>= a[1]
                elif op == 'srai': r[a[0]] = (signed(r[a[0]]) >> a[1]) & MASK
                elif op == 'srl3': r[a[0]] = r[a[1]] >> a[2]
                elif op == 'sll3': r[a[0]] = (r[a[1]] << a[2]) & MASK
                elif op == 'cmp': self.carry = signed(r[a[0]]) < signed(r[a[1]])
                elif op == 'cmpu': self.carry = r[a[0]] < r[a[1]]
                elif op == 'cmpi': self.carry = signed(r[a[0]]) < a[1]
                elif op == 'cmpui': self.carry = r[a[0]] < a[1]
                elif op in ('beq', 'bne'):
                    taken = (r[a[0]] == r[a[1]]) == (op == 'beq')
                    if taken: next_pc = a[2]
                elif op in ('bgez', 'bltz'):
                    taken = (signed(r[a[0]]) >= 0) == (op == 'bgez')
                    if taken: next_pc = a[1]
                elif op in ('bgtz', 'blez'):
                    taken = (signed(r[a[0]]) > 0) == (op == 'bgtz')
                    if taken: next_pc = a[1]
                elif op in ('beqz', 'bnez'):
                    taken = (r[a[0]] == 0) == (op == 'beqz')
                    if taken: next_pc = a[1]
                elif op in ('bra', 'bc', 'bnc'):
                    taken = op == 'bra' or self.carry == (op == 'bc')
                    if taken: next_pc = a[0]
                elif op == 'jmp':
                    next_pc, taken = r[a[0]], True
                elif op == 'bl':
                    target = a[0]
                    r[14] = pc+4
                    self.calls.append(target)
                    if target in self.hooks:
                        self.hooks[target](self)
                    else:
                        next_pc, taken = target, True
                else:
                    raise ValueError('unsupported decoded operation')
                if taken:
                    break
            pc = next_pc
        raise ValueError('instruction budget exhausted')
