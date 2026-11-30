"""Visual query designer: structured recipes, not a free-form SQL editor."""
import copy
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,
    QComboBox,QListWidget,QListWidgetItem,QCheckBox,QSpinBox,QTabWidget,QSplitter,
    QPlainTextEdit,QScrollArea,QGroupBox,QMessageBox)

from core import OPERATORS


def text(value):
    w=QLabel(value);w.setWordWrap(True);return w


def btn(value,fn,primary=False):
    w=QPushButton(value);w.clicked.connect(fn)
    if primary:w.setObjectName('primary')
    return w


def line(*widgets):
    w=QWidget();layout=QHBoxLayout(w);layout.setContentsMargins(0,0,0,0)
    for item in widgets:
        if item is None:layout.addStretch()
        else:layout.addWidget(item)
    return w


class Calculation(QWidget):
    def __init__(self,fields,remove,changed):
        super().__init__();layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.fn=QComboBox();self.fn.addItems(['COUNT','SUM','AVG','MIN','MAX'])
        self.field=QComboBox();self.field.setMinimumWidth(250);self.field.addItems(['*']+fields)
        self.alias=QLineEdit();self.alias.setPlaceholderText('Имя результата, например avg_salary')
        for w in [self.fn,self.field,self.alias,btn('×',lambda:remove(self))]:layout.addWidget(w)
        self.fn.currentTextChanged.connect(changed);self.field.currentTextChanged.connect(changed);self.alias.textChanged.connect(changed)
    def value(self):return {'function':self.fn.currentText(),'field':self.field.currentText(),'alias':self.alias.text().strip()}


class Condition(QWidget):
    def __init__(self,fields,remove,changed):
        super().__init__();layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.field=QComboBox();self.field.setMinimumWidth(210);self.field.addItems(fields);self.op=QComboBox();self.op.addItems(OPERATORS)
        self.value=QLineEdit();self.value.setPlaceholderText('Значение');self.second=QLineEdit();self.second.setPlaceholderText('Верхняя граница');self.second.hide()
        for w in [self.field,self.op,self.value,self.second,btn('×',lambda:remove(self))]:layout.addWidget(w)
        self.op.currentTextChanged.connect(self.update_op)
        self.field.currentTextChanged.connect(changed);self.op.currentTextChanged.connect(changed)
        self.value.textChanged.connect(changed);self.second.textChanged.connect(changed)
    def update_op(self,value):self.second.setVisible(value=='между');self.value.setEnabled(value not in ('пусто (NULL)','не NULL'))
    def spec(self):return [self.field.currentText(),self.op.currentText(),self.value.text(),self.second.text()]
    def load(self,value):
        self.field.setCurrentText(value[0]);self.op.setCurrentText(value[1]);self.value.setText(value[2]);self.second.setText(value[3])


class QueryBuilder(QWidget):
    def __init__(self,main):
        super().__init__();self.main=main;self.schema={};self.relations=[];self.joins=[]
        self.calculations=[];self.conditions=[];self.having_rows=[];self.loading=False;self.executed=None;self.executed_spec=None;self.saved_id=None
        layout=QVBoxLayout(self);title=text('Конструктор запросов');title.setObjectName('title');layout.addWidget(title)
        self.name=QLineEdit();self.name.setPlaceholderText('Название запроса — например «Зарплаты кредитного отдела»')
        layout.addWidget(line(self.name,btn('Новый',self.new),btn('Показать SQL',self.preview),btn('Выполнить',self.run,True),btn('Сохранить',self.save)))
        self.steps=QTabWidget();layout.addWidget(self.steps)
        self.build_fields();self.build_conditions();self.build_output()
        self.note=text('Выбери таблицу и отметь нужные поля. SQL будет составлен автоматически.');self.note.setObjectName('sub');layout.addWidget(self.note)

    def build_fields(self):
        page=QWidget();layout=QHBoxLayout(page);split=QSplitter();layout.addWidget(split)
        left=QWidget();ll=QVBoxLayout(left);ll.addWidget(text('Основная таблица'));self.base=QComboBox();ll.addWidget(self.base)
        ll.addWidget(text('Связи с другими таблицами'))
        self.relation=QComboBox();self.kind=QComboBox();self.kind.addItems(['INNER','LEFT','RIGHT','FULL'])
        ll.addWidget(self.relation);ll.addWidget(line(self.kind,btn('+ Добавить связь',self.add_join)))
        ll.addWidget(text('INNER — только совпадения. LEFT — все строки уже выбранных таблиц. RIGHT — все строки новой таблицы. FULL — обе стороны.'))
        self.join_list=QListWidget();ll.addWidget(self.join_list)
        ll.addWidget(btn('Убрать последнюю связь',self.remove_join));ll.addStretch();split.addWidget(left)
        right=QWidget();rl=QVBoxLayout(right);rl.addWidget(text('Поля результата / поля группировки'))
        rl.addWidget(line(btn('Выбрать все',lambda:self.check_all(True)),btn('Снять выбор',lambda:self.check_all(False))))
        self.fields=QListWidget();rl.addWidget(self.fields);self.distinct=QCheckBox('Убрать одинаковые строки (DISTINCT)');rl.addWidget(self.distinct)
        rl.addWidget(text('При добавлении расчётов отмеченные здесь поля становятся группами. Для итогов по отделам оставь только department; для общего итога сними все поля.'))
        split.addWidget(right);split.setSizes([480,720]);self.steps.addTab(page,'1. Таблицы и поля')
        self.base.currentTextChanged.connect(self.base_changed);self.fields.itemChanged.connect(self.changed);self.distinct.toggled.connect(self.changed)

    def build_conditions(self):
        page=QScrollArea();page.setWidgetResizable(True);body=QWidget();layout=QVBoxLayout(body)
        a=QGroupBox('Фильтры строк — WHERE');al=QVBoxLayout(a);self.logic=QComboBox();self.logic.addItem('Все условия (AND)','AND');self.logic.addItem('Любое условие (OR)','OR')
        al.addWidget(line(btn('+ Условие',self.add_condition),self.logic,None));self.condition_layout=QVBoxLayout();al.addLayout(self.condition_layout);layout.addWidget(a)
        b=QGroupBox('Расчёты и группировка');bl=QVBoxLayout(b)
        bl.addWidget(text('COUNT — количество, SUM — сумма, AVG — среднее, MIN/MAX — границы. Для суммы и среднего выбери числовое поле.'))
        bl.addWidget(btn('+ Расчёт',self.add_calculation));self.calculation_layout=QVBoxLayout();bl.addLayout(self.calculation_layout);layout.addWidget(b)
        c=QGroupBox('Фильтры итогов — HAVING');cl=QVBoxLayout(c);cl.addWidget(btn('+ Условие на расчёт',self.add_having));self.having_layout=QVBoxLayout();cl.addLayout(self.having_layout);layout.addWidget(c)
        self.sort=QComboBox();self.sort.setMinimumWidth(240);self.descending=QCheckBox('По убыванию');self.limit=QSpinBox();self.limit.setRange(0,1000000);self.limit.setSpecialValueText('Все строки')
        layout.addWidget(line(text('Сортировать по'),self.sort,self.descending,None,text('Лимит'),self.limit))
        layout.addStretch();page.setWidget(body);self.steps.addTab(page,'2. Условия и расчёты')
        self.logic.currentTextChanged.connect(self.changed);self.descending.toggled.connect(self.changed);self.limit.valueChanged.connect(self.changed);self.sort.currentTextChanged.connect(self.changed)

    def build_output(self):
        page=QWidget();layout=QVBoxLayout(page);self.sql=QPlainTextEdit();self.sql.setReadOnly(True);self.sql.setMaximumHeight(190);layout.addWidget(self.sql)
        layout.addWidget(text('Результат выполнения'))
        self.result=self.main.make_grid();layout.addWidget(self.main.make_result_area(self.result,self.export));self.steps.addTab(page,'3. SQL и результат')

    def changed(self,*_):
        if self.loading:return
        self.executed=None;self.executed_spec=None
        self.note.setText('Настройки изменены. Нажми «Выполнить», чтобы получить актуальный результат.')
        self.refresh_sort()

    def set_tables(self,tables):
        self.loading=True;self.base.clear();self.base.addItems(tables);self.loading=False
        if tables:self.load_schema()

    def load_schema(self):
        if not self.main.db:return
        db=self.main.db
        def done(result):
            if self.main.db is not db:return
            self.schema,self.relations=result;self.base_changed()
        self.main.job(db.builder_schema,done)

    def base_changed(self,*_):
        if self.loading or not self.schema:return
        self.joins=[];self.join_list.clear();self.clear_conditions();self.refresh_fields();self.changed()

    def active_tables(self):
        active=[self.base.currentText()]
        for request in self.joins:
            relation=next((r for r in self.relations if r['name']==request['name'] and r['source']==request['source']),None)
            if relation:active.append(relation['target'] if relation['source'] in active else relation['source'])
        return active

    def all_fields(self):return [t+'.'+c['name'] for t in self.active_tables() for c in self.schema.get(t,[])]

    def refresh_fields(self,preserve=False):
        old={self.fields.item(i).text() for i in range(self.fields.count()) if self.fields.item(i).checkState()==Qt.Checked} if preserve else set()
        self.loading=True;self.fields.clear()
        for f in self.all_fields():
            item=QListWidgetItem(f);item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if f in old else Qt.Unchecked);self.fields.addItem(item)
        self.relation.clear();active=self.active_tables()
        for r in self.relations:
            if (r['source'] in active)!=(r['target'] in active):
                self.relation.addItem(r['source']+'.'+','.join(r['source_columns'])+' → '+r['target']+'.'+','.join(r['target_columns']),r)
        self.loading=False;self.refresh_sort()

    def add_join(self):
        relation=self.relation.currentData()
        if not relation:return
        self.joins.append({'name':relation['name'],'source':relation['source'],'type':self.kind.currentText()})
        self.join_list.addItem(self.kind.currentText()+' · '+self.relation.currentText())
        self.refresh_fields(True);self.refresh_condition_fields();self.changed()

    def remove_join(self):
        if not self.joins:return
        self.joins.pop();self.join_list.takeItem(self.join_list.count()-1)
        self.refresh_fields(True);self.clear_conditions();self.changed()

    def check_all(self,value):
        self.loading=True
        for i in range(self.fields.count()):self.fields.item(i).setCheckState(Qt.Checked if value else Qt.Unchecked)
        self.loading=False;self.changed()

    def refresh_condition_fields(self):
        self.loading=True
        for r in self.conditions:
            old=r.field.currentText();r.field.clear();r.field.addItems(self.all_fields());r.field.setCurrentText(old)
        for r in self.calculations:
            old=r.field.currentText();r.field.clear();r.field.addItems(['*']+self.all_fields());r.field.setCurrentText(old)
        self.loading=False

    def clear_conditions(self):
        self.loading=True
        for group in (self.conditions,self.calculations,self.having_rows):
            for r in group:r.deleteLater()
            group.clear()
        self.loading=False

    def add_condition(self):
        r=Condition(self.all_fields(),lambda v:self.remove_row(self.conditions,v),self.changed);self.conditions.append(r);self.condition_layout.addWidget(r);self.changed();return r

    def add_calculation(self):
        r=Calculation(self.all_fields(),lambda v:self.remove_row(self.calculations,v),self.calculation_changed)
        self.calculations.append(r);r.alias.setText('result_'+str(len(self.calculations)));self.calculation_layout.addWidget(r);self.changed();return r

    def calculation_changed(self,*_):
        if self.loading:return
        self.loading=True;names=[r.alias.text().strip() for r in self.calculations if r.alias.text().strip()]
        for r in self.having_rows:
            old=r.field.currentText();r.field.clear();r.field.addItems(names);r.field.setCurrentText(old)
        self.loading=False;self.changed()

    def add_having(self):
        names=[r.alias.text().strip() for r in self.calculations if r.alias.text().strip()]
        if not names:QMessageBox.information(self,'Расчёты','Сначала добавь расчёт и задай имя результата.');return
        r=Condition(names,lambda v:self.remove_row(self.having_rows,v),self.changed);self.having_rows.append(r);self.having_layout.addWidget(r);self.changed();return r

    def remove_row(self,group,r):group.remove(r);r.deleteLater();self.calculation_changed()

    def refresh_sort(self):
        if not hasattr(self,'sort'):return
        names=[self.fields.item(i).text().replace('.','__') for i in range(self.fields.count()) if self.fields.item(i).checkState()==Qt.Checked]
        names += [r.alias.text().strip() for r in self.calculations if r.alias.text().strip()]
        old=self.sort.currentText();self.sort.blockSignals(True);self.sort.clear();self.sort.addItem('Без сортировки','')
        for name in names:self.sort.addItem(name,name)
        if old in names:self.sort.setCurrentText(old)
        self.sort.blockSignals(False)

    def specification(self):
        return {'base':self.base.currentText(),'joins':copy.deepcopy(self.joins),
            'fields':[self.fields.item(i).text() for i in range(self.fields.count()) if self.fields.item(i).checkState()==Qt.Checked],
            'aggregates':[r.value() for r in self.calculations],'filters':[r.spec() for r in self.conditions],
            'having':[r.spec() for r in self.having_rows],'logic':self.logic.currentData(),
            'distinct':self.distinct.isChecked(),'sort':self.sort.currentData() or '',
            'descending':self.descending.isChecked(),'limit':self.limit.value()}

    def preview(self):
        if not self.main.require_db():return
        spec=self.specification();db=self.main.db
        self.main.job(lambda:db.build_query(spec),lambda query:self.show_sql(query))

    def show_sql(self,query):
        import sqlglot
        try:query=sqlglot.transpile(query,read='postgres',write='postgres',pretty=True)[0]
        except Exception:pass
        self.sql.setPlainText(query);self.steps.setCurrentIndex(2)

    def run(self):
        if not self.main.require_db():return
        spec=self.specification();db=self.main.db;self.note.setText('Составляю и выполняю запрос…')
        def work():
            query=db.build_query(spec);return query,db.select(query,validate=True)
        def done(value):
            query,result=value
            if self.specification()!=spec:return
            self.executed=(db,query);self.executed_spec=spec;self.show_sql(query);self.main.render_result(self.result,result)
            self.note.setText(f'Получено строк: {len(result[1])}'+(' · на экране первые 1000, экспорт выгружает весь результат' if result[2] else ''))
        self.main.job(work,done)

    def save(self):
        if not self.main.require_db():return
        name=self.name.text().strip()
        if not name:QMessageBox.information(self,'Название','Введи название запроса в верхнем поле.');return
        spec=self.specification();db=self.main.db
        def done(query):
            self.saved_id=self.main.save_custom(name,query,builder=spec,query_id=self.saved_id);self.note.setText('Сохранено в «Мои запросы». Там можно снова открыть конструктор.')
        self.main.job(lambda:db.build_query(spec),done)

    def export(self):
        if not self.executed:QMessageBox.information(self,'Результат','Сначала выполни запрос с текущими настройками.');return
        db,query=self.executed;self.main.export_query(db,query,[])

    def new(self):
        self.saved_id=None
        self.name.clear();self.distinct.setChecked(False);self.limit.setValue(0);self.descending.setChecked(False)
        self.base_changed();self.sql.clear();self.steps.setCurrentIndex(0)

    def load_saved(self,name,spec,query_id=None):
        if not self.main.require_db():return
        db=self.main.db
        def done(result):
            self.saved_id=query_id
            self.schema,self.relations=result
            if spec['base'] not in self.schema:raise ValueError('Таблица сохранённого запроса отсутствует.')
            self.loading=True;self.base.clear();self.base.addItems(self.schema);self.base.setCurrentText(spec['base']);self.loading=False
            self.base_changed();self.loading=True;self.name.setText(name);self.joins=copy.deepcopy(spec.get('joins',[]));self.join_list.clear()
            for j in self.joins:self.join_list.addItem(j['type']+' · '+j['source']+' / '+j['name'])
            self.refresh_fields();self.loading=True
            for i in range(self.fields.count()):self.fields.item(i).setCheckState(Qt.Checked if self.fields.item(i).text() in spec['fields'] else Qt.Unchecked)
            self.loading=False
            for value in spec.get('filters',[]):self.add_condition().load(value)
            for value in spec.get('aggregates',[]):
                r=self.add_calculation();r.fn.setCurrentText(value['function']);r.field.setCurrentText(value['field']);r.alias.setText(value['alias'])
            for value in spec.get('having',[]):self.add_having().load(value)
            self.logic.setCurrentIndex(1 if spec.get('logic')=='OR' else 0);self.distinct.setChecked(spec.get('distinct',False))
            self.descending.setChecked(spec.get('descending',False));self.limit.setValue(spec.get('limit',0));self.refresh_sort()
            index=self.sort.findData(spec.get('sort',''));self.sort.setCurrentIndex(max(0,index));self.steps.setCurrentIndex(0);self.changed()
        self.main.job(db.builder_schema,done)
