"""Relay Cage pixels and pointer events through a private wayvnc socket."""

import os
import socket
import struct
import sys

from PIL import Image

# Share the wire format and palette with Klippy, without importing its modules.
# Read the constants from the dependency-free protocol module.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                '..', 'klippy', 'extras'))
from powerspec_wire import WIDTH, HEIGHT, PALETTE, SOCKET_PATH


class WaylandDesktop:
    """RFB 3.8, raw true-colour encoding, local Unix socket only."""
    def __init__(self, sock):
        self.sock = sock
        self.xy = (0, 0)
        self.down = False
        if self.read(12) != b'RFB 003.008\n':
            raise RuntimeError('Expected RFB 3.8 from wayvnc')
        sock.sendall(b'RFB 003.008\n')
        if 1 not in self.read(self.read(1)[0]):
            raise RuntimeError('Private wayvnc socket did not offer local no-auth mode')
        sock.sendall(b'\x01')
        if self.read(4) != bytes(4):
            raise RuntimeError('wayvnc handshake failed')
        sock.sendall(b'\x01')  # shared ClientInit
        width, height = struct.unpack('!HH', self.read(4))
        if (width, height) != (WIDTH, HEIGHT):
            raise RuntimeError('Cage output is %dx%d; expected 480x320' % (width, height))
        self.read(16)  # server pixel format
        self.read(struct.unpack('!I', self.read(4))[0])  # desktop name
        fmt = struct.pack('!BBBBHHHBBB3x', 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
        sock.sendall(bytes(4) + fmt)
        sock.sendall(struct.pack('!BxHi', 2, 1, 0))  # SetEncodings: Raw
        self.image = Image.new('RGB', (width, height))

    def read(self, size):
        data = bytearray()
        while len(data) < size:
            part = self.sock.recv(size-len(data))
            if not part:
                raise ConnectionError('wayvnc disconnected')
            data.extend(part)
        return bytes(data)

    def capture(self):
        # Request a full response even on a static desktop. Klippy receives
        # only changes; waiting for incremental damage here would block taps.
        self.sock.sendall(struct.pack('!BBHHHH', 3, 0, 0, 0, WIDTH, HEIGHT))
        while True:
            kind = self.read(1)[0]
            if kind == 2:  # Bell
                continue
            if kind == 3:  # ServerCutText
                self.read(3)
                self.read(struct.unpack('!I', self.read(4))[0])
                continue
            if kind != 0:
                raise RuntimeError('Unexpected wayvnc message %d' % kind)
            count = struct.unpack('!xH', self.read(3))[0]
            for _ in range(count):
                x, y, w, h, encoding = struct.unpack('!HHHHi', self.read(12))
                if encoding or not w or not h or x+w > WIDTH or y+h > HEIGHT:
                    raise RuntimeError('Invalid raw framebuffer rectangle')
                pixels = Image.frombytes('RGB', (w, h), self.read(w*h*4), 'raw', 'BGRX')
                self.image.paste(pixels, (x, y))
            return self.image

    def move(self, x, y, press):
        self.down = self.down or press
        self.xy = x, y
        self.sock.sendall(struct.pack('!BBHH', 5, int(self.down), x, y))

    def release(self):
        if self.down:
            self.sock.sendall(struct.pack('!BBHH', 5, 0, *self.xy))
            self.down = False


def serve(conn, pointer, palette):
    last = None
    while True:
        msg = conn.recv(32)
        if not msg:
            return
        if msg == b'F':
            frame = pointer.capture()
            if frame.size != (WIDTH, HEIGHT):
                raise RuntimeError('X display must be 480x320')
            data = frame.quantize(palette=palette, dither=Image.Dither.NONE
                                  ).tobytes('raw', 'P;4')
            conn.sendall(b'=' if data == last else b'F' + data)
            last = data
        elif msg == b'U':
            pointer.release()
        elif len(msg) == 5 and msg[:1] in (b'D', b'M'):
            kind, x, y = struct.unpack('!cHH', msg)
            if x < WIDTH and y < HEIGHT:
                pointer.move(x, y, kind == b'D')
        else:
            return


def main():
    import fcntl
    os.umask(0o077)
    folder = os.path.dirname(SOCKET_PATH)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    with open(os.path.join(folder, 'lock'), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.path.exists(SOCKET_PATH):
            os.unlink(SOCKET_PATH)
        rfb = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        rfb.settimeout(5)
        rfb.connect(os.environ['POWERSPEC_RFB'])
        pointer = WaylandDesktop(rfb)
        palette = Image.new('P', (1, 1))
        palette.putpalette(PALETTE)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server:
            server.bind(SOCKET_PATH)
            server.listen(1)
            while True:
                conn, _ = server.accept()
                with conn:
                    try:
                        serve(conn, pointer, palette)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    finally:
                        pointer.release()


if __name__ == '__main__':
    main()
