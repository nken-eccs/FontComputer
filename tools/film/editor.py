"""A single-line Qt editor with native Pango color-font support.

Launch with the path to a TrueType file. The first two choices are
standard system typefaces. The third is the supplied font.
"""
from pathlib import Path
import sys

from PyQt5.QtCore import QPoint, QPointF, QSize, QRect, QRectF, Qt, QTimer
from PyQt5.QtGui import (
    QFont, QFontDatabase, QImage, QColor, QPen, QPainter, QPainterPath,
    QLinearGradient, QPolygonF, QBrush,
)
from PyQt5.QtWidgets import QApplication, QLineEdit, QWidget

from pango import add_font, line_image

W, H = 1920, 1080
DARK = '#1a1b21'
INK = '#1a1a20'
BLUE = '#2946db'
WHITE = '#fffcf4'
LEFT = 170
RIGHT = W - LEFT
TOP = 26
BAR = 86
BASE = TOP + BAR
HEIGHT = H - TOP - BASE
WIDTH = RIGHT - LEFT
CX, CY = W // 2, BASE + HEIGHT // 2
SELECTOR = QRect(LEFT + 144, TOP + 15, 314, 56)
MENU = QRect(SELECTOR.x(), SELECTOR.bottom() + 7, 332, 204)


def font(size, bold=False, face='Inter'):
    f = QFont(face)
    f.setPixelSize(size)
    if bold:
        f.setWeight(QFont.DemiBold)
    return f


def pen(color, width=1):
    return QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def rect(p, bounds, radius, color, border=None):
    p.setPen(border if border else Qt.NoPen)
    p.setBrush(color if isinstance(color, QLinearGradient) else QColor(color))
    p.drawRoundedRect(QRectF(bounds), radius, radius)


def label(p, box, text, size, color=INK, align=Qt.AlignCenter, face='Inter', bold=False):
    p.setPen(QColor(color))
    p.setFont(font(size, bold, face))
    p.drawText(box, align | Qt.AlignVCenter, text)


def path(p, points, color, width=2.8):
    p.setBrush(Qt.NoBrush)
    p.setPen(pen(color, width))
    p.drawPolyline(QPolygonF([QPointF(*xy) for xy in points]))


def shadow(p, bounds, radius, spread, elevation, opacity):
    for i in range(spread, 0, -1):
        p.setOpacity(opacity * (1 - i / (spread + 1)) ** 2)
        rect(p, bounds.adjusted(-i, -i + elevation, i, i + elevation), radius + i, '#181822')
    p.setOpacity(1)


class Line(QLineEdit):
    """A native edit buffer. Only the paint method changes for color glyphs."""
    def __init__(self, owner):
        super().__init__(owner)
        self.setGeometry(LEFT + 10, BASE + 1, WIDTH - 20, HEIGHT - 11)
        self.setFrame(False)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet('background: transparent; border: 0px')
        self.caret = True
        self.image = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.blink)
        self.timer.start(530)
        self.textChanged.connect(self.refresh)
        self.textChanged.connect(owner.update)
        self.cursorPositionChanged.connect(lambda *_: self.update())

    def blink(self):
        self.caret = not self.caret
        self.update()

    def refresh(self):
        self.caret = True
        family, size = self.parent().faces[self.parent().active]
        self.setFont(font(size, face=family))
        self.image, self.ink, self.bounds = line_image(self.text(), family, size, self.width() - 68)
        self.update()

    def paintEvent(self, event):
        if self.image is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        cx, cy = self.width() / 2, self.height() / 2 + 5
        y = cy - self.bounds[3] / 4
        if self.ink[3] <= 320:
            y = cy - self.ink[1] / 2 - self.ink[3] / 4
        x = cx - self.bounds[2] / 4
        p.drawImage(QRectF(x, y, self.image.width() / 2, self.image.height() / 2), self.image)
        # A text insertion point can be taller than the entire view
        # for a large ligature. Only show it on ordinary text runs.
        if self.ink[3] > 320 or not self.hasFocus():
            return
        width = self.bounds[2] / 2
        step = width / max(1, len(self.text()))
        height = max(60, self.ink[3] / 2 + 18)
        if self.hasSelectedText():
            start = x + self.selectionStart() * step
            p.fillRect(QRectF(start, cy-height/2, len(self.selectedText()) * step, height),
                       QColor(87, 124, 255, 100))
        elif self.caret:
            at = x + self.cursorPosition() * step
            p.fillRect(QRectF(at - 1, cy-height/2, 4, height), QColor('#96acff'))


class Editor(QWidget):
    def __init__(self, path):
        super().__init__()
        self.setFixedSize(W, H)
        self.setWindowTitle('Untitled')
        add_font(path)
        index = QFontDatabase.addApplicationFont(str(path))
        family = QFontDatabase.applicationFontFamilies(index)[0]
        self.faces = [('DM Mono', 46), ('Inter', 46), (family, 256)]
        self.active = 0
        self.hover = -1
        self.menu = False
        self.setMouseTracking(True)
        self.line = Line(self)
        self.line.setFocus()
        self.line.refresh()
        self.line.installEventFilter(self)
        self.line.setMouseTracking(True)
        self.backdrop = self.background()
        self.popup = Menu(self)
        self.popup.setGeometry(self.rect())
        self.popup.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.popup.setAttribute(Qt.WA_TranslucentBackground)

    def background(self):
        image = QImage(W, H, QImage.Format_RGB32)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, W, H)
        g.setColorAt(0.0, QColor('#eae7de'))
        g.setColorAt(1.0, QColor('#d2d0c9'))
        p.fillRect(image.rect(), g)
        p.setPen(pen('#b2afa6', 1.7))
        for y in range(0, H, 10):
            for x in range(0, W, 10):
                if x < LEFT or x > RIGHT or y < TOP or y > H - TOP:
                    p.drawPoint(x, y)
        box = QRect(LEFT, TOP, WIDTH, H-2*TOP)
        shadow(p, box, 23, 38, 13, .040)
        shadow(p, box, 23, 10, 4, .094)
        rect(p, box, 23, DARK)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(box), 23, 23)
        p.setClipPath(outline)
        p.fillRect(QRect(LEFT, TOP, WIDTH, BAR), QColor('#faf9f5'))
        p.setClipping(False)
        p.setPen(pen('#17171c', 2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(outline)
        p.drawLine(LEFT, BASE, RIGHT, BASE)
        for i, color in enumerate(('#f16a5e', '#f6bd49', '#53bc68')):
            p.setPen(pen('#21000000', 1.4))
            p.setBrush(QColor(color))
            p.drawEllipse(QPoint(LEFT + 42 + 32*i, TOP+BAR//2), 10, 10)
        x, y = CX-77, TOP + BAR//2
        path(p, [(x,y-14),(x+14,y-14),(x+22,y-6),(x+22,y+14),(x,y+14),(x,y-14)], '#6c6b6a', 2)
        path(p, [(x+14,y-13),(x+14,y-6),(x+21,y-6)], '#6c6b6a', 2)
        for row in (0,5):
            path(p, [(x+5,y+row),(x+16,y+row)], '#6c6b6a', 1.7)
        label(p, QRect(CX-40, TOP, 152, BAR), 'Untitled', 27, align=Qt.AlignLeft, bold=True)
        p.end()
        return image

    def control(self, pos):
        if SELECTOR.contains(pos):
            return 3
        if self.menu and MENU.adjusted(0, 9, 0, -9).contains(pos):
            return (pos.y() - MENU.y() - 9) // 62
        return -1

    def eventFilter(self, watched, event):
        if event.type() in (event.MouseMove, event.MouseButtonPress):
            point = watched.mapTo(self, event.pos())
            was_open = self.menu
            self.point(point, event.type() == event.MouseButtonPress)
            return was_open or self.menu
        return False

    def point(self, pos, click):
        new = self.control(pos)
        if click:
            if new == 3:
                self.menu = not self.menu
            elif 0 <= new <= 2:
                self.menu = False
                self.active = new
                self.line.setFocus()
                self.line.refresh()
            else:
                self.menu = False
            self.line.setFocus()
        if new != self.hover or click:
            self.hover = new
            self.popup.update()
            self.update()

    def mouseMoveEvent(self, event):
        self.point(event.pos(), False)

    def mousePressEvent(self, event):
        self.point(event.pos(), True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.drawImage(0, 0, self.backdrop)
        p.setRenderHint(QPainter.Antialiasing)
        highlight = self.menu or self.hover == 3
        rect(p, SELECTOR, 10, '#ffffff', pen(BLUE if highlight else '#cbcac6', 2))
        label(p, SELECTOR.adjusted(19,0,-44,0), self.faces[self.active][0], 27, align=Qt.AlignLeft)
        x,y = SELECTOR.right() - 26, SELECTOR.center().y()
        path(p, [(x-8, y-2),(x,y+5),(x+8,y-2)], BLUE if highlight else '#565660', 2.6)
        n = len(self.line.text())
        label(p, QRect(RIGHT-350,TOP,315,BAR), f'1 line    ·    {n} character'+('s' if n!=1 else ''),
              23, '#616168', Qt.AlignRight)


class Menu(QWidget):
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ui = self.parent()
        if ui.menu:
            shadow(p, MENU, 16, 17, 7, .11)
            rect(p, MENU, 16, '#fbfaf6', pen('#bbbab4', 1))
            for i,(family,size) in enumerate(ui.faces):
                box = QRect(MENU.x()+8, MENU.y()+9+i*62, MENU.width()-16, 62)
                selected = ui.hover == i
                color = '#ffffff' if selected else INK
                if selected:
                    rect(p, box, 9, BLUE)
                if ui.active == i:
                    x,y = box.x()+26,box.center().y()
                    path(p, [(x-8,y),(x-2,y+6),(x+9,y-7)],color,3.2)
                label(p, box.adjusted(54,0,0,0),family,27,color,Qt.AlignLeft)


if __name__ == '__main__':
    app = QApplication(sys.argv)
    ui = Editor(Path(sys.argv[1]).resolve())
    ui.show()
    sys.exit(app.exec_())
