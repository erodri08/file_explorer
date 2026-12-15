"""Light/dark mode, accent colour, text size and the app's stylesheet."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

# macOS accent colours.
ACCENTS = {
    "system": None,
    "blue": "#007AFF", "purple": "#A550A7", "pink": "#F74F9E", "red": "#FF5257",
    "orange": "#F7821B", "yellow": "#FFC600", "green": "#62BA46", "graphite": "#8C8C8C",
}
TEXT_SIZES = {"small": 12, "medium": 13, "large": 15}
SCHEMES = {"system": Qt.ColorScheme.Unknown, "light": Qt.ColorScheme.Light,
           "dark": Qt.ColorScheme.Dark}


def is_dark() -> bool:
    return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def apply_theme(app: QApplication, settings):
    app.styleHints().setColorScheme(SCHEMES.get(settings.get("appearance/theme"),
                                                Qt.ColorScheme.Unknown))

    palette = QPalette()  # only the roles we set override the system palette
    accent = ACCENTS.get(settings.get("appearance/accent"))
    if accent:
        color = QColor(accent)
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            palette.setColor(group, QPalette.ColorRole.Highlight, color)
            palette.setColor(group, QPalette.ColorRole.Accent, color)
            palette.setColor(group, QPalette.ColorRole.HighlightedText, QColor("white"))
    app.setPalette(palette)

    font = app.font()
    font.setPointSize(TEXT_SIZES.get(settings.get("appearance/text_size"), 13))
    app.setFont(font)
    app.setStyleSheet(build_stylesheet())


def build_stylesheet() -> str:
    pal = QGuiApplication.palette()
    dark = is_dark()
    text = pal.color(QPalette.ColorRole.WindowText)
    secondary = QColor(text)
    secondary.setAlphaF(0.55)
    hover = QColor(text)
    hover.setAlphaF(0.08)
    selected = QColor(text)
    selected.setAlphaF(0.14)
    sidebar_bg = pal.color(QPalette.ColorRole.Window)
    sidebar_bg = sidebar_bg.lighter(112) if dark else sidebar_bg.darker(103)
    separator = QColor(text)
    separator.setAlphaF(0.12)
    card = pal.color(QPalette.ColorRole.Base)

    def rgba(c: QColor):
        return f"rgba({c.red()},{c.green()},{c.blue()},{c.alphaF():.2f})"

    return f"""
    #Sidebar {{ background: {sidebar_bg.name()}; border: none; }}
    #Sidebar::item {{ height: 24px; border-radius: 4px; padding-left: 2px; }}
    #Sidebar::item:hover {{ background: {rgba(hover)}; }}
    #Sidebar::item:selected {{ background: {rgba(selected)}; color: {text.name()}; }}
    #SidebarPanel {{ background: {sidebar_bg.name()}; }}

    #Inspector, #InspectorScroll, #InspectorBody {{ background: {card.name()}; border: none; }}
    #PreviewArea {{ background: transparent; }}
    #InspectorTitle {{ font-size: 15px; font-weight: 600; }}
    #InspectorSubtitle, #Secondary {{ color: {rgba(secondary)}; }}
    #SectionHeader {{ border: none; text-align: left; font-weight: 600;
                      color: {rgba(secondary)}; padding: 2px 0; }}
    #SectionLine {{ background: {rgba(separator)}; max-height: 1px; min-height: 1px; border: none; }}
    #FieldLabel {{ color: {rgba(secondary)}; }}
    #DateCaption {{ color: {rgba(secondary)}; font-size: 11px; }}
    #Note {{ color: #d08a10; }}
    #FooterBar {{ background: {card.name()}; border-top: 1px solid {rgba(separator)}; }}
    #DirtyLabel {{ color: {rgba(secondary)}; }}

    #PathBar {{ background: {card.name()}; border-top: 1px solid {rgba(separator)}; }}
    #PathBar QToolButton {{ border: none; padding: 2px 4px; border-radius: 4px;
                            color: {text.name()}; }}
    #PathBar QToolButton:hover {{ background: {rgba(hover)}; }}
    #PathSeparator {{ color: {rgba(secondary)}; }}

    #PlayerControls QToolButton {{ border: none; padding: 3px; border-radius: 5px; }}
    #PlayerControls QToolButton:hover {{ background: {rgba(hover)}; }}
    #TimeLabel {{ color: {rgba(secondary)}; font-size: 11px; }}

    QSplitter::handle {{ background: {rgba(separator)}; }}
    """
