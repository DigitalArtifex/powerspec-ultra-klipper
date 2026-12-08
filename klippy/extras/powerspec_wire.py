import os

WIDTH, HEIGHT = 480, 320
FRAME_BYTES = WIDTH * HEIGHT // 2
# Fixed four-bit palette avoids repainting the whole panel for palette changes.
PALETTE = bytes.fromhex(
    '10141b 252b34 374351 53616d 798895 aab4bc d7dee3 ffffff '
    '075480 288ac1 66cbef 43bd93 84ce50 f5be52 eb654f a482d2')
SOCKET_PATH = os.path.expanduser('~/.cache/powerspec-screen/bridge.sock')
