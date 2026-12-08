"""Capture the private X server and inject input only into that X session."""
import ctypes as C
import os
import socket
import struct
import sys

from PIL import Image, ImageGrab

# Share the wire format and palette with Klippy, without importing its modules.
# Read the constants from the dependency-free protocol module.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                '..', 'klippy', 'extras'))
from powerspec_wire import WIDTH, HEIGHT, PALETTE, SOCKET_PATH


class Pointer:
    def __init__(self):
        self.x = C.CDLL('libX11.so.6')
        self.xt = C.CDLL('libXtst.so.6')
        self.x.XOpenDisplay.argtypes = [C.c_char_p]
        self.x.XOpenDisplay.restype = C.c_void_p
        self.display = self.x.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError('Unable to open virtual X display')
        self.xt.XTestFakeMotionEvent.argtypes = [C.c_void_p, C.c_int, C.c_int,
                                                 C.c_int, C.c_ulong]
        self.xt.XTestFakeButtonEvent.argtypes = [C.c_void_p, C.c_uint, C.c_int,
                                                 C.c_ulong]
        self.x.XFlush.argtypes = [C.c_void_p]
        self.down = False

    def release(self):
        if self.down:
            self.xt.XTestFakeButtonEvent(self.display, 1, 0, 0)
            self.x.XFlush(self.display)
        self.down = False

    def move(self, x, y, press):
        self.xt.XTestFakeMotionEvent(self.display, 0, x, y, 0)
        if press and not self.down:
            self.xt.XTestFakeButtonEvent(self.display, 1, 1, 0)
            self.down = True
        self.x.XFlush(self.display)


def serve(conn, pointer, palette):
    last = None
    while True:
        msg = conn.recv(32)
        if not msg:
            return
        if msg == b'F':
            frame = ImageGrab.grab(xdisplay=os.environ['DISPLAY']).convert('RGB')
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
        pointer = Pointer()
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
