# Local, pull-based framebuffer transport for the PowerSpec display.
import errno
import socket
import struct

from .powerspec_touch import project

from .powerspec_wire import WIDTH, HEIGHT, FRAME_BYTES, SOCKET_PATH


class VirtualPanel:
    def __init__(self, panel):
        self.panel = panel
        self.sock = None
        self.retry = self.next_frame = self.deadline = 0.
        self.waiting = self.active = self.down = self.armed = False
        self.last_xy = None

    def close(self, *args):
        if self.sock is not None:
            self.sock.close()
        self.sock = None
        self.waiting = self.active = self.down = self.armed = False
        self.last_xy = None
        self.next_frame = 0.
        self.panel.controls = None

    def offline(self):
        panel = self.panel
        image = panel.Image.new('P', (WIDTH, HEIGHT), 0)
        panel.Draw(image).text((20, 138), 'Waiting for KlipperScreen',
                               fill=7, font=panel.font[28])
        panel.enqueue(image)

    def frame(self, now):
        p = self.panel
        if self.sock is None:
            if now < self.retry:
                return
            self.retry = now + 1.
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            self.sock.setblocking(False)
            try:
                self.sock.connect(SOCKET_PATH)
            except OSError as exc:
                self.close()
                if exc.errno not in (errno.ENOENT, errno.ECONNREFUSED, errno.EAGAIN):
                    raise
                if p.last_model != 'offline':
                    self.offline()
                    p.last_model = 'offline'
                return
        if self.waiting:
            try:
                data = self.sock.recv(FRAME_BYTES + 2)
            except BlockingIOError:
                if now < self.deadline:
                    return
                raise ConnectionError('frame capture timeout')
            self.waiting = False
            if data == b'=' and self.active:
                return
            if len(data) != FRAME_BYTES + 1 or data[:1] != b'F':
                raise ConnectionError('incomplete virtual frame')
            image = p.Image.frombytes('P', (WIDTH, HEIGHT), data[1:], 'raw', 'P;4')
            p.enqueue(image)
            self.active = True
            p.last_model = 'virtual'
        elif not p.pending and now >= self.next_frame:
            self.sock.send(b'F')
            self.waiting = True
            self.next_frame = now + .12
            self.deadline = now + 3.

    def touch(self):
        p = self.panel
        if not self.active or not p.touch.matrix:
            return
        sample = p.touch.sample()
        if sample is None:
            if self.down:
                self.sock.send(b'U')
            self.down = False
            self.last_xy = None
            self.armed = True
            return
        if not self.armed or (not self.down and p.pending):
            self.armed = False
            return
        x, y = project(p.touch.matrix, sample[:2])
        xy = (min(WIDTH-1, max(0, x)), min(HEIGHT-1, max(0, y)))
        if xy != self.last_xy:
            self.sock.send(struct.pack('!cHH', b'M' if self.down else b'D', *xy))
            self.last_xy = xy
        self.down = True

    def update(self, now):
        try:
            self.frame(now)
            if now >= self.panel.next_touch and not self.panel.touch.mode:
                self.panel.next_touch = now + .04
                self.touch()
        except (ConnectionError, BlockingIOError, BrokenPipeError):
            self.close()
            self.retry = now + 1.
            self.offline()
            self.panel.last_model = 'offline'
