"""Shared dark palette for our Qt windows and native Windows title bars."""
import ctypes
import os
from PySide6.QtGui import QColor,QPalette

def apply_dark_palette(app):
    if app.property('readerDarkPalette'): return
    app.setStyle('Fusion')
    palette=QPalette()
    colors={'Window':'#191b22','WindowText':'#e0ddea','Base':'#15171e',
            'AlternateBase':'#22252f','Text':'#e0ddea','Button':'#292c38',
            'ButtonText':'#e0ddea','ToolTipBase':'#292c38','ToolTipText':'#e0ddea',
            'Highlight':'#76578f','HighlightedText':'#ffffff','Link':'#c3a6e5',
            'Light':'#444857','Mid':'#333743','Dark':'#111319','PlaceholderText':'#9492a5'}
    for name,value in colors.items(): palette.setColor(getattr(QPalette.ColorRole,name),QColor(value))
    for role in (QPalette.ColorRole.Text,QPalette.ColorRole.ButtonText,QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled,role,QColor('#777686'))
    app.setPalette(palette); app.setProperty('readerDarkPalette',True)

def dark_titlebar(window):
    if os.name!='nt': return
    try:
        dwm=ctypes.WinDLL('dwmapi')
        dwm.DwmSetWindowAttribute.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_void_p,ctypes.c_uint]
        enabled=ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(int(window.winId()),20,ctypes.byref(enabled),ctypes.sizeof(enabled))
    except (OSError,AttributeError): pass
