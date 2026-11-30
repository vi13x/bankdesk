"""The same result tools on tables, saved queries, builder and assistant."""
import csv
import io
import decimal
from PySide6.QtCore import Qt,QSortFilterProxyModel
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLineEdit,QLabel,QPushButton,QApplication


class ResultProxy(QSortFilterProxyModel):
    def lessThan(self,left,right):
        source=self.sourceModel();a=source.rows[left.row()][left.column()];b=source.rows[right.row()][right.column()]
        if a is None:return b is not None
        if b is None:return False
        if isinstance(a,(int,float,decimal.Decimal)) and isinstance(b,(int,float,decimal.Decimal)):return a<b
        try:return a<b
        except TypeError:return str(a).casefold()<str(b).casefold()


class ResultArea(QWidget):
    def __init__(self,view,export):
        super().__init__();self.view=view;self.source=None;self.proxy=ResultProxy(self)
        self.proxy.setFilterKeyColumn(-1);self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        tools=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText('Поиск в показанных строках');self.search.setClearButtonEnabled(True)
        self.search.setToolTip('Быстрый поиск только в загруженных строках. Для полного отбора используй условия запроса.')
        self.copy=QPushButton('Копировать');self.copy.clicked.connect(self.copy_rows)
        self.export=QPushButton('Экспорт…');self.export.clicked.connect(export)
        self.export.setToolTip('Экспорт всех строк SQL-запроса. Поиск по показанным строкам не меняет запрос.')
        tools.addWidget(self.search,1);tools.addWidget(self.copy);tools.addWidget(self.export);layout.addLayout(tools);layout.addWidget(view,1)
        self.count=QLabel('Результат ещё не загружен');self.count.setObjectName('sub');layout.addWidget(self.count)
        self.search.textChanged.connect(self.filter);self.view.setSortingEnabled(True);self.view.result_area=self
        self.proxy.rowsInserted.connect(self.update_count);self.proxy.rowsRemoved.connect(self.update_count);self.proxy.modelReset.connect(self.update_count)
        self.copy.setEnabled(False);self.export.setEnabled(False)

    def set_source(self,model):
        self.source=model;self.proxy.setSourceModel(model);self.view.setModel(self.proxy);self.view.sortByColumn(-1,Qt.AscendingOrder)
        self.copy.setEnabled(bool(model.rows));self.export.setEnabled(bool(model.columns));self.update_count()

    def filter(self,value):self.proxy.setFilterFixedString(value);self.update_count()
    def update_count(self,*_):
        count=self.proxy.rowCount();total=self.source.rowCount() if self.source else 0
        self.count.setText(f'На экране: {count} из {total} загруженных · сортировка — по заголовку столбца')

    def record(self,index):
        source=self.proxy.mapToSource(index)
        return dict(zip(self.source.columns,self.source.rows[source.row()]))

    def copy_rows(self):
        if not self.source:return
        selected=self.view.selectionModel().selectedRows()
        indexes=[i.row() for i in selected] or list(range(self.proxy.rowCount()))
        stream=io.StringIO();writer=csv.writer(stream,delimiter='\t',lineterminator='\n');writer.writerow(self.source.columns)
        for i in indexes:
            row=self.source.rows[self.proxy.mapToSource(self.proxy.index(i,0)).row()]
            writer.writerow(['' if v is None else str(v) for v in row])
        QApplication.clipboard().setText(stream.getvalue())
