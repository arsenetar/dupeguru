# This software is licensed under the "GPLv3" License as described in the "LICENSE" file,
# which should be included with this package. The terms are also available at
# http://www.gnu.org/licenses/gpl-3.0.html

"""The symbols that mark linked files in the results' mark column (see :mod:`core.links`)."""

from typing import List, Tuple

from PyQt5.QtCore import QPointF, QRect, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen, QPolygonF
from PyQt5.QtWidgets import QStyledItemDelegate

from core.links import HARD_LINK, LINKED_FOLDER, SYMLINK_TARGET

# The symbol's box, in device pixels: it fits in the space Qt leaves right of the checkbox.
WIDTH, HEIGHT = 11, 12
# Gap between the symbol and the cell's right edge.
RIGHT_MARGIN = 3

Rgb = Tuple[int, int, int]

# The colours of the sets of rows of one group that are the same file, in the order a group
# hands them out: each is the farthest (CIEDE2000) from the theme's row and selection
# backgrounds, from the grey and from the colours before it. A group uses the secondary
# ones only once the primary ones run out, and starts over after them.
DARK_PRIMARY: List[Rgb] = [
    (230, 0, 0),
    (230, 0, 191),
    (0, 255, 0),
    (191, 128, 0),
    (255, 234, 0),
    (0, 255, 234),
    (255, 128, 138),
]
DARK_SECONDARY: List[Rgb] = [
    (57, 191, 124),
    (255, 181, 128),
    (230, 0, 96),
    (158, 191, 57),
    (255, 106, 0),
    (255, 128, 213),
    (191, 120, 96),
]
LIGHT_PRIMARY: List[Rgb] = [(0, 0, 115), (115, 0, 0), (191, 0, 191), (0, 153, 0), (191, 96, 0), (0, 96, 191)]
LIGHT_SECONDARY: List[Rgb] = [
    (115, 105, 0),
    (0, 115, 96),
    (115, 17, 74),
    (191, 57, 80),
    (115, 67, 0),
    (0, 96, 115),
    (102, 76, 153),
    (191, 32, 0),
]
# The colour of a file linked only to files outside its group.
DARK_OUTSIDE: Rgb = (200, 200, 200)
LIGHT_OUTSIDE: Rgb = (110, 110, 110)


def symbol_colour(pair, dark: bool) -> QColor:
    """The colour of a symbol whose file is in the set ``pair`` of its group (None: none)."""
    if pair is None:
        return QColor(*(DARK_OUTSIDE if dark else LIGHT_OUTSIDE))
    colours = DARK_PRIMARY + DARK_SECONDARY if dark else LIGHT_PRIMARY + LIGHT_SECONDARY
    return QColor(*colours[pair % len(colours)])


def _arrow(painter: QPainter, start: QPointF, end: QPointF, colour: QColor, head: float) -> None:
    painter.setPen(QPen(colour, 1.2))
    painter.drawLine(start, end)
    d = end - start
    length = (d.x() ** 2 + d.y() ** 2) ** 0.5
    ux, uy = d.x() / length, d.y() / length
    left = QPointF(end.x() - head * (ux + uy), end.y() - head * (uy - ux))
    right = QPointF(end.x() - head * (ux - uy), end.y() - head * (uy + ux))
    painter.setPen(Qt.NoPen)
    painter.setBrush(colour)
    painter.drawPolygon(QPolygonF([end, left, right]))


def draw_symbol(painter: QPainter, x: int, y: int, kind: str, colour: QColor) -> None:
    """Draws the symbol of ``kind`` in the WIDTH x HEIGHT box whose top left is (x, y)."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(Qt.NoBrush)
    if kind == HARD_LINK:
        # Two pages: one file, several names.
        painter.setPen(QPen(colour, 1.0))
        painter.drawRect(QRectF(x + 0.5, y + 0.5, 6, 7))
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawRect(QRectF(x + 4, y + 4, 7, 8))
    elif kind == SYMLINK_TARGET:
        # An arrow pointing at the file.
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawRect(QRectF(x + 5, y + 6, 6, 6))
        _arrow(painter, QPointF(x + 0.8, y + 0.8), QPointF(x + 5, y + 5), colour, 2.6)
    elif kind == LINKED_FOLDER:
        folder = QPainterPath()
        folder.moveTo(x + 0.5, y + 2.5)
        folder.lineTo(x + 0.5, y + 1.5)
        folder.lineTo(x + 4, y + 1.5)
        folder.lineTo(x + 5, y + 2.5)
        folder.lineTo(x + WIDTH - 0.5, y + 2.5)
        folder.lineTo(x + WIDTH - 0.5, y + 10.5)
        folder.lineTo(x + 0.5, y + 10.5)
        folder.closeSubpath()
        painter.setPen(QPen(colour, 1.0))
        painter.drawPath(folder)
        _arrow(painter, QPointF(x + 2.5, y + 9), QPointF(x + 8, y + 5), colour, 2.2)
    painter.restore()


class LinkSymbolDelegate(QStyledItemDelegate):
    """Paints the cells as usual, then the link symbol of the rows that have one, in the
    column ``column_name``."""

    def __init__(self, model, column_name: str, role: int) -> None:
        super().__init__(model.view)
        self._model = model
        self._column_name = column_name
        self._role = role

    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        if self._model.model._columns.column_by_index(index.column()).name != self._column_name:
            return
        mark = index.data(self._role)
        if mark is None:
            return
        cell = option.rect
        dark = option.palette.color(QPalette.Base).lightness() < 128
        painter.save()
        # Rows smaller than the symbol crop it rather than spill into the next row.
        painter.setClipRect(cell)
        box = symbol_rect(cell)
        draw_symbol(painter, box.left(), box.top(), mark.kind, symbol_colour(mark.pair, dark))
        painter.restore()


def symbol_rect(cell: QRect) -> QRect:
    """Where the symbol is drawn in the cell ``cell``: against its right edge, centred
    vertically."""
    return QRect(cell.right() + 1 - RIGHT_MARGIN - WIDTH, cell.top() + (cell.height() - HEIGHT) // 2, WIDTH, HEIGHT)
