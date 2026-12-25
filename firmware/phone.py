"""The phone's half of PROTOCOL.md, without a radio: what to ask for, what to store, when to acknowledge. Used by receiver.py and by the tests,
and meant as the model for the iPhone version. SPDX-License-Identifier: Apache-2.0"""
import os
import struct

from import_frames import LOG_MAGIC, near, parse_frame

LIVE, STORED, BEAT, CONTROL = 1, 2, 3, 4


def u24(b):
    return int.from_bytes(b, "little")


class Link:
    """One boot. `log` is an open binary file. Ask command() for what to write, one at a time, each with response."""

    def __init__(self, log, side):
        self.log, self.side, self.bad = log, side, 0
        self.have, self.next, self.last = {}, {}, {}  # per boot_id: indexes known but not yet contiguous; first index not known; newest index
        self.connected()

    def connected(self):
        self.asked, self.out, self.listed, self.waiting, self.more = {}, [b"\x01"], False, 0, False

    def command(self):
        """The next command to write, or None. The boot remembers 8 SENDs, so hold further ones back."""
        for k, c in enumerate(self.out):
            if c[0] != 2 or self.waiting < 8:
                self.waiting += c[0] == 2
                return self.out.pop(k)
        return None

    def notify(self, kind, data, host_ns):
        """Call from the Bluetooth callback, with the time taken there."""
        self.log.write(struct.pack("<BBHq", kind, self.side, len(data), host_ns) + data)
        if kind in (LIVE, STORED):
            f = parse_frame(data)
            if f is None:
                self.bad += 1
                return
            i = self._index(f["boot"], f["index"])
            if f["boot"] in self.next or self.listed:
                self._known(f["boot"], range(i - f["lost"], i + 1) if f["boot"] in self.next else [i])
            else:  # the LIST reply is still on its way and may name older frames: a live frame is not the start of the recording
                self.have.setdefault(f["boot"], set()).add(i)
            if kind == LIVE:
                self._ask(f["boot"], i - 1)
        elif kind == CONTROL and data[:1] == b"\x81":
            for k in range(data[1]):
                boot, a, z = struct.unpack_from("<I3s3s", data, 2 + 10 * k)
                a = self._index(boot, u24(a))
                z = a + ((u24(z) - a) & 0xFFFFFF)
                if boot not in self.next or a > self.next[boot]:  # what is older than the flash can no longer come
                    self.next[boot] = max(a, self.next.get(boot, a))
                self.last[boot] = max(z, self.last[boot])
                self._known(boot, [])
                self._ask(boot, z)
            self.listed, self.more = True, data[1] == 17
        elif kind == CONTROL and data[:1] == b"\x82" and len(data) == 14:
            boot, a, n = struct.unpack_from("<I3s3s", data, 1)
            a = self._index(boot, u24(a))
            self._known(boot, range(a, a + u24(n)))  # what did not come is gone
            self.waiting -= 1

    def _index(self, boot, i):
        i = near(i, self.last.get(boot, i), 24)
        self.last[boot] = max(i, self.last.get(boot, i))
        return i

    def _known(self, boot, idx):
        have = self.have.setdefault(boot, set())
        n = self.next[boot] if boot in self.next else idx[0]
        have.update(i for i in idx if i >= n)
        while n in have:
            have.remove(n)
            n += 1
        self.next[boot] = n

    def _ask(self, boot, upto):
        if boot not in self.next:
            return
        a = max(self.next[boot], self.asked.get(boot, self.next[boot]))
        have = self.have[boot]
        while a <= upto:
            if a in have:
                a += 1
                continue
            z = a
            while z < upto and z + 1 not in have:
                z += 1
            self.out.append(b"\x02" + struct.pack("<I", boot) + (a & 0xFFFFFF).to_bytes(3, "little") + (z - a + 1).to_bytes(3, "little"))
            a = z + 1
        self.asked[boot] = max(a, self.asked.get(boot, a))

    def acknowledge(self):
        """Sync the file, then queue the ACKs. Call every few seconds."""
        self.log.flush()
        os.fsync(self.log.fileno())
        for boot, n in self.next.items():
            self.out.append(b"\x03" + struct.pack("<I", boot) + ((n - 1) & 0xFFFFFF).to_bytes(3, "little"))
        if self.more:  # the list was full: there may be more recordings once these are released
            self.out.append(b"\x01")


def new_log(path):
    f = open(path, "ab")
    if f.tell() == 0:
        f.write(LOG_MAGIC)
    return f
