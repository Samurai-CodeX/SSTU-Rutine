"""Measured one-page exports; synthetic snapshots and temporary databases only."""
from tests.isolated_db import IsolatedDBTestCase

from copy import deepcopy
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QBuffer, QIODevice, QRect, QSizeF
from PySide6.QtGui import QImage, QPageLayout, QPageSize
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication, QLabel
from reportlab.lib.pagesizes import A4, A3, A2, landscape

import app_metadata
from routines_page import build_routine_pdf, RoutinePdfPreview, _pdf_paper_size, paint_pdf_to_printer


def sample_snapshot(course_count=10, days=5, slots=7, long_text=False):
    names = ('Statistical Methods and Probability','Numerical Analysis Lab',
             'Differential Equation and Series Solution','System Analysis and Design',
             'System Analysis and Design Lab','Theory of Computation',
             'Visual Programming and Advanced Concepts',
             'Visual Programming and Advanced Concepts Lab','Digital Logic Design','Digital Logic Design Lab')
    teachers = ('Md. Anwar Hossein Wadud','Md. Ashrafuzzaman Mollah','Prof. Md. Harun-or-Roshid','Md. Nur-A-Alam')
    result = dict(name='CSE 2nd Year Routine',department='CSE - Computer Science and Engineering',
        batch='1st Batch',semester='2nd Year - 1st Semester (2-1)',academic_session='2025-2026',
        status='Draft',short_break=10,lunch_start=time(13),lunch_end=time(13,30),
        slots=[],working_days=list(('Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday')[:days]),
        cells={},legend=[],unassigned=0)
    current = datetime(2026,1,1,8)
    for index in range(slots):
        if current.time()>=time(13) and current.time()<time(13,30):
            current = current.replace(hour=13,minute=30)
        end = current+timedelta(minutes=30 if slots>10 else 50)
        result['slots'].append(SimpleNamespace(number=index+1,start_time=current.time(),end_time=end.time()))
        current = end+timedelta(minutes=10)
    for index in range(course_count):
        code = f'0612 04 CSE {2201+index}'
        title = names[index%len(names)] if not long_text else f'Advanced Course {index+1} - '+('Research Methods and Engineering Applications '*4).strip()
        teacher = teachers[index%len(teachers)]
        if long_text:
            teacher += ' - Department of Applied Sciences and Engineering'
        result['legend'].append((code,f'CSE {2201+index}',title,f'T{index%4+1}',teacher,f'C{index+1}'))
    for row,day in enumerate(result['working_days']):
        for index,slot in enumerate(result['slots']):
            course = result['legend'][(row*slots+index)%course_count] if course_count else None
            if course:
                result['cells'][day,slot.number] = dict(code=course[0],short_name=course[5],teacher=course[3],
                    room='Textile Academic Building / 401',offering_id=(row*slots+index)%course_count+1,is_lab=False)
    # A complete lab block must remain joined before the lunch boundary.
    if slots>=3 and course_count:
        for index in (1,2):
            result['cells'][result['working_days'][0],result['slots'][index].number] = dict(
                code=result['legend'][0][0],short_name='SAD-Lab',teacher='T1',
                room='Textile Academic Building / 401',offering_id=900,is_lab=True)
    return result


def load_pdf(data):
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    document = QPdfDocument()
    document.load(buffer)
    if document.status()!=QPdfDocument.Status.Ready:
        raise AssertionError('PDF did not load')
    return document,buffer


class TestSinglePagePdf(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])

    def assert_complete(self, snapshot, data):
        document,buffer = load_pdf(data)
        try:
            self.assertEqual(document.pageCount(),1)
            text = ' '.join(document.getAllText(0).text().split())
            for row in snapshot['legend']:
                self.assertIn(row[0],text)
                self.assertIn(row[2],text)
                self.assertIn(row[4],text)
            for day in snapshot['working_days']:
                self.assertIn(day[:3].upper(),text)
            self.assertIn('LUNCH',text)
            self.assertIn(app_metadata.DEVELOPER_CREDIT,text)
            self.assertIn('Page 1',text)
            self.assertNotIn('Page 2',text)
            size = document.pagePointSize(0)
            self.assertGreater(size.width(),size.height())
            return size
        finally:
            document.close()
            buffer.close()

    def test_screenshot_sized_grid_and_ten_course_legend_fit_a4(self):
        snapshot = sample_snapshot()
        original = deepcopy(snapshot)
        data = build_routine_pdf(snapshot)
        size = self.assert_complete(snapshot,data)
        self.assertAlmostEqual(size.width(),landscape(A4)[0],delta=.1)
        self.assertAlmostEqual(size.height(),landscape(A4)[1],delta=.1)
        self.assertEqual(snapshot,original)

    def test_dense_week_aggregated_legend_and_custom_canvas_keep_every_record(self):
        for count,days,slots,long_text in ((24,7,14,True),(80,7,16,True),(160,7,20,True)):
            with self.subTest(count=count,days=days,slots=slots):
                snapshot = sample_snapshot(count,days,slots,long_text)
                size = self.assert_complete(snapshot,build_routine_pdf(snapshot))
                self.assertGreater(size.width(),landscape(A4)[0])
                self.assertEqual(_pdf_paper_size(size).id(),QPageSize.PageSizeId.A2 if count==24 else QPageSize.PageSizeId.Custom)

    def test_footer_developer_credit_spacing_and_long_name_do_not_overlap(self):
        snapshot = sample_snapshot()
        snapshot['name'] = 'Very long routine name '*60
        data = build_routine_pdf(snapshot)
        document,buffer = load_pdf(data)
        try:
            self.assertEqual(document.pageCount(),1)
            text = document.getAllText(0).text()
            credit_index = text.index(app_metadata.DEVELOPER_CREDIT)
            self.assertNotIn('©',text)
            page_index = text.index('Page 1')
            credit_box = document.getSelectionAtIndex(0,credit_index,len(app_metadata.DEVELOPER_CREDIT)).boundingRectangle()
            page_box = document.getSelectionAtIndex(0,page_index,len('Page 1')).boundingRectangle()
            self.assertAlmostEqual(credit_box.center().y(),page_box.center().y(),delta=1)
            self.assertGreaterEqual(page_box.left()-credit_box.right(),17)
            for rectangle in document.getAllText(0).bounds():
                self.assertGreaterEqual(rectangle.boundingRect().left(),24)
                self.assertLessEqual(rectangle.boundingRect().right(),document.pagePointSize(0).width()-24)
        finally:
            document.close();buffer.close()

    def test_empty_grid_and_preview_report_actual_single_page_paper(self):
        for count,slots,paper in ((0,7,'A4'),(24,14,'A3')):
            snapshot = sample_snapshot(count,7,slots)
            data = build_routine_pdf(snapshot)
            preview = RoutinePdfPreview(data,snapshot['name'])
            try:
                self.assertEqual(preview.document.pageCount(),1)
                self.assertIn('1 page',preview.message.text())
                self.assertTrue(any(paper+' landscape' in label.text() for label in preview.findChildren(QLabel)))
                self.assertEqual(preview.pdf_bytes,data)
            finally:
                preview.close()

    def test_print_matches_pdf_paper_and_caps_large_page_raster_memory(self):
        from PySide6.QtPrintSupport import QPrinter
        data = build_routine_pdf(sample_snapshot(24,7,14))
        document,buffer = load_pdf(data)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(self.tmp_path/'printed.pdf'))
        printer.setResolution(72)
        printer.setPageSize(_pdf_paper_size(document.pagePointSize(0)))
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        try:
            paint_pdf_to_printer(document,printer)
            printed_data = (self.tmp_path/'printed.pdf').read_bytes()
            printed,printed_buffer = load_pdf(printed_data)
            try:
                self.assertEqual(printed.pageCount(),1)
                self.assertAlmostEqual(printed.pagePointSize(0).width(),document.pagePointSize(0).width(),delta=1)
                self.assertAlmostEqual(printed.pagePointSize(0).height(),document.pagePointSize(0).height(),delta=1)
            finally:
                printed.close();printed_buffer.close()
        finally:
            document.close();buffer.close()
        large = Mock()
        large.pageCount.return_value = 1
        large.pagePointSize.return_value = QSizeF(3600,2500)
        large.render.return_value = QImage(1,1,QImage.Format.Format_RGB32)
        printer = Mock()
        printer.printRange.return_value = QPrinter.PrintRange.AllPages
        printer.pageOrder.return_value = QPrinter.PageOrder.FirstPageFirst
        printer.supportsMultipleCopies.return_value = True
        printer.printerState.return_value = QPrinter.PrinterState.Idle
        painter = Mock()
        painter.begin.return_value = True
        painter.viewport.return_value = QRect(0,0,40000,30000)
        with patch('PySide6.QtGui.QPainter',return_value=painter):
            paint_pdf_to_printer(large,printer)
        render_size = large.render.call_args.args[1]
        self.assertLessEqual(render_size.width()*render_size.height(),24_000_000)
        self.assertEqual(painter.drawImage.call_args.args[0].width(),40000)

    def test_logo_is_inline_left_of_title_and_metadata_is_below(self):
        from PySide6.QtCore import QSize
        snapshot = sample_snapshot(11)
        snapshot['name'] = '2-1 Final Routine'
        document,buffer = load_pdf(build_routine_pdf(snapshot))
        try:
            text = document.getAllText(0).text()
            # The name also occurs in the footer; inspect its heading occurrence.
            index = text.rindex(snapshot['name'])
            title = document.getSelectionAtIndex(0,index,len(snapshot['name'])).boundingRectangle()
            self.assertLess(title.top(),40)
            image = document.render(0,QSize(round(document.pagePointSize(0).width()*2),
                                           round(document.pagePointSize(0).height()*2)))
            logo_pixels = []
            for y in range(20,100):
                for x in range(image.width()):
                    color = image.pixelColor(x,y)
                    if color.green()>color.red()+30 and color.green()>color.blue()+20:
                        logo_pixels.append((x/2,y/2))
            self.assertTrue(logo_pixels)
            left,right = min(x for x,y in logo_pixels),max(x for x,y in logo_pixels)
            top,bottom = min(y for x,y in logo_pixels),max(y for x,y in logo_pixels)
            self.assertGreater(title.left(),right)
            self.assertLess(title.left()-right,12)
            self.assertAlmostEqual((top+bottom)/2,title.center().y(),delta=5)
            self.assertAlmostEqual((left+title.right())/2,document.pagePointSize(0).width()/2,delta=2)
            index = text.index('Dept:')
            metadata = document.getSelectionAtIndex(0,index,len('Dept:')).boundingRectangle()
            self.assertGreater(metadata.top(),max(title.bottom(),bottom))
            self.assertEqual(document.pageCount(),1)
        finally:
            document.close();buffer.close()

    def test_grid_and_legend_both_receive_extra_spacing_and_missing_logo_falls_back(self):
        from reportlab.platypus import Table
        original = Table.setStyle
        commands = []
        def capture(table,style):
            commands.append(list(style.getCommands()))
            return original(table,style)
        with patch.object(Table,'setStyle',capture):
            data = build_routine_pdf(sample_snapshot())
        body_padding = [command[3] for group in commands for command in group
                        if command[:3]==('TOPPADDING',(0,1),(-1,-1))]
        # Both timetable and course-list body rows gain breathing room.
        self.assertGreaterEqual(sum(value>4 for value in body_padding),2)
        self.assert_complete(sample_snapshot(),data)
        snapshot = sample_snapshot()
        with patch('routines_page._render_light_logo_png_bytes',return_value=None):
            data = build_routine_pdf(snapshot)
        document,buffer = load_pdf(data)
        try:
            self.assertEqual(document.pageCount(),1)
            text = document.getAllText(0).text()
            index = text.rindex(snapshot['name'])
            title = document.getSelectionAtIndex(0,index,len(snapshot['name'])).boundingRectangle()
            self.assertAlmostEqual(title.center().x(),document.pagePointSize(0).width()/2,delta=2)
        finally:
            document.close();buffer.close()
