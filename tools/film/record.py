"""Record the actual Qt widget offscreen, with a reproducible action timeline."""
from pathlib import Path
import os
import subprocess
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.Qt import QTest, QEvent, QMouseEvent
from editor import *

FPS = 30
FULL = (1., 960., 540.)
CLOSE = (2., 956., 447.)


def smooth(u):
    return u ** 3 * (10 - 15*u + 6*u*u)


def blend(start, stop, u):
    return tuple(a + (b - a) * smooth(u) for a, b in zip(start, stop))


class Reel:
    def __init__(self, path):
        self.app = QApplication([])
        self.ui = Editor(path)
        self.ui.show()
        self.app.processEvents()
        self.ui.line.timer.stop()
        self.ui.activateWindow()
        self.ui.line.setFocus()
        self.app.processEvents()
        self.cursor = (1026., 650.)
        self.visible = True
        self.camera = FULL
        self.frame = 0
        self.encoder = subprocess.Popen([
            'ffmpeg', '-nostdin', '-y', '-loglevel', 'error', '-f', 'rawvideo',
            '-s', f'{W}x{H}', '-pix_fmt', 'bgra', '-framerate', str(FPS),
            '-i', 'pipe:0', '-an', '-c:v', 'libx264', '-preset', 'veryfast',
            '-threads', '5', '-crf', '12', '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart', 'FontComputer.mp4'
        ], stdin=subprocess.PIPE)
        self.log = Path('timeline.txt').open('w')
        self.dir = Path("recording")
        self.dir.mkdir(exist_ok=True)
        self.num = 0

    def mark(self):
        print(f'{self.frame/FPS:6.2f}   {self.ui.faces[self.ui.active][0]:14s}    '
              f'{self.ui.line.text()}', file=self.log, flush=True)

    def snap(self):
        shot = QImage(W, H, QImage.Format_RGB32)
        p = QPainter(shot)
        p.setRenderHint(QPainter.Antialiasing)
        z, x, y = self.camera
        p.translate(W/2, H/2)
        p.scale(z, z)
        p.translate(-x, -y)
        self.ui.render(p)
        if self.visible:
            p.translate(*self.cursor)
            arrow = QPolygonF([QPointF(x,y) for x,y in (
                (0, 0), (0, 35), (9, 26), (16, 42), (23, 39), (16, 23), (29, 23))])
            p.setPen(pen('#ffffff', 3))
            p.setBrush(QColor('#101117'))
            p.drawPolygon(arrow)
        p.end()
        return shot

    def write(self, count=1):
        shot = self.snap()
        data = shot.bits().asstring(shot.sizeInBytes())
        if count >= 3:
            shot.save(str(self.dir/f'step{self.num:03d}.png'))
            self.num += 1
        for _ in range(count):
            self.encoder.stdin.write(data)
        self.frame += count

    def hold(self, seconds):
        self.write(max(1, round(seconds * FPS)))

    def zoom(self, target, seconds):
        start = self.camera
        n = round(seconds * FPS)
        for i in range(1, n + 1):
            self.camera = blend(start, target, i/n)
            self.write()

    def point(self, target, seconds):
        start = self.cursor
        self.visible = True
        n = round(seconds * FPS)
        for i in range(1, n + 1):
            self.cursor = blend(start, target, i/n)
            ev = QMouseEvent(QEvent.MouseMove, QPointF(*self.cursor), Qt.NoButton,
                             Qt.NoButton, Qt.NoModifier)
            self.app.sendEvent(self.ui, ev)
            self.write()

    def hit(self):
        QTest.mouseClick(self.ui, Qt.LeftButton, Qt.NoModifier, QPoint(*map(round,self.cursor)))
        self.mark()

    def choose(self, index):
        self.point((564., 65.), .72)
        self.hold(.15)
        self.hit()
        self.hold(.29)
        self.point((544., 140. + index * 62), .50 if index == 2 else .36)
        self.hold(.57)
        self.hit()
        assert self.ui.active == index
        self.hold(.19)
        self.point((391., 415.), .38)
        self.visible = False
        self.hold(.35)

    def keys(self, letters, times=.158):
        for i, letter in enumerate(letters):
            QTest.keyClicks(self.ui.line, letter)
            self.mark()
            self.hold(times[i] if isinstance(times, tuple) else times)

    def shift(self, n):
        for _ in range(n):
            QTest.keyClick(self.ui.line, Qt.Key_Left, Qt.ShiftModifier)

    def replace(self, before, after):
        at = self.ui.line.text().rindex(before)
        cursor = self.ui.line.cursorPosition()
        for _ in range(cursor - at - len(before)):
            QTest.keyClick(self.ui.line, Qt.Key_Left)
        self.shift(len(before))
        assert self.ui.line.selectedText() == before
        self.keys(after)
        QTest.keyClick(self.ui.line, Qt.Key_End)

    def trim(self, phrase):
        self.shift(len(phrase))
        assert self.ui.line.selectedText() == phrase
        QTest.keyClick(self.ui.line, Qt.Key_Backspace)
        self.mark()

    def run(self):
        self.hold(.42)
        self.choose(2)
        self.keys('BOOT', (.39, .34, .45, 1.35))
        print('First launch', self.frame, flush=True)
        self.keys('(37+13)*20-1=', .134)
        self.hold(1.38)
        self.replace('3', '4')
        self.hold(1.32)
        self.trim('(37+14)*20-1=')
        self.hold(.43)
        self.keys('PLOT ', .145)
        self.keys('SIN(X)', .185)
        self.hold(.85)
        QTest.keyClick(self.ui.line, Qt.Key_Backspace)
        self.keys('*X)', .20)
        self.hold(1.11)
        self.keys(';', .78)
        self.zoom(CLOSE, 1.12)
        print('Inside the document', self.frame, flush=True)
        self.keys('@', .77)
        self.keys('FontComputer', .08)
        self.hold(.37)
        self.keys(':', .76)
        self.keys('BOOT', (.37, .34, .44, 1.61))
        self.keys('(37+13)*20-1=', .137)
        self.hold(1.31)
        self.replace('3', '4')
        self.hold(1.22)
        self.trim('(37+14)*20-1=')
        self.hold(.34)
        self.keys('PLOT ', .14)
        self.keys('SIN(3X)', .162)
        self.hold(1.27)
        self.replace('3', '5')
        self.hold(1.31)
        self.zoom(FULL, 1.18)
        self.snap().save('cover.png')
        self.hold(.92)
        print('Return to editor', self.frame, flush=True)
        self.choose(0)
        assert self.ui.line.text() == 'BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(5X)'
        self.hold(.5)
        for _ in range(2):
            self.ui.line.blink()
            self.hold(.52)
            self.ui.line.blink()
            self.hold(.52)
        self.encoder.stdin.close()
        assert self.encoder.wait() == 0
        self.log.close()
        print('Film complete', self.frame / FPS, 'seconds')


if __name__ == '__main__':
    Reel(Path(sys.argv[1]).resolve()).run()
