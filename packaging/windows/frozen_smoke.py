"""Exercise the frozen app with its real Qt Windows plugin and an isolated profile."""
import io
import json
import os
from pathlib import Path
import platform
import sqlite3
import sys
import traceback


def run(report_path):
    report_path = Path(report_path).resolve()
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report = {'success':False, 'platform':platform.platform(), 'frozen':bool(getattr(sys,'frozen',False))}
    app = window = None
    try:
        assert report['frozen'], 'This check must run from the packaged executable.'
        home = Path(os.environ['SSTU_SMOKE_HOME']).resolve()
        assert Path.home().resolve() == home, 'The test must use its temporary profile.'
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCharts import QChart, QPieSeries
        from PySide6.QtSvg import QSvgRenderer
        from PySide6.QtSvgWidgets import QSvgWidget
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        from PySide6.QtPrintSupport import QPrinter
        from PIL import Image
        import app_metadata
        import config
        from firstWindow import MainWindow
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas
        import reportlab
        app = QApplication([])
        assert app.platformName() == 'windows', app.platformName()
        window = MainWindow()
        window.show()
        chart = QChart()
        series = QPieSeries()
        series.append('Smoke',1)
        chart.addSeries(series)
        for name in ('SSTU_Prohor_light_mode.svg','SSTU_Prohor_dark_mode.svg'):
            assert QSvgRenderer(str(config.ASSETS_DIR / name)).isValid(), name
        assert not window.windowIcon().isNull()
        assert config.DATABASE_PATH.resolve() == home / '.sstu_routine/routine.db'
        assert config.DATABASE_PATH.is_file()
        with sqlite3.connect(config.DATABASE_PATH) as connection:
            assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert connection.execute('SELECT COUNT(*) FROM teacher_accounts').fetchone()[0] == 0
        assert window.probe_results and all(window.probe_results.values()), window.probe_results
        fonts = Path(reportlab.__file__).parent / 'fonts'
        for name in ('Vera.ttf','VeraBd.ttf'):
            assert (fonts / name).is_file(), name
        pdfmetrics.registerFont(TTFont('PackagingVera',str(fonts / 'Vera.ttf')))
        pdf_path = report_path.with_suffix('.pdf')
        pdf = canvas.Canvas(str(pdf_path))
        pdf.setFont('PackagingVera',12)
        pdf.drawString(30,750,'SSTU Prohor Windows packaging verification')
        pdf.save()
        document = QPdfDocument()
        assert document.load(str(pdf_path)).value == 0
        assert document.pageCount() == 1
        document.close()
        image = Image.new('RGB',(16,16),(0,103,71))
        for format in ('PNG','JPEG'):
            stream = io.BytesIO()
            image.save(stream,format=format)
            stream.seek(0)
            with Image.open(stream) as decoded:
                decoded.load()
                assert decoded.size == (16,16)
        report.update(version=app_metadata.APP_VERSION, qt_platform=app.platformName(),
                      database=str(config.DATABASE_PATH), probes=window.probe_results,
                      modules=['QtCharts','QtSvg','QtSvgWidgets','QtPdf','QtPdfWidgets',
                               'QtPrintSupport','OR-Tools CP-SAT','SQLAlchemy','SQLite','ReportLab','Pillow'],
                      qt_plugins=sorted(str(p.relative_to(Path(sys._MEIPASS))) for p in Path(sys._MEIPASS).rglob('qwindows.dll')))

        def finish():
            try:
                assert window.isVisible()
                assert window.windowTitle() == config.APP_NAME
                assert window.grab().save(str(report_path.with_suffix('.png')))
                report['success'] = True
            except BaseException:
                report['error'] = traceback.format_exc()
            finally:
                window.close()
                app.quit()

        QTimer.singleShot(2000,finish)
        app.exec()
    except BaseException:
        report['error'] = traceback.format_exc()
    finally:
        if window is not None:
            window.close()
        if app is not None:
            app.quit()
        report_path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    return 0 if report['success'] else 1
