"""Квит: a small, native desktop companion drawn with Qt vector primitives."""
import math
import time

from PySide6.QtCore import Qt,QPoint,QPointF,QRectF,QTimer
from PySide6.QtGui import QPainter,QPainterPath,QPen,QColor,QFont,QPixmap,QIcon,QPolygonF,QAction
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,
    QPlainTextEdit,QFrame,QMenu,QSystemTrayIcon,QApplication,QInputDialog,QMessageBox)

from core import DATA,load_json,write_json


def draw_kvit(p,phase=0,state='idle'):
    """Original receipt clerk, 120 × 130 logical units. No external image assets."""
    p.setRenderHint(QPainter.Antialiasing)
    ink=QColor('#383f36');paper=QColor('#fff9e8');green=QColor('#697653')
    p.setPen(Qt.NoPen);p.setBrush(QColor(48,52,43,35));p.drawEllipse(QRectF(25,106,69,10))
    p.save();p.translate(0,math.sin(phase)*1.4)
    p.setPen(QPen(ink,3,Qt.SolidLine,Qt.RoundCap));p.drawLine(QPointF(46,95),QPointF(43,107));p.drawLine(QPointF(74,95),QPointF(78,107))
    p.drawLine(QPointF(43,107),QPointF(35,108));p.drawLine(QPointF(78,107),QPointF(86,108))
    body=QPainterPath();body.moveTo(32,27);body.lineTo(76,23);body.lineTo(89,36);body.lineTo(88,97)
    for x,y in [(81,93),(75,99),(68,94),(61,100),(54,95),(47,99),(40,94),(33,98)]:body.lineTo(x,y)
    body.closeSubpath();p.setBrush(paper);p.setPen(QPen(ink,2.4,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin));p.drawPath(body)
    fold=QPainterPath();fold.moveTo(76,24);fold.lineTo(75,38);fold.lineTo(89,36);p.setBrush(QColor('#e4dfc9'));p.drawPath(fold)
    # Green accountant's visor.
    p.setBrush(green);p.drawRoundedRect(QRectF(29,37,62,11),3,3)
    brim=QPainterPath();brim.moveTo(43,46);brim.quadTo(85,39,98,49);brim.quadTo(78,56,43,49)
    p.drawPath(brim)
    p.setPen(QPen(ink,2.8,Qt.SolidLine,Qt.RoundCap))
    blink=phase%9>8.65
    if blink:
        p.drawLine(QPointF(46,62),QPointF(51,62));p.drawLine(QPointF(68,62),QPointF(73,62))
    else:
        p.setBrush(ink);p.drawEllipse(QRectF(47,57,4,7));p.drawEllipse(QRectF(69,57,4,7))
    mouth=QPainterPath();mouth.moveTo(55,70)
    if state=='error':mouth.quadTo(61,65,66,70)
    else:mouth.quadTo(61,76,67,69)
    p.setBrush(Qt.NoBrush);p.drawPath(mouth)
    p.setPen(QPen(QColor('#c7c1ad'),2,Qt.SolidLine,Qt.RoundCap))
    for y,width in [(80,26),(85,19),(90,24)]:p.drawLine(QPointF(44,y),QPointF(44+width,y))
    p.setPen(QPen(ink,2.8,Qt.SolidLine,Qt.RoundCap));p.drawLine(QPointF(32,65),QPointF(22,76));p.drawLine(QPointF(87,66),QPointF(98,74))
    p.save();p.translate(99,72);p.rotate(-25+(math.sin(phase*4)*12 if state=='busy' else 0))
    p.setPen(QPen(ink,1.7));p.setBrush(QColor('#c9914b'));p.drawRoundedRect(QRectF(-3,-17,6,25),1,1)
    p.setBrush(QColor('#f4d6a5'));p.drawPolygon(QPolygonF([QPointF(-3,8),QPointF(3,8),QPointF(0,14)]));p.restore()
    if state=='busy':
        p.setPen(Qt.NoPen);p.setBrush(green)
        for i in range(3):p.drawEllipse(QRectF(35+i*12,12-abs(math.sin(phase*3+i))*3,4,4))
    elif state=='done':
        p.setPen(QPen(QColor('#4e7455'),3,Qt.SolidLine,Qt.RoundCap));p.drawLine(QPointF(86,20),QPointF(91,25));p.drawLine(QPointF(91,25),QPointF(101,13))
    elif state=='error':
        p.setPen(QColor('#a66544'));p.setFont(QFont('Segoe UI',14,QFont.Bold));p.drawText(QRectF(87,6,20,25),'?')
    p.restore()
    p.setPen(Qt.NoPen);p.setBrush(QColor('#f3f0e7'));p.drawRoundedRect(QRectF(36,114,50,16),8,8)
    p.setPen(ink);p.setFont(QFont('Segoe UI',9));p.drawText(QRectF(36,112,50,19),Qt.AlignCenter,'Квит')


def icon():
    image=QPixmap(120,132);image.fill(Qt.transparent);p=QPainter(image);draw_kvit(p);p.end();return QIcon(image)


class Mascot(QWidget):
    def __init__(self,controller):
        super().__init__(controller.main,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowDoesNotAcceptFocus)
        self.controller=controller;self.setAttribute(Qt.WA_TranslucentBackground);self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet('background: transparent;')
        self.setFixedSize(120,134);self.setCursor(Qt.PointingHandCursor)
        self.setToolTip('Квит — спросить у базы. Перетащи меня в удобное место. Правый клик — меню.')
        self.phase=0;self.state='idle';self.drag_origin=None;self.moved=False
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.start(90)
    def tick(self):self.phase+=.09;self.update()
    def paintEvent(self,event):
        p=QPainter(self);draw_kvit(p,self.phase,self.state);p.end()
    def mousePressEvent(self,event):
        if event.button()==Qt.RightButton:self.controller.menu.popup(event.globalPosition().toPoint());return
        if event.button()==Qt.LeftButton:self.drag_origin=event.globalPosition().toPoint();self.start_pos=self.pos();self.moved=False
    def mouseMoveEvent(self,event):
        if self.drag_origin is None:return
        delta=event.globalPosition().toPoint()-self.drag_origin
        if delta.manhattanLength()>5:self.moved=True
        if self.moved:self.move(self.controller.clamp(self.start_pos+delta,self.size()));self.controller.position_panel()
    def mouseReleaseEvent(self,event):
        if event.button()!=Qt.LeftButton or self.drag_origin is None:return
        self.drag_origin=None
        if self.moved:self.controller.save_position()
        else:self.controller.toggle()


class AskPanel(QWidget):
    def __init__(self,controller):
        super().__init__(controller.main,Qt.Tool|Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle('Квит — помощник BankDesk')
        self.setAttribute(Qt.WA_QuitOnClose,False)
        self.controller=controller;self.main=controller.main;self.setObjectName('kvitPanel');self.resize(470,600)
        self.query='';self.db=None;self.busy=False;self.last_result=None
        layout=QVBoxLayout(self);layout.setContentsMargins(20,16,20,16);layout.setSpacing(10)
        head=QHBoxLayout();title=QLabel('Квит');title.setObjectName('title');head.addWidget(title);head.addStretch()
        self.expand=QPushButton('Развернуть');self.expand.clicked.connect(controller.expand_panel);head.addWidget(self.expand)
        close=QPushButton('×');close.setFixedWidth(30);close.clicked.connect(self.hide);head.addWidget(close);layout.addLayout(head)
        self.connection=QLabel('Твой маленький счетовод');self.connection.setObjectName('sub');layout.addWidget(self.connection)
        self.question=QLineEdit();self.question.setPlaceholderText('Что найти или посчитать?');self.question.returnPressed.connect(self.ask);layout.addWidget(self.question)
        self.examples=QWidget();examples=QHBoxLayout(self.examples);examples.setContentsMargins(0,0,0,0)
        for title,question in [('Зарплаты','Посчитай среднюю зарплату в каждом отделе'),('Остатки','Посчитай сумму остатков по каждой валюте')]:
            b=QPushButton(title);b.clicked.connect(lambda checked=False,q=question:self.question.setText(q));examples.addWidget(b)
        self.ask_button=QPushButton('Посчитать');self.ask_button.setObjectName('primary');self.ask_button.clicked.connect(self.ask);examples.addWidget(self.ask_button);layout.addWidget(self.examples)
        self.status=QLabel('Напиши задачу обычными словами. Я составлю запрос к твоей базе.');self.status.setWordWrap(True);self.status.setObjectName('sub');layout.addWidget(self.status)
        self.table=self.main.make_grid();self.table.setMinimumHeight(190);layout.addWidget(self.main.make_result_area(self.table,self.export),1)
        self.sql=QPlainTextEdit();self.sql.setReadOnly(True);self.sql.setMaximumHeight(120);self.sql.hide();layout.addWidget(self.sql)
        controls=QHBoxLayout();self.sql_button=QPushButton('SQL');self.sql_button.setCheckable(True);self.sql_button.toggled.connect(self.sql.setVisible);controls.addWidget(self.sql_button)
        self.save_button=QPushButton('Сохранить');self.save_button.clicked.connect(self.save);controls.addWidget(self.save_button)
        self.export_button=self.table.result_area.export
        layout.addLayout(controls)
        bottom=QHBoxLayout();openbank=QPushButton('Открыть BankDesk');openbank.clicked.connect(controller.show_main);bottom.addWidget(openbank)
        connect=QPushButton('Подключение');connect.clicked.connect(self.connect_db);bottom.addWidget(connect);layout.addLayout(bottom)
        self.set_results_enabled(False)
    def set_results_enabled(self,value):
        for b in (self.sql_button,self.save_button,self.export_button):b.setEnabled(value)
    def refresh_connection(self):
        if self.main.db:self.connection.setText('На связи с '+self.main.db.config['dbname']+' · модель работает локально')
        else:self.connection.setText('Сначала подключи базу — кнопка внизу.')
    def connect_db(self):
        self.hide();self.controller.show_main();self.main.connect_dialog()
    def ask(self):
        if self.busy:return
        if not self.main.db:self.status.setText('Нажми «Подключение» и подключи PostgreSQL.');return
        question=self.question.text().strip()
        if not question:return
        self.busy=True;self.ask_button.setEnabled(False);self.set_results_enabled(False);self.query='';self.last_result=None
        self.db=self.main.db;db=self.db;self.controller.mascot.state='busy';self.controller.last_use=time.time()
        self.status.setText('Считаю… При первом запросе нужно несколько секунд на загрузку модели.')
        self.main.render_result(self.table,([],[],False));self.sql.clear()
        def work():
            schema=db.schema_text();last=''
            for attempt in range(2):
                try:
                    query,explanation=self.main.assistant.generate(question,schema,last)
                    return query,explanation,db.select(query,validate=True)
                except Exception as e:
                    if attempt:raise
                    last=('SQL: '+query+'\n' if 'query' in locals() else '')+'ERROR: '+str(e)
        def done(value):
            self.busy=False;self.ask_button.setEnabled(True);self.set_results_enabled(True)
            self.query,explanation,result=value;self.last_result=result;self.sql.setPlainText(self.query)
            self.main.render_result(self.table,result);self.controller.mascot.state='done'
            self.status.setText(f'Готово. Получено строк: {len(result[1])}.'+(' На экране первые 1000, экспорт содержит все.' if result[2] else ''))
            self.controller.last_use=time.time();QTimer.singleShot(8000,self.controller.reset_pose)
        def failed(message):
            self.busy=False;self.ask_button.setEnabled(True);self.controller.mascot.state='error'
            self.status.setText('Не получилось: '+message);QTimer.singleShot(8000,self.controller.reset_pose)
        self.main.job(work,done,failed)
    def save(self):
        if not self.query:return
        name,ok=QInputDialog.getText(self,'Сохранить запрос','Название:',text=self.question.text()[:90])
        if ok and name.strip():self.main.save_custom(name.strip(),self.query);self.status.setText('Сохранил в «Мои запросы».')
    def export(self):
        if self.query:self.main.export_query(self.db,self.query,[])
    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Escape:self.hide()
        else:super().keyPressEvent(event)
    def closeEvent(self,event):self.hide();event.ignore()


class Companion:
    def __init__(self,main):
        self.main=main;self.last_use=time.time();self.quitting=False;self.expanded=False;self.suspended=False;self.restore_panel=False
        self.settings=load_json(DATA/'companion.json',{})
        self.mascot=Mascot(self);self.panel=AskPanel(self)
        self.menu=QMenu();self.menu.addAction('Спросить Квита',self.show_panel);self.menu.addAction('Открыть BankDesk',self.show_main)
        self.visible_action=self.menu.addAction('Показывать Квита в BankDesk');self.visible_action.setCheckable(True);self.visible_action.setChecked(True);self.visible_action.toggled.connect(lambda value:self.mascot.setVisible(value and not self.suspended))
        self.menu.addSeparator();self.menu.addAction('Выйти из BankDesk',self.quit)
        self.tray=QSystemTrayIcon(icon(),main);self.tray.setToolTip('BankDesk · Квит на связи');self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda reason:self.show_panel() if reason in (QSystemTrayIcon.Trigger,QSystemTrayIcon.DoubleClick) else None)
        tray_available=QSystemTrayIcon.isSystemTrayAvailable()
        if tray_available:self.tray.show()
        else:self.visible_action.setEnabled(False)
        screen=QApplication.primaryScreen().availableGeometry()
        point=QPoint(self.settings.get('x',screen.right()-145),self.settings.get('y',screen.bottom()-170))
        self.mascot.move(self.clamp(point,self.mascot.size()));self.mascot.show()
        self.idle=QTimer(main);self.idle.timeout.connect(self.release_idle_model);self.idle.start(60000)
        QApplication.instance().applicationStateChanged.connect(self.application_state_changed)
    def application_state_changed(self,state):
        if not self.quitting:self.sync_minimized(state!=Qt.ApplicationActive or self.main.isMinimized() or not self.main.isVisible())
    def clamp(self,point,size):
        screen=QApplication.screenAt(point) or QApplication.primaryScreen();area=screen.availableGeometry()
        return QPoint(max(area.left(),min(point.x(),area.right()-size.width()+1)),max(area.top(),min(point.y(),area.bottom()-size.height()+1)))
    def position_panel(self):
        pos=self.mascot.pos();screen=QApplication.screenAt(pos) or QApplication.primaryScreen();area=screen.availableGeometry()
        self.panel.resize(min(850 if self.expanded else 470,area.width()-16),min(650 if self.expanded else 600,area.height()-16))
        self.panel.move(self.clamp(QPoint(pos.x()-self.panel.width()+80,pos.y()-self.panel.height()+10),self.panel.size()))
    def save_position(self):write_json(DATA/'companion.json',{'x':self.mascot.x(),'y':self.mascot.y()})
    def sync_minimized(self,minimized):
        if minimized and not self.suspended:
            self.suspended=True;self.restore_panel=self.panel.isVisible()
            self.panel.hide();self.mascot.hide()
        elif not minimized and self.suspended:
            self.suspended=False
            self.mascot.setVisible(self.visible_action.isChecked())
            if self.restore_panel:self.position_panel();self.panel.show()
    def expand_panel(self):
        self.expanded=not self.expanded;self.panel.expand.setText('Свернуть' if self.expanded else 'Развернуть');self.position_panel()
    def show_main(self):self.main.showNormal();self.main.raise_();self.main.activateWindow()
    def show_panel(self):
        if self.main.isMinimized() or not self.main.isVisible():self.show_main()
        self.last_use=time.time();self.panel.refresh_connection();self.position_panel();self.panel.show();self.panel.raise_();self.panel.activateWindow();self.panel.question.setFocus()
    def toggle(self):
        self.show_panel()
    def reset_pose(self):
        if not self.panel.busy:self.mascot.state='idle'
    def release_idle_model(self):
        if not self.main.jobs and time.time()-self.last_use>300:self.main.assistant.stop()
    def quit(self):
        if self.main.jobs:
            self.show_panel();self.panel.status.setText('Дождись завершения текущего запроса перед выходом.');return
        self.shutdown();self.main.close();QApplication.instance().quit()
    def shutdown(self):
        self.quitting=True;self.save_position();self.idle.stop();self.mascot.timer.stop();self.mascot.hide();self.panel.hide();self.tray.hide();self.main.assistant.stop()
