"""BankDesk — desktop client for the bank laboratory database."""
from __future__ import annotations
import datetime as dt
import decimal
import os
from pathlib import Path
import sys
import traceback
import uuid

from PySide6.QtCore import Qt, QEvent, QAbstractTableModel, QRunnable, QObject, Signal, QThreadPool, QTimer
from PySide6.QtGui import QColor, QFont, QDesktopServices, QIcon
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,
    QLabel,QPushButton,QLineEdit,QComboBox,QTableView,QHeaderView,QListWidget,QListWidgetItem,
    QSplitter,QTabWidget,QDialog,QDialogButtonBox,QMessageBox,QFileDialog,QInputDialog,
    QPlainTextEdit,QCheckBox,QSpinBox,QScrollArea,QFrame,QGroupBox,QAbstractItemView)

from core import Database,ROOT,DATA,BACKUPS,TYPES,OPERATORS,load_json,write_json,read_query
from assistant_local import LocalAssistant
from results import ResultArea

STYLE='''
QWidget {font-family:"Segoe UI";font-size:13px;color:#30372f;background:#f2f1eb;}
QMainWindow,QDialog {background:#f2f1eb;}
QLabel {background:transparent;}
QLabel#brand {font-family:Georgia;font-size:23px;font-weight:600;color:#303d2d;}
QLabel#sub {color:#76786d;}
QLabel#title {font-size:19px;font-weight:600;color:#343b31;}
QPushButton {background:#fafaf6;border:1px solid #c9cbbf;border-radius:3px;padding:6px 11px;}
QPushButton:hover {background:#e8eadf;border-color:#a6af98;}
QPushButton:pressed {background:#dce1d2;}
QPushButton:disabled {color:#9b9e91;background:#efefe8;border-color:#dcded3;}
QPushButton#primary {background:#65734e;border-color:#65734e;color:#fff;font-weight:600;}
QPushButton#primary:hover {background:#536140;}
QPushButton#danger {color:#9c4e3d;}
QLineEdit,QComboBox,QSpinBox,QPlainTextEdit {background:#fffffc;border:1px solid #caced0;border-radius:3px;padding:6px;selection-background-color:#dbe4c8;selection-color:#263026;}
QLineEdit:focus,QPlainTextEdit:focus {border-color:#879574;}
QComboBox::drop-down {border:0;width:20px;}
QListWidget {background:#eeeee6;border:1px solid #d5d7cb;padding:3px;outline:0;}
QListWidget::item {padding:9px 7px;border-radius:2px;}
QListWidget::item:selected {background:#dce3cc;color:#35452c;}
QTableView {background:#fffefa;alternate-background-color:#f5f5ee;border:1px solid #cfd3c4;gridline-color:#e4e6dc;selection-background-color:#e0e8d1;selection-color:#25351f;}
QHeaderView::section {background:#e9ece0;color:#58614e;padding:8px;border:0;border-bottom:1px solid #c6cdb9;font-weight:600;}
QTabBar::tab {background:transparent;padding:10px 18px;border-bottom:2px solid transparent;color:#7a7f71;}
QTabBar::tab:selected {color:#36452b;border-bottom:2px solid #78885d;}
QTabBar::tab:hover {background:#e8ebdf;}
QTabWidget::pane {border:0;}
QGroupBox {border:1px solid #d2d6c7;border-radius:3px;margin-top:12px;padding:13px;background:#f8f8f1;}
QGroupBox::title {subcontrol-origin:margin;left:12px;padding:0 6px;color:#68715b;}
QScrollBar:vertical {background:#eeefe6;width:11px;}
QScrollBar::handle:vertical {background:#c0c6b3;min-height:25px;border-radius:4px;}
QScrollBar:horizontal {background:#eeefe6;height:11px;}
QScrollBar::handle:horizontal {background:#c0c6b3;min-width:25px;border-radius:4px;}
QMenu {background:#fffffa;border:1px solid #c9cebf;padding:5px;}
QMenu::item {padding:7px 18px;}
QMenu::item:selected {background:#dce3cc;}
QWidget#kvitPanel {background:#fbfaf3;border:1px solid #bcc5ad;border-radius:8px;}
QToolTip {color:#30372f;background:#fffbea;border:1px solid #d4cfb9;}
'''
STYLE += 'QComboBox::down-arrow {image: url("'+str(ROOT/'chevron.svg').replace('\\','/')+'");width:12px;height:12px;}'
FRIENDLY={'countries':'Страны','passports':'Паспорта','users':'Клиенты','accounts':'Счета',
          'transactions':'Транзакции','employees':'Сотрудники','positions':'Должности','employee_positions':'Назначения'}


def label(text,name=None):
    x=QLabel(text)
    if name:x.setObjectName(name)
    x.setWordWrap(True);return x


def button(text,callback,kind=None):
    b=QPushButton(text);b.clicked.connect(callback)
    if kind:b.setObjectName(kind)
    return b


def row(*widgets):
    w=QWidget();layout=QHBoxLayout(w);layout.setContentsMargins(0,0,0,0)
    for item in widgets:
        if item is None:layout.addStretch()
        else:layout.addWidget(item)
    return w


def error(parent,e):QMessageBox.warning(parent,'Не удалось выполнить',str(e))
def confirm(parent,text):return QMessageBox.question(parent,'Подтверждение',text)==QMessageBox.Yes


class Signals(QObject):
    done=Signal(object);failed=Signal(str)


class Job(QRunnable):
    def __init__(self,fn):super().__init__();self.fn=fn;self.signals=Signals()
    def run(self):
        try:self.signals.done.emit(self.fn())
        except Exception as e:self.signals.failed.emit(str(e))


class GridModel(QAbstractTableModel):
    def __init__(self,columns=(),rows=()):super().__init__();self.columns=list(columns);self.rows=list(rows)
    def rowCount(self,parent=None):return len(self.rows)
    def columnCount(self,parent=None):return len(self.columns)
    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():return None
        value=self.rows[index.row()][index.column()]
        if role in (Qt.DisplayRole,Qt.ToolTipRole):return 'NULL' if value is None else str(value)
        if role==Qt.ForegroundRole and value is None:return QColor('#8a907e')
        if role==Qt.TextAlignmentRole and isinstance(value,(int,float,decimal.Decimal)):return Qt.AlignRight|Qt.AlignVCenter
    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if role==Qt.DisplayRole:return self.columns[section] if orientation==Qt.Horizontal else str(section+1)


def grid():
    v=QTableView();v.setAlternatingRowColors(True);v.setSelectionBehavior(QAbstractItemView.SelectRows)
    v.setSelectionMode(QAbstractItemView.SingleSelection);v.setWordWrap(False)
    v.horizontalHeader().setStretchLastSection(True);v.verticalHeader().setDefaultSectionSize(34)
    return v


def show_result(view,result):
    cols,rows,more=result
    model=GridModel(cols,rows)
    if hasattr(view,'result_area'):view.result_area.set_source(model)
    else:view.setModel(model)
    view.resizeColumnsToContents()
    for i in range(len(cols)):view.setColumnWidth(i,min(340,max(110,view.columnWidth(i))))


class ConnectionDialog(QDialog):
    def __init__(self,parent,config):
        super().__init__(parent);self.setWindowTitle('Подключение к PostgreSQL');self.resize(520,430)
        layout=QVBoxLayout(self);layout.addWidget(label('Подключение к банку','title'))
        layout.addWidget(label('Пароль используется только в текущем сеансе.','sub'))
        form=QFormLayout();self.fields={}
        defaults={'host':'localhost','port':'5432','dbname':'bank_db','user':'postgres','password':'','pg_bin':'C:/Program Files/PostgreSQL/18/bin'}
        titles=['Сервер','Порт','База данных','Пользователь','Пароль','PostgreSQL / bin']
        for (key,value),title in zip(defaults.items(),titles):
            w=QLineEdit(str(config.get(key,value)))
            if key=='password':w.setEchoMode(QLineEdit.Password)
            self.fields[key]=w;form.addRow(title,w)
        layout.addLayout(form)
        box=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);box.accepted.connect(self.accept);box.rejected.connect(self.reject);layout.addWidget(box)
    def config(self):return {k:w.text() for k,w in self.fields.items()}


class RecordDialog(QDialog):
    def __init__(self,parent,columns,original=None):
        super().__init__(parent);self.setWindowTitle('Изменить запись' if original is not None else 'Добавить запись');self.resize(640,580)
        layout=QVBoxLayout(self);layout.addWidget(label('Даты: ГГГГ-ММ-ДД. Для внешнего ключа укажи ID связанной записи.','sub'))
        scroll=QScrollArea();scroll.setWidgetResizable(True);body=QWidget();form=QFormLayout(body);self.entries=[]
        for col in columns:
            name=col['name'];field=QLineEdit();mode=QComboBox();mode.addItem('Значение')
            if col['nullable']=='YES':mode.addItem('NULL')
            if original is None:mode.addItem('По умолчанию')
            if original is not None:
                value=original[name]
                if value is None:mode.setCurrentText('NULL')
                else:field.setText(str(value))
            elif col['default'] or col['identity']=='YES' or col['generated']!='NEVER':mode.setCurrentText('По умолчанию')
            elif col['nullable']=='YES':mode.setCurrentText('NULL')
            if col['generated']!='NEVER' or col['identity']=='YES':field.setEnabled(False);mode.setEnabled(False)
            form.addRow(name+'  ·  '+col['type'],row(field,mode));self.entries.append((col,field,mode))
        scroll.setWidget(body);layout.addWidget(scroll)
        box=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);box.accepted.connect(self.accept);box.rejected.connect(self.reject);layout.addWidget(box)
    def values(self):
        data={}
        for col,field,mode in self.entries:
            if col['identity']=='YES' or col['generated']!='NEVER' or mode.currentText()=='По умолчанию':continue
            data[col['name']]=None if mode.currentText()=='NULL' else field.text()
        return data


class CreateTableDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent);self.setWindowTitle('Новая таблица');self.resize(660,500);self.fields=[]
        layout=QVBoxLayout(self);self.name=QLineEdit();self.name.setPlaceholderText('Например: bank_notes')
        layout.addWidget(label('Имя таблицы'));layout.addWidget(self.name)
        layout.addWidget(label('Поле id с автоувеличением и первичным ключом создаётся автоматически.','sub'))
        self.body=QVBoxLayout();layout.addLayout(self.body)
        layout.addWidget(button('+ Поле',self.add_field));self.add_field();layout.addStretch()
        box=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);box.accepted.connect(self.accept);box.rejected.connect(self.reject);layout.addWidget(box)
    def add_field(self):
        name=QLineEdit();name.setPlaceholderText('Имя поля');kind=QComboBox();kind.addItems(TYPES);null=QCheckBox('Можно NULL');null.setChecked(True)
        self.fields.append((name,kind,null));self.body.addWidget(row(name,kind,null))
    def values(self):return [(n.text().strip(),t.currentText(),v.isChecked()) for n,t,v in self.fields if n.text().strip()]


class FilterRow(QWidget):
    def __init__(self,columns,remove):
        super().__init__();layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.field=QComboBox();self.field.addItems(columns);self.op=QComboBox();self.op.addItems(OPERATORS)
        self.value=QLineEdit();self.value.setPlaceholderText('Значение');self.second=QLineEdit();self.second.setPlaceholderText('До');self.second.hide()
        for w in [self.field,self.op,self.value,self.second,button('×',lambda:remove(self))]:layout.addWidget(w)
        self.op.currentTextChanged.connect(self.update_op)
    def update_op(self,text):self.second.setVisible(text=='между');self.value.setEnabled(text not in ('пусто (NULL)','не NULL'))
    def values(self):return self.field.currentText(),self.op.currentText(),self.value.text(),self.second.text()


class AssistantWindow(QDialog):
    def __init__(self,main):
        super().__init__(main);self.main=main;self.setWindowTitle('BankDesk — локальный помощник');self.resize(1000,760)
        self.query='';self.db=main.db;layout=QVBoxLayout(self)
        layout.addWidget(label('Спроси у своей базы','title'))
        layout.addWidget(label('Qwen 2.5 Coder · локально на компьютере · расчёты выполняет PostgreSQL','sub'))
        self.question=QPlainTextEdit();self.question.setPlaceholderText('Например: посчитай среднюю зарплату в каждом отделе');self.question.setMaximumHeight(100);layout.addWidget(self.question)
        examples=QComboBox();examples.addItems(['Выбрать пример…','Сколько сотрудников работает в каждом отделе?','Посчитай сумму остатков по каждой валюте','Покажи пять сотрудников с самой высокой зарплатой','Сколько успешных транзакций в каждой валюте?'])
        examples.currentTextChanged.connect(lambda t:self.question.setPlainText(t) if examples.currentIndex()>0 else None)
        self.ask=button('Рассчитать',self.run,'primary');self.save=button('Сохранить запрос',self.save_query);self.save.setEnabled(False)
        self.export=button('Экспорт результата',self.export_result);self.export.setEnabled(False)
        layout.addWidget(row(examples,self.ask,self.save,self.export))
        self.status=label('При первом обращении модель загружается в память.','sub');layout.addWidget(self.status)
        self.sql=QPlainTextEdit();self.sql.setReadOnly(True);self.sql.setMaximumHeight(150);layout.addWidget(self.sql)
        self.table=grid();layout.addWidget(self.table)
        layout.addWidget(label('Проверь смысл запроса перед использованием результата: небольшая модель может ошибаться.','sub'))
    def run(self):
        question=self.question.toPlainText().strip()
        if not question:return
        self.ask.setEnabled(False);self.save.setEnabled(False);self.export.setEnabled(False)
        self.status.setText('Модель составляет запрос…');self.query='';self.table.setModel(GridModel());self.sql.clear()
        def work():
            schema=self.db.schema_text();last=''
            for attempt in range(2):
                query,explanation=self.main.assistant.generate(question,schema,last)
                try:return query,explanation,self.db.select(query,validate=True)
                except Exception as e:
                    if attempt:raise
                    last='SQL: '+query+'\nERROR: '+str(e)
        def done(result):
            self.ask.setEnabled(True);self.save.setEnabled(True);self.export.setEnabled(True)
            self.query,explanation,result=result;self.sql.setPlainText(self.query);show_result(self.table,result)
            self.status.setText(explanation+f'  Строк: {len(result[1])}'+(' (первые 1000; экспорт содержит все)' if result[2] else ''))
        def failed(message):self.ask.setEnabled(True);self.status.setText(message)
        self.main.job(work,done,failed)
    def save_query(self):
        name,ok=QInputDialog.getText(self,'Сохранить запрос','Название:',text=self.question.toPlainText()[:90])
        if ok and name.strip():self.main.save_custom(name.strip(),self.query);self.status.setText('Запрос сохранён в разделе «Мои запросы».')
    def export_result(self):self.main.export_query(self.db,self.query,[])
    def closeEvent(self,event):
        if not self.ask.isEnabled():event.ignore();self.status.setText('Дождись завершения текущего расчёта.');return
        event.accept()


class MainWindow(QMainWindow):
    make_grid=staticmethod(grid)
    make_result_area=staticmethod(ResultArea)
    render_result=staticmethod(show_result)
    def __init__(self):
        super().__init__();self.setWindowTitle('BankDesk — Банк');self.resize(1380,870);self.setMinimumSize(1080,720)
        self.companion=None;self.db=None;self.config=load_json(DATA/'connection.json',{});self.assistant=LocalAssistant();self.ai_windows=[]
        self.pool=QThreadPool.globalInstance();self.jobs=set();self.filters=[];self.offset=0;self.table_name=None;self.columns=[]
        self.current_query=None;self.current_params=[];self.query_source=None;self.load_revision=0
        self.catalog=load_json(ROOT/'catalog.json',[]);self.custom=load_json(DATA/'queries.json',[])
        central=QWidget();root=QVBoxLayout(central);root.setContentsMargins(18,12,18,12);root.setSpacing(10);self.setCentralWidget(central)
        self.connection_label=label('Нет подключения','sub')
        root.addWidget(row(label('BankDesk','brand'),label('База банка','sub'),None,self.connection_label,button('Справка',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROOT/'Руководство.html')))),button('Подключение',self.connect_dialog),button('Квит · помощник',self.open_assistant)))
        self.tabs=QTabWidget();root.addWidget(self.tabs)
        self.build_tables();self.build_queries()
        from builder import QueryBuilder
        self.builder=QueryBuilder(self);self.tabs.addTab(self.builder,'Конструктор запросов')
        self.build_backup()
        self.status=label('Подключись к PostgreSQL, чтобы начать.','sub');root.addWidget(self.status)
        QTimer.singleShot(200,self.connect_dialog)

    def job(self,fn,done,failed=None):
        job=Job(fn);self.jobs.add(job)
        def success(v):
            self.jobs.discard(job)
            try:done(v)
            except Exception as e:error(self,e)
        def failure(e):
            self.jobs.discard(job)
            if failed:failed(e)
            else:self.status.setText('Операция не выполнена');error(self,e)
        job.signals.done.connect(success);job.signals.failed.connect(failure);self.pool.start(job)

    def require_db(self):
        if not self.db:error(self,'Сначала подключись к базе.');return False
        if self.jobs:error(self,'Дождись завершения текущей операции.');return False
        return True

    def connect_dialog(self):
        if self.jobs:error(self,'Дождись завершения текущих операций.');return
        d=ConnectionDialog(self,self.config)
        if d.exec()!=QDialog.Accepted:return
        cfg=d.config();self.status.setText('Проверяю подключение…')
        def work():
            db=Database(cfg);return db,db.tables()
        def done(result):
            self.db,tables=result;self.config=cfg
            write_json(DATA/'connection.json',{k:v for k,v in cfg.items() if k!='password'})
            self.connection_label.setText(f"● {cfg['dbname']}  ·  {cfg['host']}:{cfg['port']}")
            if self.companion:self.companion.panel.refresh_connection()
            self.status.setText('Подключение установлено');self.populate_tables(tables)
        self.job(work,done)

    def build_tables(self):
        page=QWidget();layout=QHBoxLayout(page);split=QSplitter();layout.addWidget(split)
        side=QWidget();sl=QVBoxLayout(side);sl.addWidget(label('ТАБЛИЦЫ','sub'));self.table_list=QListWidget();sl.addWidget(self.table_list)
        sl.addWidget(button('+ Создать таблицу',self.create_table));sl.addWidget(button('Обновить список',self.refresh_tables));split.addWidget(side)
        body=QWidget();bl=QVBoxLayout(body);self.table_title=label('Выбери таблицу','title');bl.addWidget(self.table_title)
        self.filter_body=QVBoxLayout();bl.addLayout(self.filter_body)
        self.logic=QComboBox();self.logic.addItem('Все условия (AND)','AND');self.logic.addItem('Любое условие (OR)','OR')
        self.sort=QComboBox();self.desc=QCheckBox('По убыванию')
        bl.addWidget(row(button('+ Фильтр',self.add_filter),self.logic,button('Применить',self.apply_filters,'primary'),button('Сбросить',self.reset_filters),None,label('Сортировка'),self.sort,self.desc))
        bl.addWidget(row(button('Добавить запись',lambda:self.edit_record(False)),button('Изменить',lambda:self.edit_record(True)),button('Удалить запись',self.delete_record,'danger'),None,button('Структура',self.structure_dialog)))
        self.table_view=grid();bl.addWidget(ResultArea(self.table_view,self.export_table),1)
        self.prev=button('← Назад',lambda:self.page(-1));self.next=button('Далее →',lambda:self.page(1));self.page_label=label('','sub')
        bl.addWidget(row(self.prev,self.page_label,self.next,None,button('Удалить таблицу',self.delete_table,'danger')))
        split.addWidget(body);split.setSizes([220,1100]);self.tabs.addTab(page,'Таблицы и фильтры')
        self.table_list.currentItemChanged.connect(self.table_selected)

    def populate_tables(self,tables):
        self.builder.set_tables(tables)
        self.table_list.blockSignals(True);self.table_list.clear()
        for name in tables:
            item=QListWidgetItem(FRIENDLY.get(name,name)+'\n'+name if name in FRIENDLY else name);item.setData(Qt.UserRole,name);self.table_list.addItem(item)
        self.table_list.blockSignals(False)
        if tables:self.table_list.setCurrentRow(0)
        else:self.table_name=None;self.columns=[];show_result(self.table_view,([],[],False));self.table_title.setText('Нет таблиц')

    def refresh_tables(self):
        if self.require_db():self.job(self.db.tables,self.populate_tables)

    def table_selected(self,item,previous=None):
        if not item or not self.db:return
        self.table_name=item.data(Qt.UserRole);self.offset=0;name=self.table_name;db=self.db
        self.columns=[];show_result(self.table_view,([],[],False));self.load_revision+=1
        if hasattr(self,'table_query'):del self.table_query
        self.table_title.setText(FRIENDLY.get(name,name)+'  /  '+name)
        def done(cols):
            if self.table_name!=name or self.db is not db:return
            self.columns=cols;self.clear_filters();self.sort.clear();self.sort.addItems([c['name'] for c in cols]);self.load_table()
        self.job(lambda:db.columns(name),done)

    def add_filter(self):
        if not self.columns:return
        f=FilterRow([c['name'] for c in self.columns],self.remove_filter);self.filters.append(f);self.filter_body.addWidget(f)
    def remove_filter(self,f):self.filters.remove(f);f.deleteLater()
    def clear_filters(self):
        for f in self.filters:f.deleteLater()
        self.filters=[]
    def reset_filters(self):self.clear_filters();self.offset=0;self.load_table()
    def apply_filters(self):self.offset=0;self.load_table()
    def page(self,delta):self.offset=max(0,self.offset+delta*200);self.load_table()
    def load_table(self):
        if not self.db or not self.table_name:return
        db=self.db;name=self.table_name;filters=[f.values() for f in self.filters];logic=self.logic.currentData();sort=self.sort.currentText();desc=self.desc.isChecked();offset=self.offset
        self.load_revision+=1;revision=self.load_revision
        self.status.setText('Загружаю строки…')
        def work():
            q,p=db.filter_sql(name,filters,logic,sort,desc);return q,p,db.select(q,p,200,offset)
        def done(result):
            if self.table_name!=name or self.offset!=offset or self.db is not db or revision!=self.load_revision:return
            q,p,result=result;self.table_query=q;self.table_params=p;show_result(self.table_view,result)
            self.prev.setEnabled(offset>0);self.next.setEnabled(result[2]);self.page_label.setText(f'Строки {offset+1 if result[1] else 0}–{offset+len(result[1])}')
            self.status.setText(f'{name}: загружено {len(result[1])} строк. Экспорт выгружает все строки выбранного фильтра.')
        self.job(work,done)

    def selected_record(self):
        index=self.table_view.currentIndex();model=self.table_view.model()
        if not index.isValid() or not model:raise ValueError('Выбери строку в таблице.')
        return self.table_view.result_area.record(index)
    def edit_record(self,edit):
        if not self.require_db() or not self.table_name:return
        try:
            original=self.selected_record() if edit else None;d=RecordDialog(self,self.columns,original)
            if d.exec()==QDialog.Accepted:
                db=self.db;name=self.table_name;values=d.values();self.job(lambda:db.write_record(name,values,original),lambda _:self.load_table())
        except Exception as e:error(self,e)
    def delete_record(self):
        if not self.require_db():return
        try:
            original=self.selected_record();db=self.db;name=self.table_name
            if confirm(self,'Удалить выбранную запись? Её копия будет сохранена в data/backups.'):
                self.job(lambda:db.write_record(name,{},original,True),lambda _:self.load_table())
        except Exception as e:error(self,e)
    def create_table(self):
        if not self.require_db():return
        d=CreateTableDialog(self)
        if d.exec()==QDialog.Accepted:
            name=d.name.text().strip();fields=d.values();self.job(lambda:self.db.create_table(name,fields),lambda _:self.refresh_tables())
    def delete_table(self):
        if not self.require_db() or not self.table_name:return
        name=self.table_name;db=self.db
        if not confirm(self,f'Удалить таблицу {name}? Сначала будет создана резервная копия. Связанные таблицы удаляться не будут.'):return
        def work():db.backup(BACKUPS/f'table_{name}_{uuid.uuid4().hex[:8]}.dump',name);db.drop_table(name)
        self.job(work,lambda _:self.refresh_tables())
    def structure_dialog(self):
        if not self.require_db() or not self.table_name:return
        d=QDialog(self);d.setWindowTitle('Структура '+self.table_name);d.resize(520,330);layout=QVBoxLayout(d)
        action=QComboBox();action.addItems(['Добавить поле','Переименовать поле','Изменить тип','Удалить поле'])
        field=QComboBox();field.addItems([c['name'] for c in self.columns]);new=QLineEdit();new.setPlaceholderText('Новое имя поля');kind=QComboBox();kind.addItems(TYPES)
        for w in [action,field,new,kind]:layout.addWidget(w)
        def change(i):field.setEnabled(i!=0);new.setEnabled(i in (0,1));kind.setEnabled(i in (0,2))
        action.currentIndexChanged.connect(change);change(0)
        layout.addWidget(label('Перед изменением структуры создаётся резервная копия таблицы.','sub'))
        box=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel);layout.addWidget(box);box.rejected.connect(d.reject)
        box.button(QDialogButtonBox.Apply).clicked.connect(d.accept)
        if d.exec()!=QDialog.Accepted:return
        index=action.currentIndex();name=self.table_name;db=self.db
        if index in (2,3) and not confirm(self,'Изменение типа или удаление поля может привести к потере его данных. Продолжить?'):return
        f=new.text().strip() if index==0 else field.currentText();ty=kind.currentText() if index in (0,2) else None;nn=new.text().strip()
        def work():
            db.backup(BACKUPS/f'structure_{name}_{uuid.uuid4().hex[:8]}.dump',name)
            db.change_column(name,['add','rename','type','drop'][index],f,ty,nn)
        self.job(work,lambda _:self.table_selected(self.table_list.currentItem()))

    def build_queries(self):
        page=QWidget();layout=QHBoxLayout(page);split=QSplitter();layout.addWidget(split)
        side=QWidget();sl=QVBoxLayout(side);self.query_group=QComboBox();self.query_group.addItems(['Все запросы','ЛР5','ЛР6','Мои запросы']);sl.addWidget(self.query_group)
        self.query_list=QListWidget();self.query_list.setWordWrap(True);sl.addWidget(self.query_list);sl.addWidget(button('Сохранить каталог в файл',self.export_catalog));sl.addWidget(button('Импорт запросов',self.import_queries));split.addWidget(side)
        body=QWidget();bl=QVBoxLayout(body);self.query_title=label('Готовые запросы','title');bl.addWidget(self.query_title)
        self.query_desc=label('Выбери запрос и нажми «Выполнить». Писать SQL не требуется.','sub');bl.addWidget(self.query_desc)
        self.sql_preview=QPlainTextEdit();self.sql_preview.setReadOnly(True);self.sql_preview.setMaximumHeight(215);bl.addWidget(self.sql_preview)
        bl.addWidget(row(button('Выполнить',self.run_catalog,'primary'),button('В мои запросы',self.copy_query),button('Открыть конструктор',self.edit_design),button('Сохранить SQL',self.export_sql)))
        bl.addWidget(row(button('Переименовать мой запрос',self.rename_custom),button('Удалить мой запрос',self.delete_custom),None))
        self.query_table=grid();bl.addWidget(ResultArea(self.query_table,self.export_catalog_result));self.query_info=label('','sub');bl.addWidget(self.query_info);split.addWidget(body);split.setSizes([320,1000])
        self.tabs.addTab(page,'Запросы ЛР5–6');self.query_group.currentTextChanged.connect(self.refresh_catalog);self.query_list.currentItemChanged.connect(self.query_selected);self.refresh_catalog()
    def refresh_catalog(self):
        group=self.query_group.currentText();self.query_list.clear()
        for q in self.catalog+self.custom:
            if group!='Все запросы' and q['group']!=group:continue
            item=QListWidgetItem(q['group']+' · '+q['title']);item.setData(Qt.UserRole,q);self.query_list.addItem(item)
        if self.query_list.count():self.query_list.setCurrentRow(0)
    def query_selected(self,item,previous=None):
        if not item:return
        q=item.data(Qt.UserRole);self.query_title.setText(q['title']);self.query_desc.setText(q.get('description',''))
        self.sql_preview.setPlainText(q['sql']);self.current_query=None;show_result(self.query_table,([],[],False));self.query_info.setText('')
    def run_catalog(self):
        if not self.require_db() or not self.query_list.currentItem():return
        q=self.query_list.currentItem().data(Qt.UserRole);db=self.db;query=q['sql'];self.query_info.setText('Выполняется…')
        def done(result):
            if not self.query_list.currentItem() or self.query_list.currentItem().data(Qt.UserRole)['sql']!=query:return
            self.current_query=read_query(query);self.query_source=db;show_result(self.query_table,result)
            self.query_info.setText(f'Получено строк: {len(result[1])}'+(' · показаны первые 1000, экспорт содержит все' if result[2] else ''))
        self.job(lambda:db.select(query,validate=True),done,lambda msg:(self.query_info.setText('Ошибка'),error(self,msg)))
    def save_custom(self,title,query,builder=None,query_id=None):
        read_query(query);item={'id':query_id or uuid.uuid4().hex,'group':'Мои запросы','title':title,'sql':query,'description':'Сохранённый запрос'}
        if builder:item['builder']=builder;item['description']='Создан в визуальном конструкторе. Можно открыть и изменить настройки.'
        self.custom=[q for q in self.custom if q['id']!=item['id']];self.custom.append(item)
        write_json(DATA/'queries.json',self.custom);self.refresh_catalog()
        return item['id']
    def copy_query(self):
        if self.query_list.currentItem():
            q=self.query_list.currentItem().data(Qt.UserRole);self.save_custom(q['title'],q['sql'],q.get('builder'));self.status.setText('Запрос сохранён.')
    def edit_design(self):
        if not self.query_list.currentItem():return
        q=self.query_list.currentItem().data(Qt.UserRole)
        if not q.get('builder'):
            QMessageBox.information(self,'Конструктор','Этот запрос сохранён как SQL. Для изменения через формы создай новый запрос на вкладке «Конструктор запросов».');return
        self.builder.load_saved(q['title'],q['builder'],q['id']);self.tabs.setCurrentWidget(self.builder)
    def rename_custom(self):
        if not self.query_list.currentItem():return
        q=self.query_list.currentItem().data(Qt.UserRole)
        if q['group']!='Мои запросы':error(self,'Сначала сохрани копию в «Мои запросы».');return
        name,ok=QInputDialog.getText(self,'Название запроса','Новое название:',text=q['title'])
        if ok and name.strip():
            for item in self.custom:
                if item['id']==q['id']:item['title']=name.strip()
            write_json(DATA/'queries.json',self.custom);self.refresh_catalog()
    def delete_custom(self):
        if not self.query_list.currentItem():return
        q=self.query_list.currentItem().data(Qt.UserRole)
        if q['group']!='Мои запросы':error(self,'Готовые запросы лабораторных работ остаются в каталоге. Удалять можно личные запросы.');return
        if confirm(self,'Удалить сохранённый запрос «'+q['title']+'»?'):
            self.custom=[x for x in self.custom if x['id']!=q['id']];write_json(DATA/'queries.json',self.custom);self.refresh_catalog()
    def export_sql(self):
        if not self.query_list.currentItem():return
        path,_=QFileDialog.getSaveFileName(self,'Сохранить запрос',str(ROOT/'query.sql'),'SQL (*.sql)')
        if path:Path(path).write_text(self.query_list.currentItem().data(Qt.UserRole)['sql'],encoding='utf-8')
    def export_catalog(self):
        path,_=QFileDialog.getSaveFileName(self,'Сохранить каталог',str(ROOT/'queries.json'),'JSON (*.json)')
        if path:write_json(path,self.catalog+self.custom)
    def import_queries(self):
        path,_=QFileDialog.getOpenFileName(self,'Импорт запросов',str(ROOT),'JSON (*.json)')
        if not path:return
        try:
            values=load_json(path)
            if not isinstance(values,list):raise ValueError('Нужен массив запросов JSON.')
            prepared=[]
            for v in values:
                item={'id':uuid.uuid4().hex,'group':'Мои запросы','title':str(v['title']),'description':str(v.get('description','')),'sql':read_query(v['sql'])}
                if isinstance(v.get('builder'),dict):item['builder']=v['builder']
                prepared.append(item)
            self.custom+=prepared;write_json(DATA/'queries.json',self.custom);self.refresh_catalog()
        except Exception as e:error(self,e)
    def export_query(self,db,query,params):
        path,_=QFileDialog.getSaveFileName(self,'Экспорт всех строк результата',str(ROOT/'result.xlsx'),'Excel (*.xlsx);;CSV (*.csv)')
        if path:self.job(lambda:db.export(query,params,path),lambda count:self.status.setText(f'Сохранено {count} строк: {path}'))
    def export_table(self):
        if self.require_db() and hasattr(self,'table_query'):self.export_query(self.db,self.table_query,self.table_params)
    def export_catalog_result(self):
        if self.current_query:self.export_query(self.query_source,self.current_query,[])
        else:error(self,'Сначала выполни выбранный запрос.')

    def build_backup(self):
        page=QWidget();layout=QVBoxLayout(page);layout.addWidget(label('Резервные копии и восстановление','title'))
        layout.addWidget(label('Копия .dump сохраняет структуру и данные. Excel предназначен для просмотра и не заменяет резервную копию.','sub'))
        a=QGroupBox('Сохранить');al=QVBoxLayout(a)
        al.addWidget(row(button('Вся база → .dump',lambda:self.make_backup(False)),button('Выбранная таблица → .dump',lambda:self.make_backup(True)),button('Строки таблицы → JSON',self.backup_rows)))
        layout.addWidget(a)
        b=QGroupBox('Восстановить');bl=QVBoxLayout(b)
        bl.addWidget(label('Вся база восстанавливается под новым именем. Для таблицы нужны .dump и соседний .dump.json. Строки с существующими ключами пропускаются.','sub'))
        bl.addWidget(row(button('Базу под новым именем',self.restore_db),button('Таблицу из .dump',self.restore_table),button('Удалённые строки из JSON',self.restore_rows)))
        layout.addWidget(b)
        layout.addWidget(label('Перед удалением строки сохраняется её JSON-копия. Перед удалением таблицы или изменением её структуры создаётся .dump.','sub'))
        layout.addWidget(button('Открыть папку резервных копий',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(BACKUPS)))))
        layout.addStretch();self.tabs.addTab(page,'Резервные копии')
    def make_backup(self,one_table):
        if not self.require_db():return
        table=self.table_name if one_table else None
        if one_table and not table:return
        path,_=QFileDialog.getSaveFileName(self,'Резервная копия',str(BACKUPS/f'{table or self.config["dbname"]}_{dt.datetime.now():%Y%m%d_%H%M%S}.dump'),'PostgreSQL (*.dump)')
        if path:self.status.setText('Создаю резервную копию…');self.job(lambda:self.db.backup(path,table),lambda _:self.status.setText('Копия сохранена: '+path))
    def backup_rows(self):
        if not self.require_db() or not self.table_name:return
        name=self.table_name;path=BACKUPS/f'rows_{name}_{uuid.uuid4().hex[:8]}.json'
        self.job(lambda:self.db.snapshot_rows(name,path),lambda n:self.status.setText(f'Сохранено {n} строк: {path}'))
    def restore_rows(self):
        if not self.require_db():return
        path,_=QFileDialog.getOpenFileName(self,'Копия строк',str(BACKUPS),'JSON (*.json)')
        if path and confirm(self,'Добавить отсутствующие записи из копии? Существующие записи не будут перезаписаны.'):
            self.job(lambda:self.db.restore_rows(path),lambda r:(self.load_table(),QMessageBox.information(self,'Восстановление',f'Добавлено: {r[0]}. Пропущено: {r[1]}.')))
    def restore_table(self):
        if not self.require_db():return
        path,_=QFileDialog.getOpenFileName(self,'Копия таблицы',str(BACKUPS),'PostgreSQL (*.dump)')
        if path and confirm(self,'Заменить таблицу её состоянием из копии? Текущие изменения этой таблицы будут потеряны. Зависимости могут блокировать замену.'):
            self.job(lambda:self.db.restore_table(path),lambda _:self.refresh_tables())
    def restore_db(self):
        if not self.require_db():return
        path,_=QFileDialog.getOpenFileName(self,'Копия базы',str(BACKUPS),'PostgreSQL (*.dump)')
        if not path:return
        name,ok=QInputDialog.getText(self,'Новая база','Имя новой базы:',text='bank_restored_'+dt.datetime.now().strftime('%H%M%S'))
        if ok:self.job(lambda:self.db.restore_database(path,name),lambda n:QMessageBox.information(self,'Восстановление',f'Создана база {n}. Выбери её в настройках подключения.'))
    def open_assistant(self):
        if self.companion:
            self.companion.show_panel();return
        if self.require_db():
            d=AssistantWindow(self);self.ai_windows.append(d);d.show()
    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.WindowStateChange and getattr(self,'companion',None):
            self.companion.sync_minimized(self.isMinimized())

    def closeEvent(self,event):
        if self.companion and not self.companion.quitting:
            self.hide();event.ignore();return
        if self.jobs:error(self,'Дождись завершения операций перед закрытием.');event.ignore();return
        self.assistant.stop();event.accept()


def main():
    app=QApplication(sys.argv);app.setStyle('Fusion');app.setStyleSheet(STYLE)
    def uncaught(kind,value,tb):
        (DATA/'last-error.txt').write_text(''.join(traceback.format_exception(kind,value,tb)),encoding='utf-8')
        QMessageBox.warning(None,'BankDesk',str(value))
    sys.excepthook=uncaught
    app.setApplicationName('BankDesk');app.setQuitOnLastWindowClosed(False)
    from companion import Companion,icon
    from instance import SingleInstance
    instance=SingleInstance()
    if not instance.start(lambda:window.companion.show_main()):
        instance.close();return 0
    app.setWindowIcon(icon());window=MainWindow();window.companion=Companion(window);window.show()
    app.aboutToQuit.connect(window.companion.shutdown)
    app.aboutToQuit.connect(instance.close)
    return app.exec()


if __name__=='__main__':sys.exit(main())
